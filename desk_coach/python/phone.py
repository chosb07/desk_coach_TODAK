"""조도센서로 '폰이 거치대에 올려져 있다 / 들어올렸다'를 판정.
센서 값은 클수록 밝다(MCU가 0~1023 근처 값을 보냄). 주변 밝기(ambient) 대비 비율로 판단해서
방 밝기가 달라도 동작하고, 히스테리시스 + 지속 시간으로 깜빡임을 막는다.

흐름: 폰을 올려 센서가 가려짐(covered) -> '경계 상태(armed)' -> 폰을 들어 밝아짐 -> lifted(경고)
휴식 시간(in_break)에는 경계를 풀고 경고하지 않는다. 휴식 후엔 폰을 다시 올려야 경계가 시작된다.
"""
import config as C


class PhoneMonitor:
    def __init__(self):
        self.ambient = None     # 센서가 노출됐을 때의 기준 밝기
        self.ratio = None       # 현재 밝기 / 기준 밝기
        self.covered = False    # 폰이 올려져 있음
        self.armed = False      # 폰이 올려진 적이 있어 경계 중
        self.lifted = False     # 경계 중에 폰을 들어올림 -> 경고 대상
        self.lift_events = 0
        self._since = None

    def set_ambient(self, value):
        """보정 때 폰을 치운 상태의 밝기를 기준으로 저장"""
        self.ambient = max(float(value), 1.0)
        self.covered = self.armed = self.lifted = False
        self._since = None

    def update(self, now, light, in_break=False):
        if light is None:
            return
        if self.ambient is None:
            self.ambient = max(float(light), 1.0)
        self.ratio = light / self.ambient

        # 상태 전환 (히스테리시스: 덮임 < COVER_RATIO, 열림 > UNCOVER_RATIO, 각각 일정 시간 유지)
        if not self.covered:
            cond, need = self.ratio < C.PHONE_COVER_RATIO, C.PHONE_COVER_SEC
        else:
            cond, need = self.ratio > C.PHONE_UNCOVER_RATIO, C.PHONE_UNCOVER_SEC
        if cond:
            if self._since is None:
                self._since = now
            if now - self._since >= need:
                self.covered = not self.covered
                self._since = None
        else:
            self._since = None

        # 열려 있을 때만 주변 밝기를 천천히 따라감 (해가 지는 등)
        if not self.covered and 0.6 < self.ratio < 1.6:
            self.ambient += C.PHONE_ADAPT * (light - self.ambient)

        was_lifted = self.lifted
        if in_break:
            self.armed = self.lifted = False
        elif self.covered:
            self.armed, self.lifted = True, False
        elif self.armed:
            self.lifted = True
        if self.lifted and not was_lifted:
            self.lift_events += 1
