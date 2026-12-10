import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C
from posture import Baseline, Calibrator, Features, Smoother, is_drowsy, is_slouch_rule, ratios, rule_score
from state_machine import AWAY, BREAK, DROWSY, GOOD, SEVERE, SLOUCH, Coach

BASE = Baseline(scale=0.20, aspect=1.60, ear=0.30, neck=1.00)


def feat(scale=0.20, aspect=1.60, ear=0.30, neck=1.00):
    return Features(0, True, scale, aspect, ear, 0.0, neck)


def run(coach, t0, secs, face=True, slouch=False, drowsy=False, severe=False, step=0.5):
    t, st = t0, None
    while t < t0 + secs:
        t += step
        st = coach.update(t, face, slouch, drowsy, severe)
    return t, st


class PostureTests(unittest.TestCase):
    def test_baseline_is_good(self):
        r = ratios(feat(), BASE)
        self.assertLess(rule_score(r), 0.1)
        self.assertFalse(is_slouch_rule(r))
        self.assertFalse(is_drowsy(r))

    def test_lean_forward_is_slouch(self):
        self.assertTrue(is_slouch_rule(ratios(feat(scale=0.25), BASE)))

    def test_head_down_is_slouch(self):
        self.assertTrue(is_slouch_rule(ratios(feat(aspect=1.40), BASE)))

    def test_neck_drop_is_slouch(self):
        self.assertTrue(is_slouch_rule(ratios(feat(neck=0.70), BASE)))

    def test_missing_neck_ok(self):
        self.assertFalse(is_slouch_rule(ratios(Features(0, True, 0.2, 1.6, 0.3, 0, None), BASE)))

    def test_drowsy(self):
        self.assertTrue(is_drowsy(ratios(feat(ear=0.15), BASE)))

    def test_calibrator_median(self):
        c = Calibrator()
        c.start(0)
        for i in range(10):
            c.add(feat(scale=0.2 + (0.5 if i == 0 else 0)))   # 이상치 1개
        self.assertFalse(c.done(1))
        self.assertTrue(c.done(C.CALIB_SEC + 0.1))
        self.assertAlmostEqual(c.finish().scale, 0.2)

    def test_smoother_reduces_spike(self):
        s = Smoother(0.4)
        s.update(feat())
        out = s.update(feat(scale=0.30))
        self.assertLess(out.scale, 0.30)


class CoachTests(unittest.TestCase):
    def test_short_slouch_ignored(self):
        c = Coach()
        t, st = run(c, 0, C.SLOUCH_SEC - 2, slouch=True)
        self.assertEqual(st, GOOD)

    def test_long_slouch_triggers_and_recovers(self):
        c = Coach()
        t, st = run(c, 0, C.SLOUCH_SEC + 2, slouch=True)
        self.assertEqual(st, SLOUCH)
        self.assertEqual(c.stats["slouch_events"], 1)
        t, st = run(c, t, C.RECOVER_SEC - 1)
        self.assertEqual(st, SLOUCH)           # 아직 회복 대기
        t, st = run(c, t, C.RECOVER_SEC + 1)
        self.assertEqual(st, GOOD)

    def test_severe_after_hold(self):
        c = Coach()
        t, st = run(c, 0, C.SEVERE_SEC + 2, slouch=True, severe=True)
        self.assertEqual(st, SEVERE)
        self.assertEqual(c.stats["severe_events"], 1)

    def test_mild_slouch_stays_slouch(self):
        c = Coach()
        t, st = run(c, 0, C.SEVERE_SEC + C.SLOUCH_SEC + 2, slouch=True, severe=False)
        self.assertEqual(st, SLOUCH)

    def test_drowsy(self):
        c = Coach()
        t, st = run(c, 0, C.DROWSY_SEC + 1, drowsy=True)
        self.assertEqual(st, DROWSY)

    def test_away_pauses_pomodoro(self):
        c = Coach()
        t, st = run(c, 0, 1)
        before = c.pomo.remaining
        t, st = run(c, t, C.AWAY_SEC + 10, face=False)
        self.assertEqual(st, AWAY)
        # 자리 비움 판정 후에는 집중 타이머가 멈춰야 함 (판정 전 AWAY_SEC 만큼만 감소)
        self.assertGreater(c.pomo.remaining, before - C.AWAY_SEC - 2)

    def test_pomodoro_cycle(self):
        c = Coach()
        t, st = run(c, 0, c.pomo.focus_s + 2, step=1.0)
        self.assertEqual(st, BREAK)
        self.assertEqual(c.pomo.done, 1)
        t, st = run(c, t, c.pomo.break_s + 2, step=1.0)
        self.assertEqual(st, GOOD)

    def test_score(self):
        c = Coach()
        t, _ = run(c, 0, 10)
        self.assertEqual(c.score(), 100)


if __name__ == "__main__":
    unittest.main()
