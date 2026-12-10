"""수집한 CSV로 구부정 분류기를 학습하고, 규칙 방식과 정확도를 비교한다 (발표용 수치).
사용: python tools/train.py [data/features.csv]   -> model.pkl 생성 (main.py가 자동 사용)"""
import csv
import os
import pickle
import random
import sys
from collections import defaultdict
from statistics import median

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C
from posture import Baseline, Features, is_slouch_rule, ratios, vec

path = sys.argv[1] if len(sys.argv) > 1 else "data/features.csv"
rows = [r for r in csv.DictReader(open(path)) if r["label"] in ("good", "slouch")]
fl = lambda s: float(s) if s not in ("", None) else None

by_session = defaultdict(list)
for r in rows:
    by_session[r["session"]].append(r)

X, y, angles, rule_pred = [], [], [], []
for sid, rs in by_session.items():
    good = [r for r in rs if r["label"] == "good"]
    if len(good) < 5:
        print(f"[skip] 세션 {sid}: good 데이터 부족")
        continue
    necks = [fl(r["neck"]) for r in good if fl(r["neck"]) is not None]
    base = Baseline(median(fl(r["scale"]) for r in good), median(fl(r["aspect"]) for r in good),
                    median(fl(r["ear"]) for r in good),
                    median(necks) if len(necks) >= len(good) / 2 else None)
    for r in rs:
        f = Features(0, True, fl(r["scale"]), fl(r["aspect"]), fl(r["ear"]), fl(r["roll"]), fl(r["neck"]))
        q = ratios(f, base)
        X.append(vec(q))
        y.append(1 if r["label"] == "slouch" else 0)
        angles.append(r["angle"])
        rule_pred.append(1 if is_slouch_rule(q) else 0)

if len(set(y)) < 2:
    sys.exit("good 과 slouch 데이터가 모두 필요함")

from sklearn.ensemble import RandomForestClassifier

idx = list(range(len(X)))
random.Random(0).shuffle(idx)
cut = int(len(idx) * 0.7)
tr, te = idx[:cut], idx[cut:]
clf = RandomForestClassifier(n_estimators=60, max_depth=5, random_state=0)
clf.fit([X[i] for i in tr], [y[i] for i in tr])
ml_pred = clf.predict([X[i] for i in te])

acc = lambda p, t: sum(int(a == b) for a, b in zip(p, t)) / max(1, len(t))
yt = [y[i] for i in te]
print(f"샘플 {len(X)}개 (학습 {len(tr)} / 테스트 {len(te)})")
print(f"규칙 방식 정확도 (전체 데이터): {acc(rule_pred, y):.1%}")
print(f"학습 분류기 정확도 (테스트 30%): {acc(ml_pred, yt):.1%}")
print("\n각도별 규칙 방식 정확도 (카메라 각도 비교용)")
for ang in sorted(set(angles)):
    ids = [i for i, a in enumerate(angles) if a == ang]
    print(f"  {ang:>8}: {acc([rule_pred[i] for i in ids], [y[i] for i in ids]):.1%}  ({len(ids)}개)")

clf.fit(X, y)
with open(C.MODEL_PATH, "wb") as fh:
    pickle.dump(clf, fh)
print(f"\n저장: {C.MODEL_PATH}")
