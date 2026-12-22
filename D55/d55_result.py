# d55_result.py : YOLO 결과 객체를 열어 보고, 찾은 것을 종류별로 센다 (D55 2교시)
from ultralytics import YOLO
from ultralytics.utils import ASSETS  # ultralytics 가 함께 설치한 샘플 사진 폴더

model = YOLO("yolo26n.pt")
result = model(ASSETS / "bus.jpg", verbose=False)[0]  # 사진 한 장을 보고, 첫 결과를 꺼낸다

print("찾은 개수:", len(result.boxes))
print("종류 번호들:", result.boxes.cls)
print("번호와 이름 짝:", result.names[0], result.names[5])

counts = {}  # 종류 -> 몇 개
for number in result.boxes.cls:
    label = result.names[int(number)]
    if label in counts:
        counts[label] += 1
    else:
        counts[label] = 1
print("종류별 개수:", counts)
