import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C
from phone import PhoneMonitor
from posture import Baseline, Features, Perclos, is_drowsy, ratios
from state_machine import BREAK, GOOD, PHONE, SLOUCH, Coach

AMBIENT = 600.0


def feed(pm, t0, secs, light, step=0.25, in_break=False):
    t = t0
    while t < t0 + secs:
        t += step
        pm.update(t, light, in_break)
    return t


def mk():
    pm = PhoneMonitor()
    pm.set_ambient(AMBIENT)
    return pm


class PhoneTests(unittest.TestCase):
    def test_never_placed_no_warning(self):
        pm = mk()
        feed(pm, 0, 10, 600)
        self.assertFalse(pm.armed)
        self.assertFalse(pm.lifted)

    def test_place_arms(self):
        pm = mk()
        feed(pm, 0, C.PHONE_COVER_SEC + 1, 100)
        self.assertTrue(pm.covered)
        self.assertTrue(pm.armed)
        self.assertFalse(pm.lifted)

    def test_lift_warns(self):
        pm = mk()
        t = feed(pm, 0, 3, 100)
        t = feed(pm, t, C.PHONE_UNCOVER_SEC + 1, 600)
        self.assertTrue(pm.lifted)
        self.assertEqual(pm.lift_events, 1)

    def test_short_uncover_ignored(self):
        pm = mk()
        t = feed(pm, 0, 3, 100)
        t = feed(pm, t, C.PHONE_UNCOVER_SEC - 0.75, 600)   # 잠깐만 밝아짐
        t = feed(pm, t, 3, 100)
        self.assertTrue(pm.covered)
        self.assertFalse(pm.lifted)

    def test_hysteresis_middle_keeps_state(self):
        pm = mk()
        t = feed(pm, 0, 3, 100)
        t = feed(pm, t, 5, 0.5 * AMBIENT)    # 0.35~0.60 사이: 상태 유지
        self.assertTrue(pm.covered)

    def test_put_back_clears_warning(self):
        pm = mk()
        t = feed(pm, 0, 3, 100)
        t = feed(pm, t, 3, 600)
        self.assertTrue(pm.lifted)
        t = feed(pm, t, 3, 100)
        self.assertFalse(pm.lifted)

    def test_break_disarms_and_needs_replace(self):
        pm = mk()
        t = feed(pm, 0, 3, 100)
        t = feed(pm, t, 3, 600, in_break=True)    # 휴식 중 폰 들기: 경고 없음
        self.assertFalse(pm.lifted)
        t = feed(pm, t, 3, 600)                   # 휴식 끝, 폰은 손에 있음: 아직 경계 아님
        self.assertFalse(pm.lifted)
        t = feed(pm, t, 3, 100)                   # 다시 올림 -> 경계 시작
        self.assertTrue(pm.armed)

    def test_ambient_adapts_when_open(self):
        pm = mk()
        feed(pm, 0, 120, 400)                      # 방이 어두워짐 (0.67배)
        self.assertLess(pm.ambient, 500)


class CoachPhoneTests(unittest.TestCase):
    def run_coach(self, c, t0, secs, **kw):
        t, st = t0, None
        while t < t0 + secs:
            t += 0.5
            st = c.update(t, True, kw.get("slouch", False), kw.get("drowsy", False),
                          kw.get("severe", False), kw.get("phone", False))
        return t, st

    def test_phone_state(self):
        c = Coach()
        t, st = self.run_coach(c, 0, 2, phone=True)
        self.assertEqual(st, PHONE)
        self.assertEqual(c.stats["phone_events"], 1)

    def test_phone_beats_slouch(self):
        c = Coach()
        t, st = self.run_coach(c, 0, C.SLOUCH_SEC + 2, slouch=True, phone=True)
        self.assertEqual(st, PHONE)

    def test_break_ignores_phone(self):
        c = Coach()
        t, st = self.run_coach(c, 0, c.pomo.focus_s + 2)
        self.assertEqual(st, BREAK)
        t, st = self.run_coach(c, t, 2, phone=True)
        self.assertEqual(st, BREAK)

    def test_recovers_after_phone_down(self):
        c = Coach()
        t, st = self.run_coach(c, 0, 2, phone=True)
        t, st = self.run_coach(c, t, C.RECOVER_SEC + 1)
        self.assertEqual(st, GOOD)


class DrowsyTests(unittest.TestCase):
    BASE = Baseline(scale=0.2, aspect=1.6, ear=0.30, neck=1.0)

    def f(self, ear):
        return Features(0, True, 0.2, 1.6, ear, 0.0, 1.0)

    def test_absolute_floor(self):
        # 기준값이 이상하게 낮게 잡혀도(0.18) 절대값 0.10이면 감김으로 본다
        base = Baseline(0.2, 1.6, 0.18, 1.0)
        self.assertTrue(is_drowsy(ratios(self.f(0.10), base)))

    def test_open_eyes_not_drowsy(self):
        self.assertFalse(is_drowsy(ratios(self.f(0.30), self.BASE)))

    def test_blinks_ignored(self):
        p = Perclos()
        t = 0.0
        for i in range(30):                       # 6fps, 5번에 1번 깜빡임
            t += 1 / 6
            p.add(t, i % 5 == 0)
        self.assertLess(p.ratio(), C.PERCLOS_THRESH)

    def test_long_closure_detected(self):
        p = Perclos()
        t = 0.0
        for i in range(12):                       # 2초 눈 감음
            t += 1 / 6
            p.add(t, True)
        self.assertGreaterEqual(p.ratio(), C.PERCLOS_THRESH)

    def test_droopy_eyes_detected(self):
        p = Perclos()
        t = 0.0
        for i in range(24):                       # 4초 동안 70% 감김(졸린 눈)
            t += 1 / 6
            p.add(t, i % 10 < 7)
        self.assertGreaterEqual(p.ratio(), C.PERCLOS_THRESH)


if __name__ == "__main__":
    unittest.main()
