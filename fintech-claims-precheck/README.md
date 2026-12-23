# Fintech claims pre-check

Flags risky wording, missing disclosures and unsupported claims in fintech marketing copy, then hands a marked-up list to the person who does compliance review. It never approves anything.

[Try it in your browser](https://xmeiloox.github.io/work/tool-fintech-claims-precheck.html)

![Fintech claims pre-check running on made-up sample data](docs/demo.png)

> **This is a writing aid, not legal advice.** The rules here are general, widely known categories of risky financial wording for a made-up company. They are not a statement of any law or regulation. A real team has to set its rules with its own compliance and legal team, and every piece of copy still goes to that review.

```
$ python3 precheck.py examples/loan-email.md
  RISKY       line  2  approval-promise       pre-approved
  RISKY       line  5  approval-promise       Guaranteed approval
  RISKY       line  5  approval-promise       no credit check
  RISKY       line  6  superlative            The lowest
  NO EVIDENCE line  6  evidence-link          The lowest
  NO EVIDENCE line  7  evidence-link          30%
  MISSING     line  4  apr-range
  MISSING     line  4  apr-credit-approval
  MISSING     whole    loan-credit-approval
FIX, THEN SEND TO COMPLIANCE REVIEW: 9 flags

$ python3 precheck.py examples/savings-landing-fixed.md
NO FLAGS FOUND. Still send to compliance review: this check never approves copy.
```

Penharbor, its partner bank and every line of copy here are made up.

## Who it's for

Fintech PMMs who write regulated product copy (savings, loans, investing, cards) and send it to compliance. Review queues fill up with the same handful of problems: a guarantee, an APR with no range, FDIC wording on a product that isn't a deposit, a customer quote with no disclosure. This catches those before the copy goes over, so the reviewer spends time on judgment calls instead.

## Run it

```
python3 precheck.py examples/savings-landing.md
python3 precheck.py examples/savings-landing.md --out reviewer-output/savings-landing.md
```

Python 3, nothing to install. The first line of a copy file names the product (`product: savings`, `personal_loan`, `investing` or `card`). Exit code 1 when there are flags, so a publishing script can stop.

## How it works

1. **Risky phrases (rule).** Each line is checked against `rules.json`: guaranteed or risk-free returns, approval promises (including calling an offer pre-approved), free or no fee claims with a condition hidden behind them, FDIC wording on the company itself or on investments, and superlatives. Each rule carries a plain explanation and a suggested fix.
2. **Disclosures the copy triggers (rule).** An APR needs its range and a credit approval line. An APY needs a date and a note that the rate can change. A customer quote needs to say whether the person was paid and that results vary.
3. **Disclosures the product always needs (rule).** Savings names the partner bank, Member FDIC. Loans say subject to credit approval. Investing says not FDIC insured and can lose value. Cards point to rates, fees and terms.
4. **Claims with no evidence (rule).** Any number, comparison or superlative needs an `[evidence: source, date]` tag the reviewer can open. Rates and cash back percentages are product terms, so they're skipped.
5. **Marked-up list (rule).** `--out` writes a file for the reviewer: the copy with flagged lines marked, then each flag with why it matters and a fix. It says `Status: not approved` at the top. See `reviewer-output/savings-landing.md`.
6. **Review and approval (a person).** Only the compliance reviewer approves. The tool has no approve option, and a clean run still says to send it to review.

No AI. A reviewer needs to see exactly which rule fired and why, and get the same answer every time.

`check.js` runs the same rules in a browser. `demo.html` lets you paste copy and see the flags. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## How it was tested

```
python3 -m pytest -q
17 passed, 10 subtests passed in 0.30s
```

- Five sample pieces of copy have an answer key in `tests/cases.json`: 9 flags on the savings page, 9 on the loan email, 7 on the investing ad, 1 on the card promo and 0 on the fixed savings page. 26 flags in all, each one checked against the copy before it went into the key.
- Each rule has tests that it fires when it should and stays quiet when it shouldn't. For example, `we guarantee a reply within a day` is not a return guarantee, `no annual fee` with nothing attached is not a hidden condition, and `Member FDIC` on a savings page is the right wording.
- A second review caught a miss the first answer key shared with the code: the loan email's subject line, `Your pre-approved offer is waiting`, went unflagged. The approval rule now covers pre-approved and the key has the flag.
- Writing the tests caught a real miss: `Free transfers*` slipped past the first version of the free-with-conditions rule because the asterisk sat after a second word. The rule was widened and the test stays.
- The reviewer file marks the right lines, has one fix per flag and never says approved.
- One test runs `check.js` on all five samples and fails if any flag differs from Python.

These tests show the rules work as written on sample copy. They don't show the rules are complete. A real team's rules come from its own compliance team.

## What it can't do yet

- It matches wording, so it can't judge whether a claim is fair in context, or whether a disclosure is placed clearly enough.
- It doesn't read images, video or audio, only text.
- Evidence tags are checked for being present, not for whether the source supports the claim.
- English only, one product per file.

## How it was made

Built with Claude from Mei's PMM process.
