"""Will this pricing page hold up? Checks tiers against a price sensitivity survey.

    python3 pricing_check.py examples/planmoor.json examples/survey.json
    python3 pricing_check.py --planted examples/survey.json

Prints the acceptable price range per tier, fences that leak, price jumps that outrun value,
and a verdict: SHIP, FIX, BLOCK or UNSURE. Exits with 1 on FIX or BLOCK so it can stop a build.
No AI and nothing to install. Thresholds live in rules.json.
"""
import json
import math
import sys
from pathlib import Path

RULES = json.loads((Path(__file__).parent / "rules.json").read_text(encoding="utf-8"))


def round2(x):
    """Round half up to 2 places, the same way check.js does."""
    return math.floor(x * 100 + 0.5) / 100


def pct(share):
    return f"{math.floor(share * 100 + 0.5)}%"


def van_westendorp(prices):
    """Acceptable range from Van Westendorp answers, on a whole dollar grid.

    Low end (marginal cheapness): first price where fewer people call it too cheap than call it expensive.
    High end (marginal expensiveness): first price where more people call it too expensive than call it cheap.
    Best price (optimal): first price where too expensive overtakes too cheap.
    Counts are compared as whole numbers so the Python and browser versions agree exactly.
    """
    top = max(p["too_expensive"] for p in prices) + 1
    low = high = best = None
    for price in range(1, top + 1):
        too_cheap = sum(p["too_cheap"] >= price for p in prices)
        cheap = sum(p["cheap"] >= price for p in prices)
        expensive = sum(p["expensive"] <= price for p in prices)
        too_expensive = sum(p["too_expensive"] <= price for p in prices)
        if low is None and too_cheap <= expensive:
            low = price
        if best is None and too_expensive >= too_cheap:
            best = price
        if high is None and too_expensive >= cheap:
            high = price
    return {"low": low, "best": best, "high": high}


def fits(needs, tier):
    """True when a buyer's needs fit inside a tier's limits and features."""
    for name, need in needs.items():
        if name == "features":
            if not set(need) <= set(tier["features"]):
                return False
        else:
            limit = tier["limits"].get(name)
            if limit is not None and need > limit:
                return False
    return True


def fences(lower, upper):
    """Each limit or feature the upper tier has that the lower one doesn't."""
    found = []
    for name, limit in lower["limits"].items():
        if limit is not None and upper["limits"].get(name, limit) != limit:
            found.append(("limit", name, limit))
    for feature in upper["features"]:
        if feature not in lower["features"]:
            found.append(("feature", feature, None))
    return found


def pull(fence, needs):
    """True when this one fence is a reason the buyer needs the upper tier."""
    kind, name, limit = fence
    if kind == "limit":
        return needs.get(name, 0) > limit
    return name in needs["features"]


def check(plan, survey, rules=RULES):
    """Return the full report as a dict. Same shape as checkPricing() in check.js."""
    tiers = plan["tiers"]
    by_tier = {t["name"]: [r for r in survey["responses"] if r["tier"] == t["name"]] for t in tiers}
    report = {"tiers": [], "leaks": [], "jumps": [], "reasons": []}
    block, fix, unsure = [], [], []

    for tier in tiers:
        people = by_tier[tier["name"]]
        row = {"name": tier["name"], "price": tier["price"], "responses": len(people), "range": None, "status": "ok"}
        if tier["price"] == 0:
            row["status"] = "free"
        elif len(people) < rules["min_responses"]:
            row["status"] = "thin"
            unsure.append(f"{tier['name']}: only {len(people)} survey answers, need {rules['min_responses']}")
        else:
            row["range"] = van_westendorp([p["prices"] for p in people])
            low, high = row["range"]["low"], row["range"]["high"]
            if tier["price"] > high:
                row["status"] = "too high"
                block.append(f"{tier['name']} at ${tier['price']} is above what buyers accept (${low} to ${high})")
            elif tier["price"] < low:
                row["status"] = "too low"
                fix.append(f"{tier['name']} at ${tier['price']} is below the range buyers trust (${low} to ${high})")
        report["tiers"].append(row)

    for lower, upper in zip(tiers, tiers[1:]):
        buyers = by_tier[upper["name"]]
        if not buyers:
            continue
        enough = sum(fits(b["needs"], lower) for b in buyers) / len(buyers)
        pulls = [{"fence": f[1], "kind": f[0], "pull": sum(pull(f, b["needs"]) for b in buyers) / len(buyers)}
                 for f in fences(lower, upper)]
        pulls.sort(key=lambda x: (x["pull"], x["fence"]))
        weak = [p["fence"] for p in pulls if p["pull"] < rules["weak_fence"]]
        if enough >= rules["leak_fix"]:
            leak = {"lower": lower["name"], "upper": upper["name"], "enough": enough, "weak": weak, "pulls": pulls}
            report["leaks"].append(leak)
            line = (f"{lower['name']} is enough for {pct(enough)} of {upper['name']} buyers"
                    + (f"; fences that barely pull: {', '.join(weak)}" if weak else ""))
            (block if enough >= rules["leak_block"] else fix).append(line)

    priced = [(t, r) for t, r in zip(tiers, report["tiers"]) if r["range"] and t["price"] > 0]
    for (lo_t, lo_r), (up_t, up_r) in zip(priced, priced[1:]):
        price_jump = up_t["price"] / lo_t["price"]
        value_jump = up_r["range"]["best"] / lo_r["range"]["best"]
        jump = {"lower": lo_t["name"], "upper": up_t["name"],
                "price_jump": round2(price_jump), "value_jump": round2(value_jump),
                "flag": price_jump > value_jump * rules["jump_gap"]}
        report["jumps"].append(jump)
        if jump["flag"]:
            fix.append(f"{lo_t['name']} to {up_t['name']} costs {jump['price_jump']:g}x more, "
                       f"but buyers value it {jump['value_jump']:g}x more")

    if block:
        verdict, reasons = "BLOCK", block + fix + unsure
    elif fix:
        verdict, reasons = "FIX", fix + unsure
    elif unsure:
        verdict, reasons = "UNSURE", unsure
    else:
        verdict, reasons = "SHIP", []
    report["verdict"], report["reasons"] = verdict, reasons
    return report


