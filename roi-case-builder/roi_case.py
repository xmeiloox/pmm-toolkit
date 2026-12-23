"""Build a buyer ROI case a rep can defend, or say why it isn't ready.

    python3 roi_case.py examples/fernhollow-veterinary.json
    python3 roi_case.py examples/sorrelbrook-pet-hospital.json --json

Every input has a low, expected and high value and a source. The tool builds three
scenarios, a payback period and a sensitivity table, then gives a verdict:
READY (headline number allowed), FIX (an input has no real source) or UNSURE
(the range is too wide to quote one number). Exit code 1 for FIX or UNSURE.
roi.js runs the same math in a browser.
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).parent
MODEL = json.loads((ROOT / "model.json").read_text(encoding="utf-8"))


def whole(x):
    return math.floor(x + 0.5)


def money(x):
    n = whole(x)
    return ("-$" if n < 0 else "$") + f"{abs(n):,}"


def compute(v):
    """First-year numbers from one value per input. The formulas a buyer's finance team will check."""
    labor = v["front_desk_staff"] * v["hours_per_week_booking"] * 52 * v["time_saved_pct"] * v["loaded_hourly_cost"]
    no_shows_prevented = v["locations"] * v["appointments_per_month"] * 12 * v["no_show_rate"] * v["no_show_reduction_pct"]
    missed = no_shows_prevented * (v["rebook_cost_per_no_show"] + v["unfilled_share"] * v["avg_visit_value"])
    tools = v["tools_replaced_per_month"] * 12
    benefit = labor + missed + tools
    subscription = v["price_per_location_month"] * v["locations"] * 12
    one_time = v["implementation_one_time"] + v["training_hours_per_staff"] * v["front_desk_staff"] * v["loaded_hourly_cost"]
    cost = subscription + one_time
    net = benefit - cost
    monthly_gain = (benefit - subscription) / 12
    payback = one_time / monthly_gain if monthly_gain > 0 else None
    return {"labor_savings": labor, "no_show_savings": missed, "tool_savings": tools, "benefit": benefit,
            "subscription": subscription, "one_time": one_time, "cost": cost, "net": net,
            "roi": net / cost if cost else None, "payback_months": payback}


def values(inputs, which):
    return {k: i[which] for k, i in inputs.items()}


def direction(inputs):
    """Which way each input pushes first-year net value: +1, -1, or 0 if it has no range."""
    base = values(inputs, "expected")
    out = {}
    for k, i in inputs.items():
        if i["low"] == i["high"]:
            out[k] = 0
            continue
        lo, hi = dict(base, **{k: i["low"]}), dict(base, **{k: i["high"]})
        out[k] = 1 if compute(hi)["net"] >= compute(lo)["net"] else -1
    return out


def scenarios(inputs):
    """Conservative is the worst mix of low and high ends for the buyer, best case the best mix.

    Every combination of ends is tried, because one input can push both ways: a higher hourly
    cost raises the time saved and also the cost of training time.
    """
    base = values(inputs, "expected")
    ranged = [k for k, i in inputs.items() if i["low"] != i["high"]]
    worst = best = None
    for mask in range(2 ** len(ranged)):
        v = dict(base, **{k: inputs[k]["high" if mask >> n & 1 else "low"] for n, k in enumerate(ranged)})
        result = compute(v)
        if worst is None or result["net"] < worst["net"]:
            worst = result
        if best is None or result["net"] > best["net"]:
            best = result
    return {"conservative": worst, "expected": compute(base), "best": best}


def sensitivity(inputs):
    """Move one input from low to high, the rest at expected. Biggest swing first."""
    base = values(inputs, "expected")
    rows = []
    for k, i in inputs.items():
        if i["low"] == i["high"]:
            continue
        lo, hi = compute(dict(base, **{k: i["low"]}))["net"], compute(dict(base, **{k: i["high"]}))["net"]
        rows.append({"input": k, "net_at_low": lo, "net_at_high": hi, "swing": abs(hi - lo)})
    rows.sort(key=lambda r: (-r["swing"], r["input"]))
    total = sum(r["swing"] for r in rows) or 1
    for r in rows:
        r["share"] = r["swing"] / total
    return rows


