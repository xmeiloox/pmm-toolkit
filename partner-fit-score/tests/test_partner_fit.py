"""Run with: python3 -m pytest -q"""
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import partner_fit as pf  # noqa: E402


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


PARTNERS = load("examples/partners.json")
APPROVALS = load("examples/approvals.json")
READY_FIRST = load("examples/weights-readiness-first.json")
KEY = load("tests/expected.json")


def tiers(result):
    return {row["name"]: row["tier"] for row in result["partners"]}


def row(result, name):
    return next(r for r in result["partners"] if r["name"] == name)


def test_default_weights_match_answer_key():
    assert tiers(pf.run(PARTNERS)) == KEY["default_weights"]


def test_changed_weights_in_json_match_answer_key():
    assert tiers(pf.run(PARTNERS, READY_FIRST)) == KEY["readiness_first_weights"]


def test_fragile_partners_match_answer_key():
    assert pf.run(PARTNERS)["needs_decision"] == KEY["fragile_with_default_weights"]


def test_score_worked_by_hand():
    # Tendripay: overlap capped at 100, fit 40+30+30, readiness 100, history 35+35.
    # 0.35*100 + 0.30*100 + 0.20*100 + 0.15*70 = 95.5
    assert row(pf.run(PARTNERS), "Tendripay")["total"] == 95.5


def test_readiness_gate_holds_a_high_scorer_out_of_tier_1():
    stack = row(pf.run(PARTNERS), "Oxmere CRM")
    assert stack["total"] >= 70 and stack["tier"] == "Tier 2"
    assert any("Score alone puts it in Tier 1" in line for line in stack["why"])


def test_product_fit_gate_holds_a_partner_with_no_integration_out_of_tier_2():
    yewcrest = row(pf.run(PARTNERS), "Yewcrest Reviews")
    assert yewcrest["total"] >= 50 and yewcrest["tier"] == "Tier 3"


def test_every_partner_gets_a_reason_and_a_plan():
    for r in pf.run(PARTNERS)["partners"]:
        assert r["why"][0].startswith("Scored ")
        assert r["plan"]["gets"]


def test_weights_do_not_need_to_add_up_to_one():
    doubled = copy.deepcopy(pf.CONFIG)
    doubled["weights"] = {f: w * 2 for f, w in doubled["weights"].items()}
    assert tiers(pf.run(PARTNERS, doubled)) == tiers(pf.run(PARTNERS))


def test_overlap_score_caps_at_100():
    big = copy.deepcopy(PARTNERS)
    big["partners"][0]["shared_customers"] = 4000
    assert row(pf.run(big), "Tendripay")["scores"]["customer_overlap"] == 100


def test_sensitivity_names_the_weight_that_flips_a_tier():
    sens = pf.run(PARTNERS)["sensitivity"]
    history_up = next(s for s in sens if s["change"] == "comarketing history weight 15% to 25%")
    assert {"name": "Wayfarrow", "from": "Tier 1", "to": "Tier 2"} in history_up["flips"]
    assert len(sens) == 8


def test_zero_step_means_nothing_is_fragile():
    flat = copy.deepcopy(pf.CONFIG)
    flat["sensitivity"]["step"] = 0
    result = pf.run(PARTNERS, flat)
    assert result["sensitivity"] == [] and result["verdict"] == "READY"


def test_person_decisions_close_every_open_call():
    result = pf.run(PARTNERS, approvals=APPROVALS)
    assert result["verdict"] == "READY"
    assert row(result, "Stockmere Inventory")["final_tier"] == "Not now"
    assert "Stockmere Inventory" in result["plan_by_tier"]["Not now"]["partners"]


def test_budget_follows_final_tiers():
    plan = pf.run(PARTNERS, approvals=APPROVALS)["plan_by_tier"]
    assert plan["Tier 1"]["mdf_total"] == 30000 and plan["Tier 2"]["mdf_total"] == 20000


def test_unknown_tier_in_a_decision_is_refused():
    bad = {"decisions": {"Wayfarrow": {"tier": "Platinum", "by": "x"}}}
    with pytest.raises(ValueError):
        pf.run(PARTNERS, approvals=bad)


@pytest.mark.parametrize("args,code", [([], 1), (["--approvals", "examples/approvals.json"], 0)])
def test_exit_code_says_whether_a_person_still_has_to_decide(args, code):
    done = subprocess.run([sys.executable, "partner_fit.py", "examples/partners.json", *args],
                          cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == code


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
@pytest.mark.parametrize("weights,approvals", [
    ("weights.json", None),
    ("examples/weights-readiness-first.json", None),
    ("weights.json", "examples/approvals.json"),
])
def test_browser_version_gives_the_same_answers(weights, approvals):
    script = ("const {scorePartners}=require('./check.js'),fs=require('fs'),j=f=>JSON.parse(fs.readFileSync(f));"
              "const a=process.argv[2]?j(process.argv[2]):null;"
              "console.log(JSON.stringify(scorePartners(j('examples/partners.json'),j(process.argv[1]),a)))")
    cmd = ["node", "-e", script, weights] + ([approvals] if approvals else [])
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True)
    config = load(weights)
    expected = pf.run(PARTNERS, config, load(approvals) if approvals else None)
    assert json.loads(out.stdout) == expected
