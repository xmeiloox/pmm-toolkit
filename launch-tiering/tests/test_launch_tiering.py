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
import launch_tiering as lt  # noqa: E402

DATA = json.loads((ROOT / "examples/sample-quarter.json").read_text())
SIGNOFFS = json.loads((ROOT / "examples/signoffs.json").read_text())
PLAN = lt.plan(DATA, lt.RULES, SIGNOFFS)
BY_ID = {l["id"]: l for l in PLAN["launches"]}


def launch(**changes):
    base = {"id": "X", "name": "Test", "customer_impact": "few", "revenue_at_stake": 0, "risk": "low",
            "pricing_change": False, "date": "day 35", "depends_on": []}
    return dict(base, **changes)


# Tiering

def test_tiers_on_the_sample_quarter():
    assert {i: l["tier"] for i, l in BY_ID.items()} == {
        "L01": 1, "L02": 3, "L03": 1, "L04": 2, "L05": 3, "L06": 1, "L07": 2,
        "L08": 1, "L09": 2, "L10": 2, "L11": 3, "L12": 3, "L13": 2}


def test_score_adds_impact_revenue_and_risk():
    tier, score, why = lt.tier_launch(launch(customer_impact="all", revenue_at_stake=500000, risk="high"))
    assert (tier, score) == (1, 8)
    assert why == ["impact all +3", "revenue $500,000 +3", "risk high +2"]


def test_pricing_change_is_always_tier_1():
    assert lt.tier_launch(launch(pricing_change=True))[0] == 1


def test_high_risk_is_at_least_tier_2():
    tier, _, why = lt.tier_launch(launch(risk="high"))
    assert tier == 2 and why[-1] == "high-risk launches get at least tier 2"


def test_rules_are_editable_without_touching_code():
    rules = copy.deepcopy(lt.RULES)
    rules["tier_cutoffs"] = [[3, 1], [1, 2], [0, 3]]
    assert lt.tier_launch(launch(customer_impact="all"), rules)[0] == 1


# Calendar flags

def test_two_tier_1_launches_in_one_week_are_both_flagged():
    assert "Another tier 1 launch the same week: L03" in BY_ID["L01"]["flags"]
    assert "Another tier 1 launch the same week: L01" in BY_ID["L03"]["flags"]


def test_dependency_that_ships_later_is_flagged():
    assert BY_ID["L01"]["flags"][0] == "Depends on L02 (Help center sync API), which ships later on day 21"


def test_dependency_that_ships_earlier_is_fine():
    assert BY_ID["L08"]["flags"] == [] and BY_ID["L06"]["flags"] == []


def test_missing_dependency_is_flagged():
    assert BY_ID["L11"]["flags"] == ["Depends on L14, which is not on the calendar"]


def test_blackouts_respect_which_tiers_they_cover():
    assert BY_ID["L04"]["flags"][0].startswith("Lands in a blackout: Earnings quiet period")
    assert BY_ID["L07"]["flags"][0].startswith("Lands in a blackout: Customer conference week")
    assert BY_ID["L06"]["flags"] == []  # tier 1 is allowed on the conference stage
    assert BY_ID["L12"]["flags"][0].startswith("Lands in a blackout: Code freeze")


def test_launch_outside_the_quarter_is_flagged():
    assert BY_ID["L13"]["flags"] == ["Outside the sample quarter (day 97)"]


def test_totals():
    assert PLAN["tier_counts"] == {"1": 4, "2": 5, "3": 4}
    assert (PLAN["flag_count"], len(PLAN["flagged"])) == (8, 7)


def test_calendar_weeks_start_on_monday_and_cover_every_launch():
    weeks = PLAN["weeks"]
    assert weeks[0]["week_of"] == "week 1" and weeks[-1]["week_of"] == "week 15"
    assert sorted(i for w in weeks for i in w["launches"]) == sorted(BY_ID)
    assert next(w for w in weeks if w["week_of"] == "week 5")["blackouts"] == ["Earnings quiet period"]


# Checklists and sign-off

def test_checklist_size_follows_the_tier():
    assert [len(BY_ID[i]["checklist"]) for i in ("L01", "L04", "L02")] == [8, 5, 2]


def test_ready_only_when_every_signoff_is_in_and_nothing_is_flagged():
    assert BY_ID["L05"]["status"] == "READY" and BY_ID["L10"]["status"] == "READY"
    assert BY_ID["L06"]["status"] == "NOT SIGNED"
    assert BY_ID["L06"]["missing_signoffs"] == ["VP Marketing", "Support lead", "Analytics lead", "Product lead"]


def test_a_flag_beats_signoffs():
    signed = dict(SIGNOFFS, L12=["PMM", "Support lead"])
    assert {l["id"]: l["status"] for l in lt.plan(DATA, lt.RULES, signed)["launches"]}["L12"] == "FIX"


def test_moving_a_launch_clears_its_flag():
    data = copy.deepcopy(DATA)
    next(l for l in data["launches"] if l["id"] == "L03")["date"] = "day 7"
    moved = {l["id"]: l for l in lt.plan(data)["launches"]}
    assert moved["L03"]["flags"] == [] and len(moved["L01"]["flags"]) == 1


def test_exit_code():
    done = subprocess.run([sys.executable, "launch_tiering.py", "examples/sample-quarter.json"], cwd=ROOT, capture_output=True)
    assert done.returncode == 1


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_browser_version_gives_the_same_plan():
    script = ("const {plan}=require('./check.js'),fs=require('fs'),r=f=>JSON.parse(fs.readFileSync(f));"
              "console.log(JSON.stringify(plan(r('examples/sample-quarter.json'),r('rules.json'),r('examples/signoffs.json'))))")
    out = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == PLAN
