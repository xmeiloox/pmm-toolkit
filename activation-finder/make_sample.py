"""Make the sample event log for a made-up app called Gatherloom. Same seed, same file:

    python3 make_sample.py

Each signup gets a hidden engagement level. Two actions truly raise day 30 retention
(inviting a teammate, connecting a chat app). Others only track engagement (opening the
mobile app, commenting a lot) or do nothing. The finder never sees the hidden level,
so it has to tell those apart from the log alone.
"""
import csv
import random
from pathlib import Path

TRUE_DRIVERS = {"invited_teammate", "connected_chat"}  # the only actions that raise retention


def generate(seed=30, users=3000):
    """Return event rows [user_id, day, event] for a fresh sample."""
    rng = random.Random(seed)
    rows = []
    for n in range(1, users + 1):
        user = f"u{n:04}"
        e = rng.random()  # hidden engagement, 0 to 1
        week1 = [0] + [d for d in range(1, 7) if rng.random() < 0.05 + 0.9 * e]
        did = {
            "created_board": rng.random() < 0.55 + 0.35 * e,
            "invited_teammate": rng.random() < 0.12 + 0.30 * e,
            "connected_chat": rng.random() < 0.08 + 0.17 * e,
            "used_template": rng.random() < 0.40,
            "opened_mobile_app": rng.random() < 0.03 + 0.65 * e * e,
            "viewed_pricing": rng.random() < 0.20,
            "exported_pdf": rng.random() < 0.025,
        }
        events = [(0, "signed_up")] + [(d, "session") for d in week1]
        for action, yes in did.items():
            if yes:
                events.append((rng.choice(week1), action))
        for _ in range(sum(rng.random() < 0.15 + 0.5 * e for _ in range(8))):
            events.append((rng.choice(week1), "commented"))
        p = 0.06 + 0.42 * e + 0.20 * did["invited_teammate"] + 0.12 * did["connected_chat"] - 0.03 * did["viewed_pricing"]
        if rng.random() < p:  # retained: active somewhere in days 28 to 34
            later = rng.sample(range(7, 28), rng.randint(2, 6)) + [rng.randint(28, 34)]
        else:
            later = rng.sample(range(7, 28), rng.randint(0, 3))
        events += [(d, "session") for d in later]
        rows += [[user, d, ev] for d, ev in sorted(events)]
    return rows


if __name__ == "__main__":
    rows = generate()
    path = Path(__file__).parent / "examples/events.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["user_id", "day", "event"], *rows])
    print(f"Wrote {len(rows)} events for 3000 sample users")
