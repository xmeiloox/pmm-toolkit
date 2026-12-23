"""Write the sample accounts, signals and labels in examples/. Everything is made up.

    python3 make_data.py

Accounts come from eleven account types. The type is not written into the accounts
file, so the scoring rules can't see it. evals/RUBRIC.md says which types a good
rep would act on, and examples/labels.json applies that rubric to every account.
"""
import json
import random
from pathlib import Path

ROOT = Path(__file__).parent
SEED = 21

FIRST = ["Zellmark", "Quellmont", "Dellmarch", "Galewright", "Silverlade", "Jessamont", "Aldervane", "Kestrelmont", "Merrowgate",
         "Orrindale", "Pellworth", "Quorvale", "Wrenhollis", "Stavenmoor", "Thornquist", "Umberfield", "Vantreece", "Wexcombe",
         "Yarrowgate", "Zephrane", "Bellmarch", "Cresswick", "Dunmarch", "Everlind", "Fernholt"]
SECOND = ["Logistics", "Health", "Foods", "Labs", "Freight", "Clinics", "Retail", "Builders", "Energy", "Studios",
          "Dental", "Analytics"]
REGIONS = ["NA-East", "NA-West", "NA-Central"]
INDUSTRIES = ["logistics", "healthcare", "retail", "construction", "services"]
ROLES = ["RevOps Manager", "Head of Finance Ops", "Billing Analyst", "Controller"]
OTHER_ROLES = ["Barista", "Warehouse Associate", "Graphic Designer"]
PEOPLE = ["Pat Lee", "Sam Okafor", "Rae Lindqvist", "Jo Marsh", "Ari Benton", "Lee Tran", "Kit Moreno"]

# type: (share of 300, would a good rep act?)
TYPES = {
    "buying_now": (0.10, True),
    "champion_moved": (0.06, True),
    "expansion": (0.07, True),
    "funded_and_hiring": (0.07, True),
    "quiet_champion": (0.02, True),      # champion moved, nothing else: easy to miss
    "one_admin_import": (0.07, False),   # usage spike from one person bulk importing
    "too_small": (0.08, False),          # pricing visits from a 4-person shop or a school
    "already_open": (0.06, False),       # rep is already working an open deal
    "job_seekers": (0.03, False),        # pricing visits from candidates browsing the careers pages
    "stale": (0.08, False),              # strong signals, but months old
    "cold": (0.36, False),
}

REASONS = {
    "buying_now": "Several recent pricing visits plus hiring for the team that would use it.",
    "champion_moved": "A past champion just joined, and the account shows recent interest.",
    "expansion": "Customer with many new active users and pricing visits: seat growth.",
    "funded_and_hiring": "Fresh funding and hiring for the buyer team.",
    "quiet_champion": "A past champion just joined as a buyer. Worth a personal note even with no other signal.",
    "one_admin_import": "The usage spike is one admin importing data, not team growth.",
    "too_small": "Outside the customer profile: under 10 people or a school.",
    "already_open": "Already in an open deal. The owner is on it.",
    "job_seekers": "The pricing visits look like job candidates browsing, not buyers.",
    "stale": "The signals are more than two months old.",
    "cold": "Little or no signal.",
}


def day(rng, lo, hi):
    """Days before the data was pulled. The sample holds no calendar dates."""
    return rng.randint(lo, hi)


def headcount(n):
    """Nudge a count that reads like a year, so the public files hold nothing that looks like a date."""
    return n - 3 if 2000 + 15 <= n <= 2000 + 30 else n


