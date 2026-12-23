# Battlecard check

Tells you which battlecard claims are unsourced, stale or contradicted by the competitor's own page before sales repeats them.

[Try it in your browser](https://xmeiloox.github.io/work/tool-battlecard-check.html)

![Battlecard check running on made-up sample data](docs/demo.png)

```
$ python3 battlecard_check.py examples/trackvale.md examples/snapshots/trackvale.json --today +5
Trackvale: 6 of 14 claims sourced, dated, fresh and uncontradicted. Freshness score 43/100.
  - [contradicted] C3: Trackvale Enterprise costs $89 a month. The card says $89, the saved snapshot shows $99. Fix: Correct or remove before sales uses it.
  - [contradicted] C5: Trackvale Pro caps you at 25 seats. The card says 25 seats, the saved snapshot shows 50. Fix: Correct or remove before sales uses it.
  - [contradicted] C10: Trackvale has no time tracking on any plan. The card says no plan has time tracking, the saved snapshot lists it on Pro, Enterprise. Fix: Correct or remove before sales uses it.
  - [unsourced] C6: Trackvale onboarding takes four to six weeks for teams over 50. Fix: Find a source or take the claim off the card.
  ...
  - [theme without proof] Security without the enterprise price: No proof point listed. Fix: Add a sourced claim, customer quote or metric.
  ...
BLOCK: 14 items for a person to review
```

## Who it's for

Competitive intelligence PMMs. A battlecard is only useful while reps trust it, and one wrong price in a live deal costs that trust. This gives every claim an evidence trail (source and date), checks the checkable ones against a saved copy of the competitor's pricing page, and turns the gaps into a fix list a CI owner can work through each review cycle.

## How to run it

```
python3 battlecard_check.py examples/trackvale.md examples/snapshots/trackvale.json --today +5         # BLOCK, score 43
python3 battlecard_check.py examples/trackvale-fixed.json examples/snapshots/trackvale.json --today +5  # SHIP, score 100
```

Python 3, nothing to install. `--today +5` sets the review day 5 days after the pricing page was saved. Leave out `--today` to review as of today. It exits with 1 unless the verdict is SHIP. `demo.html` runs the same check in a browser with `check.js`. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

The card can be Markdown (one claim per line: `- C1: claim | source: ... | date: 5 days ago | check: price Pro = 39`) or JSON. A date can be relative (`today`, `today-5`, `5 days ago`) or a calendar date. The sample files use relative days only. A `check:` is optional and takes three forms: `price Plan = 39`, `limit Plan seats = 50` and `feature Plan sso = yes` (leave out the plan to mean any plan).

## How it works

1. **Evidence (plain rules).** Every claim needs a source and a date. Missing either goes on the fix list.
2. **Freshness (plain rules).** A claim last checked more than 90 days ago is stale. The number lives in `rules.json`.
3. **Contradictions (plain rules).** Claims with a `check:` are compared with the saved competitor page. A mismatch on price, a limit or a feature is a contradiction, and the fix list quotes what the page shows. If the snapshot itself is over 30 days old, nothing is marked contradicted: those claims go to a person as unchecked, along with any claim about a plan the snapshot doesn't have.
4. **Win themes (plain rules).** A theme with no proof point is flagged. So is a theme whose proof rests on a claim that failed steps 1 to 3.
5. **Score and verdict (plain rules).** The freshness score is the share of claims that pass steps 1 to 3. Any contradiction is a BLOCK, since a rep could say something false in a deal. Any other item is a FIX. A clean card with a score of 90 or more ships.
6. **A person decides.** The tool never edits the card (a test checks the file is byte for byte the same after a run). The CI owner reads each item and chooses to correct, re-source or cut.

No step uses AI. A date or a price either matches or it doesn't, so plain code is faster and easier to trust. Deciding what a claim should say instead stays with a person.

## How it was tested

`python3 -m pytest` runs 13 tests. All 13 pass.

- **Planted problems:** the sample card has 14 claims and 4 win themes with 14 problems planted on purpose: 3 unsourced, 1 undated, 3 stale, 3 contradicted (a price, a seat limit and a feature), 1 theme with no proof and 3 themes resting on bad claims. The check caught 14 of 14 with 0 false alarms. Freshness score: 43/100, verdict BLOCK.
- **Fixed card:** the same card after the fix list was worked, in JSON, scores 100/100 and ships.
- **Time passing:** move the review day to 81 days after the page was saved (`--today +81`) and three claims of the fixed card go stale, as their dates say they should.
- **Old snapshot:** with a 48 day old snapshot, no claim is marked contradicted and the checkable ones go to a person instead.
- **Same answers in the browser:** one test runs `check.js` in Node on both cards and fails if any result differs from Python.

The planted problems were written alongside the rules, so they show the rules work as written. They don't measure how many problems it would find in a real team's cards.

## What it can't do yet

- It checks only claims tagged with a `check:` line against the competitor page. Claims about support, onboarding or reviews need a person.
- It doesn't fetch competitor pages. Someone saves a copy as JSON, which keeps a record of what the page said and when it was saved.
- It doesn't measure whether a card changes win rate. That needs deal outcomes joined to card use.

## How it was made

Built with Claude from Mei's PMM process.
