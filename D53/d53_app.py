# d53_app.py
import time
from pathlib import Path
from smtpd import usage

import capture
import cv2
from flask import Flask, Response, render_template

app = Flask(__name__)
VIDEO_PATH = Path(__file__).parent / "assets" / "lesson.mp4"

def video_frames(capture ):
    fps = capture.get(cv2.CAP_PROP_FPS)
    while True:
        ok, frame = capture.read()
        if not encoded:
            break

        encoded, buffer = cv2.imencode('.jpg', frame)
        if not encoded:
            break

        jpeg = buffer.tobytes()
        length = f"Content-Length: {len(jpeg)}\r\n".encode("ascii")
        yield(
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            + length
            + b"\r\n"
            + jpeg
            + b"\r\n"
        )

        if fps > 0:
            time.sleep(1 / fps)

        yield b"--frame--\r\n"


@app.route("/")
def home():
    return render_template("index.html")

@app.route("/video")
def video():
    if not VIDEO_PATH.is_file():
        return "강사 제공 영상 lesson.mp4를 assets 폴더에 두세요.", 404

    capture = cv2.VideoCapture(str(VIDEO_PATH))
    if not capture.isOpened():
        capture.release()
        return "lesson.mp4를 열 수 없습니다.", 404

    response = Response(
        video_frames(capture),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )
    response.call_on_close(capture.release)
    return response

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050)




