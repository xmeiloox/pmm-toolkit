"""Run with: python3 -m pytest"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import themes  # noqa: E402
from themes import RULES, evaluate, place_all, rule_place, summarize  # noqa: E402

DEALS = json.loads((ROOT / "examples/deals.json").read_text(encoding="utf-8"))["deals"]
HELDOUT = json.loads((ROOT / "eval/heldout.json").read_text(encoding="utf-8"))


def test_sample_has_60_deals_and_42_losses():
    assert (len(DEALS), sum(d["outcome"] == "loss" for d in DEALS)) == (60, 42)


def test_rules_place_35_and_six_go_to_a_person():
    summary = summarize(DEALS, place_all(DEALS))
    assert summary["stages"] == {"rules": 35, "similar": 1, "llm": 0, "person": 6}


def test_themes_under_five_deals_are_unsure():
    summary = summarize(DEALS, place_all(DEALS))
    got = {t["theme"]: (t["deals"], t["status"]) for t in summary["themes"]}
    assert got == {"Price": (10, "OK"), "Missing feature": (7, "OK"), "Security review": (7, "OK"),
                   "Implementation effort": (5, "OK"), "No decision": (4, "UNSURE"), "Champion left": (3, "UNSURE")}


def test_security_losses_cluster_in_enterprise():
    security = next(t for t in summarize(DEALS, place_all(DEALS))["themes"] if t["theme"] == "Security review")
    assert security["by_segment"]["Enterprise"] == 6
    assert security["strong_cells"] == ["Enterprise", "over $100K"]


def test_rules_agree_with_the_generator_on_every_note_they_place():
    truth = {d["id"]: d["sample_truth"] for d in DEALS}
    placed = [r for r in place_all(DEALS, "off") if r["theme"]]
    assert len(placed) == 35 and all(r["theme"] == truth[r["id"]] for r in placed)


def test_heldout_eval_agreement():
    result = evaluate(HELDOUT, "similar", DEALS)
    assert (result["rules"], result["similar"]) == ({"placed": 14, "agree": 14}, {"placed": 1, "agree": 1})
    assert (result["agree"], result["person"], result["misses"]) == (15, 9, [])


def test_field_and_note_that_disagree_go_to_a_person():
    theme, _, why = rule_place({"note": "Stuck in security review.", "crm_loss_reason": "Price"})
    assert theme is None and why == "note says Security review, CRM field says Price"


def test_crm_field_breaks_a_keyword_tie():
    assert rule_place({"note": "Security signed off, then the CFO cut the budget line.", "crm_loss_reason": "Price"})[0] == "Price"


def test_model_pass_sends_low_confidence_to_a_person():
    answers = {"D012": ("Missing feature", 0.9), "D016": ("Implementation effort", 0.4)}
    rows = place_all(DEALS, "llm", ask=lambda row, rules: answers.get(row["id"], (None, 0.0)))
    by_id = {r["id"]: r for r in rows}
    assert (by_id["D012"]["stage"], by_id["D012"]["theme"]) == ("llm", "Missing feature")
    assert by_id["D016"]["stage"] == "person"


def test_model_pass_needs_a_key_from_the_environment(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        themes.llm_place({"note": "x"})


def test_no_key_is_stored_in_the_repo():
    marker = "sk-" + "ant-"
    for path in ROOT.rglob("*"):
        if path.is_file() and path.suffix in (".py", ".js", ".json", ".md", ".html") and ".pytest_cache" not in path.parts:
            assert marker not in path.read_text(encoding="utf-8"), path


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_browser_version_gives_the_same_answers():
    script = ("const w=require('./check.js'),fs=require('fs');const r=JSON.parse(fs.readFileSync('rules.json'));"
              "const d=JSON.parse(fs.readFileSync('examples/deals.json')).deals,h=JSON.parse(fs.readFileSync('eval/heldout.json'));"
              "console.log(JSON.stringify({off:w.summarize(d,w.placeAll(d,'off',r),r),sim:w.summarize(d,w.placeAll(d,'similar',r),r),"
              "ev:w.evaluate(h,'similar',d,r)}))")
    out = json.loads(subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    assert out["off"] == summarize(DEALS, place_all(DEALS, "off"))
    assert out["sim"] == summarize(DEALS, place_all(DEALS, "similar"))
    assert out["ev"] == evaluate(HELDOUT, "similar", DEALS)
