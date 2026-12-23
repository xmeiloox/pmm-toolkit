"""Writes the made-up survey in examples/survey.json. Run once; the output is committed.

    python3 examples/make_sample.py

Every respondent is invented. The seed is fixed so the file comes out the same each time.
"""
import json
import random
from pathlib import Path

rng = random.Random(1207)

# Who picks each tier, what they need, and the price they think is fair (sample only).
PROFILES = {
    "Starter": {"count": 72, "fair": 22, "seats": (1, 5), "projects": (2, 12),
                "features": {"integrations": 0.5}},
    "Team": {"count": 68, "fair": 52, "seats": (4, 22), "projects": (5, 40),
             "features": {"integrations": 0.9, "guest access": 0.45, "time tracking": 0.4}},
    "Business": {"count": 62, "fair": 95, "seats": (12, 80), "projects": (20, 200),
                 "features": {"integrations": 1.0, "guest access": 0.7, "time tracking": 0.6,
                              "sso": 0.55, "audit log": 0.45}},
}
SEGMENTS = ["agency", "in-house team", "consultancy"]


def answers(fair):
    """Four Van Westendorp prices around a person's own sense of fair, in whole dollars."""
    mid = fair * rng.uniform(0.5, 1.7)
    return {
        "too_cheap": max(1, round(mid * rng.uniform(0.4, 0.7))),
        "cheap": max(2, round(mid * rng.uniform(0.7, 0.9))),
        "expensive": round(mid * rng.uniform(1.1, 1.35)),
        "too_expensive": round(mid * rng.uniform(1.4, 1.8)),
    }


def main():
    people = []
    for tier, p in PROFILES.items():
        for _ in range(p["count"]):
            needs = {"seats": rng.randint(*p["seats"]), "projects": rng.randint(*p["projects"]),
                     "features": sorted(f for f, share in p["features"].items() if rng.random() < share)}
            people.append({"id": f"R{len(people) + 1:03d}", "tier": tier, "segment": rng.choice(SEGMENTS),
                           "needs": needs, "prices": answers(p["fair"])})
    out = {"note": "Sample data. Every respondent is made up.", "responses": people}
    Path(__file__).with_name("survey.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(people)} responses")


if __name__ == "__main__":
    main()
