import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C
import dashboard
import stretch_video
from stretch_video import VideoStretch, resolve_local_videos


def total_sec(v):
    return sum(v.clip_sec(c) for c in C.STRETCH_CLIPS)


class VideoStretchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def run_until_done(self, v, t, limit=1000):
        n = 0
        while v.active and n < limit:
            t += 1.0
            v.update(t)
            n += 1
        return t

    def test_runs_through_all_clips(self):
        v = VideoStretch(self.tmp)
        v.start(0.0)
        self.assertTrue(v.status(0.0)["active"])
        self.run_until_done(v, 0.0)
        st = v.status(10 ** 6)
        self.assertFalse(st["active"])
        self.assertEqual((v.offered, v.completed, v.skipped), (1, 1, 0))
        self.assertEqual(st["adherence"], 100)
        self.assertEqual(st["progress"], 1.0)

    def test_advances_clip_by_clip(self):
        v = VideoStretch(self.tmp)
        v.start(0.0)
        first = v.clip_sec(C.STRETCH_CLIPS[0])
        st = v.update(first - 1)
        self.assertEqual(st["idx"], 0)
        st = v.update(first + 0.1)
        self.assertEqual(st["idx"], 1)

    def test_skip_and_adherence(self):
        v = VideoStretch(self.tmp)
        v.start(0.0)
        v.skip()
        self.assertFalse(v.active)
        v.start(100.0)
        self.run_until_done(v, 100.0)
        self.assertEqual((v.offered, v.completed, v.skipped), (2, 1, 1))
        self.assertEqual(v.adherence(), 50)

    def test_adherence_none_before_first(self):
        self.assertIsNone(VideoStretch(self.tmp).adherence())

    def test_has_video_flag(self):
        v = VideoStretch(self.tmp)
        self.assertFalse(v.status()["has_video"])
        open(os.path.join(self.tmp, C.STRETCH_CLIPS[0]["file"]), "wb").write(b"x" * 10)
        self.assertTrue(v.status()["has_video"])

    def test_skip_when_inactive_does_nothing(self):
        v = VideoStretch(self.tmp)
        v.skip()
        self.assertEqual(v.skipped, 0)


class LocalModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.v1 = os.path.join(self.tmp, "a_stretch.mp4")
        self.v2 = os.path.join(self.tmp, "b_stretch.mp4")
        for p in (self.v1, self.v2):
            open(p, "wb").write(b"x" * 10)
        open(os.path.join(self.tmp, "notes.txt"), "wb").write(b"no")

    def test_resolve_file_and_folder(self):
        self.assertEqual(resolve_local_videos(self.v1), [os.path.abspath(self.v1)])
        self.assertEqual(resolve_local_videos(self.tmp), [os.path.abspath(self.v1), os.path.abspath(self.v2)])
        self.assertEqual(resolve_local_videos(os.path.join(self.tmp, "none.mp4")), [])
        self.assertEqual(resolve_local_videos(""), [])

    def test_resolve_strips_quotes(self):
        self.assertEqual(resolve_local_videos('"' + self.v1 + '"'), [os.path.abspath(self.v1)])

    def test_start_returns_path_and_rotates(self):
        v = VideoStretch(self.tmp, resolve_local_videos(self.tmp))
        p1 = v.start(0.0)
        self.assertEqual(p1, os.path.abspath(self.v1))
        v.skip()
        p2 = v.start(10.0)
        self.assertEqual(p2, os.path.abspath(self.v2))
        v.skip()
        self.assertEqual(v.start(20.0), os.path.abspath(self.v1))     # 한 바퀴 돌아서 처음으로

    def test_local_status_not_dashboard_video(self):
        v = VideoStretch(self.tmp, [self.v1])
        v.start(0.0)
        st = v.status(1.0)
        self.assertTrue(st["local"] and st["active"])
        self.assertFalse(st["has_video"])
        self.assertIn("a_stretch", st["title"])

    def test_local_session_length_uses_default_when_unreadable(self):
        v = VideoStretch(self.tmp, [self.v1])
        v.start(0.0)
        n = 0
        t = 0.0
        while v.active and n < 1000:
            t += 1.0
            v.update(t)
            n += 1
        self.assertFalse(v.active)
        self.assertEqual(v.completed, 1)
        self.assertGreaterEqual(t, v.clip_sec(v._clips()[0]))

    def test_no_local_returns_none_path(self):
        v = VideoStretch(self.tmp, [])
        self.assertIsNone(v.start(0.0))

    def test_open_in_player_handles_failure(self):
        orig = stretch_video.subprocess.Popen
        stretch_video.subprocess.Popen = lambda *a, **k: (_ for _ in ()).throw(OSError("no player"))
        try:
            platform = stretch_video.sys.platform
            stretch_video.sys.platform = "linux"
            self.assertFalse(stretch_video.open_in_player(self.v1))
            stretch_video.sys.platform = platform
        finally:
            stretch_video.subprocess.Popen = orig


class MediaServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.data = bytes(range(256)) * 40          # 10240 bytes
        open(os.path.join(cls.tmp, "a.mp4"), "wb").write(cls.data)
        open(os.path.join(cls.tmp, "secret.txt"), "wb").write(b"no")
        cls.shared = dashboard.Shared()
        cls.shared.callbacks = {"stretch_skip": lambda: cls.hits.append("skip")}
        cls.hits = []
        cls.server = dashboard.start(cls.shared, 8771, cls.tmp)
        time.sleep(0.3)
        cls.base = "http://127.0.0.1:8771"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def get(self, path, headers=None):
        req = urllib.request.Request(self.base + path, headers=headers or {})
        return urllib.request.urlopen(req)

    def test_full_file(self):
        r = self.get("/media/a.mp4")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.read(), self.data)
        self.assertEqual(r.headers["Accept-Ranges"], "bytes")

    def test_range_request(self):
        r = self.get("/media/a.mp4", {"Range": "bytes=100-199"})
        self.assertEqual(r.status, 206)
        self.assertEqual(r.read(), self.data[100:200])
        self.assertEqual(r.headers["Content-Range"], "bytes 100-199/10240")

    def test_open_ended_and_suffix_range(self):
        r = self.get("/media/a.mp4", {"Range": "bytes=10000-"})
        self.assertEqual(r.read(), self.data[10000:])
        r = self.get("/media/a.mp4", {"Range": "bytes=-100"})
        self.assertEqual(r.read(), self.data[-100:])

    def test_bad_range_416(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/media/a.mp4", {"Range": "bytes=999999-"})
        self.assertEqual(cm.exception.code, 416)

    def test_blocks_other_files_and_traversal(self):
        for p in ("/media/secret.txt", "/media/..%2Fsecret.txt", "/media/../config.py", "/media/none.mp4"):
            with self.assertRaises(urllib.error.HTTPError, msg=p):
                self.get(p)

    def test_skip_endpoint(self):
        req = urllib.request.Request(self.base + "/api/stretch/skip", method="POST")
        urllib.request.urlopen(req)
        self.assertIn("skip", self.hits)


if __name__ == "__main__":
    unittest.main()
