# d58_fake_video.py : assets 폴더의 MP4 세 개를 가짜 카메라처럼 반복 송출한다.
# 127.0.0.1:8101~8103의 /stream으로 640x360 JPEG를 초당 약 10장 보낸다.
# small_ 파일이 있으면 우선 사용한다. 다른 가짜 카메라를 정지한 뒤 이 파일을 Run 한다.
from pathlib import Path
import math
import threading
import time

import cv2

HERE = Path(__file__).resolve().parent
ASSET_DIR = HERE / "assets"
VIDEOS = [
    "1.mp4",
    "2.mp4",
    "3.mp4",
]
SIZE = (640, 360)
FPS = 10


def video_frames(path):
    while True:
        capture = cv2.VideoCapture(str(path))
        try:
            if not capture.isOpened():
                return
            source_fps = capture.get(cv2.CAP_PROP_FPS)
            if not math.isfinite(source_fps) or source_fps <= 0:
                source_fps = FPS
            position = -1
            sent = 0
            deadline = time.monotonic()
            while True:
                target = int(sent * source_fps / FPS)
                while position < target:
                    ok, frame = capture.read()
                    if not ok:
                        break
                    position += 1
                if position < target:
                    break
                image = cv2.resize(frame, SIZE, interpolation=cv2.INTER_AREA)
                encoded, buffer = cv2.imencode(".jpg", image)
                if not encoded:
                    return
                jpeg = buffer.tobytes()
                delay = deadline - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                deadline = max(deadline, time.monotonic()) + 1 / FPS
                sent += 1
                yield (
                    b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(jpeg)).encode("ascii")
                    + b"\r\n\r\n"
                    + jpeg
                    + b"\r\n"
                )
        finally:
            capture.release()
        if sent == 0:
            return


def run_camera(port, path):
    from flask import Flask, Response

    app = Flask(f"fake{port}")

    @app.route("/")
    def index():
        return '<img src="/stream" alt="cam %d">' % port

    @app.route("/stream")
    def stream():
        return Response(video_frames(path), mimetype="multipart/x-mixed-replace; boundary=frame")

    app.run(host="127.0.0.1", port=port, threaded=True)


if __name__ == "__main__":
    if not ASSET_DIR.is_dir():
        raise SystemExit(f"assets 폴더가 없습니다: {ASSET_DIR}. PyCharm 프로젝트 안에 assets 폴더를 준비해 주세요.")
    paths = []
    for filename in VIDEOS:
        path = ASSET_DIR / ("small_" + filename)
        if not path.is_file():
            path = ASSET_DIR / filename
        if not path.is_file():
            raise SystemExit(f"영상 파일이 없습니다: {path}")
        capture = cv2.VideoCapture(str(path))
        ok, _ = capture.read()
        capture.release()
        if not ok:
            raise SystemExit(f"첫 장면을 읽지 못했습니다: {path.name}. 재생 가능한 MP4인지 확인해 주세요.")
        paths.append(path)

    for index, path in enumerate(paths):
        port = 8101 + index
        print(f"등록 주소: 127.0.0.1:{port} · {path.name}", flush=True)
        threading.Thread(target=run_camera, args=(port, path), daemon=True).start()
    while True:
        time.sleep(1)
