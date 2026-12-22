import ipaddress
import threading
import time
import urllib.request

from flask import Flask, Response, jsonify, render_template, request

app = Flask(__name__)

STREAM_URL = "http://{address}/stream"
cameras = {}  # 이름: 주소

def check_name(name) -> bool:
    """이름이 1~20자이고 글자와 숫자로만 되어 있으면 참."""
    return 1 <= len(name) <= 20 and name.isalnum()

def check_address(text ) -> bool:
    """192.168.0.23 처럼 내부(사설) IP 만 참, 뒤에 : 숫자가 붙은 주소도 받는다."""
    text = text.partition("/")[0] # 폰 IP캠처럼 뒤에 /video 같은 길이 붙어도 IP 부분만 검사한다
    host, colon, port = text.partition(":")
    try :
        ip = ipaddress.IPv4Address(host)
    except ValueError :
        return False
    if not ip.is_private :
        return False
    return port == "" or (port.isdigit() and int(port) <= 65535)

class CameraReader:
    """카메라 주소 하나당 연결을 하나만 유지하고(ESP32는 동시 접속 1개만 지원),
    가장 최근 JPEG 장면을 여러 브라우저에 나눠 준다.
    cv2.VideoCapture 는 느린 ESP32 스트림에서 타임아웃이 나기 때문에
    MJPEG 스트림에서 JPEG 조각(FFD8 ~ FFD9)을 직접 잘라 그대로 전달한다."""

    def __init__(self, address):
        self.address = address
        if "/" in address:  # 폰 IP캠처럼 길이 붙은 주소는 그대로 쓴다
            self.url = "http://" + address
        else:  # 보드 IP 만 있으면 /stream 을 붙인다
            self.url = STREAM_URL.format(address=address)
        self.frame = None
        self.frame_id = 0
        self.cond = threading.Condition()
        threading.Thread(target=self._run, daemon=True).start()

    def _in_use(self) -> bool:
        return self.address in cameras.values()

    def _run(self):
        while self._in_use():  # 카메라가 삭제되면 연결을 끊고 스레드를 끝낸다
            try:
                print("스트림 연결 시도:", self.url, flush=True)
                with urllib.request.urlopen(self.url, timeout=15) as stream:
                    print("스트림 연결 성공:", self.url, flush=True)
                    buffer = b""
                    while self._in_use():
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
                print("스트림 오류:", self.url, error, flush=True)
            time.sleep(2)  # 끊기면 잠시 후 재연결
        with readers_lock:
            if readers.get(self.address) is self:
                del readers[self.address]

    def _publish(self, jpeg):
        with self.cond:
            self.frame = jpeg
            self.frame_id += 1
            self.cond.notify_all()

    def frames(self):  # 반환 없음 (return 대신 yield 로 장면을 하나씩 내준다)
        last_id = 0
        while self._in_use():
            with self.cond:
                self.cond.wait_for(lambda: self.frame_id != last_id, timeout=5)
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


readers = {}  # 주소: CameraReader
readers_lock = threading.Lock()


def get_reader(address) -> CameraReader:
    with readers_lock:
        if address not in readers:
            readers[address] = CameraReader(address)
        return readers[address]


@app.route("/")
def home() -> str:
    return render_template("pick.html")

@app.route("/api/cameras", methods=["GET"])
def list_cameras() -> Response: # 반환: 카메라 이름 목록(JSON 응답)
    return jsonify(sorted(cameras))

@app.route("/api/cameras", methods=["POST"])
def add_camera() -> tuple: # 반환: (JSON 응답, 상태 번호) 한 쌍
    data = request.get_json(silent=True)
    if not isinstance(data, dict) :
        data = {} # { } 모양이 아닌 JSON 이 오면 빈 것으로 본다
    name = str(data.get("name","")).strip()
    address = str(data.get("address","")).strip()
    address = address.removeprefix("http://").removeprefix("https://").rstrip("/") # 붙여 넣은 http:// 와 끝의 / 는 지운다

    if not check_name(name) :
        return jsonify(error="이름은 글자와 숫자만 1~20자입니다."), 400
    if not check_address(address) :
        return jsonify(error= "192.168.0.23 같은 내부(사설) IP 만 등록합니다."), 400

    cameras[name] = address
    return jsonify(name=name, address=address), 201

@app.route("/api/cameras/<name>", methods=["DELETE"])
def delete_camera(name) -> tuple: # 반환 : (JSON 응답, 상태 번호) 한 쌍
    if name not in cameras :
        return jsonify(error= "등록되지 않은 카메라입니다."), 404
    del cameras[name]
    return jsonify(name=name), 200

@app.route("/video/<name>")
def video(name):    # 반환 : 영상 응답 / 없는 이름이면 (JSON, 404) 한 쌍
    if name not in cameras :
        return jsonify(error="등록되지 않은 카메라입니다."), 404

    return Response(
        get_reader(cameras[name]).frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050, threaded=True)


