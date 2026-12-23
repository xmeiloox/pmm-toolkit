"""Run with: python3 -m pytest -q"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import release_notes_check as rnc  # noqa: E402

CASES = json.loads((ROOT / "tests/cases.json").read_text(encoding="utf-8"))
CHANGELOG = (ROOT / "examples/changelog.md").read_text(encoding="utf-8")
FIXED = (ROOT / "examples/notes-fixed.md").read_text(encoding="utf-8")


def example(name):
    return (ROOT / "examples" / name).read_text(encoding="utf-8")


def kinds(result):
    return [i["kind"] for i in result["issues"]]


@pytest.mark.parametrize("case", CASES, ids=[c["notes"] for c in CASES])
def test_each_example_matches_its_answer_key(case):
    result = rnc.check(CHANGELOG, example(case["notes"]))
    assert kinds(result) == case["kinds"]
    assert result["verdict"] == case["verdict"]


# One planted error at a time in otherwise clean notes. Each must be caught, and only it.
PLANTED = {
    "invented feature": (lambda t: t.replace("## Fixes\n", "## Fixes\n- Dark mode for the dashboard.\n"), ["invented"]),
    "unknown ref": (lambda t: t.replace("(#810)", "(#999)"), ["unknown_ref", "missing"]),
    "dropped fix": (lambda t: t.replace("- The Python SDK's `Client.list_invoices` no longer skips the last page of results.\n", ""),
                    ["missing"]),
    "breaking moved out of its heading": (lambda t: t.replace("## Breaking changes", "## Changes"), ["breaking_not_called_out"]),
    "migration step removed": (lambda t: t.replace(" To migrate, search your code for `customer_id` and replace it with `account_id` before upgrading.", ""),
                               ["breaking_no_migration"]),
    "python missing a colon": (lambda t: t.replace("import os\n", "def setup()\n    pass\nimport os\n"), ["code_does_not_parse"]),
    "python bracket left open": (lambda t: t.replace('["BILLCREST_KEY"])', '["BILLCREST_KEY"]'), ["code_does_not_parse"]),
    "json trailing comma": (lambda t: t.replace('"qty": 2}]}', '"qty": 2},]}'), ["code_does_not_parse"]),
    "json single quotes": (lambda t: t.replace('{"account_id": "acct_123"', "{'account_id': 'acct_123'"), ["code_does_not_parse"]),
    "old version pinned": (lambda t: t.replace("billcrest==4.2.0", "billcrest==4.1.3"), ["version_mismatch"]),
    "wrong title version": (lambda t: t.replace("API 4.2.0 release", "API 4.2.1 release"), ["version_mismatch", "version_mismatch"]),
    "placeholder left": (lambda t: t.replace("## Fixes\n", "## Fixes\nTBD\n"), ["placeholder"]),
}


@pytest.mark.parametrize("name", PLANTED)
def test_planted_error_is_caught(name):
    plant, expected = PLANTED[name]
    planted = plant(FIXED)
    assert planted != FIXED, "the plant did not change the notes"
    assert kinds(rnc.check(CHANGELOG, planted)) == expected


def test_internal_changes_do_not_need_notes():
    result = rnc.check(CHANGELOG, FIXED)
    assert result["shipped"] == 6 and result["covered"] == 6


def test_offline_draft_covers_everything_but_waits_for_a_person_on_migration():
    draft = rnc.draft_offline(CHANGELOG)
    assert rnc.trace(CHANGELOG, draft) == []
    result = rnc.check(CHANGELOG, draft)
    assert result["covered"] == 6
    assert kinds(result) == ["breaking_no_migration", "placeholder"]
    assert "httpx" not in draft


def test_llm_draft_lines_that_do_not_trace_are_flagged():
    fake_reply = ("# Billcrest API 4.2.0\n## New\n- Send 500 line items per batch request. (#812)\n"
                  "- Idempotency-Key header on every POST endpoint. (#815)\n"
                  "- A new analytics dashboard shows revenue by region.\n")
    draft = rnc.draft_with_llm(CHANGELOG, call=lambda prompt, rules: fake_reply)
    assert rnc.trace(CHANGELOG, draft) == ["A new analytics dashboard shows revenue by region."]


def test_llm_prompt_contains_the_changelog_and_the_rules():
    seen = {}
    rnc.draft_with_llm(CHANGELOG, call=lambda prompt, rules: seen.setdefault("p", prompt) and "")
    assert "#807" in seen["p"] and "Do not add anything" in seen["p"]


def test_llm_needs_a_key_and_says_so(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        rnc.draft_with_llm(CHANGELOG)


def test_newest_release_is_the_one_checked():
    version, entries, earlier = rnc.parse_changelog(CHANGELOG)
    assert version == "4.2.0" and earlier == ["4.1.3"] and len(entries) == 8


@pytest.mark.parametrize("name,code", [("notes-draft.md", 2), ("notes-missing-fix.md", 1), ("notes-fixed.md", 0)])
def test_exit_code_can_stop_a_publish_step(name, code):
    done = subprocess.run([sys.executable, "release_notes_check.py", "examples/changelog.md", f"examples/{name}"],
                          cwd=ROOT, capture_output=True)
    assert done.returncode == code


def browser(notes_text):
    script = ("const {checkNotes}=require('./check.js'),fs=require('fs');let n='';process.stdin.on('data',d=>n+=d);"
              "process.stdin.on('end',()=>console.log(JSON.stringify(checkNotes(fs.readFileSync('examples/changelog.md','utf8'),"
              "n,JSON.parse(fs.readFileSync('rules.json'))))))")
    out = subprocess.run(["node", "-e", script], cwd=ROOT, input=notes_text, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_browser_version_gives_the_same_answers():
    texts = [example(c["notes"]) for c in CASES] + [plant(FIXED) for plant, _ in PLANTED.values()]
    texts.append(rnc.draft_offline(CHANGELOG))
    for text in texts:
        assert browser(text) == rnc.check(CHANGELOG, text)
