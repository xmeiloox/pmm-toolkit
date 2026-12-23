"""Score the finder against the truth it can't see.

    python3 eval_truth.py          # 50 fresh samples, a few seconds

make_sample.py knows which actions really raise retention. This regenerates the sample
with 50 different seeds and counts how often the finder names the real drivers and how
often it wrongly names an action that only tracks engagement or does nothing.
"""
import sys
from collections import Counter

from activation_finder import analyze
from make_sample import TRUE_DRIVERS, generate


def score(seeds):
    found, false_aha, runs_clean = Counter(), Counter(), 0
    for seed in seeds:
        rows = [{"user_id": u, "day": d, "event": e} for u, d, e in generate(seed)]
        aha = {r["event"] for r in analyze(rows)["results"] if r["verdict"] == "AHA CANDIDATE"}
        found.update(aha & TRUE_DRIVERS)
        false_aha.update(aha - TRUE_DRIVERS)
        runs_clean += aha == TRUE_DRIVERS
    return found, false_aha, runs_clean


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    found, false_aha, clean = score(range(1, n + 1))
    for driver in sorted(TRUE_DRIVERS):
        print(f"Real driver {driver}: named in {found[driver]} of {n} samples")
    for action, count in false_aha.most_common():
        print(f"False candidate {action}: named in {count} of {n} samples")
    print(f"Exactly right (both drivers, nothing else): {clean} of {n} samples")
