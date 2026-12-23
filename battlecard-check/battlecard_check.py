"""Is this battlecard safe to hand to sales?

    python3 battlecard_check.py examples/trackvale.md examples/snapshots/trackvale.json --today +5

Days can be relative (today, today-5, 5 days ago) or calendar dates (YYYY-MM-DD). The sample files use
relative days only.

Reads a battlecard in Markdown or JSON and a saved copy of the competitor's own pricing page.
Flags claims with no source or date, stale claims, claims the competitor's page contradicts,
and win themes with no proof. Prints a freshness score and a fix list. Never edits the card:
a person decides what to change. Exits with 1 unless the verdict is SHIP.
No AI and nothing to install. Thresholds live in rules.json.
"""
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

RULES = json.loads((Path(__file__).parent / "rules.json").read_text(encoding="utf-8"))
ORDER = ["contradicted", "unsourced", "undated", "stale", "unchecked", "theme without proof", "theme on weak proof"]


def parse_check(text):
    """'price Pro = 39', 'limit Basic seats = 10', 'feature Pro sso = no', 'feature sso = no' (any plan)."""
    text = text.strip()
    if not text:
        return None
    left, _, value = text.rpartition("=")
    words, value = left.split(), value.strip()
    kind = words[0].lower() if words else ""
    if kind == "price" and len(words) == 2:
        return {"kind": "price", "plan": words[1], "value": float(value.lstrip("$"))}
    if kind == "limit" and len(words) == 3:
        return {"kind": "limit", "plan": words[1], "limit": words[2],
                "value": None if value.lower() == "unlimited" else float(value)}
    if kind == "feature" and len(words) >= 2:
        plan = words[1] if len(words) > 2 and words[1][0].isupper() else None
        name = " ".join(words[2:] if plan else words[1:])
        return {"kind": "feature", "plan": plan, "feature": name, "value": value.lower() in ("yes", "true")}
    raise ValueError(f"Can't read check: {text}")


def parse_markdown(text):
    """Turn the Markdown battlecard format into the same dict the JSON format uses."""
    card = {"competitor": "", "claims": [], "themes": []}
    section = None
    for line in text.splitlines():
        line = line.strip()
        if line.lower().startswith("competitor:"):
            card["competitor"] = line.split(":", 1)[1].strip()
        elif line.startswith("## "):
            section = line[3:].strip().lower()
        elif line.startswith("- ") and section == "claims":
            parts = [p.strip() for p in line[2:].split("|")]
            cid, _, claim = parts[0].partition(":")
            fields = {k.strip().lower(): v.strip() for k, _, v in (p.partition(":") for p in parts[1:])}
            card["claims"].append({"id": cid.strip(), "text": claim.strip(), "source": fields.get("source", ""),
                                   "date": fields.get("date", ""), "check": parse_check(fields.get("check", ""))})
        elif line.startswith("- ") and section == "win themes":
            name, _, proof = line[2:].partition(":")
            card["themes"].append({"name": name.strip(), "proof": [p.strip() for p in proof.split(",") if p.strip()]})
    return card


def day_number(value):
    """A day as a number, today = 0. Takes a number, "today", "today-5", "today+3", "5 days ago" or YYYY-MM-DD."""
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().lower()
    ago = re.fullmatch(r"(\d+) days? ago", text)
    if ago:
        return -int(ago.group(1))
    rel = re.fullmatch(r"today\s*(?:([+-])\s*(\d+))?", text)
    if rel:
        return (-1 if rel.group(1) == "-" else 1) * int(rel.group(2) or 0)
    return (date.fromisoformat(text) - date.today()).days


def days_between(start, end):
    return day_number(end) - day_number(start)


def compare(check, snapshot):
    """None if the snapshot agrees, a sentence if it disagrees, 'unchecked: ...' if it can't tell."""
    plans = snapshot["plans"]
    if check["plan"] and check["plan"] not in plans:
        return f"unchecked: no {check['plan']} plan on the snapshot"
    when = snapshot["captured"]
    if check["kind"] == "price":
        actual = plans[check["plan"]]["price"]
        return None if actual == check["value"] else f"says ${check['value']:g}, the saved snapshot shows ${actual:g}"
    if check["kind"] == "limit":
        actual = plans[check["plan"]]["limits"].get(check["limit"], "missing")
        if actual == "missing":
            return f"unchecked: no {check['limit']} limit on the snapshot"
        if actual == check["value"]:
            return None
        show = lambda v: "unlimited" if v is None else f"{v:g}"  # noqa: E731
        return f"says {show(check['value'])} {check['limit']}, the saved snapshot shows {show(actual)}"
    names = [check["plan"]] if check["plan"] else list(plans)
    has = [n for n in names if check["feature"] in plans[n]["features"]]
    if bool(has) == check["value"]:
        return None
    if check["value"]:
        return f"says {check['plan'] or 'a plan'} has {check['feature']}, the saved snapshot doesn't list it"
    where = f"{check['plan']} has" if check["plan"] else "no plan has"
    return f"says {where} {'no ' if check['plan'] else ''}{check['feature']}, the saved snapshot lists it on {', '.join(has)}"


