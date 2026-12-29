# 시작 파일: 앱을 만들고 기능별 Blueprint 를 등록한다
#   routes/   = 주소를 받는 곳 (기능별 Blueprint)
#   services/ = 실제 일을 하는 곳 (클래스)
from flask import Flask

from routes import all_blueprints


def create_app() -> Flask:
    app = Flask(__name__)
    for blueprint in all_blueprints:
        app.register_blueprint(blueprint)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050)
