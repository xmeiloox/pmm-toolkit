"""Run with: python3 -m pytest tests  (or python3 -m unittest discover tests)"""
import copy
import csv
import importlib.util
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from journey_check import check, fnv1a, in_holdout  # noqa: E402

# Loaded by path: another tool in this repo also has a make_sample.py.
_spec = importlib.util.spec_from_file_location("make_sample_" + ROOT.name.replace("-", "_"), ROOT / "make_sample.py")
_make_sample = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_make_sample)
generate = _make_sample.generate

PROGRAM = json.loads((ROOT / "examples/program.json").read_text(encoding="utf-8"))
ROWS = list(csv.DictReader(open(ROOT / "examples/events.csv", encoding="utf-8")))
RESULT = check(PROGRAM, ROWS)
BY_ID = {m["id"]: m for m in RESULT["messages"]}


def tiny(messages, rows, quiet=24, **rules):
    """A small program over a hand-written log, for checking one rule at a time."""
    program = {"name": "t", "quiet_hours": quiet, "goal_window_hours": 10, "exit_events": ["paid"],
               "rules": {"min_holdout_users": 0, "min_lift": 0.0, "max_issue_share": 0.1, **rules},
               "messages": [{"skip_if_done": [], "holdout_pct": 0, "channel": "email", **m} for m in messages]}
    log = [{"user_id": u, "hour": str(h), "event": e} for u, h, e in rows] + [{"user_id": "zz", "hour": "999", "event": "x"}]
    return program, check(program, log)


class SampleVerdicts(unittest.TestCase):
    def test_every_message_gets_the_verdict_its_setup_calls_for(self):
        got = {m["id"]: m["verdict"] for m in RESULT["messages"]}
        self.assertEqual(got, {"welcome": "KEEP", "day1_nudge": "FIX", "invite_team": "FIX", "feature_tour": "CUT",
                               "team_upgrade": "UNSURE", "calendar_tip": "UNSURE", "trial_ending": "FIX"})

    def test_reasons_name_the_real_problem(self):
        self.assertIn("quiet window", BY_ID["day1_nudge"]["why"][0])
        self.assertIn("no holdout", BY_ID["invite_team"]["why"][0])
        self.assertIn("already did upgraded", BY_ID["trial_ending"]["why"][0])
        self.assertIn("never fires", BY_ID["calendar_tip"]["why"][0])
        self.assertIn("holdout users", BY_ID["team_upgrade"]["why"][0])

    def test_dead_end_after_feature_tour(self):
        self.assertEqual([(d["after"], d["goal"]) for d in RESULT["dead_ends"]], [("feature_tour", "used_template")])

    def test_sample_file_is_what_make_sample_writes(self):
        self.assertEqual(len(ROWS), len(generate()))
        self.assertEqual(RESULT["users"], 2000)


class Rules(unittest.TestCase):
    def test_two_messages_inside_quiet_window_flag_the_second(self):
        _, r = tiny([{"id": "a", "trigger": "joined", "delay_hours": 0, "goal": "paid"},
                     {"id": "b", "trigger": "joined", "delay_hours": 5, "goal": "paid"}], [("u1", 0, "joined")])
        self.assertEqual([m["collisions"] for m in r["messages"]], [0, 1])
        self.assertEqual(r["users_crowded"], 1)

    def test_outside_quiet_window_is_fine(self):
        _, r = tiny([{"id": "a", "trigger": "joined", "delay_hours": 0, "goal": "paid"},
                     {"id": "b", "trigger": "joined", "delay_hours": 24, "goal": "paid"}], [("u1", 0, "joined")])
        self.assertEqual(r["users_crowded"], 0)

    def test_skip_if_done_suppresses_and_missing_skip_counts_already_did(self):
        msgs = [{"id": "a", "trigger": "joined", "delay_hours": 5, "goal": "paid", "skip_if_done": ["paid"]},
                {"id": "b", "trigger": "joined", "delay_hours": 5, "goal": "paid"}]
        _, r = tiny(msgs, [("u1", 0, "joined"), ("u1", 2, "paid")], quiet=0)
        a, b = r["messages"]
        self.assertEqual((a["skipped"], a["sent"]), (1, 0))
        self.assertEqual((b["sent"], b["already_did"]), (1, 1))

    def test_dead_end_and_never_fires(self):
        _, r = tiny([{"id": "a", "trigger": "joined", "delay_hours": 0, "goal": "made_thing"},
                     {"id": "b", "trigger": "linked_bank", "delay_hours": 0, "goal": "paid"}], [("u1", 0, "joined"), ("u1", 3, "made_thing")])
        self.assertEqual(r["dead_ends"], [{"goal": "made_thing", "after": "a", "users": 1}])
        self.assertEqual(r["messages"][1]["verdict"], "UNSURE")

    def test_goal_that_triggers_next_message_is_not_a_dead_end(self):
        _, r = tiny([{"id": "a", "trigger": "joined", "delay_hours": 0, "goal": "made_thing"},
                     {"id": "b", "trigger": "made_thing", "delay_hours": 0, "goal": "paid"}], [("u1", 0, "joined")])
        self.assertEqual(r["dead_ends"], [])

    def test_conversion_window_edges(self):
        rows = [("u1", 0, "joined"), ("u1", 10, "paid"), ("u2", 0, "joined"), ("u2", 11, "paid")]
        _, r = tiny([{"id": "a", "trigger": "joined", "delay_hours": 0, "goal": "paid"}], rows)
        self.assertEqual((r["messages"][0]["sent_conv"], r["messages"][0]["sent_base"]), (1, 2))

    def test_sends_after_log_end_are_not_counted(self):
        _, r = tiny([{"id": "a", "trigger": "joined", "delay_hours": 5000, "goal": "paid"}], [("u1", 0, "joined")])
        self.assertEqual(r["messages"][0]["due"], 0)

    def test_holdout_is_stable_and_close_to_its_share(self):
        m = {"id": "welcome", "holdout_pct": 10}
        self.assertEqual(in_holdout("p0001", m), in_holdout("p0001", m))
        share = sum(in_holdout(f"p{n:04}", m) for n in range(1, 2001)) / 2000
        self.assertTrue(0.08 < share < 0.12)
        self.assertEqual(fnv1a("a"), 0xE40C292C)

    def test_flat_message_with_big_holdout_is_cut(self):
        program = copy.deepcopy(PROGRAM)
        self.assertEqual(check(program, ROWS)["messages"][3]["verdict"], "CUT")
        program["messages"][3]["holdout_pct"] = 0
        self.assertEqual(check(program, ROWS)["messages"][3]["verdict"], "FIX")


class OtherVersions(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node isn't installed")
    def test_browser_version_gives_the_same_answers(self):
        script = ("const {checkJourney}=require('./check.js'),fs=require('fs');"
                  "console.log(JSON.stringify(checkJourney(JSON.parse(fs.readFileSync('examples/program.json')),"
                  "fs.readFileSync('examples/events.csv','utf8'))))")
        out = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), json.loads(json.dumps(RESULT)))


class CommandLine(unittest.TestCase):
    def test_exit_code_is_one_when_anything_needs_fixing_or_cutting(self):
        done = subprocess.run([sys.executable, "journey_check.py", "examples/program.json", "examples/events.csv"],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn("Verdicts: 1 KEEP, 3 FIX, 1 CUT, 2 UNSURE", done.stdout)


if __name__ == "__main__":
    unittest.main()
