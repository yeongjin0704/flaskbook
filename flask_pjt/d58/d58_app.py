import csv
import ipaddress
import threading
import time

from pathlib import Path

import cv2
from flask import Flask, Response, jsonify, render_template, request
from ultralytics import YOLO

"""여러 카메라 영상을 한 화면에서 보고, 등록·삭제·녹화하는 Flask 앱."""
model = YOLO("yolo26n.pt")
model_lock = threading.Lock()

app = Flask(__name__)

STREAM_URL = "http://{address}/stream"
RECORD_DIR = Path(__file__).parent / "recordings"
RECORD_FPS = 10
cameras = {}
hubs = {}
hubs_lock = threading.Lock()
LOG_FILE = Path("logs/detections.csv")
LOG_SECONDS = 2
log_look = threading.Lock()
LOG_FILE.parent.mkdir(exist_ok=True)



def check_name(name) -> bool:
    """카메라 이름이 글자·숫자로만 1~20자인지 검사한다."""
    return 1 <= len(name) <= 20 and name.isalnum()


def check_address(text) -> bool:
    """주소가 내부(사설) IPv4 + 올바른 포트인지 검사한다. 예: 192.168.0.23:8080/video"""
    text = text.partition("/")[0]
    host, colon, port = text.partition(":")
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        return False
    if not ip.is_private:
        return False
    return port == "" or (port.isdigit() and int(port) <= 65535)


