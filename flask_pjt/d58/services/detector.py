# 탐지 담당: YOLO 모델을 감싼 클래스
import threading

from ultralytics import YOLO


class Detector:
    def __init__(self, model_file):
        self.model = YOLO(model_file)  # 시작할 때 모델 객체를 한 번 만든다
        self.lock = threading.Lock()  # 여러 일꾼이 모델을 동시에 호출하지 않게 한다

    def detect(self, frame):  # 반환: 장면 한 장의 탐지 결과
        with self.lock:
            return self.model(frame, conf=0.25, verbose=False)[0]

    def labels(self) -> set:  # 반환: 모델이 탐지할 수 있는 모든 종류
        return set(self.model.names.values())
