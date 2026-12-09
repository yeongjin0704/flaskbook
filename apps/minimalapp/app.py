from flask import Flask

app = Flask(__name__)

@app.route("/")
def index():
    return "Hello, Flaskbook!"

@app.route("/about")
def about():
    return "This is abount"

@app.route("/about2")
def about2():
    return "This is abount2"

app.run(debug=True, port=5000)