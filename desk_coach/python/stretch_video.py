"""스트레칭 영상 안내: 포모도로 짝수 회차가 끝나면 영상을 자동으로 열어 준다.

두 가지 방식
1) 로컬 파일 모드(기본으로 권장): 내 컴퓨터에 있는 영상 파일(또는 폴더)을 컴퓨터의 기본 동영상 재생기로 자동 실행.
   `set STRETCH_VIDEO=C:\\Users\\me\\Videos\\stretch.mp4`  (폴더를 주면 안에 있는 영상을 번갈아 재생)
2) 대시보드 모드: python/media/ 폴더의 클립(chin_tuck.mp4 등)을 웹 대시보드(브라우저)에서 재생. 화면 없는 보드용.
이 모듈은 '지금 스트레칭 중인지, 남은 시간, 완료/건너뛰기 기록(이행률)'만 관리한다. 카메라나 AI는 필요 없다.
"""
import os
import subprocess
import sys

import config as C

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
_dur_cache = {}


def _video_seconds(path):
    """영상 길이(초). OpenCV가 없거나 못 읽으면 None."""
    if path in _dur_cache:
        return _dur_cache[path]
    sec = None
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()
        if fps and frames and fps > 0:
            sec = frames / fps
    except Exception:
        pass
    _dur_cache[path] = sec
    return sec


def resolve_local_videos(setting=None):
    """STRETCH_VIDEO(환경변수가 우선, 없으면 config)가 가리키는 영상 목록. 파일이면 1개, 폴더면 안의 영상들."""
    raw = setting if setting is not None else (os.environ.get("STRETCH_VIDEO") or C.STRETCH_VIDEO or "")
    raw = raw.strip().strip('"').strip("'")
    if not raw:
        return []
    if os.path.isfile(raw):
        return [os.path.abspath(raw)]
    if os.path.isdir(raw):
        names = sorted(n for n in os.listdir(raw) if n.lower().endswith(VIDEO_EXT))
        return [os.path.abspath(os.path.join(raw, n)) for n in names]
    print(f"[coach] STRETCH_VIDEO 경로를 찾을 수 없어요: {raw}")
    return []


def open_in_player(path):
    """컴퓨터의 기본 동영상 재생기로 영상을 연다. 성공하면 True (화면 없는 보드에서는 False)."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)                      # noqa: S606 (윈도우 전용)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        print("[coach] 영상 재생기를 열지 못했어요:", e)
        return False


class VideoStretch:
    def __init__(self, media_dir=None, local_videos=None):
        self.media_dir = media_dir or C.MEDIA_DIR
        self.local_videos = list(local_videos or [])
        self.local_clip = None
        self.current_path = None     # 방금 시작한 로컬 영상의 전체 경로 (main이 이걸 연다)
        self._next_local = 0
        self.active = False
        self.idx = 0
        self.t0 = 0.0
        self.offered = 0       # 스트레칭 알림이 뜬 횟수
        self.completed = 0     # 끝까지 본 횟수
        self.skipped = 0       # 건너뛴 횟수
        self.last_result = None

    # ---- 클립 목록 ----
    def _clips(self):
        if self.local_videos:
            if self.local_clip is None:
                self.local_clip = self._make_local_clip(self.local_videos[0])
            return [self.local_clip]
        return C.STRETCH_CLIPS

    @staticmethod
    def _make_local_clip(path):
        return {"file": os.path.basename(path), "path": path,
                "title": "스트레칭 영상 (" + os.path.splitext(os.path.basename(path))[0] + ")",
                "text": "열린 영상을 보고 따라 해 보세요. 가벼운 일반 스트레칭이며 통증이 있으면 즉시 중단하세요.",
                "sec": C.STRETCH_LOCAL_DEFAULT_SEC}

    def _path(self, clip):
        return clip.get("path") or os.path.join(self.media_dir, clip["file"])

    def has_video(self, clip):
        # 로컬 모드의 영상은 컴퓨터 재생기가 틀어주므로 대시보드 재생 대상이 아니다
        return "path" not in clip and os.path.isfile(self._path(clip))

    def clip_sec(self, clip):
        if C.DEMO:
            return C.STRETCH_CLIP_DEMO_SEC
        p = self._path(clip)
        if os.path.isfile(p):
            d = _video_seconds(p)
            if d:
                return round(d + (3.0 if "path" in clip else 1.0), 1)    # 로컬: 재생기가 뜨는 시간 여유
        return clip["sec"]

    # ---- 진행 ----
    def start(self, now):
        if self.local_videos:       # 영상이 여러 개면 번갈아 재생
            path = self.local_videos[self._next_local % len(self.local_videos)]
            self._next_local += 1
            self.local_clip = self._make_local_clip(path)
            self.current_path = path
        else:
            self.current_path = None
        self.active, self.idx, self.t0 = True, 0, now
        self.offered += 1
        self.last_result = None
        return self.current_path

    def skip(self):
        if self.active:
            self.active = False
            self.skipped += 1
            self.last_result = {"skipped": True}

    def update(self, now):
        clips = self._clips()
        if self.active and now - self.t0 >= self.clip_sec(clips[self.idx]):
            self.idx += 1
            self.t0 = now
            if self.idx >= len(clips):
                self.active = False
                self.completed += 1
                self.last_result = {"completed": True}
        return self.status(now)

    def adherence(self):
        return round(100 * self.completed / self.offered) if self.offered else None

    def status(self, now=None):
        clips = self._clips()
        i = min(self.idx, len(clips) - 1)
        clip = clips[i]
        sec = self.clip_sec(clip)
        elapsed = max(0.0, (now - self.t0)) if (self.active and now is not None) else 0.0
        if self.active:
            progress = (i + min(1.0, elapsed / sec)) / len(clips)
        else:
            progress = 1.0 if (self.last_result or {}).get("completed") else 0.0
        return {
            "active": self.active, "idx": i, "total": len(clips),
            "title": clip["title"], "text": clip["text"], "file": clip["file"],
            "has_video": self.has_video(clip), "local": "path" in clip, "sec": sec,
            "elapsed": round(elapsed, 1), "progress": round(progress, 3),
            "offered": self.offered, "completed": self.completed, "skipped": self.skipped,
            "adherence": self.adherence(), "result": self.last_result,
        }
