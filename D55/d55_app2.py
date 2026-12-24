#D55 * 카메라별 탐지 결과를 CSV에 누적한다.
import csv
import ipaddress
import threading
import time

from pathlib import Path

import cv2
from flask import Flask, Response, jsonify, render_template, request
from ultralytics import YOLO

app = Flask(__name__)
model = YOLO("yolo26n.pt") # 시작할 때 모델 객체를 한 번 만든다
model_lock =threading.Lock() # 여러 일꾼이 모델을 동시에 호출하지 않게 한다

STREAM_URL = "http://{address}/stream"
RECORD_DIR = Path(__file__).parent / "recording" #녹화 파일들 모으는 폴더
RECORD_FPS = 10             #녹화 파일의 초당 징수
cameras = {} # 등록된 카메라 : 이름 -> 보드 IP. 처음에는 비어 있고, 화면에서 등록한다
hubs = {} # 방송허브 : 카메라 이름 -> 그 카메라의 방송허브 (딕셔너리)
hubs_lock = threading.Lock()  #방송허브 목록을 한 번에 한 사람만 고치게 하는 자물쇠
LOG_FILE = Path("logs/detections.csv") # CSV를 모으는 폴더 안의 파일
LOG_SECONDS = 2
log_lock = threading.Lock()  # CSV 읽기와 쓰기가 겹치지 않게 한다.
LOG_FILE.parent.mkdir(exist_ok=True)  # logs 폴더가 없으면 만든다.

def check_name(name) -> bool:
    """이름이 1~20자이고 글자와 숫자로만 되어 있으면 참."""
    return 1 <= len(name) <= 20 and name.isalnum()

def check_address(text) -> bool:
    """192.168.0.23 처럼 내부(시설) IP 만 장, 뒤에 : 숫자 가 붙은 주소도 받는다."""
    text = text.partition("/")[0] # 폰 IP캠처럼 뒤에 /video 같은 길이 붙어도 IP 부분만 검사
    host, colon, port = text.partition(":")
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        return False  # IP 모양이 아니면 거짓
    if not ip.is_private:
        return False  # 바깥(공인) IP 는 받지 않는다
    return port == "" or (port.isdigit() and int(port) <= 65535)


def save_log(name, result) -> None: # 반환 없음, 찾은 것을 종류별로 셰어 CSV 에 적는다
    """result 에서 찾은 것을 종류별로 제어, 시각, 카메라, 종류 , 개수를 한 줄씩 적는다."""
    counts = {} # 종류 -> 몇 개
    for number in result.boxes.cls:
        label = result.names[int(number)]
        if label in counts:
            counts[label] += 1
        else:
            counts[label] = 1

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    with log_lock:
        with open(LOG_FILE, "a", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            if file.tell() == 0:
                writer.writerow(["시각", "카메라", "종류", "개수"])
            for label in counts:
                writer.writerow([now, name, label, counts[label]])



def read_camera(hub, url, name):  # 반환 없음
    """카메라 하나를 읽는 일꾼: 녹화하고, YOLO 상자를 그린 장면을 방송허브에 올린다.
    방송허브가 닫히거나, 보는 사람도 녹화도 없이 5초가 지나면 끝난다."""
    capture = cv2.VideoCapture(url)
    quiet_since = time.time()
    last_log = time.monotonic() - LOG_SECONDS # 첫 장면부터 기록할 수 있게 한다.
    writer = None      # 녹화 중일 때만 파일을 쓰는 객체가 들어간다
    next_time = 0.0    # 다음 녹화 장면을 쓸 시각
    idle_since = None  # 보는 사람도 녹화도 없어진 시각
    try:
        while hub["alive"]:
            if hub["viewers"] == 0 and not hub["recording"]:
                if idle_since is None:
                    idle_since = time.time()
                elif time.time() - idle_since > 5:
                    break  # 아무도 안 보고 녹화도 안 하면 카메라를 놓아 준다
            else:
                idle_since = None

            ok, frame = capture.read()
            if not ok:  # 못 읽으면 잠시 쉬었다가 다시 연결한다
                print("스트림 오류, 다시 연결:", url, flush=True)
                capture.release()
                time.sleep(2)
                capture = cv2.VideoCapture(url)
                continue

            if hub["recording"]:
                if writer is None:  # 녹화 시작: 새 파일을 연다
                    RECORD_DIR.mkdir(exist_ok=True)
                    file_name = f"{name}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
                    height, width = frame.shape[:2]
                    writer = cv2.VideoWriter(str(RECORD_DIR / file_name), cv2.VideoWriter_fourcc(*"mp4v"), RECORD_FPS, (width, height))
                    hub["record_file"] = file_name
                    next_time = time.time()
                now = time.time()
                if now - next_time > 1 :
                    next_time = now # 오래 멈췄으면 따라잡지 않는다
                while now >= next_time: # 시간에 맞춰 같은 장면을 필요한 만큼 쓴다.
                    writer.write(frame)
                    next_time += 1/RECORD_FPS
            elif writer is not None: # 녹화 정지 : 파일을 닫는다
                writer.release()
                writer = None

            with model_lock:
                results = model(frame, conf=0.25, verbose=False)
            result = results[0]
            now_log = time.monotonic()
            if now_log - last_log > LOG_SECONDS:
                save_log(name, result)
                last_log = now_log
            preview = result.plot()  # 상자를 그린 화면용 장면 (녹화본은 원본)
            encoded, buffer = cv2.imencode(".jpg", preview)
            if encoded:
                with hub["condition"]:
                    hub["number"] +=1
                    hub["jpeg"] = buffer.tobytes()
                    hub["condition"].notify_all()  #기다리는 사람 모두에게 새 장면을 알린다

    finally:
        capture.release()  # 오류로 끝나도 카메라를 닫고, 기다리는 사람을 깨운다
        if writer is not None:
            writer.release() # 녹화 파일도 닫는다
        with hub["condition"]:
            hub["alive"] = False
            hub["condition"].notify_all()

def get_hub(name) -> dict:  # 반환: 방송허브(딕셔너리)
    """카메라 이름의 방송허브를 돌려준다. 없으면 만들고 일꾼을 세운다."""
    with hubs_lock:
        hub = hubs.get(name)
        if hub is None or not hub["alive"]:
            hub = {"condition": threading.Condition(), "number": 0,
                   "jpeg": b"", "viewers": 0, "alive": True,
                   "recording": False, "record_file": ""}
            hubs[name] = hub
            address = cameras[name]
            if "/" in address:  # 폰 IP캠처럼 길이 붙은 주소는 그대로 쓴다
                url = "http://" + address
            else:  # 보드 IP 만 있으면 /stream 을 붙인다
                url = STREAM_URL.format(address=address)
            threading.Thread(target=read_camera, args=(hub, url, name), daemon=True).start()
        return hub


def watch(hub):  # 반환 없음(return 대신 yield 로 장면을 하나씩 내준다)
    """보는 사람 한 명에게 새 장면이 나올 때마다 보낸다."""
    with hubs_lock:
        hub["viewers"] += 1  # 보기 시작: 보는 사람이 한 명 늘었다
    last_number = 0
    try:
        while True:
            with hub["condition"]:
                if hub["number"] == last_number and hub["alive"]:
                    hub["condition"].wait(timeout=10)  # 새 장면이 올 때까지 기다린다
                number = hub["number"]
                jpeg = hub["jpeg"]
                alive = hub["alive"]

            if number == last_number:
                if not alive:
                    break  # 카메라 읽기가 끝났다
                continue
            last_number = number

            length = f"Content-Length: {len(jpeg)}\r\n".encode("ascii")
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                + length
                + b"\r\n"
                + jpeg
                + b"\r\n"
            )
    finally:
        with hubs_lock:
            hub["viewers"] -= 1  # 브라우저를 닫아도 마지막에 한 명을 뺀다


