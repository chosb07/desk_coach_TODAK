import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C
from state_machine import BREAK, GOOD, STRETCH, Coach
from stretch import StretchSession, UpperBody, arms_score, metrics, neck_points, tilt_score

W = 200.0            # 어깨 너비(px)
NECK = 120.0         # 어깨 중점-귀 중점 거리(px)


def body(tilt=0.0, shrug=0.0, arms_up=False, level=0.0):
    """tilt>0: 머리가 화면 왼쪽으로 기울어진 상체. shrug: 목 길이가 줄어든 비율."""
    sx, sy = 320.0, 300.0
    ls, rs = (sx + W / 2, sy + level * W / 2), (sx - W / 2, sy - level * W / 2)
    L = NECK * (1 - shrug)
    h = (sx - L * math.sin(math.radians(tilt)), sy - L * math.cos(math.radians(tilt)))
    pts = {
        "l_sh": ls, "r_sh": rs,
        "l_ear": (h[0] + 40, h[1]), "r_ear": (h[0] - 40, h[1]),
        "nose": (h[0], h[1] + 30),
    }
    if arms_up:
        top = h[1] - W * 1.0
        pts.update({"l_el": (ls[0], (ls[1] + top) / 2), "l_wr": (ls[0], top),
                    "r_el": (rs[0], (rs[1] + top) / 2), "r_wr": (rs[0], top)})
    else:
        pts.update({"l_el": (ls[0], ls[1] + 80), "l_wr": (ls[0], ls[1] + 160),
                    "r_el": (rs[0], rs[1] + 80), "r_wr": (rs[0], rs[1] + 160)})
    return UpperBody(pts)


def drive(sess, t, secs, ub_fn, step=0.25):
    end = t + secs
    while t < end:
        t += step
        sess.update(t, ub_fn())
    return t


class MetricTests(unittest.TestCase):
    def test_tilt_sign_and_size(self):
        self.assertAlmostEqual(metrics(body(25))["tilt"], 25, delta=0.5)
        self.assertAlmostEqual(metrics(body(-25))["tilt"], -25, delta=0.5)
        self.assertAlmostEqual(metrics(body(0))["tilt"], 0, delta=0.5)

    def test_neck_len(self):
        self.assertAlmostEqual(metrics(body())["neck_len"], NECK / W, delta=0.01)

    def test_neck_points(self):
        pts = neck_points(body(0))
        self.assertEqual(len(pts), 5)
        self.assertAlmostEqual(pts[0][1], 300, delta=0.5)         # 어깨 중점
        self.assertAlmostEqual(pts[-1][1], 300 - NECK, delta=0.5)  # 귀 중점

    def test_missing_points(self):
        self.assertIsNone(metrics(None))
        self.assertIsNone(metrics(UpperBody({"nose": (1, 1)})))

    def test_tilt_score(self):
        self.assertGreater(tilt_score(metrics(body(25))), 0.95)
        self.assertEqual(tilt_score(metrics(body(0))), 0.0)
        self.assertEqual(tilt_score(metrics(body(45))), 0.0)
        self.assertEqual(tilt_score(metrics(body(25)), required_sign=-1), 0.0)

    def test_shoulder_raise_penalty(self):
        self.assertLessEqual(tilt_score(metrics(body(25, level=0.4))), 0.55)

    def test_arms_score(self):
        self.assertGreater(arms_score(metrics(body(arms_up=True))), 0.9)
        self.assertLess(arms_score(metrics(body(arms_up=False))), 0.1)


