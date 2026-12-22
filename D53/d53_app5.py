import shutil
import subprocess
from pathlib import Path

from flask import Flask, abort, render_template, send_from_directory

app = Flask(__name__)
HERE = Path(__file__).parent
VIDEO_PATH = HERE / "assets" / "lesson.mp4"
HLS_DIR = HERE / "hls"


def find_ffmpeg():
    """ffmpeg 실행 파일의 위치를 찾는다. 없으면 imageio-ffmpeg 가 가진 것을 쓴다."""
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


def make_hls():
    """lesson.mp4 를 화질 두 개(720p, 360p)의 2초 조각 파일로 나눈다."""
    if (HLS_DIR / "master.m3u8").is_file():
        return True  # 이미 만들어 둔 것이 있으면 다시 만들지 않는다

    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        print("ffmpeg 가 없습니다. 먼저 설치하세요.")
        print("  맥      : brew install ffmpeg")
        print("  윈도우  : winget install Gyan.FFmpeg  (winget 이 없으면 pip install imageio-ffmpeg)")
        return False

    HLS_DIR.mkdir(exist_ok=True)
    command = [
        ffmpeg, "-y", "-loglevel", "error",
        "-i", str(VIDEO_PATH),
        "-filter_complex", "[0:v]split=2[hd][sd];[sd]scale=640:360[sd_small]",
        "-map", "[hd]", "-map", "[sd_small]",
        "-c:v", "libx264", "-preset", "veryfast",
        "-g", "48", "-keyint_min", "48", "-sc_threshold", "0",  # 2초마다 조각을 자를 수 있게
        "-b:v:0", "2500k", "-b:v:1", "600k",
        "-an",
        "-f", "hls", "-hls_time", "2", "-hls_playlist_type", "vod",
        "-hls_segment_filename", str(HLS_DIR / "v%v" / "seg%03d.ts"),
        "-master_pl_name", "master.m3u8",
        "-var_stream_map", "v:0,name:720p v:1,name:360p",
        str(HLS_DIR / "v%v" / "index.m3u8"),
    ]
    for name in ("v720p", "v360p"):
        (HLS_DIR / name).mkdir(exist_ok=True)
    result = subprocess.run(command)
    return result.returncode == 0


@app.route("/")
def home():
    return render_template("player.html")


@app.route("/hls/<path:name>")
def hls(name):
    """목록(.m3u8)과 조각(.ts) 파일을 그대로 내준다."""
    if not (HLS_DIR / name).is_file():
        abort(404)
    return send_from_directory(HLS_DIR, name)


if __name__ == "__main__":
    if not VIDEO_PATH.is_file():
        print("assets 폴더에 lesson.mp4 가 없습니다.")
    elif make_hls():
        print("이 컴퓨터에서  : http://127.0.0.1:5050")
        app.run(host="0.0.0.0", port=5050)