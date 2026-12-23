"""Run with: python3 -m pytest -q   (or python3 -m unittest discover tests)"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import roi_case as rc  # noqa: E402

EXAMPLES = sorted((ROOT / "examples").glob("*.json"))
EXPECTED = {"fernhollow-veterinary.json": "READY", "sorrelbrook-pet-hospital.json": "FIX", "willowmarch-animal-clinic.json": "UNSURE"}


def case(name):
    return json.loads((ROOT / "examples" / name).read_text())


class Math(unittest.TestCase):
    def test_expected_case_matches_the_numbers_worked_by_hand(self):
        r = rc.scenarios(case("fernhollow-veterinary.json")["inputs"])["expected"]
        self.assertAlmostEqual(r["labor_savings"], 81536.0)      # 14 staff x 8 h x 52 wk x 50% x $28
        self.assertAlmostEqual(r["no_show_savings"], 51609.6)     # 806.4 no-shows prevented x ($25 + 15% x $260)
        self.assertAlmostEqual(r["subscription"], 43152.0)       # $899 x 4 locations x 12
        self.assertAlmostEqual(r["one_time"], 16568.0)           # $15,000 + 4 h x 14 staff x $28
        self.assertAlmostEqual(r["net"], 77625.6)
        self.assertAlmostEqual(r["payback_months"], 2.1107, places=3)

    def test_scenarios_are_in_order(self):
        for path in EXAMPLES:
            sc = rc.scenarios(json.loads(path.read_text())["inputs"])
            self.assertLessEqual(sc["conservative"]["net"], sc["expected"]["net"])
            self.assertLessEqual(sc["expected"]["net"], sc["best"]["net"])

    def test_conservative_is_the_true_worst_mix(self):
        # Hourly cost pushes both ways (time saved and training time). With low time saved and
        # long training, the high hourly cost is worse for the buyer: -$36,096, not -$36,080.
        sc = rc.scenarios(case("willowmarch-animal-clinic.json")["inputs"])
        self.assertAlmostEqual(sc["conservative"]["net"], -36096.0, places=2)
        self.assertAlmostEqual(sc["best"]["net"], 48303.6, places=2)

    def test_it_works_out_which_way_each_input_pushes(self):
        signs = rc.direction(case("willowmarch-animal-clinic.json")["inputs"])
        self.assertEqual(signs["time_saved_pct"], 1)
        self.assertEqual(signs["training_hours_per_staff"], -1)
        self.assertEqual(signs["implementation_one_time"], -1)
        self.assertEqual(signs["locations"], 0)  # no range given

    def test_sensitivity_is_sorted_and_adds_up(self):
        rows = rc.sensitivity(case("fernhollow-veterinary.json")["inputs"])
        swings = [r["swing"] for r in rows]
        self.assertEqual(swings, sorted(swings, reverse=True))
        self.assertAlmostEqual(sum(r["share"] for r in rows), 1.0)
        self.assertNotIn("price_per_location_month", [r["input"] for r in rows])

    def test_payback_is_never_when_the_software_costs_more_than_it_saves(self):
        inputs = case("fernhollow-veterinary.json")["inputs"]
        v = rc.values(inputs, "expected")
        v["price_per_location_month"] = 5000
        self.assertIsNone(rc.compute(v)["payback_months"])


class Verdicts(unittest.TestCase):
    def test_each_example_gets_its_verdict(self):
        for path in EXAMPLES:
            with self.subTest(path.name):
                self.assertEqual(rc.build_case(json.loads(path.read_text()))["verdict"], EXPECTED[path.name])

    def test_unsure_never_prints_a_single_number(self):
        result = rc.build_case(case("willowmarch-animal-clinic.json"))
        expected = rc.money(result["scenarios"]["expected"]["net"])
        self.assertNotIn(expected, result["headline"])
        self.assertIn("No single number", result["headline"])

    def test_missing_sources_are_named_and_ranked(self):
        flags = rc.build_case(case("sorrelbrook-pet-hospital.json"))["flags"]
        self.assertIn("No real source: share of that time saved (a top 3 driver)", flags)
        self.assertIn("No real source: share of missed visits never rebooked", flags)

    def test_weak_source_words_count_as_no_source(self):
        inputs = case("fernhollow-veterinary.json")["inputs"]
        inputs["avg_visit_value"]["source"] = "  Assumed "
        inputs["no_show_rate"]["source"] = "TBD"
        self.assertEqual(rc.unsourced(inputs), ["no_show_rate", "avg_visit_value"])

    def test_losing_conservative_case_blocks_the_headline_even_in_a_narrow_range(self):
        c = case("fernhollow-veterinary.json")
        c["inputs"]["price_per_location_month"] = {"low": 2600, "expected": 2600, "high": 2600, "source": "Quote (sample)"}
        result = rc.build_case(c)
        self.assertEqual(result["verdict"], "UNSURE")
        self.assertTrue(any("loses money" in f for f in result["flags"]))

    def test_widening_one_input_flips_ready_to_unsure(self):
        c = case("fernhollow-veterinary.json")
        c["inputs"]["time_saved_pct"].update(low=0.1, high=0.8)
        self.assertEqual(rc.build_case(c)["verdict"], "UNSURE")


@unittest.skipUnless(shutil.which("node"), "Node isn't installed")
class BrowserVersion(unittest.TestCase):
    def test_javascript_gives_the_same_case(self):
        script = ("const {buildCase}=require('./roi.js'),fs=require('fs'),m=require('./model.json');"
                  "console.log(JSON.stringify(buildCase(JSON.parse(fs.readFileSync(process.argv[1],'utf8')),m)))")
        for path in EXAMPLES:
            with self.subTest(path.name):
                out = subprocess.run(["node", "-e", script, str(path)], cwd=ROOT, capture_output=True, text=True, check=True)
                js, py = json.loads(out.stdout), rc.build_case(json.loads(path.read_text()))
                for key in ("verdict", "headline", "flags"):
                    self.assertEqual(js[key], py[key])
                self.assertAlmostEqual(js["range_ratio"], py["range_ratio"], places=3)
                self.assertEqual([r["input"] for r in js["sensitivity"]], [r["input"] for r in py["sensitivity"]])
                for s in ("conservative", "expected", "best"):
                    self.assertAlmostEqual(js["scenarios"][s]["net"], py["scenarios"][s]["net"], places=1)


class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "roi_case.py", *args], cwd=ROOT, capture_output=True, text=True)

    def test_exit_code_is_zero_only_when_ready(self):
        for name, verdict in EXPECTED.items():
            self.assertEqual(self.run_cli(f"examples/{name}").returncode, 0 if verdict == "READY" else 1)

    def test_missing_input_is_refused(self):
        bad = ROOT / "tests" / "_missing.json"
        c = case("fernhollow-veterinary.json")
        del c["inputs"]["no_show_rate"]
        bad.write_text(json.dumps(c))
        try:
            done = self.run_cli(str(bad))
            self.assertIn("Missing inputs: no_show_rate", done.stderr)
        finally:
            bad.unlink()


if __name__ == "__main__":
    unittest.main()
