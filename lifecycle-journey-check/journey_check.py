"""Does this lifecycle program do what you think it does?

    python3 journey_check.py examples/program.json examples/events.csv
    python3 journey_check.py examples/program.json examples/events.csv --json

Replays the program over a real (here, sample) event log: who would get each message,
who is held out, who gets two messages too close together, who is told to do something
they already did, where the journey ends with nowhere to go, and whether each message
beats its holdout. Gives each message a verdict: KEEP, FIX, CUT or UNSURE. Plain rules
and statistics, no AI, nothing to install.
"""
import csv
import json
import math
import sys


def fnv1a(text):
    """Small stable hash, the same in Python and JavaScript, so holdouts never change."""
    h = 2166136261
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    return h


def in_holdout(user, message):
    return fnv1a(f"{user}:{message['id']}") % 100 < message["holdout_pct"]


def first_times(rows):
    """user -> {event: first hour it happened}. Later repeats don't change the journey."""
    users = {}
    for row in rows:
        seen = users.setdefault(row["user_id"], {})
        hour = float(row["hour"])
        if row["event"] not in seen or hour < seen[row["event"]]:
            seen[row["event"]] = hour
    return users


def simulate(program, users, log_end):
    """Replay every message for every user. Returns per-message counts and each user's sends."""
    window = program["goal_window_hours"]
    stats, sends = {}, {}
    for m in program["messages"]:
        s = stats[m["id"]] = {"due": 0, "skipped": 0, "sent": 0, "held": 0, "already_did": 0,
                              "sent_conv": 0, "sent_base": 0, "held_conv": 0, "held_base": 0, "collisions": 0}
        for user in sorted(users):
            ev = users[user]
            if m["trigger"] not in ev:
                continue
            t = ev[m["trigger"]] + m["delay_hours"]
            if t > log_end:
                continue
            s["due"] += 1
            if any(e in ev and ev[e] < t for e in m["skip_if_done"]):
                s["skipped"] += 1
                continue
            held = in_holdout(user, m)
            goal = ev.get(m["goal"])
            if held:
                s["held"] += 1
            else:
                s["sent"] += 1
                sends.setdefault(user, []).append((t, m["id"]))
                if goal is not None and goal < t:
                    s["already_did"] += 1
            if (goal is not None and goal < t) or t + window > log_end:
                continue  # lift only counts people who could still act, with a full window to do it
            arm = "held" if held else "sent"
            s[arm + "_base"] += 1
            s[arm + "_conv"] += goal is not None and goal <= t + window
    crowded = 0
    for user in sorted(sends):
        times = sorted(sends[user])
        hit = False
        for (t1, _), (t2, second) in zip(times, times[1:]):
            if t2 - t1 < program["quiet_hours"]:
                stats[second]["collisions"] += 1
                hit = True
        crowded += hit
    return stats, crowded


def lift(s):
    """Goal rate for people who got the message minus people held out, with a 95% interval."""
    if not s["sent_base"] or not s["held_base"]:
        return None, None, None
    p1, p2 = s["sent_conv"] / s["sent_base"], s["held_conv"] / s["held_base"]
    se = math.sqrt(p1 * (1 - p1) / s["sent_base"] + p2 * (1 - p2) / s["held_base"])
    return p1 - p2, p1 - p2 - 1.96 * se, p1 - p2 + 1.96 * se


def verdict(m, s, rules):
    est, low, high = lift(s)
    already = s["already_did"] / s["sent"] if s["sent"] else 0
    crowded = s["collisions"] / s["sent"] if s["sent"] else 0
    problems = []
    if already > rules["max_issue_share"]:
        problems.append(f"{already:.0%} of sends go to people who already did {m['goal']}; add it to skip_if_done")
    if crowded > rules["max_issue_share"]:
        problems.append(f"{crowded:.0%} of sends land within the quiet window of another message")
    if s["due"] == 0:
        return "UNSURE", [f"never fires: nobody in the log did {m['trigger']}"]
    if m["holdout_pct"] == 0:
        return "FIX", ["no holdout, so lift can't be measured; hold out at least 10%"] + problems
    if s["held_base"] < rules["min_holdout_users"]:
        return "UNSURE", [f"only {s['held_base']} holdout users; need {rules['min_holdout_users']}"] + problems
    if high < rules["min_lift"]:
        return "CUT", [f"lift is at most {high * 100:+.1f} pts, below the {rules['min_lift'] * 100:.0f} pt bar"] + problems
    if problems:
        return "FIX", problems
    if low > 0:
        return "KEEP", ["beats its holdout"]
    return "UNSURE", ["lift isn't clear yet; let it run longer"]


def dead_ends(program, users):
    """Goals that are neither an exit nor the trigger for anything next: users who do what we asked fall out."""
    triggers = {m["trigger"] for m in program["messages"]}
    found = []
    for m in program["messages"]:
        g = m["goal"]
        if g in program["exit_events"] or g in triggers or any(f["goal"] == g for f in found):
            continue
        reached = sum(1 for ev in users.values() if g in ev)
        if any(m["trigger"] in ev for ev in users.values()):
            found.append({"goal": g, "after": m["id"], "users": reached})
    return found


def check(program, rows):
    users = first_times(rows)
    log_end = max(float(r["hour"]) for r in rows)
    stats, crowded = simulate(program, users, log_end)
    messages = []
    for m in program["messages"]:
        s = stats[m["id"]]
        est, low, high = lift(s)
        v, why = verdict(m, s, program["rules"])
        messages.append({"id": m["id"], **s, "lift": est, "low": low, "high": high, "verdict": v, "why": why})
    return {"program": program["name"], "users": len(users), "log_end_hour": log_end,
            "users_crowded": crowded, "dead_ends": dead_ends(program, users), "messages": messages}


def pts(x):
    return "n/a" if x is None else f"{x * 100:+.1f}"


def report(r):
    out = [f"{r['program']}: {r['users']} users, log runs to hour {r['log_end_hour']:.0f}", ""]
    for m in r["messages"]:
        out.append(f"{m['verdict']:<7} {m['id']}: sent {m['sent']}, held out {m['held']}, skipped {m['skipped']}")
        if m["lift"] is not None:
            out.append(f"        lift {pts(m['lift'])} pts [{pts(m['low'])} to {pts(m['high'])}] "
                       f"({m['sent_conv']}/{m['sent_base']} vs {m['held_conv']}/{m['held_base']})")
        out += [f"        - {w}" for w in m["why"]]
    out.append("")
    out.append(f"{r['users_crowded']} users got two messages inside the quiet window.")
    for d in r["dead_ends"]:
        out.append(f"Dead end: after {d['after']}, {d['users']} users did {d['goal']} and the program has nothing next.")
    counts = {v: sum(m["verdict"] == v for m in r["messages"]) for v in ("KEEP", "FIX", "CUT", "UNSURE")}
    out.append("Verdicts: " + ", ".join(f"{n} {v}" for v, n in counts.items()))
    return "\n".join(out)


def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    if len(args) != 2:
        sys.exit(__doc__)
    try:
        with open(args[0], encoding="utf-8") as f:
            program = json.load(f)
        with open(args[1], newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except (OSError, ValueError) as problem:
        sys.exit(f"Can't read input: {problem}")
    if not rows or not {"user_id", "hour", "event"} <= set(rows[0]):
        sys.exit("The event log needs columns user_id, hour, event")
    result = check(program, rows)
    print(json.dumps(result, indent=2) if "--json" in sys.argv else report(result))
    sys.exit(1 if any(m["verdict"] in ("FIX", "CUT") for m in result["messages"]) else 0)


if __name__ == "__main__":
    main()
