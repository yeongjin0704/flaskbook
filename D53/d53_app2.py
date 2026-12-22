# d53_app2.py : 방송처럼 보내기
# d53_app.py 는 접속할 때마다 영상을 처음부터 따로 틀었다.
# d53_app2.py 는 영상을 한 곳에서만 읽어 모든 접속자에게 같은 장면을 보낸다.
import threading
import time
from pathlib import Path

import cv2
from flask import Flask, Response, render_template

app = Flask(__name__)
VIDEO_PATH = Path(__file__).parent / "assets" / "lesson.mp4"

# 방송실이 만든 가장 새 장면을 두는 곳
condition = threading.Condition()
latest = {"number": 0, "jpeg": b""}


def broadcast():
    """영상을 한 번만 읽어 새 장면을 만들고 기다리는 접속자를 깨운다."""
    capture = cv2.VideoCapture(str(VIDEO_PATH))
    if not capture.isOpened():
        print("영상을 열 수 없습니다:", VIDEO_PATH)
        return

    fps = capture.get(cv2.CAP_PROP_FPS)
    if fps <= 0:
        fps = 24
    number = 0

    while True:
        ok, frame = capture.read()
        if not ok:
            # 영상 끝이면 처음으로 돌아가 계속 방송한다
            capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
            time.sleep(0.1)
            continue

        number += 1
        cv2.putText(frame, f"frame {number}", (20, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)

        encoded, buffer = cv2.imencode(".jpg", frame)
        if encoded:
            with condition:
                latest["number"] = number
                latest["jpeg"] = buffer.tobytes()
                condition.notify_all()

        time.sleep(1 / fps)


def watch():
    """접속자 한 명에게 방송의 새 장면이 나올 때마다 보낸다."""
    last_number = 0
    while True:
        with condition:
            condition.wait_for(lambda: latest["number"] != last_number)
            last_number = latest["number"]
            jpeg = latest["jpeg"]

        length = f"Content-Length: {len(jpeg)}\r\n".encode("ascii")
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            + length
            + b"\r\n"
            + jpeg
            + b"\r\n"
        )


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/video")
def video():
    return Response(
        watch(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


if __name__ == "__main__":
    threading.Thread(target=broadcast, daemon=True).start()
    app.run(host="0.0.0.0", port=5050)
