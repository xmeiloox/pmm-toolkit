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
import precheck as pc  # noqa: E402

CASES = json.loads((ROOT / "tests/cases.json").read_text(encoding="utf-8"))


def example(name):
    return (ROOT / "examples" / name).read_text(encoding="utf-8")


def rules_hit(copy):
    return [f["rule"] for f in pc.check(copy)[1]]


class AnswerKey(unittest.TestCase):
    def test_each_example_matches_its_answer_key(self):
        for case in CASES:
            with self.subTest(case["file"]):
                flags = pc.check(example(case["file"]))[1]
                self.assertEqual([[f["kind"], f["rule"], f["line"]] for f in flags], case["flags"])

    def test_the_fixed_page_has_no_flags_and_still_is_not_approved(self):
        flags = pc.check(example("savings-landing-fixed.md"))[1]
        self.assertEqual(flags, [])
        self.assertIn("Still send to compliance review", pc.verdict(flags))
        self.assertNotIn("APPROVED", pc.verdict(flags).upper().replace("APPROVES", ""))


class RiskyPhrases(unittest.TestCase):
    def test_guarantees_and_no_risk(self):
        self.assertIn("guaranteed-returns", rules_hit("product: investing\nWe guarantee steady growth."))
        self.assertIn("guaranteed-returns", rules_hit("product: savings\nA risk-free way to save."))
        self.assertNotIn("guaranteed-returns", rules_hit("product: savings\nWe guarantee a reply within a day."))

    def test_free_only_flags_when_a_condition_hides_behind_it(self):
        self.assertIn("free-with-conditions", rules_hit("product: card\nNo fees if you keep $500 in the account."))
        self.assertIn("free-with-conditions", rules_hit("product: card\nFree transfers*"))
        self.assertNotIn("free-with-conditions", rules_hit("product: card\nNo annual fee. Terms apply."))

    def test_fdic_wording(self):
        self.assertIn("fdic-direct", rules_hit("product: savings\nWe are FDIC insured."))
        self.assertIn("fdic-direct", rules_hit("product: investing\nFDIC-insured crypto, finally."))
        self.assertNotIn("fdic-direct", rules_hit("product: savings\nHeld at Quillmere Trust Bank, Member FDIC."))

    def test_approval_promises(self):
        self.assertIn("approval-promise", rules_hit("product: personal_loan\nInstant approval for everyone."))

    def test_superlatives_need_evidence(self):
        hits = rules_hit("product: card\nThe #1 card for students.")
        self.assertIn("superlative", hits)
        self.assertIn("evidence-link", hits)


class Disclosures(unittest.TestCase):
    def test_apr_needs_range_and_credit_approval(self):
        bare = rules_hit("product: personal_loan\nRates as low as 6.99% APR.")
        self.assertIn("apr-range", bare)
        self.assertIn("apr-credit-approval", bare)
        full = rules_hit("product: personal_loan\nRates as low as 6.99% APR.\n"
                         "APRs range from 6.99% to 29.99%, subject to credit approval.")
        self.assertNotIn("apr-range", full)
        self.assertNotIn("apr-credit-approval", full)

    def test_testimonial_needs_disclosure(self):
        quote = 'product: savings\n"This app changed how I save money." - Lee T.\nMember FDIC.'
        self.assertIn("testimonial-disclosure", rules_hit(quote))
        self.assertNotIn("testimonial-disclosure", rules_hit(quote + "\nLee was not paid. Results may vary."))

    def test_each_product_has_its_own_required_lines(self):
        self.assertEqual(rules_hit("product: investing\nStart today."), ["not-fdic", "investing-risk"])
        self.assertEqual(rules_hit("product: card\nApply now."), ["card-terms"])

    def test_unknown_product_or_missing_header_is_refused(self):
        with self.assertRaises(ValueError):
            pc.check("product: mortgage\nHi")
        with self.assertRaises(ValueError):
            pc.check("Earn 4% APY")


class Evidence(unittest.TestCase):
    def test_numbers_and_comparisons_need_a_link(self):
        self.assertIn("evidence-link", rules_hit("product: card\nSpend 20% less on fees. Terms apply."))
        self.assertIn("evidence-link", rules_hit("product: card\nCheaper than your bank. Terms apply."))

    def test_a_link_clears_it(self):
        copy = "product: card\nSpend 20% less on fees. [evidence: fee study, sample of 400 cardholders] Terms apply."
        self.assertNotIn("evidence-link", rules_hit(copy))

    def test_rates_are_terms_not_claims(self):
        self.assertNotIn("evidence-link", rules_hit("product: card\nEarn 2% cash back. Terms apply."))


class ReviewerFile(unittest.TestCase):
    def test_markup_marks_lines_and_never_says_approved(self):
        text = example("savings-landing.md")
        product, flags = pc.check(text)
        page = pc.markup("savings-landing.md", text, product, flags)
        self.assertIn(">>   3  Earn 4.10% APY", page)
        self.assertIn("Status: not approved", page)
        self.assertIn("not legal advice", page)
        self.assertEqual(page.count("Suggested fix"), len(flags))

    def test_command_line_writes_the_file_and_exits_1(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            done = subprocess.run([sys.executable, "precheck.py", "examples/loan-email.md", "--out", str(tmp / "r.md")],
                                  cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(done.returncode, 1)
            self.assertTrue((tmp / "r.md").exists())
            clean = subprocess.run([sys.executable, "precheck.py", "examples/savings-landing-fixed.md"], cwd=ROOT)
            self.assertEqual(clean.returncode, 0)
        finally:
            shutil.rmtree(tmp)


@unittest.skipUnless(shutil.which("node"), "Node isn't installed")
class BrowserVersion(unittest.TestCase):
    def test_browser_version_gives_the_same_flags(self):
        script = ("const {check}=require('./check.js'),fs=require('fs');"
                  "console.log(JSON.stringify(check(fs.readFileSync(process.argv[1],'utf8'),"
                  "JSON.parse(fs.readFileSync('rules.json')))[1]))")
        for case in CASES:
            with self.subTest(case["file"]):
                out = subprocess.run(["node", "-e", script, f"examples/{case['file']}"],
                                     cwd=ROOT, capture_output=True, text=True, check=True)
                self.assertEqual(json.loads(out.stdout), pc.check(example(case["file"]))[1])


if __name__ == "__main__":
    unittest.main()