def check(card, snapshot, today=0, rules=RULES):
    """Return the report as a dict. Same shape as checkCard() in check.js."""
    issues = []
    flagged = set()

    def add(kind, cid, detail, action):
        issues.append({"kind": kind, "id": cid, "detail": detail, "action": action})
        if kind in ("contradicted", "unsourced", "undated", "stale"):
            flagged.add(cid)

    snapshot_age = days_between(snapshot["captured"], today)
    for c in card["claims"]:
        if not c["source"]:
            add("unsourced", c["id"], c["text"], "Find a source or take the claim off the card")
        if c["date"] in ("", None):
            add("undated", c["id"], c["text"], "Add the date the claim was last checked")
        else:
            age = days_between(c["date"], today)
            if age > rules["stale_days"]:
                add("stale", c["id"], f"{c['text']} Last checked {age} days ago.", "Re-check it against a current source")
        if c.get("check"):
            if snapshot_age > rules["snapshot_stale_days"]:
                add("unchecked", c["id"], f"snapshot is {snapshot_age} days old", "Save a fresh copy of the competitor page")
                continue
            result = compare(c["check"], snapshot)
            if result and result.startswith("unchecked"):
                add("unchecked", c["id"], result[len("unchecked: "):], "A person checks this by hand")
            elif result:
                add("contradicted", c["id"], f"{c['text']} The card {result}.", "Correct or remove before sales uses it")

    ids = {c["id"] for c in card["claims"]}
    for t in card["themes"]:
        if not t["proof"]:
            add("theme without proof", t["name"], "No proof point listed.", "Add a sourced claim, customer quote or metric")
            continue
        weak = [p for p in t["proof"] if p in flagged or p not in ids]
        if weak:
            add("theme on weak proof", t["name"], f"Rests on {', '.join(weak)}.", "Fix those claims or swap in stronger proof")

    issues.sort(key=lambda i: ORDER.index(i["kind"]))
    total = len(card["claims"])
    good = sum(c["id"] not in flagged for c in card["claims"])
    score = math.floor(100 * good / total + 0.5) if total else 0
    kinds = {i["kind"] for i in issues}
    if "contradicted" in kinds:
        verdict = "BLOCK"
    elif issues or score < rules["ship_score"]:
        verdict = "FIX"
    else:
        verdict = "SHIP"
    return {"competitor": card["competitor"], "claims": total, "good": good, "score": score,
            "snapshot_age": snapshot_age, "verdict": verdict, "issues": issues}


def score_planted(report, key):
    """How many planted problems the check found, per kind. Used by the tests and the demo."""
    kinds = {"unsourced": "unsourced", "undated": "undated", "stale": "stale", "contradicted": "contradicted",
             "themes_without_proof": "theme without proof", "themes_on_weak_proof": "theme on weak proof"}
    rows, caught, planted, extra = [], 0, 0, 0
    for name, kind in kinds.items():
        found = [i["id"] for i in report["issues"] if i["kind"] == kind]
        hits = [x for x in key[name] if x in found]
        caught, planted = caught + len(hits), planted + len(key[name])
        extra += len([x for x in found if x not in key[name]])
        rows.append({"kind": kind, "expected": len(key[name]), "caught": len(hits)})
    return {"caught": caught, "planted": planted, "false_alarms": extra, "rows": rows}


def load_card(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    if path.endswith(".json"):
        card = json.loads(text)
        for c in card["claims"]:
            c.setdefault("source", "")
            c.setdefault("date", "")
            c.setdefault("check", None)
        return card
    return parse_markdown(text)


def render(report):
    lines = [f"{report['competitor']}: {report['good']} of {report['claims']} claims sourced, dated, fresh and "
             f"uncontradicted. Freshness score {report['score']}/100."]
    for i in report["issues"]:
        lines.append(f"  - [{i['kind']}] {i['id']}: {i['detail']} Fix: {i['action']}.")
    lines.append(report["verdict"] + (f": {len(report['issues'])} item{'s' if len(report['issues']) != 1 else ''} "
                                      "for a person to review" if report["issues"] else ""))
    return "\n".join(lines)


def main():
    args = sys.argv[1:]
    today = 0
    if "--today" in args:
        at = args.index("--today")
        today = args[at + 1]
        del args[at:at + 2]
    if len(args) != 2:
        sys.exit(__doc__)
    try:
        card = load_card(args[0])
        snapshot = json.loads(Path(args[1]).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, KeyError) as problem:
        sys.exit(f"Can't read input: {problem}")
    if isinstance(today, str) and today.startswith("+"):  # +N means N days after the snapshot was saved
        today = day_number(snapshot["captured"]) + int(today[1:])
    report = check(card, snapshot, today)
    print(render(report))
    sys.exit(0 if report["verdict"] == "SHIP" else 1)


if __name__ == "__main__":
    main()