def signals_for(kind, rng):
    s = []

    def add(kind_of_signal, lo, hi, **detail):
        s.append({"type": kind_of_signal, "days_ago": day(rng, lo, hi), "detail": detail})

    if kind == "buying_now":
        for _ in range(rng.randint(2, 5)):
            add("pricing_visit", 0, 12, pages=rng.randint(1, 4))
        for _ in range(rng.randint(1, 2)):
            add("hiring_post", 0, 20, role=rng.choice(ROLES))
    elif kind == "champion_moved":
        add("job_change", 0, 25, person=rng.choice(PEOPLE), new_title="VP Operations", was_champion=True)
        add("pricing_visit", 0, 15, pages=rng.randint(1, 3))
    elif kind == "expansion":
        add("usage_spike", 0, 10, users_involved=rng.randint(6, 30), change_pct=rng.randint(40, 180))
        for _ in range(rng.randint(1, 3)):
            add("pricing_visit", 0, 14, pages=rng.randint(1, 3))
    elif kind == "funded_and_hiring":
        add("funding_news", 0, 25, round=rng.choice(["Series A", "Series B"]), amount_m=rng.randint(8, 60))
        for _ in range(rng.randint(1, 3)):
            add("hiring_post", 0, 25, role=rng.choice(ROLES))
    elif kind == "quiet_champion":
        add("job_change", 0, 20, person=rng.choice(PEOPLE), new_title="Director of Finance", was_champion=True)
    elif kind == "one_admin_import":
        add("usage_spike", 0, 10, users_involved=1, change_pct=rng.randint(200, 900))
        if rng.random() < 0.5:
            add("pricing_visit", 0, 14, pages=1)
    elif kind == "too_small":
        for _ in range(rng.randint(2, 5)):
            add("pricing_visit", 0, 12, pages=rng.randint(1, 4))
    elif kind == "already_open":
        for _ in range(rng.randint(2, 4)):
            add("pricing_visit", 0, 12, pages=rng.randint(1, 4))
        add("hiring_post", 0, 20, role=rng.choice(ROLES))
    elif kind == "job_seekers":
        # Nothing in the data marks these as candidates. A rep would know from the visit
        # paths; the rules can't. They are here so the eval can't reach 100% by design.
        for _ in range(rng.randint(3, 5)):
            add("pricing_visit", 0, 10, pages=rng.randint(1, 3))
        add("hiring_post", 0, 15, role=rng.choice(ROLES))
    elif kind == "stale":
        for _ in range(rng.randint(2, 4)):
            add("pricing_visit", 70, 150, pages=rng.randint(1, 4))
        add("funding_news", 80, 160, round="Series B", amount_m=rng.randint(10, 40))
    elif kind == "cold":
        roll = rng.random()
        if roll < 0.35:
            add("pricing_visit", 0, 60, pages=1)
        elif roll < 0.55:
            add("hiring_post", 0, 60, role=rng.choice(OTHER_ROLES))
        elif roll < 0.65:
            add("funding_news", 30, 80, round="Seed", amount_m=rng.randint(1, 4))
    return s


def build():
    rng = random.Random(SEED)
    kinds = [k for k, (share, _) in TYPES.items() for _ in range(round(share * 300))]
    kinds += ["cold"] * (300 - len(kinds))
    rng.shuffle(kinds)
    accounts, signals, labels, names = [], [], [], set()
    for i, kind in enumerate(kinds[:300], start=1):
        while True:
            name = f"{rng.choice(FIRST)} {rng.choice(SECOND)}"
            if name not in names:
                names.add(name)
                break
        acct_id = f"A{i:03d}"
        small = kind == "too_small"
        domain = name.lower().replace(" ", "") + (".edu.example" if small and rng.random() < 0.3 else ".example")
        accounts.append({
            "id": acct_id, "name": name, "domain": domain, "region": rng.choice(REGIONS),
            "industry": rng.choice(INDUSTRIES),
            "employees": rng.randint(3, 9) if small else headcount(rng.randint(40, 2500)),
            "is_customer": kind in ("expansion", "one_admin_import") or rng.random() < 0.1,
            "open_opportunity": kind == "already_open",
        })
        for sig in signals_for(kind, rng):
            signals.append({"account_id": acct_id, **sig})
        labels.append({"account_id": acct_id, "act": TYPES[kind][1], "reason": REASONS[kind]})
    # Messy on purpose: six companies entered twice, and 40 signals sent twice by the source.
    for src in rng.sample(accounts[:150], 6):
        dup = dict(src, id=f"A{len(accounts) + 1:03d}", domain="www." + src["domain"].upper())
        accounts.append(dup)
        for sig in signals:
            if sig["account_id"] == src["id"] and rng.random() < 0.5:
                sig["account_id"] = dup["id"]
    signals += [dict(sig) for sig in rng.sample(signals, 40)]
    rng.shuffle(signals)
    out = ROOT / "examples"
    out.mkdir(exist_ok=True)
    note = "Sample data. Every company, person and number is made up."
    (out / "accounts.json").write_text(json.dumps({"note": note, "accounts": accounts}, indent=1) + "\n")
    (out / "signals.json").write_text(json.dumps({"note": note, "signals": signals}, indent=1) + "\n")
    (out / "labels.json").write_text(json.dumps({
        "note": "One label per account from evals/RUBRIC.md. Accounts with an odd number are the held-out set.",
        "labels": labels}, indent=1) + "\n")
    return len(accounts), len(signals)


if __name__ == "__main__":
    a, s = build()
    print(f"Wrote examples/: {a} account rows (6 are duplicates), {s} signals (40 are repeats)")
