"""Score partners, assign tiers, show why, and test how fragile the ranking is.

    python3 partner_fit.py examples/partners.json
    python3 partner_fit.py examples/partners.json --approvals examples/approvals.json
    python3 partner_fit.py examples/partners.json --weights my-weights.json --json

Every rule and weight lives in weights.json. No AI and nothing to install.
Exits with 0 when every fragile tier has a person's decision (READY), 1 when one is
still open (UNSURE).
"""
import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).parent
CONFIG = json.loads((HERE / "weights.json").read_text(encoding="utf-8"))


def r1(x):
    """Round to one decimal the same way check.js does (half up, not banker's rounding)."""
    return math.floor(x * 10 + 0.5) / 10


def fmt(x):
    """Print 100 rather than 100.0, and 73.9 as 73.9, to match JavaScript."""
    x = r1(x)
    return str(int(x)) if x == int(x) else str(x)


def label(factor):
    return factor.replace("_", " ")


def factor_scores(partner, total_customers, scoring):
    """Turn raw partner facts into four 0-100 scores with plain point rules."""
    overlap = partner["shared_customers"] / total_customers / scoring["overlap_full_at"] * 100
    use_cases = min(partner["shared_use_cases"], scoring["max_shared_use_cases"])
    fit = (scoring["integration_points"][partner["integration"]]
           + use_cases * scoring["points_per_shared_use_case"]
           + (scoring["same_buyer_points"] if partner["same_buyer"] else 0))
    ready = sum(points for item, points in scoring["readiness_points"].items() if partner["readiness"].get(item))
    history = sum(scoring["campaign_points"][result] for result in partner["campaigns"])
    return {
        "customer_overlap": min(100.0, overlap),
        "product_fit": float(min(100, fit)),
        "readiness": float(min(100, ready)),
        "comarketing_history": float(max(0, min(100, history))),
    }


def normalize(weights):
    total = sum(weights.values())
    return {factor: w / total for factor, w in weights.items()}


def weighted_total(scores, weights):
    return sum(weights[factor] * scores[factor] for factor in weights)


def tier_for(total, scores, config):
    """Return (tier by score alone, tier after gates, the gate that moved it down or None)."""
    names = [t["name"] for t in config["tiers"]] + [config["fallback_tier"]]
    by_score = next((t["name"] for t in config["tiers"] if total >= t["min"]), config["fallback_tier"])
    tier, blocked = by_score, None
    changed = True
    while changed:
        changed = False
        for gate in config["gates"]:
            if gate["tier"] == tier and scores[gate["factor"]] < gate["min"]:
                blocked = blocked or gate
                tier = names[names.index(tier) + 1]
                changed = True
    return by_score, tier, blocked


def explain(scores, weights, total, by_score, tier, gate, partner, config):
    lines = ["Scored " + fmt(total) + " of 100: " + ", ".join(
        label(f) + " " + fmt(scores[f]) + " (weight " + str(math.floor(weights[f] * 100 + 0.5)) + "%)" for f in weights)]
    if gate:
        lines.append("Score alone puts it in " + by_score + ", but " + label(gate["factor"]) + " is "
                     + fmt(scores[gate["factor"]]) + " and " + gate["tier"] + " needs " + str(gate["min"])
                     + ": " + gate["why"])
    names = [t["name"] for t in config["tiers"]]
    if tier in names and names.index(tier) == 0:
        lines.append("Top tier.")
    else:
        up = names[names.index(tier) - 1] if tier in names else names[-1]
        need = next(t["min"] for t in config["tiers"] if t["name"] == up)
        if total < need:
            lines.append(fmt(need - total) + " points short of " + up + ".")
        weakest = min(weights, key=lambda f: scores[f])
        lines.append("Weakest factor: " + label(weakest) + " at " + fmt(scores[weakest]) + ".")
    missing = [label(item) for item in config["scoring"]["readiness_points"] if not partner["readiness"].get(item)]
    if missing:
        lines.append("Readiness gaps: " + ", ".join(missing) + ".")
    return lines


def tiers_with(partners, total_customers, weights, config):
    out = {}
    for partner in partners:
        scores = factor_scores(partner, total_customers, config["scoring"])
        out[partner["name"]] = tier_for(weighted_total(scores, weights), scores, config)[1]
    return out


