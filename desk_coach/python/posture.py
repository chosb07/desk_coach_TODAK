"""특징값 -> 구부정/졸음 판정. 카메라/MediaPipe 없이 테스트 가능한 순수 로직."""
import pickle
from collections import deque
from dataclasses import dataclass
from statistics import median
from typing import Optional

import config as C


@dataclass
class Features:
    t: float = 0.0
    face: bool = False
    scale: float = 0.0            # 눈 바깥쪽 거리 / 프레임 너비 (가까워지면 커짐)
    aspect: float = 0.0           # 얼굴 세로 / 눈 거리 (고개 숙이면 작아짐)
    ear: float = 0.0              # 눈 종횡비 (감기면 작아짐)
    roll: float = 0.0             # 머리 기울기(도)
    neck: Optional[float] = None  # (어깨중점y - 코y) / 어깨너비, 포즈 미검출이면 None


@dataclass
class Baseline:
    scale: float
    aspect: float
    ear: float
    neck: Optional[float]


class Calibrator:
    """바른 자세로 앉은 상태를 CALIB_SEC 동안 모아 중앙값을 기준값으로 저장."""

    def __init__(self):
        self.active = False
        self.t0 = 0.0
        self.samples = []

    def start(self, now):
        self.active, self.t0, self.samples = True, now, []

    def add(self, f: Features):
        if self.active and f.face:
            self.samples.append(f)

    def done(self, now):
        return self.active and now - self.t0 >= C.CALIB_SEC and len(self.samples) >= 5

    def finish(self) -> Baseline:
        s = self.samples
        necks = [f.neck for f in s if f.neck is not None]
        neck = median(necks) if len(necks) >= len(s) / 2 else None
        self.active = False
        return Baseline(
            scale=median(f.scale for f in s),
            aspect=median(f.aspect for f in s),
            ear=median(f.ear for f in s),
            neck=neck,
        )


class Smoother:
    """지수 이동평균. 얼굴이 없으면 그대로 통과."""

    def __init__(self, alpha=None):
        self.alpha = alpha or C.SMOOTH_ALPHA
        self.prev: Optional[Features] = None

    def reset(self):
        self.prev = None

    def update(self, f: Features) -> Features:
        if not f.face:
            return f
        if self.prev is None:
            self.prev = f
            return f
        a, p = self.alpha, self.prev
        mix = lambda x, y: a * x + (1 - a) * y
        neck = f.neck if p.neck is None or f.neck is None else mix(f.neck, p.neck)
        self.prev = Features(f.t, True, mix(f.scale, p.scale), mix(f.aspect, p.aspect),
                             mix(f.ear, p.ear), mix(f.roll, p.roll), neck)
        return self.prev


def ratios(f: Features, b: Baseline) -> dict:
    neck_r = (f.neck / b.neck) if (f.neck is not None and b.neck) else None
    return {
        "scale_r": f.scale / b.scale,
        "aspect_r": f.aspect / b.aspect,
        "neck_r": neck_r,
        "ear_r": f.ear / b.ear,
        "ear": f.ear,
        "roll": abs(f.roll),
    }


def rule_score(r: dict) -> float:
    """0 = 기준과 같음, 1 이상 = 구부정. 가장 크게 벗어난 신호를 채택."""
    parts = [(r["scale_r"] - 1) / C.SCALE_TOL, (1 - r["aspect_r"]) / C.ASPECT_TOL]
    if r["neck_r"] is not None:
        parts.append((1 - r["neck_r"]) / C.NECK_TOL)
    return max(0.0, max(parts))


def is_slouch_rule(r: dict) -> bool:
    return rule_score(r) >= 1.0


def is_drowsy(r: dict) -> bool:
    """지금 이 프레임에서 눈이 감겨 있는가 (기준 대비 비율 OR 절대값)"""
    return r["ear_r"] < C.EAR_RATIO or r["ear"] < C.EAR_ABS


class Perclos:
    """최근 PERCLOS_WINDOW초 중 눈이 감긴 프레임의 비율 (졸음 판정의 표준 지표)."""

    def __init__(self, window=None):
        self.window = window or C.PERCLOS_WINDOW
        self.buf = deque()

    def reset(self):
        self.buf.clear()

    def add(self, t, closed: bool):
        self.buf.append((t, bool(closed)))
        while self.buf and t - self.buf[0][0] > self.window:
            self.buf.popleft()

    def ratio(self) -> float:
        n = len(self.buf)
        if n < 4:
            return 0.0
        return sum(c for _, c in self.buf) / n


def vec(r: dict):
    """학습 분류기 입력 벡터 (train.py와 공용)."""
    return [r["scale_r"], r["aspect_r"], r["neck_r"] if r["neck_r"] is not None else 1.0, r["roll"]]


class MLModel:
    """tools/train.py가 만든 model.pkl 로드. label 1 = 구부정."""

    def __init__(self, path):
        with open(path, "rb") as fh:
            self.clf = pickle.load(fh)

    def slouch(self, r: dict) -> bool:
        return int(self.clf.predict([vec(r)])[0]) == 1
