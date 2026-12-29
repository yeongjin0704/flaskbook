# 탐지 기록·검색·사진: /api/detections, /api/search, /snapshots
from flask import Blueprint, jsonify, request, send_from_directory

from services import camera_manager, detection_log, detector

detection_bp = Blueprint("detection", __name__)


@detection_bp.route("/api/detections", methods=["GET"])
def list_detections():
    return jsonify(detection_log.recent())


@detection_bp.route("/api/search/options", methods=["GET"])
def search_options():
    """검색 목록: 기록에 있는 것 + 등록된 카메라 + 모델이 아는 종류."""
    rows = detection_log.read_rows()
    cameras = {row["카메라"] for row in rows if row.get("카메라")} | set(camera_manager.names())
    labels = {row["종류"] for row in rows if row.get("종류")} | detector.labels()
    return jsonify(cameras=sorted(cameras), labels=sorted(labels))


@detection_bp.route("/api/search", methods=["GET"])
def search_photos():
    """?camera=이름&label=종류&date=2026-12-23&time_from=09:00&time_to=10:30 (모두 비워도 된다)."""
    keys = ["camera", "label", "date", "time_from", "time_to"]
    conditions = {key: request.args.get(key, "").strip() for key in keys}
    return jsonify(detection_log.search(**conditions))


@detection_bp.route("/snapshots/<path:photo>")
def snapshot(photo):
    return send_from_directory(detection_log.snap_dir.resolve(), photo)
