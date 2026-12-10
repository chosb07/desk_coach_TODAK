"""상태 결정 + 포모도로 + 통계. 시간은 now 인자로 받아서 테스트 가능."""
import config as C

GOOD, SLOUCH, DROWSY, AWAY, BREAK, CALIB, SEVERE, PHONE, STRETCH = range(9)
NAMES = ["GOOD", "SLOUCH", "DROWSY", "AWAY", "BREAK", "CALIB", "SEVERE", "PHONE", "STRETCH"]


class Pomodoro:
    def __init__(self, focus_s, break_s):
        self.focus_s, self.break_s = focus_s, break_s
        self.phase = "focus"
        self.remaining = focus_s
        self.running = True
        self.done = 0
        self._last = None

    def toggle(self):
        self.running = not self.running

    def tick(self, now, counting, paused=False):
        dt = 0.0 if self._last is None else min(now - self._last, 1.0)
        self._last = now
        if not self.running or paused:   # 스트레칭 중에는 타이머도 멈춤
            return
        if self.phase == "break" or counting:   # 자리 비우면 집중 시간은 멈춤
            self.remaining -= dt
        if self.remaining <= 0:
            if self.phase == "focus":
                self.done += 1
                self.phase, self.remaining = "break", self.break_s
            else:
                self.phase, self.remaining = "focus", self.focus_s


class Coach:
    def __init__(self):
        self.pomo = Pomodoro(C.FOCUS_MIN * 60, C.BREAK_MIN * 60)
        self.state = GOOD
        self.stretch_due = False     # 짝수 번째 포모도로 직후면 True (main이 스트레칭을 시작하고 False로 돌림)
        self._last_done = 0
        self._since = {"slouch": None, "severe": None, "drowsy": None, "away": None}
        self._clear_since = None
        self._last = None
        self.stats = {"good": 0.0, "slouch": 0.0, "drowsy": 0.0, "away": 0.0,
                      "slouch_events": 0, "drowsy_events": 0, "severe_events": 0, "phone": 0.0, "phone_events": 0}

    def _track(self, name, cond, now):
        if cond:
            if self._since[name] is None:
                self._since[name] = now
        else:
            self._since[name] = None

    def _held(self, name, sec, now):
        s = self._since[name]
        return s is not None and now - s >= sec

    def update(self, now, face, slouch, drowsy, severe=False, phone=False, stretch=False):
        dt = 0.0 if self._last is None else min(now - self._last, 1.0)
        self._last = now

        self._track("away", not face, now)
        self._track("slouch", face and bool(slouch), now)
        self._track("drowsy", face and bool(drowsy), now)
        self._track("severe", face and bool(severe), now)
        away = self._held("away", C.AWAY_SEC, now)

        self.pomo.tick(now, counting=not away, paused=stretch)
        if self.pomo.done > self._last_done:
            self._last_done = self.pomo.done
            if self.pomo.done % C.STRETCH_EVERY == 0:
                self.stretch_due = True
        prev = self.state

        if stretch:
            cand = STRETCH
        elif self.pomo.running and self.pomo.phase == "break":
            cand = BREAK
        elif away:
            cand = AWAY
        elif self._held("drowsy", C.DROWSY_SEC, now):
            cand = DROWSY
        elif phone:
            cand = PHONE          # 휴식 중이면 위에서 BREAK로 이미 빠짐
        elif self._held("severe", C.SEVERE_SEC, now):
            cand = SEVERE
        elif self._held("slouch", C.SLOUCH_SEC, now):
            cand = SLOUCH
        else:
            cand = GOOD

        # 회복 히스테리시스: 나쁜 상태에서 바로 GOOD으로 튀지 않게
        if prev in (SLOUCH, DROWSY, SEVERE, PHONE) and cand == GOOD:
            if self._clear_since is None:
                self._clear_since = now
            if now - self._clear_since < C.RECOVER_SEC:
                cand = prev
        else:
            self._clear_since = None

        self.state = cand
        if cand == SLOUCH and prev != SLOUCH:
            self.stats["slouch_events"] += 1
        if cand == DROWSY and prev != DROWSY:
            self.stats["drowsy_events"] += 1
        if cand == SEVERE and prev != SEVERE:
            self.stats["severe_events"] += 1
        if cand == PHONE and prev != PHONE:
            self.stats["phone_events"] += 1

        if self.pomo.phase == "focus" and self.pomo.running:
            key = {GOOD: "good", SLOUCH: "slouch", SEVERE: "slouch", DROWSY: "drowsy", AWAY: "away", PHONE: "phone"}.get(cand)
            if key:
                self.stats[key] += dt
        return cand

    def progress(self, now):
        """각 나쁜 상태가 지금 몇 초째 이어지는지 (디버그 표시용)"""
        f = lambda n: 0.0 if self._since[n] is None else now - self._since[n]
        return {"slouch": f("slouch"), "severe": f("severe"), "drowsy": f("drowsy"), "away": f("away")}

    def score(self):
        s = self.stats
        total = s["good"] + s["slouch"] + s["drowsy"]
        return round(100 * s["good"] / total) if total > 0 else 100

    def snapshot(self):
        s = self.stats
        return {
            "state": self.state, "phase": self.pomo.phase,
            "remaining": max(0, round(self.pomo.remaining)),
            "running": self.pomo.running, "done": self.pomo.done,
            "score": self.score(),
            "good": round(s["good"]), "slouch": round(s["slouch"]),
            "drowsy": round(s["drowsy"]), "away": round(s["away"]),
            "slouch_events": s["slouch_events"], "drowsy_events": s["drowsy_events"],
            "severe_events": s["severe_events"], "stretch_due": self.stretch_due, "phone": round(s["phone"]), "phone_events": s["phone_events"],
        }