@app.route("/")
def home() -> str:  # 반환: 화면 글자(HTML)
    return render_template("multi_rec.html")


@app.route("/api/cameras", methods=["GET"])
def list_cameras() -> Response:  # 반환: 카메라 이름 목록(JSON 응답)
    return jsonify(sorted(cameras))


@app.route("/api/cameras", methods=["POST"])
def add_camera() -> tuple:  # 반환: (JSON 응답, 상태 번호) 한 쌍
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}  # { } 모양이 아닌 JSON 이 오면 빈 것으로 본다
    name = str(data.get("name", "")).strip()
    address = str(data.get("address", "")).strip()
    address = address.removeprefix("http://").rstrip("/")  # 붙여 넣은 http:// 와 끝의 / 는 지운다

    if not check_name(name):
        return jsonify(error="이름은 글자와 숫자만 1~20자입니다."), 400
    if not check_address(address):
        return jsonify(error="192.168.0.23 같은 내부(사설) IP 만 등록합니다."), 400

    changed = cameras.get(name) != address
    cameras[name] = address
    if changed:
        with hubs_lock:
            old_hub = hubs.pop(name, None)  # 주소가 바뀌었으니 옛 방송허브를 닫는다
            if old_hub is not None:
                old_hub["alive"] = False
    return jsonify(name=name, address=address), 201


@app.route("/api/cameras/<name>", methods=["DELETE"])
def delete_camera(name) -> tuple:  # 반환: (JSON 응답, 상태 번호) 한 쌍
    if name not in cameras:
        return jsonify(error="등록되지 않은 카메라입니다."), 404
    del cameras[name]
    with hubs_lock:
        old_hub = hubs.pop(name, None)  # 그 카메라의 방송허브도 닫는다
        if old_hub is not None:
            old_hub["alive"] = False
    return jsonify(name=name), 200


@app.route("/api/records", methods=["GET"])
def list_records() -> Response:  # 반환: 카메라별 녹화 상태(JSON 응답)
    """카메라마다 녹화 중인지와 파일 이름을 돌려준다."""
    result = {}
    for name in cameras:
        hub = hubs.get(name)
        recording = hub is not None and hub["alive"] and hub["recording"]
        result[name] = {"recording": recording, "file": hub["record_file"] if hub else ""}
    return jsonify(result)


@app.route("/api/cameras/<name>/record", methods=["POST"])
def set_record(name) -> tuple:  # 반환: (JSON 응답, 상태 번호) 한 쌍
    """{"on": true} 이면 녹화 시작, {"on": false} 이면 정지."""
    if name not in cameras:
        return jsonify(error="등록되지 않은 카메라입니다."), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    hub = get_hub(name)
    hub["recording"] = data.get("on") is True  # true 만 시작, 그 밖의 값은 정지
    return jsonify(name=name, recording=hub["recording"]), 200


@app.route("/video/<name>")
def video(name):  # 반환: 영상 응답 / 없는 이름이면 (JSON, 404) 한 쌍
    if name not in cameras:
        return jsonify(error="등록되지 않은 카메라입니다."), 404

    return Response(
        watch(get_hub(name)),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050)
