from flask import Flask, render_template

from D49.d49_analyzer import analyze, read_records

app = Flask(__name__)


@app.route("/")
def home():
    return render_template("index.html", title="내 AI 판독 페이지")


@app.route("/about")
def about():
    return render_template("about.html", title="이 페이지는 무엇인가")


@app.route("/result")
def result():
    return render_template("result.html", title="판독 결과", data=analyze())


@app.route("/records")
def records():
    return render_template("records.html", title="판독 기록", rows=read_records())


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050)
