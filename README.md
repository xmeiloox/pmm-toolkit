# PMM toolkit

A set of small working tools, one for each product marketing job. Every company, product, person and number in them is made up. Each tool has its own folder with a README, sample data, tests and a demo that runs in the browser.

Built with Claude from Mei's PMM process.

Portfolio: https://xmeiloox.github.io

## The tools

### Pricing and packaging

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [pricing-page-check](pricing-page-check/) | Checks a SaaS pricing page against a buyer price survey before it goes live: price range, tier fences and price jumps. | Caught 9 of 9 planted packaging leaks with 0 false alarms across 11 test pages and 202 sample survey answers. |

### Competitive intelligence

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [battlecard-check](battlecard-check/) | Tells you which battlecard claims are unsourced, stale or contradicted by the competitor's own page before sales repeats them. | Caught 14 of 14 planted problems (unsourced, stale, contradicted claims and unproven win themes) with 0 false alarms; the sample card scored 43/100 before fixes and 100/100 after. |

### Enterprise and sales-led

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [win-loss-themes](win-loss-themes/) | Groups win/loss interview notes into loss themes and tells you which themes have enough deals behind them to act on. | On a held-out set of 24 made-up loss notes with sample labels, all 15 notes it placed matched the label and the other 9 went to a person instead of being guessed. |
| [roi-case-builder](roi-case-builder/) | Builds a buyer ROI case from numbers a rep can fill in, and refuses to print one headline number when the range is too wide or an input has no source. | For a 2-location sample buyer it refused a headline: first-year value ran from -$36,096 to $48,304, 11.6 times the expected value, and it named the input to pin down first. |

### Sales enablement

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [enablement-coverage](enablement-coverage/) | Checks sales calls against the message house: which objections reps hear with no approved answer, which value props never get said, which proof points are out of date, and it builds a certification quiz with an answer key. | On 32 made-up held-out call lines the rules matched with 100% precision and 52% recall, and on 12 sample calls they surfaced an unanswered AI objection raised in 4 calls plus a stale proof point quoted in 3. |

### Lifecycle, retention and self-serve

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [lifecycle-journey-check](lifecycle-journey-check/) | Replays a lifecycle program over your event log and tells you, message by message, whether to keep it, fix it, cut it, or wait for more users. | On 2,000 sample users it gave all 7 messages the verdict their planted setup called for; across 30 regenerated logs, 205 of 210 verdicts matched. |
| [activation-finder](activation-finder/) | Finds the first-week actions that separate users who stay from users who leave, and warns when an action is only a sign of a user who was already engaged. | On the sample signups it named both real retention drivers and flagged all 6 engagement-only actions; across 50 regenerated samples it was exactly right in 37. |

### Launch and PMM operations

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [launch-tiering](launch-tiering/) | Tiers a quarter of launches with rules you can edit, puts them on a calendar, flags collisions and lists who signs off on what. | On a sample quarter of 13 launches it assigned 4 tier 1, 5 tier 2 and 4 tier 3, raised 8 scheduling flags across 7 launches (same-week tier 1 clashes, blackouts, late or missing dependencies, a date outside the quarter), and marked only 2 launches ready to go. |

### AI product marketing

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [ai-feature-eval](ai-feature-eval/) | Checks each marketing claim about an AI feature against test results and says SUPPORTED, NOT SUPPORTED or UNSURE, with wording the evidence does support. | Of 7 sample claims about a made-up AI summarizer, the evidence supported 2, did not support 2 (including 9 out of 10 accurate, when the held-out result was 18 of 24) and left 3 unsure, with the scorer agreeing with sample hand grades on 17 of 20 (kappa 0.625). |

### Technical and developer

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [release-notes-check](release-notes-check/) | Compares developer release notes to the engineering changelog and blocks the notes when they promise something that didn't ship, skip something that did, or hide a breaking change. | Caught all 8 problems planted in a sample draft and 12 of 12 single planted errors, with no false flags on the fixed notes. |

### Consumer and mobile

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [store-listing-check](store-listing-check/) | Checks App Store and Google Play listings in every language, plus the LiveOps calendar, before a store update goes out. | Found 17 issues across 10 kinds of check in 6 sample listings and a 5-event calendar, including 2 that weren't planted; the fixed files pass with 0. |

### Partner and ecosystem

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [partner-fit-score](partner-fit-score/) | Ranks integration and channel partners with weights you can see and change, then shows which tiers would flip if you weighted things a little differently. | Across 8 runs that each move one weight by 10 points, 5 of 12 sample partners change tier at least once; those 5 wait for a person's call before the plan is READY. |

### Fintech

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [fintech-claims-precheck](fintech-claims-precheck/) | Flags risky wording, missing disclosures and unsupported claims in fintech marketing copy, then hands a marked-up list to the person who does compliance review. It never approves anything. | Across five sample pieces of copy it raised all 26 flags in the checked answer key, and the corrected savings page came back with 0 flags and still went to review. |

### Marketing and GTM engineering

| Tool | What it does | Result on sample data |
| --- | --- | --- |
| [signal-to-play](signal-to-play/) | Turns account signals into a ranked list of plays (which message, which channel, which owner) and stops at a human approval queue before anything would reach the CRM. | On held-out accounts, all of the top 20 carried the sample label for worth acting on, against 9 of 20 when ranking by number of signals. |

## Where AI is used and where it isn't

- Plain rules do every check that has a yes or no answer: a price matches or it doesn't, a claim has a source or it doesn't. Those checks give the same answer every time and need no model.
- Four tools have an optional Claude pass for the part that needs reading or writing: [enablement-coverage](enablement-coverage/) and [win-loss-themes](win-loss-themes/) send only the lines the rules couldn't place to a small model, [release-notes-check](release-notes-check/) can draft notes and then traces every drafted line back to the changelog, and [signal-to-play](signal-to-play/) can draft the first touch and checks each draft before it is queued. The key is read from `ANTHROPIC_API_KEY` in your environment and never stored. All four run offline by default, and their tests need no key.
- Every tool stops at a person. None of them sends, publishes, approves or edits anything by itself.
- Each README says how the tool was tested, with a held-out set or planted errors where that applies, and what it can't do yet. The Claude passes have been tested with stand-in replies only, not against the live API.

## How to run a tool

You need Python 3. The tools use the standard library. Node is needed for the tests that compare the browser demo with the Python results.

```
git clone https://github.com/xmeiloox/pmm-toolkit
cd pmm-toolkit/pricing-page-check
python3 pricing_check.py examples/planmoor.json examples/survey.json
```

The other tools work the same way, and each folder's README gives its own command. To see a tool's browser demo, run `python3 -m http.server` in its folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

To run the tests, from a tool's folder for that tool or from the top of the repo for all 14:

```
pip install pytest
python3 -m pytest -q
```

## License

MIT, see [LICENSE](LICENSE).
