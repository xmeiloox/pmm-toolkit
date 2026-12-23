"""Why are we losing deals? Groups win/loss notes into loss themes and checks each theme has enough deals.

    python3 themes.py examples/deals.json                 # rules, then the offline similarity pass (default)
    python3 themes.py examples/deals.json --mode off      # rules only; everything else goes to a person
    python3 themes.py examples/deals.json --mode llm      # rules, then Claude for the rest (needs ANTHROPIC_API_KEY)
    python3 themes.py --eval eval/heldout.json examples/deals.json

Plain rules go first. Only notes the rules can't place go to the second pass, and anything that pass
isn't sure of goes to a person. Themes with fewer than 5 deals are marked UNSURE.
"""
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

RULES = json.loads((Path(__file__).parent / "rules.json").read_text(encoding="utf-8"))
MODEL = "claude-haiku-5-5"  # the cheapest model that can do it; rules have already done the easy part


def keyword_hits(note, rules=RULES):
    """Count distinct keywords per theme found in the note."""
    text = note.lower()
    return {theme: sum(k in text for k in words) for theme, words in rules["themes"].items()}


def rule_place(deal, rules=RULES):
    """Return (theme, confidence, why) or (None, None, why) when the rules can't decide."""
    hits = keyword_hits(deal["note"], rules)
    top = max(hits.values())
    leaders = [t for t, n in hits.items() if n == top and n > 0]
    field = rules["field_map"].get(deal.get("crm_loss_reason", ""))
    if len(leaders) == 1:
        theme = leaders[0]
        if field and field != theme:
            return None, None, f"note says {theme}, CRM field says {field}"
        return theme, "high" if top >= 2 or field == theme else "medium", "keywords" + (" and CRM field" if field else "")
    if len(leaders) > 1:
        if field in leaders:
            return field, "medium", "CRM field broke a keyword tie"
        return None, None, f"keywords tie: {', '.join(leaders)}"
    if field:
        return field, "medium", "CRM field only"
    return None, None, "no keyword and no usable CRM field"


def words(text, rules=RULES):
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 3 and w not in rules["stopwords"]}


def similar_place(deal, placed, rules=RULES):
    """Offline second pass: borrow the theme of the most similar note the rules already placed."""
    mine, best, theme, near = words(deal["note"], rules), 0.0, None, None
    for other in placed:
        theirs = words(other["note"], rules)
        score = len(mine & theirs) / len(mine | theirs) if mine | theirs else 0.0
        if score > best:
            best, theme, near = score, other["theme"], other["id"]
    return theme, best, near


def llm_place(deal, rules=RULES, key=None):
    """Live second pass: ask Claude for a theme and a 0 to 1 confidence. Key comes from the environment only."""
    key = key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit("Set ANTHROPIC_API_KEY to use --mode llm, or run without it for the offline pass.")
    prompt = ("Pick the one loss reason that best fits this sales note, or None if it doesn't say. "
              f"Reasons: {', '.join(rules['themes'])}. Reply with JSON only: "
              '{"theme": "...", "confidence": 0.0 to 1.0}.\n\nNote: ' + deal["note"])
    body = json.dumps({"model": MODEL, "max_tokens": 60, "messages": [{"role": "user", "content": prompt}]}).encode()
    request = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        reply = json.loads(json.loads(response.read())["content"][0]["text"])
    theme = reply.get("theme") if reply.get("theme") in rules["themes"] else None
    return theme, float(reply.get("confidence", 0))


def place_all(deals, mode="similar", rules=RULES, ask=llm_place):
    """Place every loss. Returns rows with theme, stage (rules, similar, llm, person) and why."""
    rows, waiting = [], []
    for d in deals:
        if d["outcome"] != "loss":
            continue
        theme, confidence, why = rule_place(d, rules)
        row = {"id": d["id"], "segment": d["segment"], "amount": d["amount"], "note": d["note"],
               "theme": theme, "stage": "rules" if theme else None, "confidence": confidence, "why": why}
        rows.append(row)
        if not theme:
            waiting.append(row)
    placed = [r for r in rows if r["theme"]]
    for row in waiting:
        if mode == "similar":
            theme, score, near = similar_place(row, placed, rules)
            if theme and score >= rules["similar_min"]:
                row.update(theme=theme, stage="similar", confidence=f"{math.floor(score * 100 + 0.5)}%",
                           why=f"closest placed note is {near}")
        elif mode == "llm":
            theme, score = ask(row, rules)
            if theme and score >= rules["llm_min"]:
                row.update(theme=theme, stage="llm", confidence=f"{math.floor(score * 100 + 0.5)}%", why="model")
        if not row["theme"]:
            row["stage"] = "person"
    return rows