def unsourced(inputs, model=MODEL):
    return [k for k, i in inputs.items() if i.get("source", "").strip().lower() in model["weak_sources"]]


def build_case(case, model=MODEL):
    inputs = case["inputs"]
    sc, sens, weak = scenarios(inputs), sensitivity(inputs), unsourced(inputs, model)
    lo, mid, hi = sc["conservative"]["net"], sc["expected"]["net"], sc["best"]["net"]
    ratio = (hi - lo) / abs(mid) if mid else float("inf")
    flags = []
    if ratio > model["max_range_ratio"]:
        flags.append(f"Range too wide: {money(lo)} to {money(hi)} is {ratio:.1f}x the expected value "
                     f"(limit {model['max_range_ratio']:.1f}x). Narrow {model['labels'][sens[0]['input']].lower()} first.")
    if lo < 0:
        flags.append(f"The conservative case loses money in year one ({money(lo)}).")
    pay = sc["expected"]["payback_months"]
    if pay is None or pay > model["max_payback_months_for_headline"]:
        flags.append("Expected payback is longer than " + f"{model['max_payback_months_for_headline']} months.")
    top3 = {r["input"] for r in sens[:3]}
    for k in weak:
        flags.append(f"No real source: {model['labels'][k].lower()}" + (" (a top 3 driver)" if k in top3 else ""))
    if any(not f.startswith("No real source") for f in flags):
        verdict = "UNSURE"
        headline = f"No single number. First-year net value is somewhere from {money(lo)} to {money(hi)}."
    elif weak:
        verdict = "FIX"
        headline = f"Add sources before sending. Draft headline: {money(mid)} first-year net value."
    else:
        verdict = "READY"
        headline = (f"{money(mid)} first-year net value (range {money(lo)} to {money(hi)}), "
                    f"pays back in {whole(pay * 10) / 10:.1f} months.")
    return {"customer": case["customer"], "verdict": verdict, "headline": headline, "flags": flags,
            "range_ratio": round(ratio, 3), "scenarios": {k: {m: (round(x, 2) if isinstance(x, float) else x)
                                                               for m, x in s.items()} for k, s in sc.items()},
            "sensitivity": [{**r, "swing": round(r["swing"], 2), "share": round(r["share"], 4),
                             "net_at_low": round(r["net_at_low"], 2), "net_at_high": round(r["net_at_high"], 2)}
                            for r in sens]}


def report(result, model=MODEL):
    sc = result["scenarios"]
    lines = [f"{result['customer']}", ""]
    lines.append(f"{'':<24}{'Conservative':>14}{'Expected':>14}{'Best case':>14}")
    for key, name in [("benefit", "Yearly benefit"), ("cost", "First-year cost"), ("net", "First-year net value")]:
        lines.append(f"{name:<24}" + "".join(f"{money(sc[s][key]):>14}" for s in ("conservative", "expected", "best")))
    pay = [sc[s]["payback_months"] for s in ("conservative", "expected", "best")]
    lines.append(f"{'Payback (months)':<24}" + "".join(f"{('never' if p is None else f'{whole(p * 10) / 10:.1f}'):>14}" for p in pay))
    lines += ["", "What moves the answer most (one input low to high, the rest expected):"]
    for r in result["sensitivity"][:5]:
        lines.append(f"  {model['labels'][r['input']]:<46} {money(r['swing']):>10}  {r['share']:.0%}")
    lines.append("")
    lines += [f"  - {f}" for f in result["flags"]]
    lines.append(f"{result['verdict']}: {result['headline']}")
    return "\n".join(lines)


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    path = Path(argv[1])
    try:
        case = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as problem:
        sys.exit(f"Can't read {path}: {problem}")
    missing = set(MODEL["labels"]) - set(case["inputs"])
    if missing:
        sys.exit(f"Missing inputs: {', '.join(sorted(missing))}")
    result = build_case(case)
    print(json.dumps(result, indent=1) if "--json" in argv else report(result))
    sys.exit(0 if result["verdict"] == "READY" else 1)


if __name__ == "__main__":
    main(sys.argv)
