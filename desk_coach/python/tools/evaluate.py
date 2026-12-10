"""수집한 CSV로 정확도 통계를 낸다 (발표/보고서용 표를 그대로 출력).
사용: python tools/evaluate.py [data/features.csv]

데이터 이름 규칙: collect.py 의 --session 을 '참가자_각도' 로 쓴다. 예) p1_front, p1_30, p2_45
첫 '_' 앞이 참가자다. 같은 세션에 label=good 을 먼저 모아야 하고, 그 앞 3초가 '보정 구간'이 된다.
평가는 보정 구간을 뺀 나머지 프레임으로 한다 (보정에 쓴 데이터로 채점하면 점수가 부풀려지기 때문).

출력: (1) 규칙 방식 혼동행렬/정확도/정밀도/재현율/F1  (2) 각도별  (3) 참가자별 평균±표준편차
      (4) 학습 분류기: 참가자 단위 교차검증(한 명을 빼고 학습, 그 사람으로 테스트)  (5) 눈 감김 프레임 정확도
"""
import csv
import os
import sys
from collections import defaultdict
from statistics import mean, median, pstdev

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C
from posture import Baseline, Features, is_drowsy, is_slouch_rule, ratios, vec

CALIB_FRAMES = max(3, int(C.CALIB_SEC * C.TARGET_FPS))


def fl(s):
    return float(s) if s not in ("", None) else None


def prf(tp, fp, fn, tn):
    div = lambda a, b: a / b if b else 0.0
    acc = div(tp + tn, tp + fp + fn + tn)
    p, r = div(tp, tp + fp), div(tp, tp + fn)
    return {"acc": acc, "prec": p, "rec": r, "f1": div(2 * p * r, p + r), "n": tp + fp + fn + tn}


def confusion(pairs):
    """pairs = [(정답, 예측)] (1=양성)"""
    tp = sum(1 for y, p in pairs if y == 1 and p == 1)
    fp = sum(1 for y, p in pairs if y == 0 and p == 1)
    fn = sum(1 for y, p in pairs if y == 1 and p == 0)
    tn = sum(1 for y, p in pairs if y == 0 and p == 0)
    return tp, fp, fn, tn


def show(title, pairs, pos_name, neg_name):
    tp, fp, fn, tn = confusion(pairs)
    m = prf(tp, fp, fn, tn)
    print(f"\n[{title}]  n={m['n']}")
    print(f"              예측:{neg_name:>8} 예측:{pos_name:>8}")
    print(f"  실제:{neg_name:>8}   {tn:>8}   {fp:>8}")
    print(f"  실제:{pos_name:>8}   {fn:>8}   {tp:>8}")
    print(f"  정확도 {m['acc']:.1%} / 정밀도 {m['prec']:.1%} / 재현율 {m['rec']:.1%} / F1 {m['f1']:.3f}")
    return m


def spread(vals):
    if not vals:
        return "-"
    return f"{mean(vals):.1%} ± {pstdev(vals):.1%}  (최소 {min(vals):.1%}, 최대 {max(vals):.1%}, 사람 {len(vals)}명)"


def load(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    by_session = defaultdict(list)
    for r in rows:
        by_session[r["session"]].append(r)
    recs = []
    for sid, rs in by_session.items():
        good = [r for r in rs if r["label"] == "good"]
        if len(good) <= CALIB_FRAMES:
            print(f"[건너뜀] 세션 {sid}: good 데이터가 보정 구간({CALIB_FRAMES}프레임)보다 많아야 함")
            continue
        cal = good[:CALIB_FRAMES]
        necks = [fl(r["neck"]) for r in cal if fl(r["neck"]) is not None]
        base = Baseline(median(fl(r["scale"]) for r in cal), median(fl(r["aspect"]) for r in cal),
                        median(fl(r["ear"]) for r in cal),
                        median(necks) if len(necks) >= len(cal) / 2 else None)
        calib_ids = {id(r) for r in cal}
        for r in rs:
            if id(r) in calib_ids:
                continue
            f = Features(0, True, fl(r["scale"]), fl(r["aspect"]), fl(r["ear"]), fl(r["roll"]), fl(r["neck"]))
            q = ratios(f, base)
            recs.append({"person": sid.split("_")[0], "angle": r["angle"], "label": r["label"],
                         "rule": int(is_slouch_rule(q)), "closed": int(is_drowsy(q)), "x": vec(q)})
    return recs


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "data/features.csv"
    recs = load(path)
    posture = [r for r in recs if r["label"] in ("good", "slouch")]
    if not posture or len({r["label"] for r in posture}) < 2:
        sys.exit("good 과 slouch 데이터가 모두 필요함")
    y = lambda r: 1 if r["label"] == "slouch" else 0

    print(f"참가자 {len({r['person'] for r in posture})}명, 각도 {sorted({r['angle'] for r in posture})}")
    show("규칙 방식 전체 (구부정=양성)", [(y(r), r["rule"]) for r in posture], "구부정", "바름")

    print("\n[각도별 규칙 방식]  <- 카메라 각도 선택의 근거")
    print("  각도      정확도   재현율   정밀도   n")
    for ang in sorted({r["angle"] for r in posture}):
        sub = [r for r in posture if r["angle"] == ang]
        m = prf(*confusion([(y(r), r["rule"]) for r in sub]))
        print(f"  {ang:<8} {m['acc']:>6.1%}  {m['rec']:>6.1%}  {m['prec']:>6.1%}   {m['n']}")

    per = defaultdict(list)
    for r in posture:
        per[r["person"]].append(r)
    accs = [prf(*confusion([(y(r), r["rule"]) for r in v]))["acc"] for v in per.values()]
    print("\n[참가자별 정확도(규칙)]", spread(accs))

    try:
        from sklearn.ensemble import RandomForestClassifier
    except ImportError:
        print("\n[학습 분류기] scikit-learn 이 없어서 건너뜀 (pip install scikit-learn)")
        RandomForestClassifier = None
    if RandomForestClassifier and len(per) >= 2:
        pairs, accs = [], []
        for held in per:
            train = [r for p, v in per.items() if p != held for r in v]
            if len({y(r) for r in train}) < 2:
                continue
            clf = RandomForestClassifier(n_estimators=60, max_depth=5, random_state=0)
            clf.fit([r["x"] for r in train], [y(r) for r in train])
            pred = clf.predict([r["x"] for r in per[held]])
            pp = [(y(r), int(p)) for r, p in zip(per[held], pred)]
            pairs += pp
            accs.append(prf(*confusion(pp))["acc"])
        show("학습 분류기: 참가자 단위 교차검증 (처음 보는 사람 기준)", pairs, "구부정", "바름")
        print("  참가자별 정확도(학습):", spread(accs))
    elif RandomForestClassifier:
        print("\n[학습 분류기] 참가자가 2명 이상이어야 '처음 보는 사람' 기준 검증이 가능함")

    eyes = [r for r in recs if r["label"] in ("good", "eyes_closed")]
    if any(r["label"] == "eyes_closed" for r in eyes):
        show("눈 감김 프레임 판정 (감김=양성)", [(1 if r["label"] == "eyes_closed" else 0, r["closed"]) for r in eyes],
             "감김", "뜸")
    else:
        print("\n[눈 감김] label=eyes_closed 데이터가 없어서 건너뜀")


if __name__ == "__main__":
    main()
