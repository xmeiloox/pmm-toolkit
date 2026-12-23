"""Run with: python3 -m pytest"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pricing_check import RULES, apply_changes, check, fits, run_planted, van_westendorp  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


SURVEY = load("examples/survey.json")
PLANTED = load("tests/planted/cases.json")
BASE = load(PLANTED["base"])


def test_sample_survey_is_about_200_people():
    assert len(SURVEY["responses"]) == 202


def test_original_page_is_blocked_for_three_reasons():
    report = check(load("examples/planmoor.json"), SURVEY)
    assert report["verdict"] == "BLOCK"
    assert report["reasons"] == [
        "Business at $149 is above what buyers accept ($78 to $108)",
        "Starter is enough for 57% of Team buyers; fences that barely pull: seats",
        "Team to Business costs 3.04x more, but buyers value it 1.83x more",
    ]


def test_revised_page_ships():
    report = check(load("examples/planmoor-fixed.json"), SURVEY)
    assert report["verdict"] == "SHIP"
    assert [t["range"] for t in report["tiers"][1:]] == [
        {"low": 18, "best": 20, "high": 25},
        {"low": 41, "best": 48, "high": 57},
        {"low": 78, "best": 88, "high": 108},
    ]


def test_planted_leaks_are_all_caught_with_no_false_alarms():
    score = run_planted(PLANTED, BASE, SURVEY)
    assert (score["caught"], score["planted"], score["false_alarms"]) == (9, 9, 0)


def test_thin_survey_makes_the_verdict_unsure():
    few = {"responses": [r for r in SURVEY["responses"] if r["tier"] != "Business"]
           + [r for r in SURVEY["responses"] if r["tier"] == "Business"][:12]}
    report = check(load("examples/planmoor-fixed.json"), few)
    assert report["verdict"] == "UNSURE"
    assert report["reasons"] == ["Business: only 12 survey answers, need 30"]


def test_price_below_range_is_a_fix():
    cheap = apply_changes(BASE, [])
    cheap["tiers"][3]["price"] = 60
    report = check(cheap, SURVEY)
    assert report["verdict"] == "FIX"
    assert "Business at $60 is below the range buyers trust ($78 to $108)" in report["reasons"]


def test_range_on_a_four_person_sample_worked_by_hand():
    # At $18 one person still calls it too cheap and one calls it expensive: low end.
    # At $21 nobody calls it too cheap or too expensive: best price.
    # At $22 one calls it too expensive and one still calls it cheap: high end.
    prices = [{"too_cheap": 10, "cheap": 15, "expensive": 25, "too_expensive": 30},
              {"too_cheap": 20, "cheap": 25, "expensive": 35, "too_expensive": 45},
              {"too_cheap": 5, "cheap": 10, "expensive": 18, "too_expensive": 22},
              {"too_cheap": 15, "cheap": 20, "expensive": 30, "too_expensive": 40}]
    assert van_westendorp(prices) == {"low": 18, "best": 21, "high": 22}


def test_unlimited_limit_fits_any_need():
    tier = {"limits": {"seats": None}, "features": ["sso"]}
    assert fits({"seats": 900, "features": ["sso"]}, tier)
    assert not fits({"seats": 1, "features": ["audit log"]}, tier)


def test_rules_file_drives_the_leak_threshold():
    strict = dict(RULES, leak_fix=0.99, leak_block=1.01)
    assert check(load("examples/planmoor.json"), SURVEY, strict)["leaks"] == []


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_browser_version_gives_the_same_answers():
    script = ("const {checkPricing,runPlanted}=require('./check.js'),fs=require('fs');"
              "const read=(f)=>JSON.parse(fs.readFileSync(f,'utf8'));const r=read('rules.json'),s=read('examples/survey.json');"
              "const p=read('tests/planted/cases.json');"
              "console.log(JSON.stringify({a:checkPricing(read('examples/planmoor.json'),s,r),"
              "b:checkPricing(read('examples/planmoor-fixed.json'),s,r),c:runPlanted(p,read(p.base),s,r)}))")
    out = json.loads(subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    assert out["a"] == check(load("examples/planmoor.json"), SURVEY)
    assert out["b"] == check(load("examples/planmoor-fixed.json"), SURVEY)
    assert out["c"] == run_planted(PLANTED, BASE, SURVEY)


def test_exit_code_tells_a_build_whether_to_stop():
    for plan, code in (("examples/planmoor.json", 1), ("examples/planmoor-fixed.json", 0)):
        done = subprocess.run([sys.executable, "pricing_check.py", plan, "examples/survey.json"],
                              cwd=ROOT, capture_output=True)
        assert done.returncode == code
