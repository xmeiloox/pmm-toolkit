# Win/loss themes

Groups win/loss interview notes into loss themes and tells you which themes have enough deals behind them to act on.

[Try it in your browser](https://xmeiloox.github.io/work/tool-win-loss-themes.html)

![Win/loss themes running on made-up sample data](docs/demo.png)

```
$ python3 themes.py examples/deals.json
42 losses: 35 placed by rules, 1 by similarity, 0 by the model, 6 waiting for a person
  Price                  10 deals  OK      SMB 5, Mid-market 2, Enterprise 3  |  under $25K 5, $25K to $100K 2, over $100K 3
  Missing feature         7 deals  OK      SMB 3, Mid-market 4, Enterprise 0  |  under $25K 3, $25K to $100K 4, over $100K 0
  Security review         7 deals  OK      SMB 0, Mid-market 1, Enterprise 6  |  under $25K 0, $25K to $100K 1, over $100K 6
  Implementation effort   5 deals  OK      SMB 3, Mid-market 1, Enterprise 1  |  under $25K 3, $25K to $100K 1, over $100K 1
  No decision             4 deals  UNSURE  SMB 1, Mid-market 2, Enterprise 1  |  under $25K 1, $25K to $100K 2, over $100K 1
  Champion left           3 deals  UNSURE  SMB 0, Mid-market 0, Enterprise 3  |  under $25K 0, $25K to $100K 0, over $100K 3
  Win rate by segment: SMB 10 of 23, Mid-market 4 of 17, Enterprise 4 of 20
  For a person: D012 (no keyword and no usable CRM field): They wanted reports we can't build yet.
  ...
```

## Who it's for

Enterprise and sales-led PMMs running a win/loss program. CRM loss reasons are often blank or set to `Other`, and the real reason sits in call notes. This reads both, groups losses into themes by segment and deal size, and refuses to call something a theme until enough deals back it. In the sample, security review shows up as an Enterprise problem (6 of 7 deals over $100K), which is the kind of finding that changes a narrative or a roadmap ask.

## How to run it

```
python3 themes.py examples/deals.json                                # rules, then the offline similarity pass (default)
python3 themes.py examples/deals.json --mode off                     # rules only
python3 themes.py --eval eval/heldout.json examples/deals.json       # held-out eval
ANTHROPIC_API_KEY=... python3 themes.py examples/deals.json --mode llm   # optional live model pass
```

Python 3, nothing to install. `demo.html` runs the rules and the similarity pass in a browser with `check.js`. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## How it works

1. **Keyword and field rules (plain rules).** Each theme has a keyword list in `rules.json`, and CRM picklist values map to themes. A note with one clear keyword winner gets that theme. If the CRM field names a different theme, the note goes to a person instead of guessing. A keyword tie is broken by the CRM field when it agrees with one side. A useful CRM field alone places the deal at medium confidence.
2. **Second pass, only for what the rules couldn't place.** By default this runs offline: it finds the most similar note the rules already placed (word overlap) and borrows its theme if the overlap is at least 20%. With `--mode llm` it asks Claude instead (the cheapest model, `claude-haiku-5-5`, since the rules already did the easy part) for a theme and a confidence. The key comes from the `ANTHROPIC_API_KEY` environment variable and is never stored. Answers under 70% confidence are not used.
3. **A person decides the rest.** Anything still unplaced lands in a queue with the reason it couldn't be placed: no keyword, a keyword tie, or a note that disagrees with the CRM field.
4. **Enough deals behind each claim (plain rules).** A theme with fewer than 5 deals is marked UNSURE. The report also names segment and size cells with 5 or more deals, so a claim that security review is an Enterprise problem has its count next to it.

## How it was tested

`python3 -m pytest` runs 12 tests. All 12 pass.

- **Sample deals:** 60 made-up deals (42 losses, 18 wins) written by `examples/make_sample.py` with a fixed seed. Rules placed 35 losses, the similarity pass placed 1, and 6 went to a person. Every one of the 35 rule placements matches the reason the generator used.
- **Held-out eval:** 24 made-up loss notes in `eval/heldout.json`, written after the keyword lists were set, with phrasing the rules weren't built around. Each note's label was assigned by hand when the note was written. They are sample labels, not a real team's. Rules placed 14 and agreed with the label on all 14. The similarity pass placed 1 more, also correct. The other 9 went to a person: 7 had no keyword or useful CRM field (like "The number never landed with the COO") and 2 were keyword ties (like "Budget was fine; they needed SOC 2 Type II"). So: 15 of 15 placed notes agree, and 9 of 24 (38%) need a person.
- **Routing:** a test with stand-in model answers checks that a 90% answer is used and a 40% answer goes to a person. Another checks the live pass refuses to run without a key, and one scans the repo for anything that looks like a stored key.
- **Same answers in the browser:** one test runs `check.js` in Node on the sample and the held-out set and fails if any result differs from Python.

The rules and the held-out notes come from the same author, so 100% agreement on placed notes says the rules are careful, not that they would hold on a real team's notes. The 38% sent to a person is the more honest number: plain rules miss notes that never name the reason.

## What it can't do yet

- The live model pass has not been measured against the held-out set here; no key was used in this build. Run `--eval` with `--mode llm` to get that number before trusting it.
- It themes losses only. Win reasons are counted per segment but not grouped.
- Keywords are matched as plain text, so a note saying price was not the issue still counts as a price mention.
- One theme per deal. Real losses often have two reasons.

## How it was made

Built with Claude from Mei's PMM process.