def band(amount, rules=RULES):
    for low, high, name in rules["size_bands"]:
        if amount >= low and (high is None or amount < high):
            return name
    return "unknown"


def summarize(deals, rows, rules=RULES):
    """Themes by segment and deal size, each marked OK or UNSURE by how many deals back it."""
    segments = sorted({d["segment"] for d in deals}, key=["SMB", "Mid-market", "Enterprise"].index)
    bands = [b[2] for b in rules["size_bands"]]
    themes = []
    for theme in rules["themes"]:
        mine = [r for r in rows if r["theme"] == theme]
        by_segment = {s: sum(r["segment"] == s for r in mine) for s in segments}
        by_size = {b: sum(band(r["amount"], rules) == b for r in mine) for b in bands}
        themes.append({"theme": theme, "deals": len(mine), "status": "OK" if len(mine) >= rules["min_deals"] else "UNSURE",
                       "by_segment": by_segment, "by_size": by_size,
                       "strong_cells": [k for k, v in {**by_segment, **by_size}.items() if v >= rules["min_deals"]]})
    themes.sort(key=lambda t: -t["deals"])
    win_rate = {}
    for s in segments:
        won = sum(d["segment"] == s and d["outcome"] == "win" for d in deals)
        total = sum(d["segment"] == s for d in deals)
        win_rate[s] = f"{won} of {total}"
    stages = {k: sum(r["stage"] == k for r in rows) for k in ("rules", "similar", "llm", "person")}
    return {"losses": len(rows), "stages": stages, "themes": themes, "win_rate": win_rate,
            "person_queue": [{"id": r["id"], "note": r["note"], "why": r["why"]} for r in rows if r["stage"] == "person"]}


def evaluate(heldout, mode="similar", train=None, rules=RULES):
    """Agreement with sample labels on notes the rules were not written from."""
    deals = [dict(d, outcome="loss") for d in heldout["deals"]]
    rows = place_all((train or []) + deals, mode, rules)
    ids = {d["id"]: d["label"] for d in heldout["deals"]}
    mine = [r for r in rows if r["id"] in ids]
    out = {}
    for stage in ("rules", "similar"):
        got = [r for r in mine if r["stage"] == stage]
        out[stage] = {"placed": len(got), "agree": sum(r["theme"] == ids[r["id"]] for r in got)}
    agree = sum(r["theme"] == ids[r["id"]] for r in mine if r["theme"])
    out.update(total=len(mine), agree=agree, person=sum(r["stage"] == "person" for r in mine),
               misses=[{"id": r["id"], "label": ids[r["id"]], "got": r["theme"], "stage": r["stage"]}
                       for r in mine if r["theme"] and r["theme"] != ids[r["id"]]])
    return out


def render(summary):
    s = summary["stages"]
    lines = [f"{summary['losses']} losses: {s['rules']} placed by rules, {s['similar']} by similarity, "
             f"{s['llm']} by the model, {s['person']} waiting for a person"]
    for t in summary["themes"]:
        seg = ", ".join(f"{k} {v}" for k, v in t["by_segment"].items())
        size = ", ".join(f"{k} {v}" for k, v in t["by_size"].items())
        lines.append(f"  {t['theme']:<22} {t['deals']:>2} deals  {t['status']:<6}  {seg}  |  {size}")
    lines.append("  Win rate by segment: " + ", ".join(f"{k} {v}" for k, v in summary["win_rate"].items()))
    for p in summary["person_queue"]:
        lines.append(f"  For a person: {p['id']} ({p['why']}): {p['note']}")
    return "\n".join(lines)


def main():
    args = sys.argv[1:]
    mode = "similar"
    if "--mode" in args:
        at = args.index("--mode")
        mode = args[at + 1]
        del args[at:at + 2]
    load = lambda p: json.loads(Path(p).read_text(encoding="utf-8-sig"))  # noqa: E731
    if args[:1] == ["--eval"] and len(args) == 3:
        result = evaluate(load(args[1]), mode, load(args[2])["deals"])
        print(f"Held-out set: {result['total']} sample-labeled notes")
        print(f"  Rules placed {result['rules']['placed']}, agreed with the label on {result['rules']['agree']}")
        print(f"  Similarity placed {result['similar']['placed']}, agreed on {result['similar']['agree']}")
        print(f"  Sent to a person: {result['person']}")
        for m in result["misses"]:
            print(f"  Miss: {m['id']} labeled {m['label']}, {m['stage']} said {m['got']}")
        print(f"Agreement: {result['agree']} of {result['total'] - result['person']} placed notes")
        return
    if args[:1] == ["--eval"] or len(args) != 1 or mode not in ("off", "similar", "llm"):
        sys.exit(__doc__)
    deals = load(args[0])["deals"]
    print(render(summarize(deals, place_all(deals, mode))))


if __name__ == "__main__":
    main()
