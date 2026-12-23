"""Make the sample event log for a made-up project app called Taskmoor. Same seed, same file:

    python3 make_sample.py

2,000 trial users sign up over 10 days. Each message in examples/program.json has a true
effect planted here (welcome works, feature_tour does nothing), so the checker's verdicts
can be compared with the truth. Messages are only simulated to plant effects; the log
holds user actions alone, as a real export would.
"""
import csv
import json
import random
from pathlib import Path

from journey_check import in_holdout

ROOT = Path(__file__).parent
PROGRAM = json.loads((ROOT / "examples/program.json").read_text(encoding="utf-8"))
TRUE_EFFECT = {"welcome": 0.20, "day1_nudge": 0.12, "invite_team": 0.15, "feature_tour": 0.0,
               "team_upgrade": 0.10, "calendar_tip": 0.0, "trial_ending": 0.10}


def generate(seed=11, users=2000):
    rng = random.Random(seed)
    rows = []
    by_id = {m["id"]: m for m in PROGRAM["messages"]}
    for n in range(1, users + 1):
        user = f"p{n:04}"
        ev = {"signed_up": rng.randint(0, 240)}
        s = ev["signed_up"]
        if rng.random() < 0.40:
            ev["created_project"] = s + 1 + int(rng.expovariate(1 / 36))

        def nudge(mid):
            m = by_id[mid]
            if m["trigger"] not in ev:
                return
            t = ev[m["trigger"]] + m["delay_hours"]
            if any(e in ev and ev[e] < t for e in m["skip_if_done"]) or in_holdout(user, m):
                return
            if (m["goal"] not in ev or ev[m["goal"]] > t) and rng.random() < TRUE_EFFECT[mid]:
                ev[m["goal"]] = t + rng.randint(1, 30)

        nudge("welcome")
        nudge("day1_nudge")
        if "created_project" in ev:
            if rng.random() < 0.25:
                ev["invited_teammate"] = ev["created_project"] + int(rng.expovariate(1 / 20))
            nudge("invite_team")
            if rng.random() < 0.30:
                ev["used_template"] = ev["created_project"] + 1 + int(rng.expovariate(1 / 48))
        nudge("feature_tour")
        if rng.random() < 0.08 + 0.15 * ("invited_teammate" in ev):
            ev["upgraded"] = s + rng.randint(24, 330)
        nudge("team_upgrade")
        nudge("trial_ending")
        for _ in range(rng.randint(1, 6)):  # ordinary sessions, so the log runs past the last message
            ev.setdefault("_sessions", []).append(s + rng.randint(1, 400))
        sessions = ev.pop("_sessions")
        rows += [[user, hour, "session"] for hour in sessions]
        rows += [[user, hour, event] for event, hour in ev.items()]
    rows.sort(key=lambda r: (r[1], r[0], r[2]))
    return rows


if __name__ == "__main__":
    rows = generate()
    with open(ROOT / "examples/events.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["user_id", "hour", "event"], *rows])
    print(f"Wrote {len(rows)} events for 2000 sample users")
