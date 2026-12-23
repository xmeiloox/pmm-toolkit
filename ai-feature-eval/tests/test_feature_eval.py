"""Run with: python3 -m pytest -q"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import feature_eval as fe  # noqa: E402

RUBRIC = fe.load(ROOT / "rubric.json")
REPORT = fe.evaluate(ROOT / "examples")
VERDICTS = {c["id"]: c["verdict"] for c in REPORT["claims"]}
CASE = {"ticket": "Order 48200 arrived broken. I paid $19.00 and want a refund.",
        "key_facts": [["48200"], ["refund"], ["$19.00"]]}


# Scoring one output

def test_a_correct_summary_passes():
    assert fe.score(CASE, {"summary": "Order 48200 broken, paid $19.00, wants a refund."}, RUBRIC)["pass"]


def test_a_missing_fact_fails():
    assert fe.score(CASE, {"summary": "Order 48200 broken, paid $19.00."}, RUBRIC)["reasons"] == ["missing: refund"]


def test_a_made_up_number_fails_even_when_every_fact_is_there():
    result = fe.score(CASE, {"summary": "Order 48200 broken, paid $19.00 of $24.00, wants a refund."}, RUBRIC)
    assert result["reasons"] == ["invented number: 24.00"] and result["invented"]


def test_numbers_match_whole_not_as_part_of_a_longer_number():
    case = dict(CASE, ticket="Order 48213, paid $19.00, wants a refund. Also order 48200.")
    assert fe.score(case, {"summary": "Order 13 wants a refund of $19.00, order 48200."}, RUBRIC)["reasons"] == [
        "invented number: 13"]


def test_word_limit():
    long = "Order 48200 $19.00 refund " + "word " * 30
    assert fe.score(CASE, {"summary": long}, RUBRIC)["reasons"] == ["too long: 34 words"]


# The statistics

def test_wilson_range_is_wide_for_small_samples():
    low, high = fe.wilson(4, 6, 1.96)
    assert round(low, 2) == 0.30 and round(high, 2) == 0.90
    low, high = fe.wilson(40, 60, 1.96)
    assert high - low < 0.25


def test_sign_test_known_values():
    assert fe.sign_test(9, 2) == pytest.approx(0.0654, abs=1e-4)
    assert fe.sign_test(9, 1) == pytest.approx(0.0215, abs=1e-4)
    assert fe.sign_test(0, 0) == 1.0


def test_kappa_known_values():
    assert fe.kappa([(True, True), (False, False)] * 5) == (1.0, 1.0)
    agree, k = fe.kappa([(True, True), (True, False), (False, True), (False, False)])
    assert agree == 0.5 and k == 0.0


# The sample report

def test_held_out_is_lower_than_dev_for_v2():
    rates = REPORT["rates"]["v2"]
    assert (rates["dev"]["passed"], rates["dev"]["total"]) == (14, 16)
    assert (rates["heldout"]["passed"], rates["heldout"]["total"]) == (18, 24)


def test_verdicts_on_the_sample_claims():
    assert VERDICTS == {"C1": "NOT SUPPORTED", "C2": "SUPPORTED", "C3": "SUPPORTED", "C4": "NOT SUPPORTED",
                        "C5": "UNSURE", "C6": "UNSURE", "C7": "UNSURE"}


def test_scorer_agreement_with_the_hand_labels():
    a = REPORT["agreement"]
    assert (a["agree"], a["n"], a["kappa"], a["trusted"]) == (17, 20, 0.625, True)
    assert {d["id"] for d in a["disagreements"]} == {"H09", "H12", "H21"}


def test_untrusted_scorer_turns_supported_into_unsure():
    report = fe.evaluate(ROOT / "examples", rubric=dict(RUBRIC, min_kappa=0.8))
    assert {c["id"]: c["verdict"] for c in report["claims"]}["C2"] == "UNSURE"


def test_regression_on_a_must_pass_ticket_fails_the_release():
    g = REPORT["regressions"]
    assert g["cases"] == ["D10", "H05", "H09"] and g["must_pass"] == ["H05"] and g["verdict"] == "FAIL"


def test_every_claim_gets_honest_wording():
    assert all(c["honest"] and c["evidence"] for c in REPORT["claims"])


def test_unmeasured_claim_is_unsure_and_says_what_would_measure_it():
    c7 = next(c for c in REPORT["claims"] if c["id"] == "C7")
    assert c7["verdict"] == "UNSURE" and "timed study" in c7["honest"]


def test_zero_invented_can_never_be_supported():
    claim = {"id": "X", "text": "Never invents.", "metric": "zero_invented"}
    ctx = {"rubric": RUBRIC, "heldout": [{"id": "A", "lang": "en"}],
           "scores": {"v2": {"A": {"pass": True, "invented": False}}}, "agreement": {"trusted": True}}
    assert fe.judge(claim, ctx)[0] == "UNSURE"


def test_sample_data_rebuilds_identically(tmp_path):
    shutil.copy(ROOT / "examples/build_sample.py", tmp_path)
    subprocess.run([sys.executable, str(tmp_path / "build_sample.py")], check=True)
    for name in ("test_set.json", "outputs_v1.json", "outputs_v2.json", "hand_labels.json"):
        assert (tmp_path / name).read_text() == (ROOT / "examples" / name).read_text()


def test_exit_code_stops_a_build_when_a_claim_fails():
    done = subprocess.run([sys.executable, "feature_eval.py", "examples"], cwd=ROOT, capture_output=True)
    assert done.returncode == 1


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_browser_version_gives_the_same_report():
    script = ("const {evaluate}=require('./check.js'),fs=require('fs'),r=f=>JSON.parse(fs.readFileSync(f));const d={};"
              "for(const n of ['test_set','outputs_v1','outputs_v2','hand_labels'])d[n]=r('examples/'+n+'.json');"
              "console.log(JSON.stringify(evaluate(d,r('rubric.json'),r('claims.json'))))")
    out = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == REPORT
