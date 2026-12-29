# 카메라 관리 담당: 등록·삭제하고, 카메라마다 방송허브를 하나씩 붙여 주는 클래스
import ipaddress
import threading

from services.camera_hub import CameraHub


class CameraManager:
    def __init__(self, detector, detection_log):
        self.detector = detector
        self.detection_log = detection_log
        self.cameras = {}  # 등록된 카메라: 이름 -> 주소
        self.hubs = {}  # 방송허브: 이름 -> CameraHub 객체
        self.lock = threading.Lock()  # 방송허브 목록을 한 번에 한 사람만 고치게 한다

    @staticmethod
    def check_name(name) -> bool:
        """이름이 1~20자이고 글자와 숫자로만 되어 있으면 참."""
        return 1 <= len(name) <= 20 and name.isalnum()

    @staticmethod
    def check_address(text) -> bool:
        """192.168.0.23 처럼 내부(사설) IP 만 참. 뒤에 :숫자 나 /video 가 붙어도 받는다."""
        host, _, port = text.partition("/")[0].partition(":")
        try:
            ip = ipaddress.IPv4Address(host)
        except ValueError:
            return False
        if not ip.is_private:
            return False
        return port == "" or (port.isdigit() and int(port) <= 65535)

    def exists(self, name) -> bool:
        return name in self.cameras

    def names(self) -> list:
        return sorted(self.cameras)

    def add(self, name, address) -> None:
        changed = self.cameras.get(name) != address
        self.cameras[name] = address
        if changed:
            self._close_hub(name)  # 주소가 바뀌었으니 옛 방송허브를 닫는다

    def remove(self, name) -> None:
        del self.cameras[name]
        self._close_hub(name)

    def get_hub(self, name) -> CameraHub:
        """카메라 이름의 방송허브를 돌려준다. 없으면 만들고 일꾼을 세운다."""
        with self.lock:
            hub = self.hubs.get(name)
            if hub is None or not hub.alive:
                hub = CameraHub(name, self._make_url(self.cameras[name]), self.detector, self.detection_log)
                self.hubs[name] = hub
                hub.start()
            return hub

    def record_status(self) -> dict:  # 반환: 이름 -> 녹화 중인지와 파일 이름
        result = {}
        for name in self.names():
            hub = self.hubs.get(name)
            recording = hub is not None and hub.alive and hub.recording
            result[name] = {"recording": recording, "file": hub.record_file if hub else ""}
        return result

    def _close_hub(self, name) -> None:
        with self.lock:
            hub = self.hubs.pop(name, None)
            if hub is not None:
                hub.close()

    @staticmethod
    def _make_url(address) -> str:
        if "/" in address:  # 폰 IP캠처럼 길이 붙은 주소는 그대로 쓴다
            return "http://" + address
        return f"http://{address}/stream"  # 보드 IP 만 있으면 /stream 을 붙인다
