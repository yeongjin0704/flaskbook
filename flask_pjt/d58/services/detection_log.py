# 기록 담당: 탐지 기록(CSV)과 사진을 저장하고 찾는 클래스
import csv
import threading
import time
from pathlib import Path

import cv2


class DetectionLog:
    def __init__(self, log_file="logs/detections_photo.csv", snap_dir="snapshots"):
        self.log_file = Path(log_file)  # 사진 이름까지 적는 CSV 파일
        self.snap_dir = Path(snap_dir)  # 탐지 사진을 모으는 폴더
        self.lock = threading.Lock()  # CSV 읽기와 쓰기가 겹치지 않게 한다
        self.log_file.parent.mkdir(exist_ok=True)
        self.snap_dir.mkdir(exist_ok=True)

    def save(self, name, result, picture) -> None:
        """찾은 것이 있으면 사진을 저장하고, 시각·카메라·종류·개수·사진 이름을 한 줄씩 적는다."""
        counts = {}  # 종류 -> 몇 개
        for number in result.boxes.cls:
            label = result.names[int(number)]
            counts[label] = counts.get(label, 0) + 1
        if not counts:
            return  # 아무것도 못 찾았으면 사진도 기록도 만들지 않는다

        now = time.strftime("%Y-%m-%d %H:%M:%S")
        photo = name + "_" + time.strftime("%Y%m%d_%H%M%S") + ".jpg"
        cv2.imwrite(str(self.snap_dir / photo), picture)  # 상자가 그려진 사진을 저장한다
        with self.lock:
            # 파일을 비워도 맨 앞에 보이지 않는 표시(BOM, 3바이트)가 남을 수 있어 3바이트까지 빈 파일로 본다
            is_empty = not self.log_file.exists() or self.log_file.stat().st_size <= 3
            with open(self.log_file, "a", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                if is_empty:
                    writer.writerow(["시각", "카메라", "종류", "개수", "사진"])
                for label in counts:
                    writer.writerow([now, name, label, counts[label], photo])

    def read_rows(self) -> list:  # 반환: CSV 의 모든 줄(딕셔너리 목록)
        with self.lock:
            if not self.log_file.exists():
                return []
            with open(self.log_file, newline="", encoding="utf-8-sig") as file:
                return list(csv.DictReader(file))

    def recent(self, limit=20) -> list:  # 반환: 파일 맨 뒤의 최대 limit 줄
        return self.read_rows()[-limit:]

    def search(self, camera="", label="", date="", time_from="", time_to="", limit=30) -> list:
        """조건에 맞고 사진 파일이 남아 있는 기록을 최근 것부터 돌려준다. 빈 조건은 모두 통과."""
        found = []
        for row in self.read_rows():
            day = row["시각"][:10]  # 2026-12-23
            clock = row["시각"][11:16]  # 09:30
            if camera and row["카메라"] != camera:
                continue
            if label and row["종류"] != label:
                continue
            if date and day != date:
                continue
            if time_from and clock < time_from:
                continue
            if time_to and clock > time_to:
                continue
            if not (self.snap_dir / row["사진"]).is_file():
                continue  # 사진 파일이 지워졌으면 건너뛴다
            found.append(row)
        found.reverse()  # 최근 것이 먼저 보이게 한다
        return found[:limit]
