"""Which first-week actions separate users who stay from users who leave?

    python3 activation_finder.py examples/events.csv
    python3 activation_finder.py examples/events.csv --json

Reads a log of user_id, day, event (day 0 is signup). Tests each candidate action from
config.json on 70% of users, checks the winners again on the other 30%, and warns when an
action only shows up in users who were already engaged. Plain statistics, no AI, nothing
to install.
"""
import csv
import json
import math
import sys
from pathlib import Path

CONFIG = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))


def fnv1a(text):
    """Small stable hash, the same in Python and JavaScript, so the split never changes."""
    h = 2166136261
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    return h


def normal_cdf(z):
    """Abramowitz and Stegun 7.1.26. demo.js uses the same formula so the numbers match."""
    x = abs(z) / math.sqrt(2)
    t = 1 / (1 + 0.3275911 * x)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    erf = 1 - poly * math.exp(-x * x)
    return 0.5 * (1 + erf) if z >= 0 else 0.5 * (1 - erf)


def load_users(rows, config=CONFIG):
    """Turn event rows into one record per user: first-week counts and whether they stayed."""
    users = {}
    for row in rows:
        user, day, event = row["user_id"], int(row["day"]), row["event"]
        u = users.setdefault(user, {"id": user, "counts": {}, "days": set(), "retained": False})
        if day < config["first_days"]:
            u["counts"][event] = u["counts"].get(event, 0) + 1
            if event == config["engagement_measure"]:
                u["days"].add(day)
        if config["retained_from_day"] <= day <= config["retained_to_day"]:
            u["retained"] = True
    for u in users.values():
        u["active_days"] = len(u["days"])
        u["test"] = fnv1a(u["id"]) % 100 < config["test_share_pct"]
    return [users[k] for k in sorted(users)]


def compare(group, did):
    """Retention for users who did the action versus those who didn't, with a z score and 95% interval."""
    a = [u for u in group if did(u)]
    b = [u for u in group if not did(u)]
    out = {"doers": len(a), "others": len(b), "doers_kept": sum(u["retained"] for u in a),
           "others_kept": sum(u["retained"] for u in b)}
    if not a or not b:
        return {**out, "rate_doers": None, "rate_others": None, "diff": None, "z": 0.0, "low": None, "high": None}
    p1, p2 = out["doers_kept"] / len(a), out["others_kept"] / len(b)
    pooled = (out["doers_kept"] + out["others_kept"]) / len(group)
    se_pooled = math.sqrt(pooled * (1 - pooled) * (1 / len(a) + 1 / len(b)))
    se = math.sqrt(p1 * (1 - p1) / len(a) + p2 * (1 - p2) / len(b))
    return {**out, "rate_doers": p1, "rate_others": p2, "diff": p1 - p2,
            "z": (p1 - p2) / se_pooled if se_pooled else 0.0,
            "low": p1 - p2 - 1.96 * se, "high": p1 - p2 + 1.96 * se}


def activity_level(u, event, config=CONFIG):
    """How busy the user was in week one apart from this action: active days plus every other event."""
    other = sum(n for ev, n in u["counts"].items() if ev not in (event, config["engagement_measure"], "signed_up"))
    return u["active_days"] + other


def adjusted_diff(group, did, event, config=CONFIG):
    """Difference in retention within users of the same week-one activity level, averaged.
    If most of the raw gap disappears here, the action mostly marks people who were already engaged."""
    total, weighted = 0, 0.0
    levels = {}
    for u in group:
        levels.setdefault(activity_level(u, event, config), []).append(u)
    for level in sorted(levels):
        stratum = levels[level]
        a = [u for u in stratum if did(u)]
        b = [u for u in stratum if not did(u)]
        if len(a) < config["min_stratum_users"] or len(b) < config["min_stratum_users"]:
            continue
        gap = sum(u["retained"] for u in a) / len(a) - sum(u["retained"] for u in b) / len(b)
        weighted += gap * len(stratum)
        total += len(stratum)
    return weighted / total if total else None


