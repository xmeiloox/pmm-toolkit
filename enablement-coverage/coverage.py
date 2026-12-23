"""Are reps saying what the message house says, and does the message house answer what buyers ask?

    python3 coverage.py examples/message_house.json examples/calls.json
    python3 coverage.py examples/message_house.json examples/calls.json --quiz
    python3 coverage.py examples/message_house.json examples/calls.json --llm    # optional, needs ANTHROPIC_API_KEY

Plain phrase rules run first and need nothing installed. The optional --llm pass sends only
the lines the rules couldn't place to a small model, and any match it isn't sure of goes to a
person instead of into the report.
"""
import json
import os
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

RULES = json.loads((Path(__file__).parent / "rules.json").read_text(encoding="utf-8"))


def fnv1a(text):
    """Small stable hash, the same in Python and JavaScript, so quiz order never changes."""
    h = 2166136261
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    return h


def normalize(text):
    """Lowercase, straight apostrophes, keep $ and decimal points, everything else becomes a space."""
    t = text.lower().replace("\u2019", "'")
    t = re.sub(r"\.(?!\d)", " ", t)
    t = re.sub(r"[^a-z0-9$.' ]", " ", t)
    return " " + " ".join(t.split()) + " "


def says(text, phrases):
    t = normalize(text)
    return any(normalize(p) in t for p in phrases)


def rule_match(text, items):
    """First item whose phrases appear in the text, or None."""
    for item in items:
        if says(text, item["phrases"]):
            return item["id"]
    return None


def rep_value_prop(text, house):
    """Value prop a rep line expresses: by its own phrases, or through a proof point that backs it."""
    hit = rule_match(text, house["value_props"])
    if hit:
        return hit
    pp = rule_match(text, house["proof_points"])
    return next((p["supports"] for p in house["proof_points"] if p["id"] == pp), None)


def is_pushback(text, rules=RULES):
    t = " " + text.lower().replace("\u2019", "'") + " "
    return any(cue in t for cue in rules["pushback_cues"])


def words(text, rules=RULES):
    out = set()
    for w in normalize(text).split():
        w = w.strip(".'$")
        if len(w) < 2 or w in rules["stopwords"] or w.isdigit():
            continue
        out.add(w[:-1] if w.endswith("s") and len(w) > 3 else w)
    return out


