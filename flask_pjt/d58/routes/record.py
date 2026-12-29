# 녹화 상태와 시작·정지: /api/records, /api/cameras/이름/record
from flask import Blueprint, jsonify, request

from services import camera_manager

record_bp = Blueprint("record", __name__, url_prefix="/api")


@record_bp.route("/records", methods=["GET"])
def list_records():
    return jsonify(camera_manager.record_status())


@record_bp.route("/cameras/<name>/record", methods=["POST"])
def set_record(name):
    """{"on": true} 이면 녹화 시작, {"on": false} 이면 정지."""
    if not camera_manager.exists(name):
        return jsonify(error="등록되지 않은 카메라입니다."), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    hub = camera_manager.get_hub(name)
    hub.recording = data.get("on") is True  # true 만 시작, 그 밖의 값은 정지
    return jsonify(name=name, recording=hub.recording), 200
