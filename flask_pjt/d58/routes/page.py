# 화면: /
from flask import Blueprint, render_template

page_bp = Blueprint("page", __name__)


@page_bp.route("/")
def home() -> str:
    return render_template("multi_photo.html")
