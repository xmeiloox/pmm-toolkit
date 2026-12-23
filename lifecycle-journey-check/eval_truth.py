"""Score the verdicts against the problems planted in the sample.

    python3 eval_truth.py        # 30 fresh samples, a few seconds

make_sample.py plants a known effect for every message, and program.json carries known
mistakes. This regenerates the log with 30 seeds and counts how often each message gets
the verdict its planted truth calls for.
"""
import sys

from journey_check import check
from make_sample import PROGRAM, generate

EXPECTED = {
    "welcome": "KEEP",         # real effect, clean setup
    "day1_nudge": "FIX",       # real effect, but sent 20 hours after welcome
    "invite_team": "FIX",      # no holdout
    "feature_tour": "CUT",     # no effect, 50% holdout
    "team_upgrade": "UNSURE",  # 5% holdout is too small
    "calendar_tip": "UNSURE",  # trigger never happens
    "trial_ending": "FIX",     # real effect, but no skip for people who already upgraded
}

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    right = dict.fromkeys(EXPECTED, 0)
    for seed in range(1, n + 1):
        rows = [{"user_id": u, "hour": h, "event": e} for u, h, e in generate(seed)]
        for m in check(PROGRAM, rows)["messages"]:
            right[m["id"]] += m["verdict"] == EXPECTED[m["id"]]
    for mid, count in right.items():
        print(f"{mid:<13} expected {EXPECTED[mid]:<6} got it in {count} of {n} samples")
    print(f"Overall: {sum(right.values())} of {n * len(EXPECTED)} verdicts match the planted truth")
