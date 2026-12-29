# 기능별 Blueprint 를 한곳에 모은다. 새 기능을 만들면 이 목록에 추가한다
from routes.camera import camera_bp
from routes.detection import detection_bp
from routes.page import page_bp
from routes.record import record_bp
from routes.video import video_bp

all_blueprints = [page_bp, camera_bp, video_bp, record_bp, detection_bp]