def analyze(rows, config=CONFIG):
    users = load_users(rows, config)
    train = [u for u in users if not u["test"]]
    test = [u for u in users if u["test"]]
    k = len(config["candidates"])
    z_needed = z_for(config["alpha"] / k)  # Bonferroni: we look at many actions, so each needs a higher bar
    results = []
    for event, times in config["candidates"]:
        if event == config["engagement_measure"]:
            def did(u, times=times):
                return u["active_days"] >= times
        else:
            def did(u, event=event, times=times):
                return u["counts"].get(event, 0) >= times
        tr, te = compare(train, did), compare(test, did)
        reach = tr["doers"] / len(train)
        adj = None if event == config["engagement_measure"] else adjusted_diff(train, did, event, config)
        r = {"action": f"{event} x{times}" if times > 1 else event, "event": event, "times": times,
             "reach": reach, "train": tr, "test": te, "adjusted_diff": adj,
             "lift": tr["rate_doers"] / tr["rate_others"] if tr["rate_others"] else None}
        r["verdict"], r["why"] = verdict(r, z_needed, config)
        results.append(r)
    order = {"AHA CANDIDATE": 0, "ENGAGEMENT SIGN": 1, "DIDN'T HOLD": 2, "TOO COMMON": 3, "TOO RARE": 4, "NO LIFT": 5}
    results.sort(key=lambda r: (order[r["verdict"]], -(r["train"]["diff"] or 0)))
    return {"users": len(users), "train_users": len(train), "test_users": len(test),
            "retained_share": sum(u["retained"] for u in users) / len(users),
            "z_needed": z_needed, "results": results}


def z_for(p_two_sided):
    """Smallest z whose two-sided p value is at or below p, found by bisection on normal_cdf."""
    lo, hi = 0.0, 10.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if 2 * (1 - normal_cdf(mid)) > p_two_sided:
            lo = mid
        else:
            hi = mid
    return hi


def verdict(r, z_needed, config=CONFIG):
    tr, te = r["train"], r["test"]
    if r["reach"] * 100 < config["min_reach_pct"]:
        return "TOO RARE", f"only {r['reach']:.1%} of users do it in week one"
    if r["reach"] * 100 > config["max_reach_pct"]:
        return "TOO COMMON", f"{r['reach']:.0%} of users do it, so it only singles out the few who barely showed up"
    if tr["diff"] is None or tr["diff"] <= 0 or tr["z"] < z_needed:
        return "NO LIFT", "no clear retention gap on the training users"
    if te["low"] is None or te["low"] <= 0:
        return "DIDN'T HOLD", "looked good on training users but the gap is not clear on held-out users"
    if r["event"] == config["engagement_measure"]:
        return "ENGAGEMENT SIGN", "this is first-week activity itself, so it describes engaged users rather than causing them"
    if r["adjusted_diff"] is None or r["adjusted_diff"] < config["proxy_ratio"] * tr["diff"]:
        kept = 0 if r["adjusted_diff"] is None else max(r["adjusted_diff"], 0) / tr["diff"]
        return "ENGAGEMENT SIGN", f"among users equally active in week one, only {kept:.0%} of the gap remains"
    return "AHA CANDIDATE", "holds on held-out users and survives the engagement check"


def pts(x):
    return "n/a" if x is None else f"{x * 100:+.1f} pts"


def report(result):
    lines = [f"{result['users']} users, {result['retained_share']:.1%} active in days 28 to 34. "
             f"Tested on {result['train_users']}, checked on {result['test_users']} held out.", ""]
    for r in result["results"]:
        tr, te = r["train"], r["test"]
        lines.append(f"{r['verdict']:<16} {r['action']}")
        if r["verdict"] not in ("TOO RARE",) and tr["rate_doers"] is not None:
            lift = f"{r['lift']:.2f}x" if r["lift"] else "n/a"
            lines.append(f"    reach {r['reach']:.0%}, kept {tr['rate_doers']:.0%} vs {tr['rate_others']:.0%} "
                         f"({lift}); held-out gap {pts(te['diff'])} [{pts(te['low'])} to {pts(te['high'])}]; "
                         f"same-activity gap {pts(r['adjusted_diff'])}")
        lines.append(f"    {r['why']}")
    found = [r["action"] for r in result["results"] if r["verdict"] == "AHA CANDIDATE"]
    lines += ["", f"Aha candidates to test next: {', '.join(found) if found else 'none'}",
              "These are correlations. Prove cause with an experiment, such as prompting half of new users to do the action."]
    return "\n".join(lines)


def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    if len(args) != 1:
        sys.exit(__doc__)
    try:
        with open(args[0], newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except OSError as problem:
        sys.exit(f"Can't read {args[0]}: {problem}")
    missing = {"user_id", "day", "event"} - set(rows[0] if rows else {})
    if missing:
        sys.exit(f"The file needs these columns: user_id, day, event. Missing: {', '.join(sorted(missing))}")
    result = analyze(rows)
    print(json.dumps(summary(result), indent=2) if "--json" in sys.argv else report(result))


def summary(result):
    """The parts the browser demo must reproduce exactly."""
    keep = ("action", "reach", "lift", "adjusted_diff", "verdict")
    return {"users": result["users"], "train_users": result["train_users"], "test_users": result["test_users"],
            "results": [{**{k: r[k] for k in keep}, "train_diff": r["train"]["diff"], "test_diff": r["test"]["diff"],
                         "test_low": r["test"]["low"]} for r in result["results"]]}


if __name__ == "__main__":
    main()
