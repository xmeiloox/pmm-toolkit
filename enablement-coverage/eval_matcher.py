"""Precision and recall of the phrase matcher on sample-labeled lines.

    python3 eval_matcher.py            # rules only, offline
    python3 eval_matcher.py --llm      # rules, then the model on lines the rules missed (needs ANTHROPIC_API_KEY)

Scores dev lines (the ones the phrases were written against) and held-out lines (written
later, never used to tune) separately, so you can see how much the rules overfit.
"""
import json
import sys
from pathlib import Path

from coverage import RULES, llm_classifier, rep_value_prop, rule_match

ROOT = Path(__file__).parent
HOUSE = json.loads((ROOT / "examples/message_house.json").read_text(encoding="utf-8"))
LABELS = json.loads((ROOT / "tests/labeled.json").read_text(encoding="utf-8"))


def predict(speaker, text, llm=None, rules=RULES):
    """Returns (label or None, routed_to_person)."""
    hit = rule_match(text, HOUSE["objections"]) if speaker == "buyer" else rep_value_prop(text, HOUSE)
    if hit or llm is None:
        return hit, False
    options = HOUSE["objections"] if speaker == "buyer" else HOUSE["value_props"]
    guess, conf = llm(text, "objection" if speaker == "buyer" else "value_prop", options)
    if guess and conf >= rules["llm"]["accept_at"]:
        return guess, False
    return None, bool(guess and conf >= rules["llm"]["review_at"])


def score(lines, llm=None):
    tp = fp = fn = review = 0
    misses = []
    for speaker, text, label in lines:
        got, to_person = predict(speaker, text, llm)
        review += to_person
        if got is None and label == "none":
            continue
        if got and got == label:
            tp += 1
        else:
            if got:
                fp += 1
            if label != "none":
                fn += 1
            if to_person:
                continue
            misses.append((label, got, text))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {"lines": len(lines), "precision": precision, "recall": recall, "tp": tp, "fp": fp, "fn": fn,
            "to_person": review, "misses": misses}


if __name__ == "__main__":
    llm = llm_classifier() if "--llm" in sys.argv else None
    if "--llm" in sys.argv and llm is None:
        sys.exit("Set ANTHROPIC_API_KEY to run the model pass. Without it this script scores the rules only.")
    for split in ("dev", "heldout"):
        s = score(LABELS[split], llm)
        print(f"{split}: {s['lines']} lines, precision {s['precision']:.0%} ({s['tp']}/{s['tp'] + s['fp']}), "
              f"recall {s['recall']:.0%} ({s['tp']}/{s['tp'] + s['fn']}), sent to a person {s['to_person']}")
        if split == "heldout":
            for label, got, text in s["misses"]:
                print(f"   expected {label}, got {got or 'none'}: {text}")
