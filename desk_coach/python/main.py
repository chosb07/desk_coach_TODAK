"""Desk Coach 메인. UNO Q(App Lab)에서는 App.run, 노트북에서는 그냥 python main.py 로 실행.

노트북 테스트:  PREVIEW=1 python main.py   (c=보정, p=포모도로, o/u=폰 올림/들어올림, t=스트레칭 시작, s=스트레칭 건너뛰기, q=종료)
시연 모드:      DEMO=1 python main.py
"""
import csv
import os
import sys
import time
from statistics import median

import cv2

import config as C
import dashboard
from link import BridgeLink, PrintLink, SerialLink
from phone import PhoneMonitor
from posture import (Calibrator, MLModel, Perclos, Smoother, ratios, is_drowsy,
                     is_slouch_rule, rule_score)
from state_machine import CALIB, GOOD, NAMES, Coach
from stretch_video import VideoStretch, open_in_player, resolve_local_videos
from vision import Vision

try:  # UNO Q 위에서만 존재
    from arduino.app_utils import App, Bridge
    ON_BOARD = True
except ImportError:
    ON_BOARD = False

    Bridge, App = None, None

PREVIEW = os.environ.get("PREVIEW") == "1"


class Runner:
    def __init__(self):
        self.cap = None
        self.vision = None
        self.cal = Calibrator()
        self.base = None
        self.smooth = Smoother()
        self.coach = Coach()
        self.ml = MLModel(C.MODEL_PATH) if os.path.exists(C.MODEL_PATH) else None
        self.shared = dashboard.Shared()
        self.shared.callbacks = {"calibrate": self.start_calibration,
                                 "pomodoro": self.coach.pomo.toggle,
                                 "stretch": self.request_stretch,
                                 "stretch_skip": lambda: self.stretch.skip()}
        self.phone = PhoneMonitor()
        self.perclos = Perclos()
        local_videos = resolve_local_videos()
        self.stretch = VideoStretch(os.path.join(os.path.dirname(os.path.abspath(__file__)), C.MEDIA_DIR),
                                    local_videos)
        print("[coach] 스트레칭 영상:", f"내 컴퓨터 파일 {len(local_videos)}개 자동 실행" if local_videos
              else "STRETCH_VIDEO 미설정 -> 대시보드(media 폴더)에서 재생")
        self.stretch_st = self.stretch.status()
        self.last_prog = (None, 0.0)
        self.light, self.light_t, self.cal_light = None, 0.0, []
        self.sim = None            # 노트북 테스트용 가짜 조도값 (PREVIEW에서 o/u 키)
        if ON_BOARD:
            self.link = BridgeLink(Bridge)
        elif C.SERIAL_PORT:
            self.link = SerialLink(C.SERIAL_PORT, self.on_button, self.on_light)
        else:
            self.link = PrintLink()
            if PREVIEW:
                self.sim = 600.0   # 폰 없음(밝음)으로 시작. o=폰 올림, u=폰 들어올림
        self.last_sent_state, self.last_sent_t = None, 0.0
        self.last_hist, self.last_log = 0.0, 0.0
        self.last_low = -999.0   # 마지막으로 눈 감김이 관찰된 시각
        self.log_writer = None
        self.state = CALIB
        self.start_calibration()
        dashboard.start(self.shared, C.DASH_PORT, self.stretch.media_dir)
        print(f"[coach] dashboard: http://<보드 IP>:{C.DASH_PORT}  model={'ML' if self.ml else 'rule'}")

    def start_calibration(self):
        self.cal_light = []
        self.cal.start(time.monotonic())

    def request_stretch(self):
        """다음 프레임에 스트레칭을 시작 (포모도로 짝수 회차 뒤에는 자동으로 호출됨)"""
        self.coach.stretch_due = True

    def _throttle(self, t0):
        time.sleep(max(0.0, 1.0 / C.TARGET_FPS - (time.monotonic() - t0)))

    def _on_stretch_end(self, st):
        res = st["result"] or {}
        print("[coach] 스트레칭", "완료" if res.get("completed") else "건너뜀",
              f"(이행률 {st['adherence']}%  {st['completed']}/{st['offered']}회)")
        self.smooth.reset()
        self.perclos.reset()
        self.link.send_progress(0)

    def _step_stretch(self, frame, now):
        """스트레칭 시간: 영상은 대시보드(브라우저)가 재생하고, 여기서는 시간 관리와 로봇 신호만 처리"""
        was_active = self.stretch.active
        st = self.stretch.update(now)
        self.stretch_st = st
        self.state = self.coach.update(now, True, False, False, False, False, stretch=self.stretch.active)
        self._send(self.state, now)
        pct = int(100 * st["progress"])
        if pct != self.last_prog[0] or now - self.last_prog[1] > 2.0:
            self.link.send_progress(pct)      # 로봇 LED 링이 진행 게이지가 됨
            self.last_prog = (pct, now)
        if was_active and not self.stretch.active:
            self._on_stretch_end(st)
        snap = self.coach.snapshot()
        snap["state"] = int(self.state)
        snap["calibrating"] = False
        snap["stretch"] = st
        self.shared.set_status(snap)
        if PREVIEW:
            cv2.putText(frame, f"STRETCH {st['idx'] + 1}/{st['total']}  watch: localhost:{C.DASH_PORT}",
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
            cv2.imshow("coach", frame)
            self._keys()

    def _keys(self):
        k = cv2.waitKey(1) & 0xFF
        if k == ord("c"):
            self.start_calibration()
        elif k == ord("p"):
            self.coach.pomo.toggle()
        elif k == ord("o") and self.sim is not None:
            self.sim = 100.0
            print("[test] 폰 올림")
        elif k == ord("u") and self.sim is not None:
            self.sim = 600.0
            print("[test] 폰 들어올림")
        elif k == ord("t"):
            self.request_stretch()
            print("[test] 스트레칭 요청")
        elif k == ord("s"):
            self.stretch.skip()
            print("[test] 스트레칭 건너뛰기")
        elif k == ord("q"):
            sys.exit(0)

    def on_button(self, btn):
        """MCU 버튼: 1=자세 보정, 2=포모도로 시작/정지"""
        if btn == 1:
            self.start_calibration()
        elif btn == 2:
            self.coach.pomo.toggle()
        return True

    def on_light(self, value):
        """MCU 조도센서 값 (클수록 밝음)"""
        self.light, self.light_t = float(value), time.monotonic()
        if self.cal.active:
            self.cal_light.append(float(value))
        return True

    def _open(self):
        # 웹캠이 없을 때: set VIDEO=C:\\경로\\영상.mp4 (녹화한 영상) 또는 폰 카메라 앱의 스트림 주소
        # 예) set VIDEO=http://192.168.0.10:8080/video   (IP Webcam 앱)
        src = os.environ.get("VIDEO", "")
        self.is_file = bool(src) and os.path.isfile(src)
        if src:
            print(f"[coach] 영상 입력: {src}")
            self.cap = cv2.VideoCapture(src)
            if not self.cap.isOpened():
                print("[coach] 영상을 못 열었어요. 경로나 주소를 확인하세요.")
            self.vision = Vision(C.POSE_EVERY_N)
            os.makedirs(C.LOG_DIR, exist_ok=True)
            fh = open(os.path.join(C.LOG_DIR, time.strftime("session_%Y%m%d_%H%M%S.csv")), "w", newline="")
            self.log_writer = csv.writer(fh)
            self.log_writer.writerow(["t", "state", "score", "scale_r", "aspect_r", "neck_r", "ear_r"])
            self._log_fh = fh
            return
        # 윈도우는 백엔드에 따라 열리는 게 달라서 DSHOW -> MSMF -> 기본 순서로 시도
        backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_ANY]
        self.cap = None
        for b in backends:
            cap = cv2.VideoCapture(C.CAMERA_INDEX, b)
            if cap.isOpened() and cap.read()[0]:
                self.cap = cap
                break
            cap.release()
        if self.cap is None:
            print(f"[coach] 카메라 {C.CAMERA_INDEX}번을 못 열었어요. 이전에 켠 python이 아직 카메라를 잡고 있거나, "
                  "Zoom/카메라 앱이 쓰는 중이거나, 연결이 빠졌을 수 있어요. (다른 번호는 set CAM=1)")
            self.cap = cv2.VideoCapture(C.CAMERA_INDEX)   # 아래 코드가 죽지 않게 빈 캡처 유지
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, C.FRAME_W)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, C.FRAME_H)
        self.vision = Vision(C.POSE_EVERY_N)
        os.makedirs(C.LOG_DIR, exist_ok=True)
        fh = open(os.path.join(C.LOG_DIR, time.strftime("session_%Y%m%d_%H%M%S.csv")), "w", newline="")
        self.log_writer = csv.writer(fh)
        self.log_writer.writerow(["t", "state", "score", "scale_r", "aspect_r", "neck_r", "ear_r"])
        self._log_fh = fh

    def _send(self, state, now):
        if state != self.last_sent_state or now - self.last_sent_t > 2.0:  # 2초마다 하트비트
            self.link.send_state(state)
            self.last_sent_state, self.last_sent_t = state, now

    COLORS = {0: (255, 160, 0), 1: (0, 140, 255), 2: (0, 0, 255),
              3: (160, 160, 160), 4: (0, 200, 0), 5: (255, 255, 255), 6: (255, 0, 255), 7: (200, 80, 255)}

    def _overlay(self, frame, r, score, now):
        put = lambda txt, y, col=(0, 255, 0), sz=0.55: cv2.putText(
            frame, txt, (10, y), cv2.FONT_HERSHEY_SIMPLEX, sz, col, 2)
        put(NAMES[self.state], 32, self.COLORS[self.state], 1.0)
        ph = self.phone
        if ph.ratio is None:
            put("phone sensor n/a  (o=place, u=lift)", 244, (160, 160, 160))
        else:
            tag = "LIFTED" if ph.lifted else ("ON PAD" if ph.covered else "open")
            put(f"phone ratio {ph.ratio:.2f}  {tag}  (o=place, u=lift)", 244, (200, 80, 255))
        if r is None:
            put("no face / calibrating", 60, (200, 200, 200))
            return
        prog = self.coach.progress(now)
        bad = score >= 1.0
        put(f"score {score:.2f}  (>=1.0 = BAD)", 62, (0, 0, 255) if bad else (0, 255, 0))
        put(f"size  {r['scale_r']:.2f}  (bad > {1 + C.SCALE_TOL:.2f})", 86)
        put(f"tilt  {r['aspect_r']:.2f}  (bad < {1 - C.ASPECT_TOL:.2f})", 108)
        if r["neck_r"] is not None:
            put(f"neck  {r['neck_r']:.2f}  (bad < {1 - C.NECK_TOL:.2f})", 130)
        else:
            put("neck  n/a (shoulders not visible)", 130, (160, 160, 160))
        put(f"eyes  {r['ear_r']:.2f}  raw {r['ear']:.2f}  (closed < {C.EAR_RATIO:.2f} or raw < {C.EAR_ABS:.2f})", 152)
        put(f"bad hold {prog['slouch']:.1f}/{C.SLOUCH_SEC}s", 178, (0, 140, 255))
        put(f"severe (score>={C.SEVERE_SCORE:.1f}) {prog['severe']:.1f}/{C.SEVERE_SEC}s", 200, (255, 0, 255))
        put(f"eyes closed {self.perclos.ratio() * 100:.0f}%  (drowsy >= {C.PERCLOS_THRESH * 100:.0f}%)", 222, (0, 0, 255))

    def step(self):
        if self.cap is None:
            self._open()
        t0 = time.monotonic()
        ok, frame = self.cap.read()
        if not ok and getattr(self, "is_file", False):   # 영상 파일이 끝나면 처음부터 반복
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.cap.read()
        if not ok:
            if time.monotonic() - getattr(self, "_warn_t", 0) > 3:
                print("[coach] 카메라 영상이 안 들어와요 (set CAM=1 로 바꿔보세요)")
                self._warn_t = time.monotonic()
            time.sleep(0.2)
            return
        now = time.monotonic()
        if self.base is not None and not self.cal.active:
            if self.coach.stretch_due and not self.stretch.active:
                self.coach.stretch_due = False
                path = self.stretch.start(now)
                print("[coach] 스트레칭 시작")
                if path:    # 내 컴퓨터의 영상 파일을 기본 재생기로 자동 실행
                    if open_in_player(path):
                        print("[coach] 영상 재생:", path)
                    else:
                        print("[coach] 영상을 못 열었어요. 파일 경로와 기본 동영상 앱을 확인하세요:", path)
            if self.stretch.active:
                self._step_stretch(frame, now)
                self._throttle(t0)
                return
        f = self.vision.process(frame, now)
        r, score = None, 0.0
        if self.sim is not None:
            self.on_light(self.sim)

        if self.cal.active:
            self.cal.add(f)
            if self.cal.done(now):
                self.base = self.cal.finish()
                self.smooth.reset()
                self.perclos.reset()
                if len(self.cal_light) >= 3:   # 보정 때는 폰을 치워 둔 상태여야 함
                    self.phone.set_ambient(median(self.cal_light))
                print("[coach] calibrated:", self.base)
            self.state = CALIB
        elif self.base is None:
            self.state = CALIB
        else:
            fs = self.smooth.update(f)
            if fs.face:
                r = ratios(fs, self.base)
                score = rule_score(r)
                slouch = self.ml.slouch(r) if self.ml else is_slouch_rule(r)
                closed = is_drowsy(r)
                self.perclos.add(now, closed)
                drowsy = self.perclos.ratio() >= C.PERCLOS_THRESH
                if closed:
                    self.last_low = now
                severe = slouch and score >= C.SEVERE_SCORE
                face_ok = True
            else:
                slouch = drowsy = severe = False
                face_ok = False
                # 눈을 감으면 얼굴 인식이 끊기기도 해서, 직전까지 눈이 감기는 중이었으면 계속 감은 것으로 봄
                if now - self.last_low < C.EYE_LOST_GRACE:
                    drowsy, face_ok = True, True
            in_break = self.coach.pomo.phase == "break" and self.coach.pomo.running
            fresh = self.light is not None and now - self.light_t < C.LIGHT_STALE_SEC
            if fresh:
                self.phone.update(now, self.light, in_break)
            phone = self.phone.lifted if fresh else False
            self.state = self.coach.update(now, face_ok, slouch, drowsy, severe, phone)

        self._send(self.state, now)

        snap = self.coach.snapshot()
        snap["state"] = int(self.state)
        snap["calibrating"] = self.cal.active
        snap["stretch"] = self.stretch.status(now)
        self.shared.set_status(snap)
        if now - self.last_hist >= 5:
            self.shared.add_history(time.time(), int(self.state))
            self.last_hist = now
        if r and now - self.last_log >= 1 and self.log_writer:
            self.log_writer.writerow([round(time.time(), 1), NAMES[self.state], round(score, 2),
                                      round(r["scale_r"], 3), round(r["aspect_r"], 3),
                                      round(r["neck_r"], 3) if r["neck_r"] else "", round(r["ear_r"], 3)])
            self._log_fh.flush()
            self.last_log = now

        if PREVIEW:
            self._overlay(frame, r, score, now)
            cv2.imshow("coach", frame)
            self._keys()

        self._throttle(t0)


runner = Runner()


def on_button(btn: int):
    return runner.on_button(btn)


def on_light(value: int):
    return runner.on_light(value)


def linux_started():
    return True


if ON_BOARD:
    Bridge.provide("on_button", on_button)
    Bridge.provide("on_light", on_light)
    Bridge.provide("linux_started", linux_started)
    App.run(user_loop=runner.step)
elif __name__ == "__main__":
    while True:
        runner.step()
