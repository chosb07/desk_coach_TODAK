"""웹캠 프레임 -> Features (MediaPipe 얼굴 메시 + 포즈)."""
import math

import cv2
import mediapipe as mp
import numpy as np

from posture import Features
from stretch import UpperBody

R_EYE = [33, 160, 158, 133, 153, 144]
L_EYE = [362, 385, 387, 263, 373, 380]


def _ear(p):
    return (np.linalg.norm(p[1] - p[5]) + np.linalg.norm(p[2] - p[4])) / (2 * np.linalg.norm(p[0] - p[3]) + 1e-6)


class Vision:
    def __init__(self, pose_every=2):
        self.mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=1, refine_landmarks=False,
            min_detection_confidence=0.5, min_tracking_confidence=0.5)
        self.pose = mp.solutions.pose.Pose(
            model_complexity=0, min_detection_confidence=0.5, min_tracking_confidence=0.5)
        self.pose_every = max(1, pose_every)
        self.n = 0
        self.neck = None

    def _update_neck(self, rgb, w, h):
        res = self.pose.process(rgb)
        self.neck = None
        if not res.pose_landmarks:
            return
        lm = res.pose_landmarks.landmark
        nose, ls, rs = lm[0], lm[11], lm[12]
        if min(ls.visibility, rs.visibility) < 0.5:
            return
        shoulder_w = abs(ls.x - rs.x) * w
        if shoulder_w < 20:
            return
        self.neck = ((ls.y + rs.y) / 2 * h - nose.y * h) / shoulder_w

    def process(self, bgr, now) -> Features:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        res = self.mesh.process(rgb)
        if not res.multi_face_landmarks:
            return Features(t=now, face=False)

        lm = res.multi_face_landmarks[0].landmark
        pt = lambda i: np.array([lm[i].x * w, lm[i].y * h])

        eye_dist = float(np.linalg.norm(pt(33) - pt(263)))
        face_h = float(np.linalg.norm(pt(10) - pt(152)))
        ear = (_ear([pt(i) for i in R_EYE]) + _ear([pt(i) for i in L_EYE])) / 2
        d = pt(263) - pt(33)
        roll = math.degrees(math.atan2(d[1], d[0]))

        if self.n % self.pose_every == 0:
            self._update_neck(rgb, w, h)
        self.n += 1

        return Features(t=now, face=True, scale=eye_dist / w, aspect=face_h / (eye_dist + 1e-6),
                        ear=float(ear), roll=roll, neck=self.neck)

    _NAMES = {"nose": 0, "l_ear": 7, "r_ear": 8, "l_sh": 11, "r_sh": 12,
              "l_el": 13, "r_el": 14, "l_wr": 15, "r_wr": 16}

    def upper_body(self, bgr):
        """스트레칭용: 얼굴 메시는 건너뛰고 포즈만 매 프레임 실행해서 상반신 점(픽셀 좌표)을 돌려준다."""
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        res = self.pose.process(rgb)
        if not res.pose_landmarks:
            return None
        lm = res.pose_landmarks.landmark
        pts = {k: (lm[i].x * w, lm[i].y * h) for k, i in self._NAMES.items() if lm[i].visibility >= 0.5}
        return UpperBody(pts)

    def close(self):
        self.mesh.close()
        self.pose.close()
