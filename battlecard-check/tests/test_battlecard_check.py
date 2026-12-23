"""Run with: python3 -m pytest"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from battlecard_check import check, load_card, parse_check, parse_markdown, score_planted  # noqa: E402

TODAY = 0  # the review day: 5 days after the pricing page was saved
SNAPSHOT = json.loads((ROOT / "examples/snapshots/trackvale.json").read_text(encoding="utf-8"))
KEY = json.loads((ROOT / "tests/planted.json").read_text(encoding="utf-8"))
CARD = str(ROOT / "examples/trackvale.md")
FIXED = str(ROOT / "examples/trackvale-fixed.json")


def test_planted_card_is_blocked_with_score_43():
    report = check(load_card(CARD), SNAPSHOT, TODAY)
    assert (report["verdict"], report["score"], report["good"], report["claims"]) == ("BLOCK", 43, 6, 14)
    assert len(report["issues"]) == 14


def test_every_planted_problem_is_caught_with_no_false_alarms():
    score = score_planted(check(load_card(CARD), SNAPSHOT, TODAY), KEY)
    assert (score["caught"], score["planted"], score["false_alarms"]) == (14, 14, 0)


def test_contradictions_come_first_and_name_the_snapshot_value():
    issues = check(load_card(CARD), SNAPSHOT, TODAY)["issues"]
    assert [i["id"] for i in issues[:3]] == ["C3", "C5", "C10"]
    assert "the saved snapshot shows $99" in issues[0]["detail"]


def test_fixed_card_ships_at_100():
    report = check(load_card(FIXED), SNAPSHOT, TODAY)
    assert (report["verdict"], report["score"], report["issues"]) == ("SHIP", 100, [])


def test_claims_go_stale_as_time_passes():
    later = check(load_card(FIXED), dict(SNAPSHOT, captured="today+71"), 76)
    assert later["verdict"] == "FIX"
    assert {i["id"] for i in later["issues"] if i["kind"] == "stale"} == {"C6", "C9", "C13"}


def test_old_snapshot_means_nothing_is_marked_contradicted():
    report = check(load_card(CARD), SNAPSHOT, 43)
    assert not [i for i in report["issues"] if i["kind"] == "contradicted"]
    assert any(i["kind"] == "unchecked" and "snapshot is 48 days old" in i["detail"] for i in report["issues"])


def test_plan_missing_from_snapshot_goes_to_a_person():
    card = {"competitor": "Trackvale", "themes": [], "claims": [
        {"id": "X1", "text": "Starter is $5.", "source": "page", "date": TODAY,
         "check": parse_check("price Starter = 5")}]}
    issue = check(card, SNAPSHOT, TODAY)["issues"][0]
    assert (issue["kind"], issue["action"]) == ("unchecked", "A person checks this by hand")


def test_check_syntax():
    assert parse_check("feature time tracking = no") == {"kind": "feature", "plan": None, "feature": "time tracking", "value": False}
    assert parse_check("limit Pro seats = unlimited")["value"] is None
    assert parse_check("") is None
    with pytest.raises(ValueError):
        parse_check("vibes Pro = good")


def test_markdown_and_json_formats_read_the_same():
    md = "Competitor: L\n## Claims\n- A1: Pro is $39. | source: page | date: 5 days ago | check: price Pro = 39\n## Win themes\n- Cheap: A1\n"
    as_json = {"competitor": "L", "claims": [{"id": "A1", "text": "Pro is $39.", "source": "page", "date": "5 days ago",
                                               "check": {"kind": "price", "plan": "Pro", "value": 39.0}}],
               "themes": [{"name": "Cheap", "proof": ["A1"]}]}
    assert parse_markdown(md) == as_json


def test_tool_never_edits_the_card():
    before = hashlib.sha256(Path(CARD).read_bytes()).hexdigest()
    subprocess.run([sys.executable, "battlecard_check.py", CARD, "examples/snapshots/trackvale.json", "--today", "+5"],
                   cwd=ROOT, capture_output=True)
    assert hashlib.sha256(Path(CARD).read_bytes()).hexdigest() == before


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_browser_version_gives_the_same_answers():
    script = ("const {checkCard,loadCard,scorePlanted}=require('./check.js'),fs=require('fs');"
              "const r=JSON.parse(fs.readFileSync('rules.json')),s=JSON.parse(fs.readFileSync('examples/snapshots/trackvale.json'));"
              "const a=checkCard(loadCard(fs.readFileSync('examples/trackvale.md','utf8'),false),s,0,r);"
              "const b=checkCard(loadCard(fs.readFileSync('examples/trackvale-fixed.json','utf8'),true),s,0,r);"
              "console.log(JSON.stringify({a,b,p:scorePlanted(a,JSON.parse(fs.readFileSync('tests/planted.json')))}))")
    out = json.loads(subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    planted = check(load_card(CARD), SNAPSHOT, TODAY)
    assert out["a"] == planted
    assert out["b"] == check(load_card(FIXED), SNAPSHOT, TODAY)
    assert out["p"] == score_planted(planted, KEY)


def test_exit_code_tells_a_build_whether_to_stop():
    for card, code in ((CARD, 1), (FIXED, 0)):
        done = subprocess.run([sys.executable, "battlecard_check.py", card, "examples/snapshots/trackvale.json",
                               "--today", "+5"], cwd=ROOT, capture_output=True)
        assert done.returncode == code


def test_relative_days_read_the_same_in_every_form():
    from battlecard_check import day_number
    assert day_number("5 days ago") == day_number("today-5") == -5
    assert day_number("1 day ago") == -1 and day_number("today") == 0 and day_number("today+3") == 3 and day_number(7) == 7
