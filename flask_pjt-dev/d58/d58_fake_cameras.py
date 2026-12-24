# d55_fake_cameras.py : 보드가 없어도 D54 코드를 시험하는 가짜 카메라 3대 (강사 점검용)
# 주소 127.0.0.1:8101, 8102, 8103 의 /stream 으로 움직이는 JPEG 영상을 보낸다. 실제 보드의 /stream 과 같은 모양이다.
# 이 파일을 먼저 Run 해 두고, 다른 D54 파일에서 위 주소를 등록한다. 끄려면 PyCharm 실행 창의 정지 단추를 누른다.
import threading
import time

import cv2
import numpy as np
from flask import Flask, Response

CAMERAS = {8101: (60, 60, 200), 8102: (60, 150, 40), 8103: (200, 90, 60)}  # 포트: 배경색(B, G, R)


def make_frames(port, color):
    number = 0
    while True:
        image = np.full((240, 320, 3), color, np.uint8)
        x = 30 + (number * 6) % 260
        cv2.circle(image, (x, 150), 20, (255, 255, 255), -1)
        cv2.putText(image, f"cam {port}  #{number}", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        encoded, buffer = cv2.imencode(".jpg", image)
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


def run_camera(port, color):
    app = Flask(f"fake{port}")

    @app.route("/")
    def index():  # 주소만 열어도 영상이 보이게 한다 (진짜 보드의 첫 화면과 같은 모양)
        return '<img src="/stream" alt="cam %d">' % port

    @app.route("/stream")
    def stream():
        return Response(make_frames(port, color), mimetype="multipart/x-mixed-replace; boundary=frame")

    app.run(host="127.0.0.1", port=port, threaded=True)


if __name__ == "__main__":
    for port, color in CAMERAS.items():
        threading.Thread(target=run_camera, args=(port, color), daemon=True).start()
    print("가짜 카메라 3대 시작. 브라우저로 열어 보기: http://127.0.0.1:8101  http://127.0.0.1:8102  http://127.0.0.1:8103")
    print("서버에 등록하는 주소: 127.0.0.1:8101  127.0.0.1:8102  127.0.0.1:8103")
    while True:
        time.sleep(1)
