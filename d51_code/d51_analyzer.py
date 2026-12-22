# d51_analyzer.py
import csv
import time
from pathlib import Path

import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision
from PIL import Image, ImageOps

CSV_PATH = Path(__file__).with_name("events.csv")
MODEL_PATH = Path(__file__).with_name("hand_landmarker.task")
MAX_PIXELS = 12_000_000
FINGER_PAIRS = [(8, 6), (12, 10), (16, 14), (20, 18)]
SHAPES = {0: "바위", 2: "가위", 4: "보"}


class InvalidPhoto(ValueError):
    """열거나 읽을 수 없는 사진에 대한 입력 오류."""


def load_photo(image_path):
    """JPG·PNG 한 장을 RGB 이미지로 읽는다."""
    try:
        with Image.open(image_path, formats=("JPEG", "PNG")) as photo:
            if photo.width * photo.height > MAX_PIXELS:
                raise InvalidPhoto("사진의 픽셀 수가 1,200만 이하여야 합니다.")
            rgb = ImageOps.exif_transpose(photo).convert("RGB")
    except Image.DecompressionBombError as error:
        raise InvalidPhoto("사진의 픽셀 수가 1,200만 이하여야 합니다.") from error
    except OSError as error:
        raise InvalidPhoto("사진을 읽을 수 없습니다. JPG 또는 PNG 사진을 골라 주세요.") from error
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(rgb))


def count_fingers(hand):
    """손가락 끝이 마디보다 위에 있는 검지~새끼의 개수를 센다."""
    count = 0
    for tip, joint in FINGER_PAIRS:
        if hand[tip].y < hand[joint].y:
            count += 1
    return count


def analyze(image_path):
    """사진 한 장을 판독해 result와 detail을 돌려준다."""
    image = load_photo(image_path)
    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=vision.RunningMode.IMAGE,
        num_hands=1,
    )
    with vision.HandLandmarker.create_from_options(options) as detector:
        result = detector.detect(image)

    if not result.hand_landmarks:
        return {"result": "판독 불가", "detail": "사진에서 손을 찾지 못했습니다."}

    count = count_fingers(result.hand_landmarks[0])
    shape = SHAPES.get(count, "모름")
    return {"result": shape, "detail": f"펴진 손가락 {count}개 (엄지 제외)"}


def read_records():
    """머리글 없는 CSV의 세 칸을 이름 붙은 기록으로 읽는다."""
    rows = []
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as csv_file:
        for fields in csv.reader(csv_file):
            row = {
                "time": fields[0],
                "camera": fields[1],
                "value": fields[2],
            }
            rows.append(row)
    return rows


def save_event(result):
    """현재 시각·카메라 이름표·판독 이름을 CSV에 한 줄 추가한다."""
    with CSV_PATH.open("a", newline="", encoding="utf-8-sig") as csv_file:
        csv.writer(csv_file).writerow([time.strftime("%H:%M:%S"), "cam1", result])


if not CSV_PATH.exists():
    CSV_PATH.touch()
