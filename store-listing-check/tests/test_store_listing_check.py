"""Run with: python3 -m pytest -q"""
import copy
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import store_listing_check as slc  # noqa: E402

CASES = json.loads((ROOT / "tests/cases.json").read_text(encoding="utf-8"))


def load(name):
    return json.loads((ROOT / "examples" / name).read_text(encoding="utf-8")) if name else None


CLEAN = load("listings-clean.json")
CLEAN_CAL = load("liveops-clean.json")


def listing(data, store, locale):
    return next(l for l in data["listings"] if l["store"] == store and l["locale"] == locale)


def checks(result):
    return [i["check"] for i in result["issues"]]


@pytest.mark.parametrize("case", CASES, ids=[f"{c['listings']}+{c['calendar']}" for c in CASES])
def test_each_example_matches_its_answer_key(case):
    result = slc.check(load(case["listings"]), load(case["calendar"]))
    assert dict(Counter(checks(result))) == case["counts"]
    assert result["verdict"] == case["verdict"]


def planted(change):
    data = copy.deepcopy(CLEAN)
    change(data)
    return checks(slc.check(data, CLEAN_CAL))


def test_title_one_character_over_is_blocked():
    def change(d):
        listing(d, "apple", "de-DE")["fields"]["title"] = "x" * 31
    assert planted(change) == ["too_long"]


def test_title_exactly_at_the_limit_passes():
    def change(d):
        listing(d, "apple", "de-DE")["fields"]["title"] = "x" * 30
    assert planted(change) == []


def test_japanese_counts_characters_not_bytes():
    def change(d):
        listing(d, "apple", "ja-JP")["fields"]["subtitle"] = "習" * 30
    assert planted(change) == []


def test_new_limit_in_json_is_used_without_code_changes():
    limits = copy.deepcopy(slc.LIMITS)
    limits["stores"]["google"]["short_description"] = 60
    result = slc.check(CLEAN, CLEAN_CAL, limits)
    assert [i["where"] for i in result["issues"]] == ["google en-US short_description", "google de-DE short_description"]


def test_duplicate_keyword_and_spaces_are_flagged():
    def change(d):
        listing(d, "apple", "en-US")["fields"]["keywords"] = "streak, mood,streak,habit tracker,routine"
    assert sorted(planted(change)) == ["keyword_duplicate", "keyword_spaces"]


def test_missing_target_keyword_is_flagged():
    def change(d):
        listing(d, "google", "de-DE")["target_keywords"].append("tagebuch")
    assert planted(change) == ["keyword_missing"]


def test_string_left_in_english_is_flagged_but_brand_name_is_not():
    def change(d):
        de = listing(d, "apple", "de-DE")["fields"]
        de["whats_new"] = listing(d, "apple", "en-US")["fields"]["whats_new"]
        de["promotional_text"] = "Sunvel Habits"
        listing(d, "apple", "en-US")["fields"]["promotional_text"] = "Sunvel Habits"
    assert planted(change) == ["untranslated"]


def test_unsourced_claims_block_and_sourced_ones_pass():
    def change(d):
        f = listing(d, "google", "en-US")["fields"]
        f["full_description"] += " The best routine app, 2 million users."
    assert planted(change) == ["claim_without_source", "claim_without_source"]
    assert "4.8 stars" in listing(CLEAN, "google", "en-US")["fields"]["full_description"]


def test_adding_a_source_clears_the_claim():
    data = load("listings.json")
    data["claims_sources"].append({"claim": "the #1 habit app for busy parents", "source": "Sample award page"})
    assert "claim_without_source" not in checks(slc.check(data))


def test_two_big_events_in_one_week_collide():
    cal = copy.deepcopy(CLEAN_CAL)
    cal["events"].append({"name": "Flash sale", "start": "day 86", "end": "day 87", "size": "big",
                          "needs_store_update": False})
    assert checks(slc.check(CLEAN, cal)) == ["big_events_collide"]


def test_small_events_never_collide():
    cal = copy.deepcopy(CLEAN_CAL)
    cal["events"].append({"name": "Badge", "start": "day 6", "end": "day 6", "size": "small",
                          "needs_store_update": False})
    assert checks(slc.check(CLEAN, cal)) == []


def test_update_too_early_does_not_count():
    cal = copy.deepcopy(CLEAN_CAL)
    cal["store_updates"][0]["date"] = "day -26"
    assert checks(slc.check(CLEAN, cal)) == ["event_without_store_update"]


@pytest.mark.parametrize("pair,code", [
    (("listings.json", "liveops.json"), 2),
    (("listings-clean.json", "liveops-clean.json"), 0),
])
def test_exit_code_can_stop_a_release(pair, code):
    done = subprocess.run([sys.executable, "store_listing_check.py", *[f"examples/{p}" for p in pair]],
                          cwd=ROOT, capture_output=True)
    assert done.returncode == code


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
@pytest.mark.parametrize("case", CASES, ids=[f"{c['listings']}+{c['calendar']}" for c in CASES])
def test_browser_version_gives_the_same_answers(case):
    script = ("const {checkStore}=require('./check.js'),fs=require('fs'),j=f=>JSON.parse(fs.readFileSync(f,'utf8'));"
              "const c=process.argv[2]!=='none'?j('examples/'+process.argv[2]):null;"
              "console.log(JSON.stringify(checkStore(j('examples/'+process.argv[1]),c,j('limits.json'))))")
    out = subprocess.run(["node", "-e", script, case["listings"], case["calendar"] or "none"],
                         cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == slc.check(load(case["listings"]), load(case["calendar"]))
