# d55_fake_people.py : D55 탐지 실습용 가짜 카메라 세 대를 실행한다
# 127.0.0.1:8101은 bus.jpg, 8102는 zidane.jpg, 8103은 흰 동그라미를 /stream으로 보낸다.
# 이 파일을 먼저 Run 하고 주소를 등록한다. 끝나면 PyCharm에서 실행을 정지한다.
import threading
import time

import cv2
from flask import Flask, Response
from ultralytics.utils import ASSETS

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "D54"))  # D54 폴더의 d54_fake_cameras.py 를 불러올 수 있게 한다
from d54_fake_cameras import CAMERAS, make_frames

PHOTOS = {8101: "bus.jpg", 8102: "zidane.jpg"}


def photo_frames(port, photo):
    number = 0
    while True:
        image = photo.copy()
        cv2.putText(image, f"cam {port} #{number}", (14, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4)
        cv2.putText(image, f"cam {port} #{number}", (14, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 1)
        encoded, buffer = cv2.imencode(".jpg", image)
        if not encoded:
            return
        number += 1
        jpeg = buffer.tobytes()
        yield (
            b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
            + str(len(jpeg)).encode("ascii")
            + b"\r\n\r\n"
            + jpeg
            + b"\r\n"
        )
        time.sleep(0.1)


def run_camera(port, photo):
    app = Flask(f"fake{port}")

    @app.route("/")
    def index():
        return '<img src="/stream" alt="cam %d">' % port

    @app.route("/stream")
    def stream():
        if photo is None:
            frames = make_frames(port, CAMERAS[port])
        else:
            frames = photo_frames(port, photo)
        return Response(frames, mimetype="multipart/x-mixed-replace; boundary=frame")

    app.run(host="127.0.0.1", port=port, threaded=True)


if __name__ == "__main__":
    photos = {}
    for port, filename in PHOTOS.items():
        path = ASSETS / filename
        if not path.is_file():
            raise FileNotFoundError(f"샘플 사진이 없습니다: {path}")
        photo = cv2.imread(str(path))
        if photo is None:
            raise ValueError(f"샘플 사진을 읽지 못했습니다: {path}")
        photos[port] = photo
    for port in (8101, 8102, 8103):
        threading.Thread(target=run_camera, args=(port, photos.get(port)), daemon=True).start()
    print("등록 주소: 127.0.0.1:8101 / 127.0.0.1:8102 / 127.0.0.1:8103")
    while True:
        time.sleep(1)
