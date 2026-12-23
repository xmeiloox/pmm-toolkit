"""Run with: python3 -m pytest tests  (or python3 -m unittest discover tests)"""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import coverage as cv  # noqa: E402
from eval_matcher import LABELS, score  # noqa: E402

HOUSE = json.loads((ROOT / "examples/message_house.json").read_text(encoding="utf-8"))
CALLS = json.loads((ROOT / "examples/calls.json").read_text(encoding="utf-8"))["calls"]
RESULT = cv.analyze(HOUSE, CALLS)


class SampleReport(unittest.TestCase):
    def test_objections_with_no_approved_answer_are_grouped(self):
        topics = [(g["topic"], g["calls"]) for g in RESULT["unanswered"]]
        self.assertEqual(topics, [("ai", ["C01", "C02", "C05", "C08"]), ("contract", ["C03", "C07"]),
                                  ("invoice", ["C04", "C09"])])
        self.assertEqual([l["call"] for l in RESULT["one_offs"]], ["C06", "C11"])

    def test_value_prop_never_said(self):
        never = [v["id"] for v in RESULT["value_props"] if not v["said_in"]]
        self.assertEqual(never, ["VP4"])

    def test_stale_proof_points_and_where_reps_cited_them(self):
        old = {p["id"]: p["cited_in"] for p in RESULT["proof_points"] if p["stale"]}
        self.assertEqual(old, {"PP2": ["C02", "C05", "C08"], "PP3": ["C06"]})

    def test_on_message_rate_for_known_objections(self):
        ob1 = next(o for o in RESULT["objections"] if o["id"] == "OB1")
        self.assertEqual((ob1["heard"], ob1["on_message"]), (4, 2))

    def test_value_props_without_current_proof(self):
        self.assertEqual([v["id"] for v in RESULT["value_props"] if not v["current_proof"]], ["VP2", "VP3", "VP4"])


class Matching(unittest.TestCase):
    def test_normalize_keeps_money_and_drops_sentence_periods(self):
        self.assertTrue(cv.says("We caught $2.1M.", ["$2.1m"]))
        self.assertFalse(cv.says("We caught 2.15 million", ["2.1 million"]))

    def test_whole_words_only(self):
        self.assertFalse(cv.says("That's unpricey", ["pricey"]))

    def test_heldout_precision_and_recall(self):
        dev, held = score(LABELS["dev"]), score(LABELS["heldout"])
        self.assertEqual((dev["precision"], dev["recall"]), (1.0, 1.0))
        self.assertEqual((held["tp"], held["fp"], held["fn"]), (11, 0, 10))


class Quiz(unittest.TestCase):
    def test_quiz_has_a_key_and_skips_stale_proof_as_right_answers(self):
        q = cv.quiz(HOUSE)
        self.assertEqual(len(q), 8)
        self.assertEqual("".join(x["key"] for x in q), "CBBAAABB")
        backing = [x for x in q if x["ask"].startswith("Which proof point backs")]
        for x in backing:
            right = x["options"]["ABCD".index(x["key"])]
            self.assertNotIn("$2.1M", right)

    def test_every_question_has_distinct_options(self):
        for x in cv.quiz(HOUSE):
            self.assertEqual(len(set(x["options"])), 3)


class ModelPass(unittest.TestCase):
    def stub(self, reply):
        return cv.llm_classifier(send=lambda prompt, model, key: reply)

    def test_no_key_means_offline(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(cv.llm_classifier())

    def test_confident_match_is_counted(self):
        r = cv.analyze(HOUSE, CALLS, llm=self.stub('{"id": "OB4", "confidence": 0.95}'))
        self.assertEqual(r["unanswered"], [])
        self.assertGreater(next(o for o in r["objections"] if o["id"] == "OB4")["heard"], 2)
        self.assertGreater(r["llm_lines"], 0)

    def test_unsure_match_goes_to_a_person_not_the_report(self):
        r = cv.analyze(HOUSE, CALLS, llm=self.stub('{"id": "OB1", "confidence": 0.6}'))
        self.assertTrue(r["needs_person"])
        self.assertEqual(r["unanswered"], [])
        self.assertEqual(r["one_offs"], [])
        self.assertEqual(next(o for o in r["objections"] if o["id"] == "OB1")["heard"], 4)

    def test_low_confidence_or_bad_reply_changes_nothing(self):
        for reply in ('{"id": "OB1", "confidence": 0.2}', "no json here", '{"id": "OB99", "confidence": 1}'):
            r = cv.analyze(HOUSE, CALLS, llm=self.stub(reply))
            self.assertEqual(r["unanswered"], RESULT["unanswered"], reply)
            self.assertEqual(r["needs_person"], [])

    def test_key_is_read_from_env_and_never_put_in_the_prompt(self):
        seen = []
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-test-123"}):
            classify = cv.llm_classifier(send=lambda p, m, k: seen.append((p, m, k)) or '{"id":"none","confidence":0}')
            classify("too much money", "objection", HOUSE["objections"])
        prompt, model, key = seen[0]
        self.assertEqual(key, "sk-test-123")
        self.assertNotIn("sk-test", prompt)
        self.assertEqual(model, cv.RULES["llm"]["default_model"])


class OtherVersions(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node isn't installed")
    def test_browser_version_gives_the_same_answers(self):
        script = ("const {analyzeCalls,makeQuiz}=require('./demo.js'),fs=require('fs');"
                  "const h=JSON.parse(fs.readFileSync('examples/message_house.json')),"
                  "c=JSON.parse(fs.readFileSync('examples/calls.json')).calls,r=JSON.parse(fs.readFileSync('rules.json'));"
                  "console.log(JSON.stringify({analysis:analyzeCalls(h,c,r),quiz:makeQuiz(h,r)}))")
        out = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
        expected = json.loads(json.dumps({"analysis": RESULT, "quiz": cv.quiz(HOUSE)}))
        self.assertEqual(json.loads(out.stdout), expected)


class CommandLine(unittest.TestCase):
    def test_llm_flag_without_key_falls_back_to_rules(self):
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        done = subprocess.run([sys.executable, "coverage.py", "examples/message_house.json", "examples/calls.json", "--llm"],
                              cwd=ROOT, capture_output=True, text=True, env=env, check=True)
        self.assertIn("running rules only", done.stderr)
        self.assertIn("VP4 An audit trail your auditors accept: NEVER SAID", done.stdout)


if __name__ == "__main__":
    unittest.main()
