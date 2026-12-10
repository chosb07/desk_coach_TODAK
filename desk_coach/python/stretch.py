"""거북목 스트레칭 코치: 상반신 점 -> 동작별 정확도(%).
카메라/MediaPipe 없이 테스트할 수 있도록 입력은 UpperBody(점 좌표)만 받는다.

주의: '목 점'은 MediaPipe가 주는 점이 아니다. 어깨 중점과 귀 중점을 이은 선 위에서 계산한 점이다.
"""
import math
from dataclasses import dataclass
from statistics import median
from typing import Dict, Optional, Tuple

import config as C

Pt = Tuple[float, float]


@dataclass
class UpperBody:
    pts: Dict[str, Pt]          # 화면에 잘 보이는 점만 들어 있음 (픽셀 좌표)

    def get(self, name):
        return self.pts.get(name)


def _mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def _angle(a, b, c):
    """b를 꼭짓점으로 하는 각도(도)"""
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n = math.hypot(*v1) * math.hypot(*v2)
    if n == 0:
        return 0.0
    return math.degrees(math.acos(_clip((v1[0] * v2[0] + v1[1] * v2[1]) / n, -1.0, 1.0)))


def neck_points(ub: UpperBody, n=3):
    """어깨 중점에서 귀 중점까지 n개로 나눈 점들 (양 끝 포함). 화면에 목 선을 그릴 때 쓴다."""
    ls, rs, le, re_ = ub.get("l_sh"), ub.get("r_sh"), ub.get("l_ear"), ub.get("r_ear")
    if not (ls and rs and le and re_):
        return []
    s, h = _mid(ls, rs), _mid(le, re_)
    return [(s[0] + (h[0] - s[0]) * k / (n + 1), s[1] + (h[1] - s[1]) * k / (n + 1)) for k in range(n + 2)]


def metrics(ub: Optional[UpperBody]):
    if ub is None:
        return None
    ls, rs, le, re_ = ub.get("l_sh"), ub.get("r_sh"), ub.get("l_ear"), ub.get("r_ear")
    if not (ls and rs and le and re_):
        return None
    s, h = _mid(ls, rs), _mid(le, re_)
    w = _dist(ls, rs)
    if w < 20:
        return None
    nose, lw, rw = ub.get("nose"), ub.get("l_wr"), ub.get("r_wr")
    height = (nose[1] - (lw[1] + rw[1]) / 2) / w if (nose and lw and rw) else None   # 손목이 코보다 위면 +
    angs = [_angle(sh, el, wr) for sh, el, wr in ((ls, ub.get("l_el"), lw), (rs, ub.get("r_el"), rw))
            if sh and el and wr]
    return {
        # 머리가 어깨 중점 기준으로 화면 왼쪽으로 기울면 +, 오른쪽이면 -  (0도 = 수직)
        "tilt": math.degrees(math.atan2(s[0] - h[0], s[1] - h[1])),
        "level": (rs[1] - ls[1]) / w,            # 두 어깨 높이 차 (0이면 수평)
        "neck_len": _dist(s, h) / w,             # 어깨 중점-귀 중점 거리 / 어깨 너비 (으쓱하면 감소)
        "height": height,
        "ext": (sum(angs) / len(angs) / 180) if angs else None,   # 팔꿈치 펴짐 (1.0 = 완전히 폄)
    }


def tilt_score(m, required_sign=None):
    t = m["tilt"]
    if required_sign is not None and t * required_sign <= 0:
        return 0.0
    s = _clip(1 - abs(abs(t) - C.STRETCH_TILT_TARGET) / C.STRETCH_TILT_TOL)
    penalty = _clip((abs(m["level"]) - 0.08) / 0.20, 0.0, 0.5)    # 어깨가 같이 올라가면 감점
    return s * (1 - penalty)


def arms_score(m):
    if m["height"] is None:
        return 0.0
    hs = _clip((m["height"] - 0.2) / 0.6)          # 손목이 코보다 얼마나 위에 있나
    es = 0.5 if m["ext"] is None else _clip((m["ext"] - 0.7) / 0.3)   # 팔꿈치가 펴졌나
    return hs * (0.6 + 0.4 * es)                   # 팔이 안 올라가 있으면 펴짐 점수는 무시


EXERCISES = [
    {"key": "neck_a", "kind": "tilt", "first": True,
     "ko": "고개를 한쪽 어깨 쪽으로 천천히 기울이세요", "en": "Tilt your head to one side"},
    {"key": "neck_b", "kind": "tilt", "first": False,
     "ko": "이번에는 반대쪽으로 기울이세요", "en": "Now tilt to the other side"},
    {"key": "shrug", "kind": "shrug",
     "ko": "어깨를 귀까지 으쓱했다 내리세요 (3회)", "en": "Shrug your shoulders x3"},
    {"key": "arms_up", "kind": "arms",
     "ko": "두 팔을 위로 쭉 뻗으세요", "en": "Reach both arms up"},
]