def save_log(name,result) -> None:
    counts = {}
    for number in result.boxes.cls:
        label = result.names[int(number)]
        if label in counts:
            counts[label] += 1
        else:
            counts[label] = 1


    now = time.strftime("%Y-%m-%d %H:%M:%S")
    with log_look:
        with open(LOG_FILE, "a", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            if file.tell() == 0:
                writer.writerow(["시각", "카메라", "종류", "개수"])
            for label in counts:
                writer.writerow([now, label, counts[label], counts[label]])


def read_camera(hub, url, name) -> None:
    """(백그라운드 스레드) 카메라에서 프레임을 계속 읽어 hub에 JPEG로 넣고, 녹화 중이면 mp4로 저장한다.

    보는 사람도 녹화도 없이 5초가 지나면 스스로 멈춘다.
    """
    capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
    quiet_since = time.time()
    last_log = time.monotonic() - LOG_SECONDS
    writer = None
    next_time = 0.0
    try:
        while capture.isOpened() and hub["alive"]:
            if hub["viewers"] > 0 or hub["recording"]:
                quiet_since = time.time()
            elif time.time() - quiet_since > 5:
                with hubs_lock:
                    if hub["viewers"] == 0 and not hub["recording"]:
                        hub["alive"] = False
                        break

            ok, frame = capture.read()
            if not ok:
                break
            if hub["recording"]:
                if writer is None:
                    RECORD_DIR.mkdir(exist_ok=True)
                    file_name = name + "-" + time.strftime("%H%M%S") + ".mp4"
                    height, width = frame.shape[:2]
                    writer = cv2.VideoWriter(str(RECORD_DIR / file_name), cv2.VideoWriter_fourcc(*"mp4v"), RECORD_FPS, (width, height))
                    hub["record_file"] = file_name
                    next_time = time.time()
                now = time.time()
                if now >= next_time > 1:
                    next_time = now
                while now >= next_time:
                    writer.write(frame)
                    next_time += 1 / RECORD_FPS
            elif writer is not None:
                writer.release()
                writer = None

            with model_lock:
                results = model(frame, verbose=False)
            result = results[0]
            now_log = time.monotonic()
            if now_log - last_log >= LOG_SECONDS:
                save_log(name, result)
                last_log = now_log
            priview = result.plot()
            encoded, buffer = cv2.imencode('.jpg', priview)

            if encoded:
                with hub["condition"]:
                    hub["number"] += 1
                    hub["jpeg"] = buffer.tobytes()
                    hub["condition"].notify_all()

    finally:
        capture.release()
        if writer is not None:
            writer.release()
        with hub["condition"]:
            hub["alive"] = False
            hub["recording"] = False
            hub["condition"].notify_all()


def get_hub (name) -> dict:
    """카메라 이름의 hub(영상 공유 상자)를 돌려준다. 없거나 꺼졌으면 새로 만들고 읽기 스레드를 켠다."""
    with hubs_lock:
        hub = hubs.get(name)
        if hub is None or not hub["alive"]:
            hub = {"condition" : threading.Condition(), "number" : 0,
                   "jpeg" : b"", "viewers" : 0, "alive" : True,
                   "recording" : False, "record_file" : ""}
            hubs[name] = hub
            address = cameras[name]
            if "/" in address:
                url = "http://" + address

            else:
                url = STREAM_URL.format(address=address)
            threading.Thread(target=read_camera, args=(hub, url, name), daemon=True).start()
        return hub

def watch(hub):
    """hub의 새 JPEG를 기다렸다가 MJPEG 조각(--frame)으로 하나씩 브라우저에 보내는 제너레이터."""
    with hubs_lock:
        hub["viewers"] += 1
    last_number = 0
    try:
        while True:
            with hub["condition"]:
                if hub["number"] == last_number and hub["alive"]:
                    hub["condition"].wait(timeout=10)
                number = hub["number"]
                jpeg = hub["jpeg"]
                alive = hub["alive"]

            if number == last_number:
                if not alive:
                    break
                continue
            last_number = number

            length = f"Content-Length: {len(jpeg)}\r\n".encode("ascii")
            yield (
                b'--frame\r\n'
                b'Content-Type: image/jpeg\r\n'
                + length
                + b'\r\n'
                + jpeg
                + b'\r\n'
            )
    finally:
        with hubs_lock:
            hub["viewers"] -= 1


@app.route("/")
def home() -> str:
    """메인 화면(multi_rec.html)을 보여준다."""
    return render_template("multi_rec.html")

@app.route("/api/cameras", methods=["GET"])
def list_cameras() -> Response:
    """등록된 카메라 이름 목록을 JSON으로 돌려준다."""
    return jsonify(sorted(cameras))

@app.route("/api/cameras", methods=["POST"])
def add_cameras() -> tuple:
    """카메라를 등록(또는 주소 변경)한다. 주소가 바뀌면 예전 hub는 끈다."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    name = str(data.get("name", "")).strip()
    address = str(data.get("address", "")).strip()
    address = address.removeprefix("http://").rstrip("/")

    if not check_name(name):
        return jsonify(error="이름은 글자와 숫자만 1~20자 입니다."), 400
    if not check_address(address):
        return jsonify(error="192.168.0.23 같은 내부(사설) IP 만 등록합니다."), 400

    changed = cameras.get(name) != address
    cameras[name] = address
    if changed:
        with hubs_lock:
            old_hub = hubs.pop(name, None)
            if old_hub is not None:
                old_hub["alive"] = False
    return jsonify(name=name, address=address), 201

@app.route("/api/cameras/<name>", methods=["DELETE"])
def delete_cameras(name) -> tuple:
    """카메라를 목록에서 지우고, 돌던 hub도 끈다."""
    if name not in cameras:
        return jsonify(error="등록되지 않은 카메라입니다."), 404
    del cameras[name]
    with hubs_lock:
        old_hub = hubs.pop(name, None)
        if old_hub is not None:
            old_hub["alive"] = False
    return jsonify(name=name), 200


@app.route("/api/records", methods=["GET"])
def list_records() -> Response:
    """카메라별 녹화 중 여부와 마지막 녹화 파일 이름을 돌려준다."""
    result = {}
    for name in cameras:
        hub = hubs.get(name)
        recording = hub is not None and hub["alive"] and hub["recording"]
        result[name] = {"recording": recording, "file" : hub["record_file"] if hub else ""}
    return jsonify(result)


@app.route("/api/cameras/<name>/record", methods=["POST"])
def set_record(name) -> tuple:
    """{"on": true/false} 를 받아 해당 카메라 녹화를 켜거나 끈다."""
    if name not in cameras:
        return jsonify(error="등록되지 않은 카메라입니다."), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    hub = get_hub(name)
    hub["recording"] = data.get("on") is True
    return jsonify(name=name, recording=hub["recording"]), 200



@app.route("/video/<name>")
def video(name):
    """카메라 영상을 MJPEG 스트림으로 브라우저에 보낸다 (<img src>로 사용)."""
    if name not in cameras:
        return jsonify(error="등록되지 않은 카메라입니다."), 404

    return Response(
        watch(get_hub(name)),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050)