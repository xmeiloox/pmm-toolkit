"""Run with: python3 -m pytest -q   (or python3 -m unittest discover tests)"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import signal_to_play as stp  # noqa: E402

ACCTS = stp.load("accounts.json")
SIGNALS = stp.load("signals.json")["signals"]
TODAY = 0  # review on the day the sample data was pulled


def account(**kw):
    base = {"id": "X1", "name": "Testco", "domain": "testco.example", "region": "NA-East", "industry": "retail",
            "employees": 200, "is_customer": False, "open_opportunity": False}
    return dict(base, **kw)


def sig(kind, days_ago=0, **detail):
    return {"account_id": "X1", "type": kind, "days_ago": days_ago, "detail": detail}


class Dedupe(unittest.TestCase):
    def test_same_domain_is_one_account(self):
        accts = [account(), account(id="X2", domain="WWW.TestCo.example ")]
        merged, signals, stats = stp.dedupe(accts, [dict(sig("pricing_visit", pages=1), account_id="X2")])
        self.assertEqual(len(merged), 1)
        self.assertEqual(signals[0]["account_id"], "X1")
        self.assertEqual(stats["merged_accounts"], 1)

    def test_repeated_signal_counts_once(self):
        s = sig("pricing_visit", pages=2)
        self.assertEqual(len(stp.dedupe([account()], [s, dict(s)])[1]), 1)

    def test_sample_data_has_its_known_mess(self):
        _, _, stats = stp.dedupe(ACCTS["accounts"], SIGNALS)
        self.assertEqual(stats["merged_accounts"], 6)
        self.assertGreaterEqual(stats["dropped_signals"], 40)  # 40 planted repeats, plus any exact matches by chance

    def test_no_company_is_queued_twice(self):
        result = stp.plan(ACCTS["accounts"], SIGNALS, TODAY)
        names = [r["account"] for r in result["ranked"]]
        self.assertEqual(len(names), len(set(names)))


class Scoring(unittest.TestCase):
    def test_points_halve_every_half_life(self):
        old = 30  # days before the review
        self.assertAlmostEqual(stp.score_account([sig("funding_news", old, round="Series A")], TODAY)[0],
                               stp.RULES["signals"]["funding_news"]["points"] / 2, places=1)

    def test_old_signals_count_for_nothing(self):
        self.assertEqual(stp.score_account([sig("pricing_visit", 111, pages=3)], TODAY)[0], 0)

    def test_one_person_spike_scores_low(self):
        one = stp.score_account([sig("usage_spike", users_involved=1)], TODAY)[0]
        team = stp.score_account([sig("usage_spike", users_involved=12)], TODAY)[0]
        self.assertLess(one, stp.RULES["act_threshold"])
        self.assertGreaterEqual(team, stp.RULES["act_threshold"])

    def test_counts_are_capped(self):
        many = [sig("pricing_visit", pages=1) for _ in range(10)]
        self.assertEqual(len(stp.score_account(many, TODAY)[2]), stp.RULES["signals"]["pricing_visit"]["max_count"])

    def test_unrelated_hiring_and_seed_rounds_are_ignored(self):
        self.assertEqual(stp.score_account([sig("hiring_post", role="Barista"), sig("funding_news", round="Seed")], TODAY)[0], 0)

    def test_fit_rules_hold_accounts(self):
        self.assertIn("employees", stp.fit_problem(account(employees=4)))
        self.assertIn("domain", stp.fit_problem(account(domain="school.edu")))
        self.assertIn("open opportunity", stp.fit_problem(account(open_opportunity=True)))
        self.assertIsNone(stp.fit_problem(account()))


class Plays(unittest.TestCase):
    def test_customer_spike_goes_to_the_account_manager(self):
        s = [sig("usage_spike", users_involved=12)]
        play = stp.pick_play(account(is_customer=True), s)
        self.assertEqual((play["play"], play["owner"]), ("Seat growth", "Ines Cho"))
        self.assertIn("12 active users", play["message"])

    def test_champion_beats_pricing(self):
        s = [sig("pricing_visit", pages=1), sig("job_change", was_champion=True)]
        self.assertEqual(stp.pick_play(account(region="NA-West"), s)["owner"], "Theo Park")

    def test_daily_cap_holds_the_rest(self):
        result = stp.plan(ACCTS["accounts"], SIGNALS, TODAY)
        self.assertEqual(len(result["queue"]), stp.RULES["daily_cap"])
        self.assertTrue(all("daily cap" in w["why"] for w in result["waiting"]))
        self.assertGreater(len(result["waiting"]), 0)


class Drafts(unittest.TestCase):
    item = {"id": "X1", "account": "Testco", "owner": "Dana Ruiz", "channel": "email",
            "message": "Saw that Testco is hiring.", "reasons": ["hiring_post +12.0"]}

    def test_template_passes_its_own_check(self):
        self.assertEqual(stp.check_draft(stp.template_draft(self.item), self.item), [])

    def test_every_sample_template_draft_passes(self):
        for row in stp.plan(ACCTS["accounts"], SIGNALS, TODAY)["queue"]:
            self.assertEqual(stp.check_draft(stp.template_draft(row), row), [], row["id"])

    def test_check_catches_bad_drafts(self):
        self.assertIn("does not name the company", stp.check_draft("Hello {first_name}", self.item))
        self.assertIn("unfilled placeholder", stp.check_draft("Hello {first_name} at Testco", self.item))
        self.assertIn("banned phrase: guarantee", stp.check_draft("Testco, we guarantee results", self.item))
        self.assertTrue(stp.check_draft("Testco " + "word " * 100, self.item))

    def test_default_needs_no_key_and_no_network(self):
        text, source = stp.draft(self.item)
        self.assertEqual(source, "template")

    def test_good_llm_draft_is_used(self):
        text, source = stp.draft(self.item, caller=lambda p: "Hi, Testco is hiring. Worth a chat? Dana")
        self.assertEqual(source, "llm")

    def test_retries_then_falls_back_and_logs_it(self):
        calls, audit = [], []

        def broken(prompt):
            calls.append(prompt)
            raise TimeoutError

        text, source = stp.draft(self.item, caller=broken, audit=audit, wait=0)
        self.assertEqual(len(calls), stp.RULES["draft"]["max_retries"] + 1)
        self.assertEqual(source, "template (fallback)")
        self.assertEqual([e["step"] for e in audit][-1], "draft_fallback")

    def test_draft_that_fails_the_check_is_not_used(self):
        audit = []
        text, source = stp.draft(self.item, caller=lambda p: "We guarantee Testco a 10x return", audit=audit, wait=0)
        self.assertEqual(source, "template (fallback)")
        self.assertTrue(any(e["step"] == "draft_failed_check" for e in audit))


class ApprovalGate(unittest.TestCase):
    def setUp(self):
        self.queue = {"items": [{"id": f"A{i:03d}", "status": "pending", "account": "c", "play": "p", "owner": "o",
                                 "channel": "e", "score": 1, "draft": "d"} for i in range(30)]}

    def test_nothing_is_approved_by_default(self):
        result = stp.plan(ACCTS["accounts"], SIGNALS, TODAY)
        self.assertTrue(result["queue"])
        self.assertNotIn("status", result["queue"][0])  # status is only ever set to pending, then by a person

    def test_approvals_stop_at_the_cap(self):
        audit = stp.approve(self.queue, {i["id"] for i in self.queue["items"]}, set(), "Dana Ruiz")
        approved = [i for i in self.queue["items"] if i["status"] == "approved"]
        self.assertEqual(len(approved), stp.RULES["daily_cap"])
        self.assertEqual(sum(1 for e in audit if e["step"] == "cap_reached"), 30 - stp.RULES["daily_cap"])
        self.assertTrue(all(i["decided_by"] == "Dana Ruiz" for i in approved))

    def test_unknown_ids_are_logged_not_ignored(self):
        audit = stp.approve(self.queue, {"A999"}, set(), "Dana Ruiz")
        self.assertEqual(audit, [{"step": "not_in_queue", "id": "A999", "by": "Dana Ruiz"}])

    def test_export_writes_only_approved_items(self):
        stp.approve(self.queue, {"A001", "A002"}, {"A003"}, "Dana Ruiz")
        tmp = Path(tempfile.mkdtemp())
        old, stp.OUTBOX = stp.OUTBOX, tmp
        try:
            self.assertEqual(stp.export(self.queue), 2)
            lines = (tmp / "crm_ready.csv").read_text().splitlines()
            self.assertEqual(len(lines), 3)
        finally:
            stp.OUTBOX = old
            shutil.rmtree(tmp)


class Eval(unittest.TestCase):
    def test_precision_at_top_20_beats_the_volume_baseline(self):
        e = stp.evaluate()
        self.assertGreaterEqual(e["rules_holdout"], 0.85)
        self.assertGreater(e["rules_holdout"], e["volume_holdout"] + 0.3)
        self.assertGreaterEqual(e["holdout_recall"], 0.9)

    def test_known_blind_spot_stays_visible(self):
        # Job-seeker traffic looks like buying traffic to the rules. If this ever passes 100%
        # precision over the threshold, the sample data or the eval has changed.
        self.assertLess(stp.evaluate()["holdout_precision_all"], 1.0)


@unittest.skipUnless(shutil.which("node"), "Node isn't installed")
class BrowserVersion(unittest.TestCase):
    def test_javascript_gives_the_same_queue_and_scores(self):
        script = ("const d=require('./demo.js'),a=require('./examples/accounts.json'),s=require('./examples/signals.json'),"
                  "r=require('./rules.json'),L=require('./examples/labels.json');"
                  "const p=d.plan(a.accounts,s.signals,0,r),lab={};L.labels.forEach(l=>lab[l.account_id]=l.act);"
                  "console.log(JSON.stringify({ranked:p.ranked,held:p.held.map(h=>[h.id,h.score,h.why]),"
                  "p20:d.precisionAt(p.ranked.map(x=>x.id),lab)}))")
        out = json.loads(subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        py = stp.plan(ACCTS["accounts"], SIGNALS, TODAY)
        self.assertEqual(out["ranked"], json.loads(json.dumps(py["ranked"])))
        self.assertEqual(out["held"], [[h["id"], h["score"], h["why"]] for h in py["held"]])
        self.assertEqual(out["p20"], stp.evaluate()["rules_holdout"])


if __name__ == "__main__":
    unittest.main()