class SessionTests(unittest.TestCase):
    def test_full_routine(self):
        s = StretchSession()
        s.start(0.0)
        t = drive(s, 0.0, C.STRETCH_PREP_SEC + 0.5, lambda: body(0))
        self.assertEqual(s.phase, "ex")
        # 1) 한쪽으로 기울이기
        t = drive(s, t, C.STRETCH_HOLD_SEC + 1, lambda: body(25))
        self.assertEqual(s.idx, 1)
        self.assertGreaterEqual(s.results[0]["accuracy"], 90)
        # 2) 같은 쪽으로 또 기울이면 인정 안 됨
        t = drive(s, t, 2, lambda: body(25))
        self.assertEqual(s.in_target, 0.0)
        t = drive(s, t, C.STRETCH_HOLD_SEC + 1, lambda: body(-25))
        self.assertEqual(s.idx, 2)
        # 3) 어깨 으쓱 3회
        for _ in range(C.SHRUG_REPS):
            t = drive(s, t, 1.0, lambda: body(0, shrug=0.13))
            t = drive(s, t, 1.0, lambda: body(0))
        self.assertEqual(s.idx, 3)
        self.assertTrue(s.results[2]["completed"])
        # 4) 팔 뻗기
        t = drive(s, t, C.STRETCH_ARMS_SEC + 1, lambda: body(arms_up=True))
        self.assertTrue(s.finished and not s.active)
        self.assertEqual(s.result["completed"], 4)
        self.assertGreaterEqual(s.result["accuracy"], 85)

    def test_sloppy_form_gets_lower_accuracy(self):
        s = StretchSession()
        s.start(0.0)
        t = drive(s, 0.0, C.STRETCH_PREP_SEC + 0.5, lambda: body(0))
        t = drive(s, t, C.STRETCH_HOLD_SEC + 2, lambda: body(20))   # 목표 25도에서 5도 모자람
        self.assertEqual(s.idx, 1)
        self.assertTrue(s.results[0]["completed"])
        self.assertTrue(55 <= s.results[0]["accuracy"] <= 80, s.results[0])

    def test_timeout_moves_on_with_zero(self):
        s = StretchSession()
        s.start(0.0)
        t = drive(s, 0.0, C.STRETCH_PREP_SEC + 0.5, lambda: body(0))
        t = drive(s, t, C.STRETCH_EX_TIMEOUT + 2, lambda: body(0))   # 아무것도 안 함
        self.assertEqual(s.idx, 1)
        self.assertFalse(s.results[0]["completed"])
        self.assertEqual(s.results[0]["accuracy"], 0)

    def test_abort_when_no_body(self):
        s = StretchSession()
        s.start(0.0)
        drive(s, 0.0, C.STRETCH_NO_POSE_SEC + 2, lambda: None)
        self.assertFalse(s.active)
        self.assertEqual(s.result, {"aborted": "no_pose"})

    def test_skip(self):
        s = StretchSession()
        s.start(0.0)
        s.skip()
        self.assertFalse(s.active)
        self.assertEqual(s.result, {"skipped": True})


class CoachStretchTests(unittest.TestCase):
    def mk(self):
        c = Coach()
        c.pomo.focus_s = c.pomo.remaining = 10.0
        c.pomo.break_s = 5.0
        return c

    def run_s(self, c, t, secs, **kw):
        end, st = t + secs, None
        while t < end:
            t += 1.0
            st = c.update(t, True, False, False, **kw)
        return t, st

    def test_due_on_even_pomodoro_only(self):
        c = self.mk()
        t, _ = self.run_s(c, 0, 12)             # 1번째 집중 끝 -> 휴식
        self.assertEqual(c.pomo.done, 1)
        self.assertFalse(c.stretch_due)
        t, _ = self.run_s(c, t, 6 + 11)         # 휴식 끝, 2번째 집중 끝
        self.assertEqual(c.pomo.done, 2)
        self.assertTrue(c.stretch_due)

    def test_stretch_state_beats_break_and_pauses_timer(self):
        c = self.mk()
        t, st = self.run_s(c, 0, 12)
        self.assertEqual(st, BREAK)
        before = c.pomo.remaining
        t, st = self.run_s(c, t, 3, stretch=True)
        self.assertEqual(st, STRETCH)
        self.assertEqual(c.pomo.remaining, before)    # 스트레칭 중에는 휴식 타이머 정지
        t, st = self.run_s(c, t, 1)
        self.assertEqual(st, BREAK)

    def test_every_setting(self):
        self.assertEqual(C.STRETCH_EVERY, 2)


if __name__ == "__main__":
    unittest.main()
