"""Turn account signals into plays a rep can approve, without anything reaching the CRM on its own.

    python3 signal_to_play.py run                 # score, route and draft into outbox/queue.json
    python3 signal_to_play.py run --live          # same, drafts written by an LLM (needs ANTHROPIC_API_KEY)
    python3 signal_to_play.py approve A012 A044 --reject A101 --by "Dana Ruiz"
    python3 signal_to_play.py export              # approved items only, to outbox/crm_ready.csv
    python3 signal_to_play.py eval                # precision at top 20 against the labeled set

Rules live in rules.json. Sample data lives in examples/. demo.js runs the same scoring in a browser.
Nothing here calls a CRM. export writes the file a person would import.
"""
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
OUTBOX = ROOT / "outbox"
RULES = json.loads((ROOT / "rules.json").read_text(encoding="utf-8"))


def load(name):
    return json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))


def log(entries, step, **detail):
    entries.append({"step": step, **detail})


# ---------- 1. dedupe (plain rules) ----------

def clean_domain(domain):
    domain = domain.strip().lower()
    return domain[4:] if domain.startswith("www.") else domain


def dedupe(accounts, signals):
    """Merge accounts that share a domain, and drop signals the source sent twice."""
    keep, alias = {}, {}
    for acct in accounts:
        key = clean_domain(acct["domain"])
        if key in keep:
            alias[acct["id"]] = keep[key]["id"]
        else:
            keep[key] = dict(acct, domain=key)
    seen, clean = set(), []
    for sig in signals:
        sig = dict(sig, account_id=alias.get(sig["account_id"], sig["account_id"]))
        fingerprint = json.dumps(sig, sort_keys=True)
        if fingerprint not in seen:
            seen.add(fingerprint)
            clean.append(sig)
    return list(keep.values()), clean, {"merged_accounts": len(alias), "dropped_signals": len(signals) - len(clean)}


# ---------- 2. score (plain rules) ----------

def age_days(sig, today=0):
    """Days since the signal on the review day. Signals carry days_ago (0 = the day the data was pulled);
    today moves the review that many days later."""
    return sig["days_ago"] + (today or 0)


def score_account(signals, today=0, rules=RULES):
    """Points per signal, halved every half_life_days. Returns score, reasons and the signals that counted."""
    total, reasons, counted = 0.0, [], []
    for kind, rule in rules["signals"].items():
        mine = sorted((s for s in signals if s["type"] == kind), key=lambda s: s["days_ago"])
        used = 0
        for sig in mine:
            age, d = age_days(sig, today), sig["detail"]
            if age > rules["max_age_days"] or used >= rule["max_count"]:
                continue
            if "only_roles" in rule and d.get("role") not in rule["only_roles"]:
                continue
            if d.get("round") in rule.get("skip_rounds", []):
                continue
            if rule.get("only_if_was_champion") and not d.get("was_champion"):
                continue
            points = rule["points"]
            if "min_users_involved" in rule and d.get("users_involved", 0) < rule["min_users_involved"]:
                points = rule["points_if_fewer_users"]
            earned = points * 0.5 ** (age / rules["half_life_days"])
            total += earned
            used += 1
            counted.append(sig)
            reasons.append(f"{kind} {age}d ago +{earned:.1f}")
    return round(total, 1), reasons, counted


def fit_problem(account, rules=RULES):
    fit = rules["fit"]
    if account["employees"] < fit["min_employees"]:
        return f"held: under {fit['min_employees']} employees"
    if any(account["domain"].endswith(end) for end in fit["excluded_domain_endings"]):
        return "held: excluded domain"
    if fit["suppress_open_opportunity"] and account["open_opportunity"]:
        return "held: open opportunity, owner already working it"
    return None


# ---------- 3. route to a play (plain rules) ----------

def pick_play(account, counted, rules=RULES):
    types = {s["type"] for s in counted}
    for play in rules["plays"]:
        when = play["when"]
        if when.get("has_signal") not in types:
            continue
        if "is_customer" in when and account["is_customer"] != when["is_customer"]:
            continue
        sig = next(s for s in counted if s["type"] == when["has_signal"])
        fill = {"company": account["name"], "users": sig["detail"].get("users_involved", ""),
                "role": sig["detail"].get("role", "")}
        return {"play": play["name"], "channel": play["channel"],
                "owner": rules["owners"][account["region"]][play["owner_role"]],
                "message": play["message"].format(**fill)}
    return None


def plan(accounts, signals, today=0, rules=RULES, audit=None):
    """The whole rule-based pipeline. Returns the queue, the waiting list and the held list."""
    audit = [] if audit is None else audit
    accounts, signals, stats = dedupe(accounts, signals)
    log(audit, "dedupe", **stats)
    by_account = {}
    for sig in signals:
        by_account.setdefault(sig["account_id"], []).append(sig)
    eligible, held = [], []
    for acct in accounts:
        score, reasons, counted = score_account(by_account.get(acct["id"], []), today, rules)
        problem = fit_problem(acct, rules)
        row = {"id": acct["id"], "account": acct["name"], "score": score, "reasons": reasons}
        if problem:
            held.append(dict(row, why=problem))
        elif score >= rules["act_threshold"]:
            play = pick_play(acct, counted, rules)
            eligible.append(dict(row, **play)) if play else held.append(dict(row, why="held: no play matches"))
        else:
            row["why"] = "below threshold"
            held.append(row)
    eligible.sort(key=lambda r: (-r["score"], r["id"]))
    queue, waiting = eligible[:rules["daily_cap"]], eligible[rules["daily_cap"]:]
    for row in waiting:
        row["why"] = f"over the daily cap of {rules['daily_cap']}"
    log(audit, "score_and_route", scored=len(accounts), over_threshold=len(eligible),
        held_for_fit=sum(1 for h in held if h["why"].startswith("held")), queued=len(queue), waiting=len(waiting))
    return {"queue": queue, "waiting": waiting, "held": held, "ranked": eligible, "accounts": accounts, "signals": signals}


# ---------- 4. draft the first touch (template, or an LLM if you ask for it) ----------

def template_draft(item):
    first = item["owner"].split()[0]
    return f"Hi {item['account']} team,\n\n{item['message']}\n\nWould a short call next week help?\n\n{first}"


def check_draft(text, item, rules=RULES):
    """A draft has to be short, name the company, keep no blanks and avoid banned claims."""
    problems = []
    if len(text.split()) > rules["draft"]["max_words"]:
        problems.append(f"over {rules['draft']['max_words']} words")
    if item["account"] not in text:
        problems.append("does not name the company")
    if "{" in text or "}" in text:
        problems.append("unfilled placeholder")
    problems += [f"banned phrase: {p}" for p in rules["draft"]["banned_phrases"] if p.lower() in text.lower()]
    return problems


def call_claude(prompt, rules=RULES):
    key = os.environ["ANTHROPIC_API_KEY"]  # read at call time, never stored or logged
    body = json.dumps({"model": rules["draft"]["model"], "max_tokens": 300,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())["content"][0]["text"].strip()


def draft(item, rules=RULES, caller=None, audit=None, wait=1.0):
    """Template by default. With a caller, try the LLM, retry on errors, and fall back to the
    template if every try fails or the draft fails the check. Every outcome is logged."""
    audit = [] if audit is None else audit
    if caller is None:
        return template_draft(item), "template"
    prompt = (f"Write a first-touch {item['channel']} from {item['owner']} to {item['account']}. "
              f"Under {rules['draft']['max_words']} words. Use only these facts: {item['message']} "
              f"Signals: {'; '.join(item['reasons'])}. Name {item['account']}. No claims beyond the facts.")
    for attempt in range(1, rules["draft"]["max_retries"] + 2):
        try:
            text = caller(prompt)
        except Exception as problem:  # network, rate limit, bad key
            log(audit, "draft_error", id=item["id"], attempt=attempt, error=type(problem).__name__)
            time.sleep(wait * attempt)
            continue
        problems = check_draft(text, item, rules)
        if not problems:
            return text, "llm"
        log(audit, "draft_failed_check", id=item["id"], attempt=attempt, problems=problems)
    log(audit, "draft_fallback", id=item["id"])
    return template_draft(item), "template (fallback)"


# ---------- 5. human approval and export ----------

def save_queue(result, audit, today, caller=None):
    OUTBOX.mkdir(exist_ok=True)
    items = []
    for row in result["queue"]:
        text, source = draft(row, caller=caller, audit=audit)
        items.append(dict(row, draft=text, draft_source=source, status="pending"))
    log(audit, "queued_for_approval", count=len(items))
    (OUTBOX / "queue.json").write_text(json.dumps({"days_after_data": today, "items": items}, indent=1) + "\n")
    write_audit(audit)
    return items


def write_audit(audit):
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    with open(OUTBOX / "audit.jsonl", "a", encoding="utf-8") as f:
        for entry in audit:
            f.write(json.dumps({"at": stamp, **entry}) + "\n")


def approve(queue, approve_ids, reject_ids, by, rules=RULES):
    """A person marks items. Approvals stop at the daily cap."""
    audit = []
    approved = sum(1 for i in queue["items"] if i["status"] == "approved")
    for item in queue["items"]:
        if item["id"] in reject_ids:
            item.update(status="rejected", decided_by=by)
            log(audit, "rejected", id=item["id"], by=by)
        elif item["id"] in approve_ids and item["status"] != "approved":
            if approved >= rules["daily_cap"]:
                log(audit, "cap_reached", id=item["id"], by=by)
                continue
            item.update(status="approved", decided_by=by)
            approved += 1
            log(audit, "approved", id=item["id"], by=by)
    known = {i["id"] for i in queue["items"]}
    for missing in sorted((approve_ids | reject_ids) - known):
        log(audit, "not_in_queue", id=missing, by=by)
    return audit


def export(queue):
    rows = [i for i in queue["items"] if i["status"] == "approved"]
    with open(OUTBOX / "crm_ready.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["account_id", "account", "play", "owner", "channel", "score", "approved_by", "draft"])
        for i in rows:
            w.writerow([i["id"], i["account"], i["play"], i["owner"], i["channel"], i["score"], i["decided_by"], i["draft"]])
    return len(rows)


# ---------- 6. eval ----------

def precision_at(ranked_ids, labels, k=20, holdout=True):
    """Share of the top k accounts that a good rep would act on, held-out accounts only by default."""
    pool = [i for i in ranked_ids if i in labels and (int(i[1:]) % 2 == 1) == holdout]
    top = pool[:k]
    return sum(labels[i] for i in top) / len(top), top


def evaluate(today=0):
    accts, sigs, labels = load("accounts.json"), load("signals.json")["signals"], load("labels.json")["labels"]
    truth = {l["account_id"]: l["act"] for l in labels}
    result = plan(accts["accounts"], sigs, today)
    ranked = [r["id"] for r in result["ranked"]]
    counts = {}
    for s in result["signals"]:
        counts[s["account_id"]] = counts.get(s["account_id"], 0) + 1
    by_volume = sorted(counts, key=lambda i: (-counts[i], i))
    odd = [i for i in ranked if int(i[1:]) % 2 == 1]
    positives = [i for i, act in truth.items() if act and int(i[1:]) % 2 == 1]
    return {"holdout_over_threshold": len(odd), "holdout_precision_all": sum(truth[i] for i in odd) / len(odd),
            "holdout_recall": sum(1 for i in positives if i in ranked) / len(positives), "holdout_positives": len(positives),
            "rules_holdout": precision_at(ranked, truth)[0], "rules_tuning": precision_at(ranked, truth, holdout=False)[0],
            "volume_holdout": precision_at(by_volume, truth)[0],
            "misses": [i for i in precision_at(ranked, truth)[1] if not truth[i]]}


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    command, args = argv[1], argv[2:]
    accts = load("accounts.json")
    if command == "run":
        today = 0  # review on the day the sample data was pulled
        live = "--live" in args
        if live and not os.environ.get("ANTHROPIC_API_KEY"):
            sys.exit("--live needs ANTHROPIC_API_KEY in your environment. Without it, drafts use templates.")
        audit = []
        result = plan(accts["accounts"], load("signals.json")["signals"], today, audit=audit)
        items = save_queue(result, audit, today, caller=call_claude if live else None)
        print(f"{len(items)} accounts queued for approval, {len(result['waiting'])} waiting (daily cap), "
              f"{len(result['held'])} held or below threshold")
        for i in items:
            print(f"  {i['id']}  {i['score']:>5}  {i['play']:<20} {i['owner']:<11} {i['account']}")
        print("Nothing has gone to the CRM. Approve with: python3 signal_to_play.py approve <ids>")
    elif command == "approve":
        queue = json.loads((OUTBOX / "queue.json").read_text())
        by, ids, reject, bucket = "unnamed reviewer", set(), set(), None
        for i, arg in enumerate(args):
            if arg == "--by":
                by = args[i + 1]
            elif arg == "--reject":
                bucket = reject
            elif arg.startswith("A") and (i == 0 or args[i - 1] != "--by"):
                (bucket if bucket is not None else ids).add(arg)
        audit = approve(queue, ids, reject, by)
        (OUTBOX / "queue.json").write_text(json.dumps(queue, indent=1) + "\n")
        write_audit(audit)
        print(f"{sum(1 for e in audit if e['step'] == 'approved')} approved, "
              f"{sum(1 for e in audit if e['step'] == 'rejected')} rejected, "
              f"{sum(1 for e in audit if e['step'] == 'cap_reached')} stopped by the daily cap, "
              f"{sum(1 for e in audit if e['step'] == 'not_in_queue')} not in today's queue")
    elif command == "export":
        n = export(json.loads((OUTBOX / "queue.json").read_text()))
        print(f"Wrote outbox/crm_ready.csv with {n} approved accounts. Import it yourself; nothing was sent.")
    elif command == "eval":
        e = evaluate()
        print(f"Precision at top 20, held-out accounts:  rules {e['rules_holdout']:.0%}   "
              f"most signals first {e['volume_holdout']:.0%}")
        print(f"Precision at top 20, tuning accounts:    rules {e['rules_tuning']:.0%}")
        print(f"Held-out misses in the top 20: {', '.join(e['misses']) or 'none'}")
        print(f"All {e['holdout_over_threshold']} held-out accounts over the threshold: {e['holdout_precision_all']:.0%} precision, "
              f"{e['holdout_recall']:.0%} of the {e['holdout_positives']} worth acting on found")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