def apply_changes(plan, changes):
    """Copy of a plan with a planted change: new limits and added features on named tiers."""
    plan = json.loads(json.dumps(plan))
    for change in changes:
        tier = next(t for t in plan["tiers"] if t["name"] == change["tier"])
        tier["limits"].update(change.get("limits", {}))
        tier["features"] += [f for f in change.get("add", []) if f not in tier["features"]]
    return plan


def run_planted(planted, base, survey, rules=RULES):
    """Score the leak check on planted errors. Returns caught, planted, false alarms and per-case rows."""
    rows, caught, total, false_alarms = [], 0, 0, 0
    for case in planted["cases"]:
        report = check(apply_changes(base, case["changes"]), survey, rules)
        found = [f"{l['lower']}>{l['upper']}" for l in report["leaks"]]
        hits = [k for k in case["leaks"] if k in found]
        extra = [k for k in found if k not in case["leaks"]]
        caught, total, false_alarms = caught + len(hits), total + len(case["leaks"]), false_alarms + len(extra)
        rows.append({"name": case["name"], "expected": case["leaks"], "found": found, "verdict": report["verdict"]})
    return {"caught": caught, "planted": total, "false_alarms": false_alarms, "rows": rows}


def render(plan, report):
    lines = [f"{plan['product']}"]
    for row in report["tiers"]:
        r = row["range"]
        span = f"buyers accept ${r['low']} to ${r['high']}, best ${r['best']}" if r else row["status"]
        lines.append(f"  {row['name']:<10} ${row['price']:<5} {row['responses']:>3} answers  {span}")
    for reason in report["reasons"]:
        lines.append(f"  - {reason}")
    lines.append(report["verdict"] + (f": {len(report['reasons'])} reason{'s' if len(report['reasons']) != 1 else ''}"
                                      if report["reasons"] else ""))
    return "\n".join(lines)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    if sys.argv[1] == "--planted":
        root = Path(__file__).parent
        planted = json.loads((root / "tests/planted/cases.json").read_text(encoding="utf-8"))
        base = json.loads((root / planted["base"]).read_text(encoding="utf-8"))
        score = run_planted(planted, base, json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
        for row in score["rows"]:
            mark = "ok  " if sorted(row["found"]) == sorted(row["expected"]) else "MISS"
            print(f"  {mark} {row['name']}: expected {row['expected'] or 'none'}, found {row['found'] or 'none'}")
        print(f"Caught {score['caught']} of {score['planted']} planted leaks, {score['false_alarms']} false alarms")
        sys.exit(0 if score["caught"] == score["planted"] and not score["false_alarms"] else 1)
    try:
        plan, survey = (json.loads(Path(a).read_text(encoding="utf-8-sig")) for a in sys.argv[1:3])
    except (OSError, ValueError) as problem:
        sys.exit(f"Can't read input: {problem}")
    report = check(plan, survey)
    print(render(plan, report))
    sys.exit(1 if report["verdict"] in ("FIX", "BLOCK") else 0)


if __name__ == "__main__":
    main()
