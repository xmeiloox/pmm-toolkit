"""Run with: python3 -m pytest tests  (or python3 -m unittest discover tests)"""
import csv
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from activation_finder import CONFIG, analyze, compare, fnv1a, load_users, normal_cdf, summary, z_for  # noqa: E402

# Loaded by path: another tool in this repo also has a make_sample.py.
_spec = importlib.util.spec_from_file_location("make_sample_" + ROOT.name.replace("-", "_"), ROOT / "make_sample.py")
_make_sample = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_make_sample)
TRUE_DRIVERS = _make_sample.TRUE_DRIVERS
generate = _make_sample.generate

ROWS = list(csv.DictReader(open(ROOT / "examples/events.csv", encoding="utf-8")))
RESULT = analyze(ROWS)
VERDICTS = {r["action"]: r["verdict"] for r in RESULT["results"]}


class SampleAnswers(unittest.TestCase):
    def test_sample_file_is_what_make_sample_writes(self):
        self.assertEqual(len(ROWS), len(generate()))
        self.assertEqual([ROWS[0]["user_id"], ROWS[-1]["user_id"]], ["u0001", "u3000"])

    def test_finds_both_real_drivers(self):
        found = {r["event"] for r in RESULT["results"] if r["verdict"] == "AHA CANDIDATE"}
        self.assertEqual(found, TRUE_DRIVERS)

    def test_engagement_only_actions_are_flagged(self):
        for action in ("opened_mobile_app", "created_board", "commented x3", "commented x5", "session x3", "session x5"):
            self.assertEqual(VERDICTS[action], "ENGAGEMENT SIGN", action)

    def test_noise_and_edge_cases(self):
        self.assertEqual(VERDICTS["used_template"], "NO LIFT")
        self.assertEqual(VERDICTS["viewed_pricing"], "NO LIFT")
        self.assertEqual(VERDICTS["commented"], "TOO COMMON")
        self.assertEqual(VERDICTS["exported_pdf"], "NO LIFT")

    def test_split_is_about_seventy_thirty(self):
        self.assertEqual(RESULT["train_users"] + RESULT["test_users"], 3000)
        self.assertTrue(0.27 < RESULT["test_users"] / 3000 < 0.33)


class Math(unittest.TestCase):
    def test_normal_cdf(self):
        self.assertAlmostEqual(normal_cdf(1.96), 0.975, places=4)
        self.assertAlmostEqual(normal_cdf(0), 0.5, places=6)

    def test_bonferroni_bar_rises_with_more_candidates(self):
        self.assertAlmostEqual(z_for(0.05), 1.96, places=2)
        self.assertGreater(z_for(0.05 / 13), 2.8)

    def test_fnv_matches_known_value(self):
        self.assertEqual(fnv1a("a"), 0xE40C292C)

    def test_compare_counts(self):
        users = [{"retained": r, "x": x} for r, x in [(1, 1), (1, 1), (0, 1), (0, 0), (1, 0), (0, 0)]]
        out = compare(users, lambda u: u["x"])
        self.assertEqual((out["doers"], out["doers_kept"], out["others"], out["others_kept"]), (3, 2, 3, 1))
        self.assertAlmostEqual(out["diff"], 1 / 3)

    def test_retention_window_edges(self):
        rows = [{"user_id": "a", "day": "28", "event": "session"}, {"user_id": "b", "day": "35", "event": "session"},
                {"user_id": "c", "day": "34", "event": "session"}, {"user_id": "d", "day": "27", "event": "session"}]
        self.assertEqual([u["retained"] for u in load_users(rows)], [True, False, True, False])

    def test_week_one_means_days_zero_to_six(self):
        rows = [{"user_id": "a", "day": "6", "event": "invited_teammate"}, {"user_id": "b", "day": "7", "event": "invited_teammate"}]
        self.assertEqual([u["counts"] for u in load_users(rows)], [{"invited_teammate": 1}, {}])


class OtherVersions(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node isn't installed")
    def test_browser_version_gives_the_same_answers(self):
        script = ("const {analyzeCsv}=require('./demo.js'),fs=require('fs');"
                  "console.log(JSON.stringify(analyzeCsv(fs.readFileSync('examples/events.csv','utf8'),"
                  "JSON.parse(fs.readFileSync('config.json')))))")
        out = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), json.loads(json.dumps(summary(RESULT))))

    def test_sql_first_look_matches_python_counts(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE events (user_id TEXT, day INT, event TEXT)")
        db.executemany("INSERT INTO events VALUES (?,?,?)", [(r["user_id"], int(r["day"]), r["event"]) for r in ROWS])
        users = load_users(ROWS)
        for event, doers, doers_kept, others, others_kept in db.execute((ROOT / "activation.sql").read_text()):
            py = compare(users, lambda u, e=event: u["counts"].get(e, 0) >= 1)
            self.assertEqual((doers, doers_kept, others, others_kept),
                             (py["doers"], py["doers_kept"], py["others"], py["others_kept"]), event)


class CommandLine(unittest.TestCase):
    def test_report_runs_and_names_candidates(self):
        done = subprocess.run([sys.executable, "activation_finder.py", "examples/events.csv"], cwd=ROOT,
                              capture_output=True, text=True, check=True)
        self.assertIn("Aha candidates to test next: invited_teammate, connected_chat", done.stdout)

    def test_bad_file_gives_plain_error(self):
        done = subprocess.run([sys.executable, "activation_finder.py", "nope.csv"], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Can't read", done.stderr)


if __name__ == "__main__":
    unittest.main()
