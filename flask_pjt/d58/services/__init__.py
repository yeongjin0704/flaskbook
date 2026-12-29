# 여러 라우트가 함께 쓰는 객체를 여기서 한 번만 만든다
from services.camera_manager import CameraManager
from services.detection_log import DetectionLog
from services.detector import Detector

detector = Detector("yolo26n.pt")
detection_log = DetectionLog()
camera_manager = CameraManager(detector, detection_log)
