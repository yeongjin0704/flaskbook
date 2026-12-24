# D55 · 탐지 사진을 저장하고, 카메라·날짜 시간·종류로 검색해 사진을 보여 준다
import csv
import ipaddress
import threading
import time

from pathlib import Path

import cv2
from flask import Flask, Response, jsonify, render_template, request, send_from_directory
from ultralytics import YOLO

app = Flask(__name__)
model = YOLO("yolo26n.pt")  # 시작할 때 모델 객체를 한 번 만든다
model_lock = threading.Lock()  # 여러 일꾼이 모델을 동시에 호출하지 않게 한다

STREAM_URL = "http://{address}/stream"
RECORD_DIR = Path("recordings")  # 녹화 파일을 모으는 폴더
RECORD_FPS = 10                                     # 녹화 파일의 초당 장수
cameras = {}  # 등록된 카메라: 이름 -> 보드 IP. 처음에는 비어 있고, 화면에서 등록한다
hubs = {}     # 방송허브: 카메라 이름 -> 그 카메라의 방송허브(딕셔너리)
hubs_lock = threading.Lock()  # 방송허브 목록을 한 번에 한 사람만 고치게 하는 자물쇠
LOG_FILE = Path("logs/detections_photo.csv")  # 사진 이름까지 적는 CSV 파일
SNAP_DIR = Path("snapshots")  # 탐지 사진을 모으는 폴더
LOG_SECONDS = 2
log_lock = threading.Lock()  # CSV 읽기와 쓰기가 겹치지 않게 한다
LOG_FILE.parent.mkdir(exist_ok=True)  # logs 폴더가 없으면 만든다
SNAP_DIR.mkdir(exist_ok=True)  # snapshots 폴더가 없으면 만든다

def check_name(name) -> bool:
    """이름이 1~20자이고 글자와 숫자로만 되어 있으면 참."""
    return 1 <= len(name) <= 20 and name.isalnum()


def check_address(text) -> bool:
    """192.168.0.23 처럼 내부(사설) IP 만 참. 뒤에 :숫자 가 붙은 주소도 받는다."""
    text = text.partition("/")[0]  # 폰 IP캠처럼 뒤에 /video 같은 길이 붙어도 IP 부분만 검사한다
    host, colon, port = text.partition(":")
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        return False
    if not ip.is_private:
        return False
    return port == "" or (port.isdigit() and int(port) <= 65535)