def group_unanswered(lines, rules=RULES):
    """Group unplaced buyer pushback by the word shared across the most calls. Lines left alone are one-offs."""
    left = list(lines)
    groups = []
    while left:
        calls_per_word = {}
        for line in left:
            for w in words(line["text"], rules):
                calls_per_word.setdefault(w, set()).add(line["call"])
        best = sorted(calls_per_word.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        if not best or len(best[0][1]) < 2:
            break
        word = best[0][0]
        hit = [l for l in left if word in words(l["text"], rules)]
        groups.append({"topic": word, "calls": sorted({l["call"] for l in hit}), "lines": hit})
        left = [l for l in left if l not in hit]
    return groups, left


def stale(point, check_date=None):
    """A proof point carries age_days (its age on the check day), or as_of with the house's check_date (YYYY-MM-DD)."""
    if "age_days" in point:
        age = point["age_days"]
    else:
        age = (date.fromisoformat(check_date) - date.fromisoformat(point["as_of"])).days
    return age > point["max_age_days"], age


def analyze(house, calls, rules=RULES, llm=None):
    """llm, if given, is a function(text, kind, options) -> (id or None, confidence). See llm_classifier()."""
    vp_calls = {v["id"]: set() for v in house["value_props"]}
    pp_calls = {p["id"]: set() for p in house["proof_points"]}
    ob = {o["id"]: {"heard": 0, "on_message": 0, "calls": []} for o in house["objections"]}
    unplaced, review, llm_used = [], [], 0
    by_ob = {o["id"]: o for o in house["objections"]}

    for call in calls:
        turns = call["turns"]
        for i, turn in enumerate(turns):
            text = turn["text"]
            if turn["speaker"] == "rep":
                hit = rep_value_prop(text, house)
                pp = rule_match(text, house["proof_points"])
                if pp:
                    pp_calls[pp].add(call["id"])
                if hit is None and pp is None and llm:
                    llm_used += 1
                    hit, conf = llm(text, "value_prop", house["value_props"])
                    hit = route(hit, conf, call, text, review, rules)
                if hit:
                    vp_calls[hit].add(call["id"])
                continue
            hit = rule_match(text, house["objections"])
            if hit is None and is_pushback(text, rules):
                if llm:
                    llm_used += 1
                    guess, conf = llm(text, "objection", house["objections"])
                    hit = route(guess, conf, call, text, review, rules)
                    if hit is None and guess and conf >= rules["llm"]["review_at"]:
                        continue  # waiting on a person, not counted either way yet
                if hit is None:
                    unplaced.append({"call": call["id"], "rep": call["rep"], "text": text})
                    continue
            if hit:
                reply = turns[i + 1]["text"] if i + 1 < len(turns) and turns[i + 1]["speaker"] == "rep" else ""
                ob[hit]["heard"] += 1
                ob[hit]["calls"].append(call["id"])
                ob[hit]["on_message"] += says(reply, by_ob[hit]["answer_phrases"])

    groups, one_offs = group_unanswered(unplaced, rules)
    proof = []
    for p in house["proof_points"]:
        old, age = stale(p, house.get("check_date"))
        proof.append({"id": p["id"], "claim": p["claim"], "supports": p["supports"], "age_days": age, "stale": old, "cited_in": sorted(pp_calls[p["id"]])})
    return {
        "product": house["product"], "calls": len(calls), "check_date": house.get("check_date", "today"),
        "value_props": [{"id": v["id"], "text": v["text"], "said_in": sorted(vp_calls[v["id"]]),
                         "current_proof": [p["id"] for p in proof if p["supports"] == v["id"] and not p["stale"]]}
                        for v in house["value_props"]],
        "objections": [{"id": o["id"], "objection": o["objection"], **ob[o["id"]]} for o in house["objections"]],
        "unanswered": groups, "one_offs": one_offs, "proof_points": proof,
        "needs_person": review, "llm_lines": llm_used,
    }


def route(guess, conf, call, text, review, rules):
    """Accept a confident model match, send a middling one to a person, drop the rest."""
    if guess and conf >= rules["llm"]["accept_at"]:
        return guess
    if guess and conf >= rules["llm"]["review_at"]:
        review.append({"call": call["id"], "text": text, "guess": guess, "confidence": conf})
    return None


def llm_classifier(rules=RULES, send=None):
    """Return a classify function for analyze(), or None when no key is set (offline mode).
    send(prompt, model, key) -> reply text; the default posts to the Anthropic Messages API."""
    key = os.environ.get(rules["llm"]["key_env"])
    if not key and send is None:
        return None
    model = os.environ.get(rules["llm"]["model_env"], rules["llm"]["default_model"])
    send = send or post_to_anthropic

    def classify(text, kind, options):
        listing = "\n".join(f"{o['id']}: {o.get('text') or o.get('objection')}" for o in options)
        prompt = (f"A line from a sales call:\n{text}\n\nWhich of these {kind.replace('_', ' ')}s does it express? "
                  f"If none fits, answer none.\n{listing}\n\n"
                  'Reply with JSON only: {"id": "<id or none>", "confidence": <0 to 1>}')
        try:
            reply = json.loads(re.search(r"\{.*\}", send(prompt, model, key), re.S).group(0))
            guess = reply.get("id")
            conf = float(reply.get("confidence", 0))
        except (AttributeError, ValueError, TypeError):
            return None, 0.0
        valid = {o["id"] for o in options}
        return (guess, conf) if guess in valid else (None, 0.0)

    return classify


def post_to_anthropic(prompt, model, key):
    body = json.dumps({"model": model, "max_tokens": 60, "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())["content"][0]["text"]


def quiz(house, rules=RULES):
    """Multiple-choice certification quiz from the message house, with an answer key.
    Stale proof points are left out so reps aren't certified on numbers they shouldn't use."""
    questions = []
    obs = house["objections"]
    for o in obs:
        wrong = [x["answer"] for x in obs if x["id"] != o["id"]]
        wrong.sort(key=lambda a: fnv1a(o["id"] + a))
        questions.append({"id": f"Q-{o['id']}", "ask": f"A buyer says: {o['objection']}. Which answer is approved?",
                          "right": o["answer"], "options": [o["answer"]] + wrong[:rules["quiz_distractors"]]})
    fresh = [p for p in house["proof_points"] if p["supports"] and not stale(p, house.get("check_date"))[0]]
    vps = {v["id"]: v for v in house["value_props"]}
    for p in fresh:
        wrong = [x["claim"] for x in house["proof_points"] if x["id"] != p["id"]]
        wrong.sort(key=lambda a: fnv1a(p["id"] + a))
        questions.append({"id": f"Q-{p['id']}", "ask": f"Which proof point backs this value prop: {vps[p['supports']]['text']}?",
                          "right": p["claim"], "options": [p["claim"]] + wrong[:rules["quiz_distractors"]]})
    current = [p["claim"] for p in house["proof_points"] if not stale(p, house.get("check_date"))[0]]
    for p in house["proof_points"]:
        if stale(p, house.get("check_date"))[0] and len(current) >= rules["quiz_distractors"]:
            wrong = sorted(current, key=lambda a: fnv1a(p["id"] + a))
            questions.append({"id": f"Q-old-{p['id']}", "ask": "Which proof point is out of date and should not be used on calls?",
                              "right": p["claim"], "options": [p["claim"]] + wrong[:rules["quiz_distractors"]]})
    for q in questions:
        q["options"].sort(key=lambda a: fnv1a(q["id"] + ":" + a))
        q["key"] = "ABCD"[q["options"].index(q.pop("right"))]
    return questions


def report(r):
    out = [f"{r['product']}: {r['calls']} calls, checked {r['check_date']}", ""]
    gaps = sum(len(g["lines"]) for g in r["unanswered"]) + len(r["one_offs"])
    out.append(f"Objections with no approved answer ({gaps} lines):")
    for g in r["unanswered"]:
        out.append(f"  - {g['topic']}: heard in {len(g['calls'])} calls ({', '.join(g['calls'])})")
        out += [f"      {l['call']}: {l['text']}" for l in g["lines"]]
    for l in r["one_offs"]:
        out.append(f"  - one-off, {l['call']}: {l['text']}")
    out += ["", "Objections in the message house:"]
    for o in r["objections"]:
        rate = f", approved answer used {o['on_message']} of {o['heard']}" if o["heard"] else ""
        out.append(f"  {o['id']} {o['objection']}: heard {o['heard']}x{rate}")
    out += ["", "Value props:"]
    for v in r["value_props"]:
        note = "NEVER SAID" if not v["said_in"] else f"said in {len(v['said_in'])} of {r['calls']} calls"
        proof = "" if v["current_proof"] else "; no current proof point"
        out.append(f"  {v['id']} {v['text']}: {note}{proof}")
    out += ["", "Proof points:"]
    for p in r["proof_points"]:
        flag = f"OUT OF DATE ({p['age_days']} days old)" if p["stale"] else f"current ({p['age_days']} days old)"
        cited = f", cited in {', '.join(p['cited_in'])}" if p["cited_in"] else ", not cited"
        out.append(f"  {p['id']} {p['claim']}: {flag}{cited}")
    if r["needs_person"]:
        out += ["", "For a person to confirm (model wasn't sure):"]
        out += [f"  {x['call']}: {x['text']} -> {x['guess']}? ({x['confidence']:.0%})" for x in r["needs_person"]]
    out += ["", f"AI pass: {'off (rules only)' if r['llm_lines'] == 0 else str(r['llm_lines']) + ' lines sent to the model'}"]
    return "\n".join(out)


def main():
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit(__doc__)
    try:
        house = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        calls = json.loads(Path(args[1]).read_text(encoding="utf-8"))["calls"]
    except (OSError, ValueError, KeyError) as problem:
        sys.exit(f"Can't read input: {problem}")
    if "--quiz" in flags:
        for n, q in enumerate(quiz(house), 1):
            print(f"{n}. {q['ask']}")
            print("\n".join(f"   {'ABCD'[i]}. {o}" for i, o in enumerate(q["options"])))
        print("\nAnswer key: " + " ".join(f"{n}{q['key']}" for n, q in enumerate(quiz(house), 1)))
        return
    llm = None
    if "--llm" in flags:
        llm = llm_classifier()
        if llm is None:
            print(f"No {RULES['llm']['key_env']} set, so running rules only.", file=sys.stderr)
    result = analyze(house, calls, llm=llm)
    print(json.dumps(result, indent=2) if "--json" in flags else report(result))


if __name__ == "__main__":
    main()
