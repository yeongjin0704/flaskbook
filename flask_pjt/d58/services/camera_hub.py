# 방송 담당: 카메라 한 대를 읽어 여러 사람에게 나눠 주는 클래스 (카메라 1대 = 객체 1개)
import threading
import time
from pathlib import Path

import cv2


class CameraHub:
    RECORD_DIR = Path("recordings")  # 녹화 파일을 모으는 폴더
    RECORD_FPS = 10  # 녹화 파일의 초당 장수
    LOG_SECONDS = 2  # 탐지 기록 간격(초)
    QUIET_SECONDS = 5  # 시청과 녹화가 없으면 이만큼 뒤에 멈춘다

    def __init__(self, name, url, detector, detection_log):
        self.name = name
        self.url = url
        self.detector = detector
        self.detection_log = detection_log
        self.condition = threading.Condition()  # 새 장면이 나왔음을 알리는 종
        self.lock = threading.Lock()  # 시청자 수를 한 번에 한 사람만 고치게 한다
        self.number = 0  # 장면 번호
        self.jpeg = b""
        self.viewers = 0
        self.alive = True
        self.recording = False
        self.record_file = ""
        self._writer = None  # 녹화 중일 때만 있는 파일 기록기
        self._next_time = 0.0  # 다음 장을 파일에 쓸 시각

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def close(self) -> None:
        self.alive = False

    def watch(self):
        """보는 사람 한 명에게 새 장면이 나올 때마다 보낸다."""
        with self.lock:
            self.viewers += 1
        last_number = 0
        try:
            while True:
                with self.condition:
                    if self.number == last_number and self.alive:
                        self.condition.wait(timeout=10)  # 새 장면이 올 때까지 기다린다
                    number, jpeg, alive = self.number, self.jpeg, self.alive

                if number == last_number:
                    if not alive:
                        break  # 카메라 읽기가 끝났다
                    continue
                last_number = number

                length = f"Content-Length: {len(jpeg)}\r\n".encode("ascii")
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n" + length + b"\r\n" + jpeg + b"\r\n")
        finally:
            with self.lock:
                self.viewers -= 1  # 브라우저를 닫아도 마지막에 한 명을 뺀다

    # 이름 앞의 _ 는 "이 클래스 안에서만 쓴다"는 약속이다
    def _run(self) -> None:
        """일꾼: 카메라를 한 번만 읽어 탐지·기록·녹화하고 새 장면을 알린다."""
        # 열기 3초·읽기 5초까지만 기다린다(꺼진 카메라 하나가 오래 붙잡지 않게)
        capture = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
        quiet_since = time.time()
        last_log = time.monotonic() - self.LOG_SECONDS  # 첫 장면부터 기록할 수 있게 한다
        try:
            while capture.isOpened() and self.alive:
                if self.viewers > 0 or self.recording:
                    quiet_since = time.time()
                elif time.time() - quiet_since > self.QUIET_SECONDS and self._close_if_unused():
                    break

                ok, frame = capture.read()
                if not ok:
                    break
                self._record(frame)  # 녹화는 상자 없는 원본

                result = self.detector.detect(frame)
                preview = result.plot()  # 상자를 그린 화면용 장면
                now = time.monotonic()
                if now - last_log >= self.LOG_SECONDS:
                    self.detection_log.save(self.name, result, preview)
                    last_log = now
                self._publish(preview)
        finally:
            capture.release()  # 오류로 끝나도 카메라를 닫고, 기다리는 사람을 깨운다
            self._stop_writer()
            with self.condition:
                self.alive = False
                self.recording = False
                self.condition.notify_all()

    def _close_if_unused(self) -> bool:  # 반환: 닫았으면 참
        with self.lock:
            if self.viewers == 0 and not self.recording:
                self.alive = False
                return True
        return False

    def _record(self, frame) -> None:
        """녹화가 켜져 있으면 파일에 쓰고, 꺼져 있으면 파일을 닫는다."""
        if not self.recording:
            self._stop_writer()
            return
        if self._writer is None:  # 녹화를 막 시작했다: 파일을 연다
            self.RECORD_DIR.mkdir(exist_ok=True)
            file_name = self.name + "_" + time.strftime("%H%M%S") + ".mp4"
            height, width = frame.shape[:2]
            self._writer = cv2.VideoWriter(str(self.RECORD_DIR / file_name), cv2.VideoWriter_fourcc(*"mp4v"), self.RECORD_FPS, (width, height))
            self.record_file = file_name
            self._next_time = time.time()
        now = time.time()
        if now - self._next_time > 1:
            self._next_time = now  # 오래 멈췄으면 따라잡지 않는다
        while now >= self._next_time:  # 시간에 맞춰 같은 장면을 필요한 만큼 쓴다
            self._writer.write(frame)
            self._next_time += 1 / self.RECORD_FPS

    def _stop_writer(self) -> None:
        if self._writer is not None:
            self._writer.release()
            self._writer = None

    def _publish(self, preview) -> None:
        encoded, buffer = cv2.imencode(".jpg", preview)
        if encoded:
            with self.condition:
                self.number += 1
                self.jpeg = buffer.tobytes()
                self.condition.notify_all()  # 기다리는 사람 모두에게 새 장면을 알린다
