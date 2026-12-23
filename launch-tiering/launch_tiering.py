"""Tier a quarter of launches, build the calendar, flag collisions and list who signs off on what.

    python3 launch_tiering.py examples/sample-quarter.json
    python3 launch_tiering.py examples/sample-quarter.json --signoffs examples/signoffs.json
    python3 launch_tiering.py examples/sample-quarter.json --checklist L01
    python3 launch_tiering.py examples/sample-quarter.json --json

No AI and nothing to install. The tier rules, blackout windows and checklists live in rules.json.
Days are written day 1, day 2 and so on from the first day of the quarter, and rules.json names the weekday
of day 1 so weeks start on Monday. Calendar dates (YYYY-MM-DD) work too; use one style per plan.
Exits with 1 when any launch has a flag, so it can stop a planning script.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
RULES = json.loads((ROOT / "rules.json").read_text(encoding="utf-8"))


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def day(value, rules=RULES):
    """A day as an ordinal number. "day 1" is the first day of the quarter; YYYY-MM-DD also works."""
    text = str(value).strip().lower()
    if text.startswith("day "):
        first = WEEKDAYS.index(rules["quarter"].get("day_1_weekday", "Monday"))
        return first + int(text[4:])  # ordinal 1 is a Monday, so day 1 lands on the named weekday
    return date.fromisoformat(text).toordinal()


def monday(n):
    return n - (n - 1) % 7


# ---------- Tiering (plain rules) ----------

def tier_launch(launch, rules=RULES):
    """Score impact, revenue and risk, map the score to a tier, then apply overrides. Returns tier, score and why."""
    points = rules["points"]
    impact = points["customer_impact"][launch["customer_impact"]]
    risk = points["risk"][launch["risk"]]
    revenue = next((p for floor, p in points["revenue_at_stake"] if launch["revenue_at_stake"] >= floor), 0)
    score = impact + risk + revenue
    why = [f"impact {launch['customer_impact']} +{impact}", f"revenue ${launch['revenue_at_stake']:,} +{revenue}",
           f"risk {launch['risk']} +{risk}"]
    tier = next(t for cutoff, t in rules["tier_cutoffs"] if score >= cutoff)
    for rule in rules["overrides"]:
        if launch.get(rule["field"]) == rule["equals"] and tier > rule["at_least_tier"]:
            tier = rule["at_least_tier"]
            why.append(rule["why"])
    return tier, score, why


# ---------- Calendar and collision flags (plain rules) ----------

def plan(data, rules=RULES, signoffs=None):
    signoffs = signoffs or {}
    launches = {l["id"]: dict(l) for l in data["launches"]}
    for l in launches.values():
        l["tier"], l["score"], l["why"] = tier_launch(l, rules)
        l["flags"] = []
    start, end = day(rules["quarter"]["start"], rules), day(rules["quarter"]["end"], rules)
    first_monday = monday(min([start] + [day(l["date"], rules) for l in launches.values()]))
    week = lambda n: f"week {(monday(n) - first_monday) // 7 + 1}"  # noqa: E731
    for l in launches.values():
        l["week_of"] = week(day(l["date"], rules))

    for l in launches.values():
        when = day(l["date"], rules)
        if not start <= when <= end:
            l["flags"].append(f"Outside {rules['quarter']['name']} ({l['date']})")
        for window in rules["blackouts"]:
            if day(window["start"], rules) <= when <= day(window["end"], rules) and l["tier"] in window["tiers"]:
                l["flags"].append(f"Lands in a blackout: {window['name']} ({window['start']} to {window['end']})")
        for dep in l["depends_on"]:
            if dep not in launches:
                l["flags"].append(f"Depends on {dep}, which is not on the calendar")
            elif day(launches[dep]["date"], rules) > when:
                l["flags"].append(f"Depends on {dep} ({launches[dep]['name']}), which ships later on {launches[dep]['date']}")

    weeks, cursor = [], first_monday
    last = max([end] + [day(l["date"], rules) for l in launches.values()])
    while cursor <= last:
        ids = sorted((l["id"] for l in launches.values() if l["week_of"] == week(cursor)),
                     key=lambda i: (day(launches[i]["date"], rules), i))
        tier1 = [i for i in ids if launches[i]["tier"] == 1]
        if len(tier1) > rules["max_tier1_per_week"]:
            for i in tier1:
                others = ", ".join(x for x in tier1 if x != i)
                launches[i]["flags"].append(f"Another tier 1 launch the same week: {others}")
        blackouts = [w["name"] for w in rules["blackouts"]
                     if day(w["start"], rules) <= cursor + 6 and day(w["end"], rules) >= cursor]
        weeks.append({"week_of": week(cursor), "launches": ids, "blackouts": blackouts})
        cursor += 7

    for l in launches.values():
        checklist = rules["checklists"][str(l["tier"])]
        done = signoffs.get(l["id"], [])
        l["checklist"] = [dict(item, signed=item["signs"] in done) for item in checklist]
        missing = [item["signs"] for item in checklist if item["signs"] not in done]
        l["status"] = "FIX" if l["flags"] else ("READY" if not missing else "NOT SIGNED")
        l["missing_signoffs"] = missing

    ordered = sorted(launches.values(), key=lambda l: (day(l["date"], rules), l["id"]))
    counts = {str(t): sum(1 for l in ordered if l["tier"] == t) for t in (1, 2, 3)}
    return {"quarter": rules["quarter"], "launches": ordered, "weeks": weeks, "tier_counts": counts,
            "flag_count": sum(len(l["flags"]) for l in ordered),
            "flagged": [l["id"] for l in ordered if l["flags"]]}


def checklist_text(launch):
    lines = [f"{launch['id']} {launch['name']}: tier {launch['tier']}, {launch['date']}"]
    for item in launch["checklist"]:
        box = "x" if item["signed"] else " "
        lines.append(f"  [{box}] {item['task']}. {item['does']} does it, {item['signs']} signs off.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("launches")
    parser.add_argument("--signoffs", help="JSON of launch id to the roles that have signed")
    parser.add_argument("--checklist", help="print the owner checklist for one launch id")
    parser.add_argument("--json", action="store_true", help="print the full plan as JSON")
    args = parser.parse_args(argv)
    data = json.loads(Path(args.launches).read_text(encoding="utf-8"))
    signoffs = json.loads(Path(args.signoffs).read_text(encoding="utf-8")) if args.signoffs else {}
    result = plan(data, RULES, signoffs)
    if args.json:
        print(json.dumps(result, indent=1))
    elif args.checklist:
        launch = next((l for l in result["launches"] if l["id"] == args.checklist), None)
        if launch is None:
            sys.exit(f"No launch called {args.checklist}")
        print(checklist_text(launch))
        return 0
    else:
        for l in result["launches"]:
            print(f"{l['id']}  {l['date']:<6}  tier {l['tier']}  score {l['score']}  {l['status']:<10}  {l['name']}")
            for flag in l["flags"]:
                print(f"      - {flag}")
        c = result["tier_counts"]
        print(f"{len(result['launches'])} launches: {c['1']} tier 1, {c['2']} tier 2, {c['3']} tier 3. "
              f"{result['flag_count']} flags on {len(result['flagged'])} launches.")
    return 1 if result["flagged"] else 0


if __name__ == "__main__":
    sys.exit(main())
