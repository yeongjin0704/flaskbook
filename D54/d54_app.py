import threading
import time
import urllib.request
import functools

print = functools.partial(print, flush=True)

from flask import Flask, Response, render_template

app = Flask(__name__)

# 이 ESP32는 80번 포트의 /stream 에서 MJPEG 영상을 보냅니다.
# cv2.VideoCapture(FFMPEG)는 연결할 때 데이터를 많이 읽어 분석하려고 해서
# 느린 ESP32 스트림에서는 30초 타임아웃이 나고 실패합니다.
# 그래서 MJPEG 스트림에서 JPEG 조각(FFD8 ~ FFD9)을 직접 잘라 그대로 전달합니다.
cameras = {"내카메라": "192.168.0.242"}


class CameraReader:
    """카메라 하나당 연결 하나만 유지하고(ESP32는 동시 접속 1개만 지원),
    가장 최근 프레임을 여러 브라우저에 나눠 줍니다."""

    def __init__(self, address):
        self.url = f"http://{address}/stream"
        self.frame = None
        self.frame_id = 0
        self.cond = threading.Condition()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                print("스트림 연결 시도:", self.url)
                with urllib.request.urlopen(self.url, timeout=15) as stream:
                    print("스트림 연결 성공:", self.url)
                    buffer = b""
                    while True:
                        chunk = stream.read1(4096)
                        if not chunk:
                            break
                        buffer += chunk
                        start = buffer.find(b"\xff\xd8")
                        end = buffer.find(b"\xff\xd9", start + 2)
                        while start != -1 and end != -1:
                            self._publish(buffer[start:end + 2])
                            buffer = buffer[end + 2:]
                            start = buffer.find(b"\xff\xd8")
                            end = buffer.find(b"\xff\xd9", start + 2)
                        if len(buffer) > 2_000_000:  # 깨진 데이터 방지
                            buffer = b""
            except Exception as error:
                print("스트림 오류:", error)
            time.sleep(2)  # 끊기면 잠시 후 재연결

    def _publish(self, jpeg):
        with self.cond:
            self.frame = jpeg
            self.frame_id += 1
            self.cond.notify_all()

    def frames(self):
        last_id = 0  # 아직 프레임이 없으면 기다림
        while True:
            with self.cond:
                self.cond.wait_for(lambda: self.frame_id != last_id, timeout=30)
                if self.frame_id == last_id:
                    continue
                last_id = self.frame_id
                jpeg = self.frame
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                + f"Content-Length: {len(jpeg)}\r\n".encode("ascii")
                + b"\r\n"
                + jpeg
                + b"\r\n"
            )


readers = {}
readers_lock = threading.Lock()


def get_reader(name):
    with readers_lock:
        if name not in readers:
            readers[name] = CameraReader(cameras[name])
        return readers[name]


@app.route("/")
def home():
    return render_template(template_name_or_list="one.html", names=sorted(cameras))


@app.route("/video/<name>")
def video(name):
    if name not in cameras:
        return "등록되지 않은 카메라입니다.", 404

    return Response(
        get_reader(name).frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, threaded=True)
