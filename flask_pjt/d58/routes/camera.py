# 카메라 등록·목록·삭제: /api/cameras
from flask import Blueprint, jsonify, request

from services import camera_manager

camera_bp = Blueprint("camera", __name__, url_prefix="/api/cameras")


@camera_bp.route("", methods=["GET"])
def list_cameras():
    return jsonify(camera_manager.names())


@camera_bp.route("", methods=["POST"])
def add_camera():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}  # { } 모양이 아닌 JSON 이 오면 빈 것으로 본다
    name = str(data.get("name", "")).strip()
    address = str(data.get("address", "")).strip()
    address = address.removeprefix("http://").rstrip("/")  # 붙여 넣은 http:// 와 끝의 / 는 지운다

    if not camera_manager.check_name(name):
        return jsonify(error="이름은 글자와 숫자만 1~20자입니다."), 400
    if not camera_manager.check_address(address):
        return jsonify(error="192.168.0.23 같은 내부(사설) IP 만 등록합니다."), 400

    camera_manager.add(name, address)
    return jsonify(name=name, address=address), 201


@camera_bp.route("/<name>", methods=["DELETE"])
def delete_camera(name):
    if not camera_manager.exists(name):
        return jsonify(error="등록되지 않은 카메라입니다."), 404
    camera_manager.remove(name)
    return jsonify(name=name), 200
