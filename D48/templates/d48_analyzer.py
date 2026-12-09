# d49_analyzer.py (D50에서 analyze 함수 안을 내 모델로 바꿉니다)
import csv
from pathlib import Path

CSV_PATH = Path(__file__).with_name("events.csv")


def analyze():
    """지금은 정해 둔 값을 돌려준다. 나중에 내 모델의 판독 결과를 바꾼다"""
    return {"result": "보", "detail" : "펴진 손가락 4개 (연습용으로 정해 둔 값)"}

def read_records():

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

# events.csv 가 없으면 빈 파일로 만들어 둔다 (있으면 그대로 둔다)
if not CSV_PATH.exists():
    CSV_PATH.write_text(data:"", encoding="utf-8")