class StretchSession:
    def __init__(self):
        self.active = False
        self.finished = False
        self.result = None
        self._reset()

    def _reset(self):
        self.phase = "prep"
        self.idx = 0
        self.live = 0.0
        self.results = []
        self.side = None
        self._base = []
        self.base_len = None
        self.last_seen = 0.0
        self._last = None
        self.t_phase = 0.0
        self._ex_init(0.0)

    def _ex_init(self, now):
        self.ex_t0 = now
        self.in_target = 0.0
        self.frame_scores = []
        self.started = False
        self.reps = 0
        self.rep_scores = []
        self._up = False
        self._peak = 0.0
        self.ex_progress = 0.0

    def start(self, now):
        self._reset()
        self.active, self.finished, self.result = True, False, None
        self.t_phase = self.last_seen = now

    def skip(self):
        if self.active:
            self.active, self.finished = False, False
            self.result = {"skipped": True}

    def _abort(self, reason):
        self.active, self.finished = False, False
        self.result = {"aborted": reason}

    def _hold(self, s, dt, hold):
        if s >= 0.3:
            self.started = True
        if self.started:
            self.frame_scores.append(s)
        if s >= C.STRETCH_OK:
            self.in_target += dt
        self.ex_progress = min(1.0, self.in_target / hold)
        return self.in_target >= hold

    def _ex_finish(self, ex, completed, now):
        scores = self.rep_scores if ex["kind"] == "shrug" else self.frame_scores
        acc = sum(scores) / len(scores) if scores else 0.0
        self.results.append({"key": ex["key"], "accuracy": round(100 * acc), "completed": bool(completed)})
        self.idx += 1
        if self.idx >= len(EXERCISES):
            accs = [r["accuracy"] for r in self.results]
            self.result = {"accuracy": round(sum(accs) / len(accs)),
                           "completed": sum(r["completed"] for r in self.results),
                           "total": len(EXERCISES), "details": list(self.results)}
            self.active, self.finished = False, True
        else:
            self._ex_init(now)

    def update(self, now, ub):
        if not self.active:
            return self.status()
        dt = 0.0 if self._last is None else min(now - self._last, 1.0)
        self._last = now
        m = metrics(ub)
        if m is None:
            self.live = 0.0
            if now - self.last_seen > C.STRETCH_NO_POSE_SEC:
                self._abort("no_pose")
            return self.status()
        self.last_seen = now

        if self.phase == "prep":      # 편하게 앉은 상태의 목 길이를 기준으로 저장
            self._base.append(m["neck_len"])
            if now - self.t_phase >= C.STRETCH_PREP_SEC and len(self._base) >= 3:
                self.base_len = median(self._base)
                self.phase = "ex"
                self._ex_init(now)
            self.live = 0.0
            return self.status()

        ex = EXERCISES[self.idx]
        if ex["kind"] == "tilt":
            req = None if (ex["first"] or self.side is None) else -self.side
            s = tilt_score(m, req)
            if ex["first"] and s >= C.STRETCH_OK:
                self.side = 1 if m["tilt"] > 0 else -1
            done = self._hold(s, dt, C.STRETCH_HOLD_SEC)
        elif ex["kind"] == "arms":
            s = arms_score(m)
            done = self._hold(s, dt, C.STRETCH_ARMS_SEC)
        else:                          # 어깨 으쓱
            rise = 1 - m["neck_len"] / self.base_len
            s = _clip(rise / C.SHRUG_FULL)
            if not self._up and rise >= C.SHRUG_UP:
                self._up, self._peak = True, rise
            elif self._up:
                self._peak = max(self._peak, rise)
                if rise <= C.SHRUG_DOWN:
                    self.reps += 1
                    self.rep_scores.append(_clip(self._peak / C.SHRUG_FULL))
                    self._up = False
            self.ex_progress = min(1.0, self.reps / C.SHRUG_REPS)
            done = self.reps >= C.SHRUG_REPS

        self.live = s
        if done or now - self.ex_t0 > C.STRETCH_EX_TIMEOUT:
            self._ex_finish(ex, done, now)
        return self.status()

    def status(self):
        total = len(EXERCISES)
        in_ex = self.active and self.phase == "ex" and self.idx < total
        ex = EXERCISES[self.idx] if in_ex else None
        if in_ex:
            prog = (self.idx + self.ex_progress) / total
        else:
            prog = 1.0 if self.finished else 0.0
        accs = [r["accuracy"] for r in self.results]
        return {
            "active": self.active, "finished": self.finished,
            "phase": self.phase if self.active else "idle",
            "index": min(self.idx, total - 1), "total": total,
            "key": ex["key"] if ex else "",
            "ko": ex["ko"] if ex else ("허리를 펴고 편하게 앉아서 잠깐 기다리세요" if self.active else ""),
            "en": ex["en"] if ex else ("Sit up straight and wait" if self.active else ""),
            "progress": round(prog, 3), "live": round(self.live, 2),
            "accuracy": round(sum(accs) / len(accs)) if accs else None,
            "result": self.result,
        }
