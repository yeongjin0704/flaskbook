# d53_app3.py : 방송처럼 보내기 + 접속자마다 스레드를 만들지 않기
# d53_app2.py 는 접속자마다 서버 스레드가 하나씩 붙었다.
# d53_app3.py 는 gevent 로 스레드 하나가 여러 접속을 번갈아 처리한다.
# 처음 한 번만 설치한다:  pip install gevent
from gevent import monkey

monkey.patch_all()  # 반드시 맨 위. 기다리는 코드(sleep, Condition)를 gevent 방식으로 바꾼다.

import socket
import threading
import time
from pathlib import Path

import cv2
import gevent
from flask import Flask, Response, render_template
from gevent.pywsgi import WSGIServer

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


def lan_address():
    """같은 공유기의 다른 기기(아이폰 등)가 접속할 이 컴퓨터 주소를 알아낸다."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))  # 실제로 보내지는 않고 쓸 네트워크만 고른다
        return probe.getsockname()[0]
    except OSError:
        return "내컴퓨터IP"
    finally:
        probe.close()


if __name__ == "__main__":
    gevent.spawn(broadcast)  # 방송실도 스레드가 아니라 gevent 일꾼 하나
    print("이 컴퓨터에서  : http://127.0.0.1:5050")
    print(f"다른 기기에서  : http://{lan_address()}:5050")
    print("접속하면 아래에 한 줄씩 기록이 나옵니다.")
    WSGIServer(("0.0.0.0", 5050), app).serve_forever()  # 접속 기록(log)을 끄지 않는다
