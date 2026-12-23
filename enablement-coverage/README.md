# Enablement coverage

Checks sales calls against the message house: which objections reps hear with no approved answer, which value props never get said, which proof points are out of date, and it builds a certification quiz with an answer key.

[Try it in your browser](https://xmeiloox.github.io/work/tool-enablement-coverage.html)

![Enablement coverage running on made-up sample data](docs/demo.png)

```
$ python3 coverage.py examples/message_house.json examples/calls.json
Trackvale AP (sample product): 12 calls, checked today

Objections with no approved answer (10 lines):
  - ai: heard in 4 calls (C01, C02, C05, C08)
      C01: I'm worried the AI will approve a wrong invoice and nobody notices.
      C02: What happens if the AI reads an invoice wrong? Who catches the mistake?
      ...
  - contract: heard in 2 calls (C03, C07)
      ...
  - invoice: heard in 2 calls (C04, C09)
      ...
  - one-off, C06: Who owns the data if we leave? Can we export everything?
  - one-off, C11: Is there a mobile app for approvers?

Objections in the message house:
  OB1 It costs too much: heard 4x, approved answer used 2 of 4
  ...
Value props:
  VP1 Close the books in days, not weeks: said in 3 of 12 calls
  VP2 Catch duplicate and wrong invoices before they are paid: said in 7 of 12 calls; no current proof point
  VP3 Works inside the ERP you already run: said in 4 of 12 calls; no current proof point
  VP4 An audit trail your auditors accept: NEVER SAID; no current proof point

Proof points:
  PP1 Customers close 4 days faster on average: current (197 days old), cited in C01, C10
  PP2 Caught $2.1M in duplicate payments for customers last year: OUT OF DATE (774 days old), cited in C02, C05, C08
  PP3 9 of 10 customers are live within 30 days: OUT OF DATE (456 days old), cited in C06
  PP4 SOC 2 Type II report, renewed every year: current (289 days old), cited in C04, C07

AI pass: off (rules only)
```

## Who it's for

Sales enablement and product marketing teams who own the message house, the battlecards and rep certification. The message house says what reps should say. Call recordings say what they actually say and what buyers actually ask. This puts the two side by side.

## Why it exists

A message house gets written once and then drifts. Buyers start asking something new, reps improvise an answer, and a proof point from two years ago keeps getting quoted because nobody took it out of the deck. In this sample the most common objection isn't in the message house at all: four of twelve buyers worry about the AI approving a wrong invoice, and every rep improvised. Meanwhile three calls quoted a $2.1M figure that is 774 days old.

## How to run it

```
python3 coverage.py examples/message_house.json examples/calls.json           # coverage report
python3 coverage.py examples/message_house.json examples/calls.json --quiz    # certification quiz and answer key
python3 coverage.py examples/message_house.json examples/calls.json --json    # for other tools
python3 eval_matcher.py                                                       # precision and recall on labeled lines
```

Python 3 and nothing to install. The message house is JSON with value props, proof points (with their age in days and a shelf life) and objections (with the approved answer). Calls are JSON snippets of buyer and rep turns, the kind you'd export from a call recorder. Matching rules live in `rules.json`.

`demo.html` and `demo.js` run the rules and the quiz in a browser. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

### Optional AI pass

```
export ANTHROPIC_API_KEY=...        # read from the environment, never stored
python3 coverage.py examples/message_house.json examples/calls.json --llm
```

Without a key, `--llm` says so and runs the rules only. All tests run offline.

## How it works

1. **Rule.** Each value prop, proof point and objection has phrases. A line matches when a phrase appears as whole words. Rep lines that cite a proof point also count for the value prop it backs.
2. **Rule.** A buyer line with no match but with a pushback cue (a question, worried, not sure, too, and so on) is an objection with no approved answer.
3. **Rule.** Those lines are grouped by the word they share across the most calls, so the report says the AI concern came up in 4 calls instead of listing 4 separate lines. Lines that share nothing are one-offs.
4. **Rule.** For known objections, it checks whether the rep's next turn uses the approved answer.
5. **Rule.** A proof point is out of date when its age in days (`age_days`) is past its shelf life (`max_age_days`).
6. **AI, optional.** With `--llm`, only the lines the rules couldn't place go to a small model (Claude Haiku by default, set by `ENABLEMENT_MODEL`), so a 12-call sample costs a handful of short requests. The model returns a match and a confidence.
7. **A person decides.** A match at 80% confidence or more is counted. From 50% to 80% it goes to a list for a person to confirm and is left out of every count until someone decides. Below 50% it's ignored.
8. **Rule.** The quiz has one question per objection (pick the approved answer), one per current proof point (which value prop it backs), and one per stale proof point (spot the one reps should stop using). Stale numbers are never a right answer.

## How it was tested

The sample is a made-up accounts payable product, Trackvale, with 12 made-up calls across three made-up reps.

- `tests/labeled.json` has 68 made-up lines, each labeled by hand when it was written (sample labels, not a real team's). 36 dev lines come from the sample calls, which the phrases were written against. 32 held-out lines were written afterwards and never used to change the phrases.
- On dev lines the phrase rules score 100% precision and 100% recall. On held-out lines precision stays at 100% (11 of 11 matches correct) and recall drops to 52% (11 of 21). The rules never put a line in the wrong place, but they miss paraphrases like "we can't afford this right now". That gap is what the optional AI pass is for.
- The AI pass has not been scored on the held-out set yet, since that needs a key. `python3 eval_matcher.py --llm` scores it, counting lines sent to a person separately.
- 17 tests (`python3 -m pytest tests`) cover the sample report, matching edge cases, the quiz and its key, the AI routing with a stand-in model (confident, unsure, low and broken replies, and that the key never reaches the prompt), the fallback with no key, and a check that the browser version gives exactly the same report and quiz as Python.

## What it can't do yet

- Phrase rules miss paraphrases. Held-out recall is 52% without the AI pass.
- Grouping by a shared word is rough. Two lines about the same worry in different words land as separate one-offs.
- It reads snippets, not whole transcripts, and expects each turn labeled buyer or rep.
- It checks that the approved answer's key phrases appear in the rep's next turn, not that the answer was good.
- The AI pass's accuracy on the held-out set hasn't been measured yet.

## How it was made

Built with Claude from Mei's PMM process.
