"""스트레칭 화면 표시 (노트북 PREVIEW 창): 상반신 점, 목 점/목 선, 정확도.
한글은 PIL + 시스템 한글 글꼴이 있으면 한글로, 없으면 영어로 표시한다."""
import cv2
import numpy as np

from stretch import neck_points

_FONT_PATHS = ["C:/Windows/Fonts/malgun.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
               "/System/Library/Fonts/AppleSDGothicNeo.ttc"]
_fonts = {}


def _font(size):
    if size in _fonts:
        return _fonts[size]
    f = None
    try:
        from PIL import ImageFont
        for p in _FONT_PATHS:
            try:
                f = ImageFont.truetype(p, size)
                break
            except OSError:
                continue
    except ImportError:
        pass
    _fonts[size] = f
    return f


def put_text(frame, ko, en, org, color, size=22):
    f = _font(size)
    if f is None:
        cv2.putText(frame, en, (org[0], org[1] + size), cv2.FONT_HERSHEY_SIMPLEX, size / 38, color, 2)
        return
    from PIL import Image, ImageDraw
    img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    ImageDraw.Draw(img).text(org, ko, font=f, fill=(color[2], color[1], color[0]))
    frame[:] = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _score_color(s):
    return (0, 200, 0) if s >= 0.7 else ((0, 200, 255) if s >= 0.4 else (0, 0, 255))   # BGR


def draw_stretch(frame, ub, st):
    """거울처럼 좌우를 뒤집어서 점과 안내를 그린 새 프레임을 돌려준다."""
    h, w = frame.shape[:2]
    out = cv2.flip(frame, 1)
    col = _score_color(st["live"])
    mx = lambda p: (int(w - p[0]), int(p[1]))
    if ub is not None:
        links = [("l_sh", "r_sh"), ("l_sh", "l_el"), ("l_el", "l_wr"), ("r_sh", "r_el"), ("r_el", "r_wr")]
        for a, b in links:
            if ub.get(a) and ub.get(b):
                cv2.line(out, mx(ub.get(a)), mx(ub.get(b)), (200, 200, 200), 2)
        for name, p in ub.pts.items():
            cv2.circle(out, mx(p), 5, (255, 255, 255), -1)
        np_ = neck_points(ub)
        for a, b in zip(np_, np_[1:]):
            cv2.line(out, mx(a), mx(b), col, 3)
        for p in np_:
            cv2.circle(out, mx(p), 7, col, -1)
    put_text(out, st["ko"], st["en"], (10, 8), (255, 255, 255), 22)
    put_text(out, f"{st['index'] + 1}/{st['total']}  따라 하는 정확도 {int(st['live'] * 100)}%",
             f"step {st['index'] + 1}/{st['total']}  live {int(st['live'] * 100)}%", (10, 40), col, 20)
    if st["accuracy"] is not None:
        put_text(out, f"지금까지 평균 {st['accuracy']}%", f"avg so far {st['accuracy']}%", (10, 66), (255, 255, 0), 18)
    cv2.rectangle(out, (10, h - 24), (w - 10, h - 10), (80, 80, 80), 1)
    cv2.rectangle(out, (10, h - 24), (10 + int((w - 20) * st["progress"]), h - 10), col, -1)
    return out
