# 실시간 영상: /video/이름
from flask import Blueprint, Response, jsonify

from services import camera_manager

video_bp = Blueprint("video", __name__, url_prefix="/video")


@video_bp.route("/<name>")
def video(name):
    if not camera_manager.exists(name):
        return jsonify(error="등록되지 않은 카메라입니다."), 404
    return Response(
        camera_manager.get_hub(name).watch(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )
