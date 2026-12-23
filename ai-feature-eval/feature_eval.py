"""Does the evidence support what marketing says about an AI feature?

    python3 feature_eval.py examples
    python3 feature_eval.py examples --json

Scores recorded outputs from two versions of a feature against a test set and a rubric, checks the scorer
against a person's grades, looks for regressions between versions, and gives each marketing claim in
claims.json a verdict: SUPPORTED, NOT SUPPORTED or UNSURE, with wording the evidence does support.
No AI and nothing to install. Exits with 1 when a claim is NOT SUPPORTED or a must-pass ticket regressed.
"""
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
NUMBER = r"\d+(?:[.,]\d+)*"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def r4(x):
    """Round half up the same way check.js does, so both give identical numbers."""
    return math.floor(x * 1e4 + 0.5) / 1e4


def pct(x):
    return f"{math.floor(x * 100 + 0.5)}%"


# ---------- Scoring one output (plain rules) ----------

def score(case, output, rubric):
    """Pass only if every key fact is covered, no number is made up and the summary fits the word limit."""
    summary = output["summary"]
    text = summary.lower()
    reasons = [f"missing: {fact[0]}" for fact in case["key_facts"] if not any(p.lower() in text for p in fact)]
    in_ticket = set(re.findall(NUMBER, case["ticket"]))
    reasons += [f"invented number: {n}" for n in re.findall(NUMBER, summary) if n not in in_ticket]
    words = len(summary.split())
    if words > rubric["max_words"]:
        reasons.append(f"too long: {words} words")
    return {"pass": not reasons, "reasons": reasons, "invented": any(r.startswith("invented") for r in reasons)}


def score_all(cases, outputs, rubric):
    return {c["id"]: score(c, outputs[c["id"]], rubric) for c in cases}


# ---------- Statistics (plain math, no libraries) ----------

def wilson(k, n, z):
    """95% range for a pass rate. Wide when n is small, which is the point."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def sign_test(wins, losses):
    """Exact two-sided McNemar test on the tickets where the two versions disagree."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(wins, losses) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def kappa(pairs):
    """Cohen's kappa between the scorer and a person: agreement beyond what chance would give."""
    n = len(pairs)
    agree = sum(1 for a, b in pairs if a == b) / n
    yes_a, yes_b = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
    chance = yes_a * yes_b + (1 - yes_a) * (1 - yes_b)
    return agree, (agree - chance) / (1 - chance) if chance < 1 else 1.0


def p95(values):
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


# ---------- The report ----------

def rate(ids, scores):
    passed = sum(1 for i in ids if scores[i]["pass"])
    return {"passed": passed, "total": len(ids), "rate": r4(passed / len(ids)) if ids else 0.0}


def judge(claim, ctx):
    """Turn one marketing claim into a verdict, the evidence behind it and wording the evidence supports."""
    z, metric = ctx["rubric"]["confidence_z"], claim["metric"]
    held = [c for c in ctx["heldout"] if all(c.get(k) == v for k, v in claim.get("subset", {}).items())]
    ids = [c["id"] for c in held]
    v2 = ctx["scores"]["v2"]
    if metric == "pass_rate":
        k = sum(1 for i in ids if v2[i]["pass"])
        n, threshold = len(ids), claim["threshold"]
        low, high = wilson(k, n, z)
        verdict = "SUPPORTED" if low >= threshold else "NOT SUPPORTED" if high < threshold else "UNSURE"
        note = ""
        if verdict == "SUPPORTED" and not ctx["agreement"]["trusted"]:
            verdict, note = "UNSURE", " The scorer doesn't agree with the person's grades closely enough to trust it."
        where = " Spanish" if claim.get("subset", {}).get("lang") == "es" else ""
        evidence = (f"{k} of {n}{where} held-out tickets passed ({pct(k / n)}). The 95% range is {pct(low)} to {pct(high)}, "
                    f"against the {pct(threshold)} the claim needs.{note}")
        honest = f"In testing, Recap got the key facts right in {k} of {n}{where} support tickets."
        if verdict == "UNSURE" and n < 10:
            honest += " That's too few tickets to promise more."
        return verdict, evidence, honest, {"k": k, "n": n, "low": r4(low), "high": r4(high)}
    if metric == "latency_p95":
        times = [ctx["outputs"]["v2"][i]["latency_ms"] for i in ids]
        value, worst = p95(times), max(times)
        verdict = "SUPPORTED" if value <= claim["threshold"] else "NOT SUPPORTED"
        evidence = f"95% of {len(times)} held-out summaries took {value} ms or less. The slowest took {worst} ms."
        honest = f"95% of summaries arrive within {math.floor(value / 100 + 0.5) / 10:.1f} seconds in testing."
        return verdict, evidence, honest, {"p95_ms": value, "max_ms": worst}
    if metric == "zero_invented":
        bad = [i for i in ids if v2[i]["invented"]]
        if bad:
            evidence = f"{len(bad)} of {len(ids)} held-out summaries added a number that wasn't in the ticket ({', '.join(bad)})."
            honest = "Recap writes from the ticket, and the agent should check numbers before acting on them."
            return "NOT SUPPORTED", evidence, honest, {"invented": len(bad), "n": len(ids)}
        evidence = (f"No made-up numbers in {len(ids)} held-out summaries. With that many tests the true rate could "
                    f"still be as high as {pct(3 / len(ids))}, and the scorer only catches made-up numbers.")
        return "UNSURE", evidence, f"We saw no made-up numbers in {len(ids)} test tickets.", {"invented": 0, "n": len(ids)}
    if metric == "better_than":
        old = ctx["scores"][claim["baseline"]]
        wins = sum(1 for i in ids if v2[i]["pass"] and not old[i]["pass"])
        losses = sum(1 for i in ids if old[i]["pass"] and not v2[i]["pass"])
        a, b, p = sum(old[i]["pass"] for i in ids), sum(v2[i]["pass"] for i in ids), sign_test(wins, losses)
        significant = p < ctx["rubric"]["significance"]
        verdict = "UNSURE" if not significant else "SUPPORTED" if wins > losses else "NOT SUPPORTED"
        evidence = (f"Old version {a} of {len(ids)}, new version {b} of {len(ids)}. The new one fixed {wins} tickets and "
                    f"broke {losses}. Chance of a gap this size by luck: {r4(p):.4f}.")
        honest = f"The new Recap got {b} of {len(ids)} test tickets right, up from {a}."
        return verdict, evidence, honest, {"old": a, "new": b, "wins": wins, "losses": losses, "p": r4(p)}
    return ("UNSURE", "This eval doesn't measure it.", f"Don't make this claim until there is {claim['needs']}.", {})


def evaluate(folder, rubric=None, claims=None):
    folder = Path(folder)
    rubric = rubric or load(ROOT / "rubric.json")
    claims = claims or load(ROOT / "claims.json")
    cases = load(folder / "test_set.json")
    outputs = {v: load(folder / f"outputs_{v}.json") for v in ("v1", "v2")}
    scores = {v: score_all(cases, outputs[v], rubric) for v in outputs}
    split = {s: [c for c in cases if c["split"] == s] for s in ("dev", "heldout")}

    human = load(folder / "hand_labels.json")
    graded = sorted(human["labels"])
    pairs = [(scores[human["version"]][i]["pass"], human["labels"][i] == "pass") for i in graded]
    raw, k = kappa(pairs)
    agreement = {"n": len(pairs), "agree": sum(a == b for a, b in pairs), "raw": r4(raw), "kappa": r4(k),
                 "trusted": k >= rubric["min_kappa"], "min_kappa": rubric["min_kappa"],
                 "disagreements": [{"id": i, "scorer": "pass" if a else "fail", "person": "pass" if b else "fail"}
                                   for i, (a, b) in zip(graded, pairs) if a != b]}

    broke = [c["id"] for c in cases if scores["v1"][c["id"]]["pass"] and not scores["v2"][c["id"]]["pass"]]
    must = [i for i in broke if next(c for c in cases if c["id"] == i)["must_pass"]]
    regressions = {"cases": broke, "must_pass": must, "verdict": "FAIL" if must else "PASS",
                   "detail": {i: scores["v2"][i]["reasons"] for i in broke}}

    ctx = {"rubric": rubric, "scores": scores, "outputs": outputs, "heldout": split["heldout"], "agreement": agreement}
    judged = []
    for claim in claims:
        verdict, evidence, honest, numbers = judge(claim, ctx)
        judged.append({"id": claim["id"], "text": claim["text"], "verdict": verdict, "evidence": evidence,
                       "honest": honest, "numbers": numbers})
    return {
        "rates": {v: {s: rate([c["id"] for c in split[s]], scores[v]) for s in split} for v in scores},
        "agreement": agreement, "regressions": regressions, "claims": judged,
        "cases": [{"id": c["id"], "split": c["split"], "lang": c["lang"], "must_pass": c["must_pass"],
                   "v1": scores["v1"][c["id"]], "v2": scores["v2"][c["id"]]} for c in cases],
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        sys.exit(__doc__)
    report = evaluate(argv[0])
    if "--json" in argv:
        print(json.dumps(report, indent=1))
    else:
        for v, splits in report["rates"].items():
            print(f"{v}: dev {splits['dev']['passed']}/{splits['dev']['total']}, "
                  f"held-out {splits['heldout']['passed']}/{splits['heldout']['total']}")
        a = report["agreement"]
        print(f"Scorer vs person: agree on {a['agree']} of {a['n']}, kappa {a['kappa']} "
              f"({'trusted' if a['trusted'] else 'not trusted'}, needs {a['min_kappa']})")
        g = report["regressions"]
        print(f"Regressions v1 to v2: {len(g['cases'])} ({', '.join(g['cases']) or 'none'}); "
              f"must-pass: {', '.join(g['must_pass']) or 'none'} -> {g['verdict']}")
        print()
        for c in report["claims"]:
            print(f"{c['verdict']:<14}{c['text']}\n{'':14}{c['evidence']}\n{'':14}Say instead: {c['honest']}\n")
        counts = {v: sum(c["verdict"] == v for c in report["claims"]) for v in ("SUPPORTED", "NOT SUPPORTED", "UNSURE")}
        print(", ".join(f"{n} {v}" for v, n in counts.items()))
    failed = any(c["verdict"] == "NOT SUPPORTED" for c in report["claims"]) or report["regressions"]["must_pass"]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