def sensitivity(partners, total_customers, config):
    """Move each weight up and down by one step, rebalance the rest, and list tier flips."""
    base_w = normalize(config["weights"])
    base = tiers_with(partners, total_customers, base_w, config)
    step = config["sensitivity"]["step"]
    results = []
    for factor in base_w:
        for sign in (1, -1):
            old = base_w[factor]
            new = max(0.0, min(1.0, old + sign * step))
            if new == old or old == 1:
                continue
            scale = (1 - new) / (1 - old)
            weights = {f: (new if f == factor else w * scale) for f, w in base_w.items()}
            tiers = tiers_with(partners, total_customers, weights, config)
            flips = [{"name": n, "from": base[n], "to": tiers[n]} for n in base if tiers[n] != base[n]]
            results.append({
                "change": label(factor) + " weight " + str(math.floor(old * 100 + 0.5)) + "% to "
                          + str(math.floor(new * 100 + 0.5)) + "%",
                "flips": flips,
            })
    return results


def run(data, config=CONFIG, approvals=None):
    decisions = (approvals or {}).get("decisions", {})
    weights = normalize(config["weights"])
    total_customers = data["our_customer_total"]
    sens = sensitivity(data["partners"], total_customers, config)
    flips_by_name = {}
    for scenario in sens:
        for flip in scenario["flips"]:
            flips_by_name.setdefault(flip["name"], []).append(scenario["change"] + ": " + flip["to"])

    rows = []
    for partner in data["partners"]:
        scores = factor_scores(partner, total_customers, config["scoring"])
        total = weighted_total(scores, weights)
        by_score, tier, gate = tier_for(total, scores, config)
        decision = decisions.get(partner["name"])
        if decision and decision["tier"] not in config["plans"]:
            raise ValueError("Unknown tier in decision for " + partner["name"])
        final = decision["tier"] if decision else tier
        rows.append({
            "name": partner["name"],
            "type": partner["type"],
            "scores": {f: r1(s) for f, s in scores.items()},
            "total": r1(total),
            "_raw": total,
            "tier": tier,
            "why": explain(scores, weights, total, by_score, tier, gate, partner, config),
            "flips": flips_by_name.get(partner["name"], []),
            "fragile": partner["name"] in flips_by_name,
            "decision": decision,
            "final_tier": final,
            "plan": config["plans"][final],
        })
    rows.sort(key=lambda row: (-row["_raw"], row["name"]))
    for row in rows:
        del row["_raw"]

    order = [t["name"] for t in config["tiers"]] + [config["fallback_tier"]]
    by_tier = {}
    for tier in order:
        names = [r["name"] for r in rows if r["final_tier"] == tier]
        by_tier[tier] = {"partners": names, "mdf_total": config["plans"][tier]["mdf"] * len(names)}
    open_calls = [r["name"] for r in rows if r["fragile"] and not r["decision"]]
    return {
        "partners": rows,
        "sensitivity": sens,
        "plan_by_tier": by_tier,
        "needs_decision": open_calls,
        "verdict": "UNSURE" if open_calls else "READY",
    }


def report(result):
    out = []
    for row in result["partners"]:
        flag = ""
        if row["decision"]:
            flag = "  (set by " + row["decision"]["by"] + ")"
        elif row["fragile"]:
            flag = "  NEEDS A PERSON: tier flips when weights move"
        out.append(f"{row['name']}: {row['total']} -> {row['final_tier']}{flag}")
        out += ["  - " + line for line in row["why"]]
        out += ["  ~ flips under " + line for line in row["flips"]]
    out.append("")
    fragile = sum(1 for row in result["partners"] if row["fragile"])
    out.append(f"Sensitivity: {fragile} of {len(result['partners'])} partners change tier when one weight moves "
               "one step (others rebalanced):")
    for scenario in result["sensitivity"]:
        moved = ", ".join(f"{f['name']} {f['from']} to {f['to']}" for f in scenario["flips"]) or "no change"
        out.append(f"  {scenario['change']}: {moved}")
    out.append("")
    out.append("Co-marketing plan by tier:")
    for tier, info in result["plan_by_tier"].items():
        out.append(f"  {tier} ({len(info['partners'])}, MDF ${info['mdf_total']:,}): " + (", ".join(info["partners"]) or "none"))
    out.append("")
    if result["needs_decision"]:
        out.append("UNSURE: a person should set the tier for " + ", ".join(result["needs_decision"]))
    else:
        out.append("READY: every fragile tier has a decision")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("partners")
    parser.add_argument("--weights", help="a weights.json of your own")
    parser.add_argument("--approvals", help="decisions a person made on fragile tiers")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.partners).read_text(encoding="utf-8"))
        config = json.loads(Path(args.weights).read_text(encoding="utf-8")) if args.weights else CONFIG
        approvals = json.loads(Path(args.approvals).read_text(encoding="utf-8")) if args.approvals else None
    except (OSError, ValueError) as problem:
        sys.exit(f"Can't read input: {problem}")
    result = run(data, config, approvals)
    print(json.dumps(result, indent=2) if args.json else report(result))
    return 0 if result["verdict"] == "READY" else 1


if __name__ == "__main__":
    sys.exit(main())