def save_log(name, result, picture) -> None:  # 반환 없음. 찾은 것을 세어 CSV 에 적고 사진도 저장한다
    """찾은 것이 있으면 사진을 snapshots 에 저장하고, 시각·카메라·종류·개수·사진 이름을 한 줄씩 적는다."""
    counts = {}  # 종류 -> 몇 개
    for number in result.boxes.cls:
        label = result.names[int(number)]
        if label in counts:
            counts[label] += 1
        else:
            counts[label] = 1
    if not counts:
        return  # 아무것도 못 찾았으면 사진도 기록도 만들지 않는다

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    photo = name + "_" + time.strftime("%Y%m%d_%H%M%S") + ".jpg"
    cv2.imwrite(str(SNAP_DIR / photo), picture)  # 상자가 그려진 사진을 파일로 저장한다
    with log_lock:
        with open(LOG_FILE, "a", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            if file.tell() == 0:
                writer.writerow(["시각", "카메라", "종류", "개수", "사진"])
            for label in counts:
                writer.writerow([now, name, label, counts[label], photo])


def read_camera(hub, url, name) -> None:  # 반환 없음. 일꾼으로 돌며 장면을 방송허브에 놓는다
    """방송허브 일꾼: 카메라를 한 번만 읽어 새 장면을 방송허브에 둔다. 시청과 녹화가 모두 없으면 약 5초 뒤 멈춘다."""
    # 열기 3초·읽기 5초까지만 기다린다(꺼진 카메라 하나가 오래 붙잡지 않게)
    capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
    quiet_since = time.time()
    last_log = time.monotonic() - LOG_SECONDS  # 첫 장면부터 기록할 수 있게 한다
    writer = None      # 녹화 중일 때만 있는 파일 기록기
    next_time = 0.0    # 다음 장을 파일에 쓸 시각
    try:
        while capture.isOpened() and hub["alive"]:  # 삭제·재등록으로 방송허브가 닫히면 읽기도 멈춘다
            if hub["viewers"] > 0 or hub["recording"]:
                quiet_since = time.time()
            elif time.time() - quiet_since > 5:
                with hubs_lock:
                    if hub["viewers"] == 0 and not hub["recording"]:
                        hub["alive"] = False  # 이 방송허브는 닫는다. 새 시청자는 새 방송허브를 쓴다
                        break

            ok, frame = capture.read()
            if not ok:
                break
            if hub["recording"]:
                if writer is None:  # 녹화를 막 시작했다: 파일을 연다
                    RECORD_DIR.mkdir(exist_ok=True)
                    file_name = name + "_" + time.strftime("%H%M%S") + ".mp4"
                    height, width = frame.shape[:2]
                    writer = cv2.VideoWriter(str(RECORD_DIR / file_name), cv2.VideoWriter_fourcc(*"mp4v"), RECORD_FPS, (width, height))
                    hub["record_file"] = file_name
                    next_time = time.time()
                now = time.time()
                if now - next_time > 1:
                    next_time = now  # 오래 멈췄으면 따라잡지 않는다
                while now >= next_time:  # 시간에 맞춰 같은 장면을 필요한 만큼 쓴다
                    writer.write(frame)
                    next_time += 1 / RECORD_FPS
            elif writer is not None:  # 녹화 정지: 파일을 닫는다
                writer.release()
                writer = None

            with model_lock:
                results = model(frame, conf=0.25, verbose=False)
            result = results[0]
            preview = result.plot()  # 상자를 그린 화면용 장면(녹화는 원본)
            now_log = time.monotonic()
            if now_log - last_log >= LOG_SECONDS:
                save_log(name, result, preview)
                last_log = now_log
            encoded, buffer = cv2.imencode(".jpg", preview)
            if encoded:
                with hub["condition"]:
                    hub["number"] += 1
                    hub["jpeg"] = buffer.tobytes()
                    hub["condition"].notify_all()  # 기다리는 사람 모두에게 새 장면을 알린다
    finally:
        capture.release()  # 오류로 끝나도 카메라를 닫고, 기다리는 사람을 깨운다
        if writer is not None:
            writer.release()  # 녹화 파일도 닫는다
        with hub["condition"]:
            hub["alive"] = False
            hub["recording"] = False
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
    return render_template("multi_photo.html")


@app.route("/api/detections", methods=["GET"])
def list_detections() -> Response:  # 반환: 최근 기록(JSON 응답)
    rows = []
    with log_lock:
        if LOG_FILE.exists():
            with open(LOG_FILE, newline="", encoding="utf-8-sig") as file:
                rows = list(csv.DictReader(file))
    return jsonify(rows[-20:])  # 파일 맨 뒤의 최대 20행


def read_rows() -> list:  # 반환: CSV 의 모든 줄(딕셔너리 목록)
    with log_lock:
        if not LOG_FILE.exists():
            return []
        with open(LOG_FILE, newline="", encoding="utf-8-sig") as file:
            return list(csv.DictReader(file))


@app.route("/api/search/options", methods=["GET"])
def search_options() -> Response:  # 반환: 기록에 있는 카메라 이름과 종류 목록(JSON 응답)
    rows = read_rows()
    return jsonify(cameras=sorted({row["카메라"] for row in rows}),
                   labels=sorted({row["종류"] for row in rows}))


@app.route("/api/search", methods=["GET"])
def search_photos() -> Response:  # 반환: 조건에 맞는 기록과 사진 이름(JSON 응답)
    """?camera=이름&label=종류&date=2026-12-23&time_from=09:00&time_to=10:30 (모두 비워도 된다)."""
    camera = request.args.get("camera", "").strip()
    label = request.args.get("label", "").strip()
    date = request.args.get("date", "").strip()
    time_from = request.args.get("time_from", "").strip()
    time_to = request.args.get("time_to", "").strip()

    found = []
    for row in read_rows():
        day = row["시각"][:10]  # 2026-12-23
        clock = row["시각"][11:16]  # 09:30
        if camera and row["카메라"] != camera:
            continue
        if label and row["종류"] != label:
            continue
        if date and day != date:
            continue
        if time_from and clock < time_from:
            continue
        if time_to and clock > time_to:
            continue
        if not (SNAP_DIR / row["사진"]).is_file():
            continue  # 사진 파일이 지워졌으면 건너뛴다
        found.append(row)
    found.reverse()  # 최근 것이 먼저 보이게 한다
    return jsonify(found[:30])  # 최대 30장


@app.route("/snapshots/<path:photo>")
def snapshot(photo):  # 반환: 사진 파일
    return send_from_directory(SNAP_DIR.resolve(), photo)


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
