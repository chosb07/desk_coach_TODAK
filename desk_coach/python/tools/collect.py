"""자세 데이터 수집. 예) python tools/collect.py --label good --seconds 30 --angle 30deg --session s1
같은 session 안에 반드시 label=good 을 먼저 수집해야 (그 기준값으로 비율을 계산함).
session 이름은 "참가자_각도" 로 (예: p1_front, p1_30, p2_45). 눈 감김은 --label eyes_closed.
각도 비교 실험: --angle front / 30deg / 45deg 로 태그만 바꿔서 반복."""
import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2
import config as C
from vision import Vision

ap = argparse.ArgumentParser()
ap.add_argument("--label", required=True, choices=["good", "slouch", "eyes_closed"])
ap.add_argument("--seconds", type=float, default=30)
ap.add_argument("--angle", default="front")
ap.add_argument("--session", default="s1")
ap.add_argument("--out", default="data/features.csv")
a = ap.parse_args()

os.makedirs(os.path.dirname(a.out), exist_ok=True)
new = not os.path.exists(a.out)
cap = cv2.VideoCapture(C.CAMERA_INDEX)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, C.FRAME_W)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, C.FRAME_H)
vis = Vision(1)

print(f"3초 뒤 시작: {a.label} / {a.angle} / {a.session}")
time.sleep(3)
n, end = 0, time.monotonic() + a.seconds
with open(a.out, "a", newline="") as fh:
    w = csv.writer(fh)
    if new:
        w.writerow(["session", "angle", "label", "scale", "aspect", "ear", "roll", "neck"])
    while time.monotonic() < end:
        ok, frame = cap.read()
        if not ok:
            continue
        f = vis.process(frame, time.monotonic())
        if f.face:
            w.writerow([a.session, a.angle, a.label, f.scale, f.aspect, f.ear, f.roll,
                        "" if f.neck is None else f.neck])
            n += 1
        time.sleep(1 / C.TARGET_FPS)
print(f"저장 {n}행 -> {a.out}")
