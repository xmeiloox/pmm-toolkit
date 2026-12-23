# AI feature eval

Checks each marketing claim about an AI feature against test results and says SUPPORTED, NOT SUPPORTED or UNSURE, with wording the evidence does support.

[Try it in your browser](https://xmeiloox.github.io/work/tool-ai-feature-eval.html)

![AI feature eval running on made-up sample data](docs/demo.png)

```
$ python3 feature_eval.py examples
v1: dev 9/16, held-out 11/24
v2: dev 14/16, held-out 18/24
Scorer vs person: agree on 17 of 20, kappa 0.625 (trusted, needs 0.6)
Regressions v1 to v2: 3 (D10, H05, H09); must-pass: H05 -> FAIL

NOT SUPPORTED Recap gets the key facts right in 9 out of 10 tickets.
              18 of 24 held-out tickets passed (75%). The 95% range is 55% to 88%, against the 90% the claim needs.
              Say instead: In testing, Recap got the key facts right in 18 of 24 support tickets.

...
SUPPORTED     Summaries arrive in under 2 seconds.
              95% of 24 held-out summaries took 1770 ms or less. The slowest took 2640 ms.
              Say instead: 95% of summaries arrive within 1.8 seconds in testing.

NOT SUPPORTED Recap never makes things up.
              1 of 24 held-out summaries added a number that wasn't in the ticket (H17).
              Say instead: Recap writes from the ticket, and the agent should check numbers before acting on them.

UNSURE        Works in Spanish too.
              4 of 6 Spanish held-out tickets passed (67%). The 95% range is 30% to 90%, against the 80% the claim needs.
...
2 SUPPORTED, 2 NOT SUPPORTED, 3 UNSURE
```

`demo.html` runs the same checks in the browser and lets you edit the claims and run again. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## Who it's for

Product marketers launching AI features. The hard part of AI product marketing is saying what the feature does without saying more than it does. This tool puts every claim next to the test that backs it, before the claim reaches a launch page.

The feature is made up: Deskmere Recap summarizes a support ticket for the agent who picks it up. The 40 tickets, both versions' outputs and the hand labels are sample data, written by `examples/build_sample.py`.

## Run it

```
python3 feature_eval.py examples          # readable report
python3 feature_eval.py examples --json   # everything, for a dashboard or another script
python3 -m pytest -q                      # tests
```

Python 3.8 or newer, nothing to install. It exits with 1 when any claim is NOT SUPPORTED or a must-pass ticket got worse, so it can stop a build that would publish the page.

## How it works

1. **The test set** (made by a person). Each ticket lists its key facts and the phrases that count for each one, for example a refund fact counts if the summary says refund or reembolso. Tickets are split into 16 dev tickets, used while writing the rubric, and 24 held out. Claims are judged on the held-out 24 only, so the rubric can't be tuned to flatter the result.
2. **Scoring** (plain rules). A summary passes only if it covers every key fact, adds no number that isn't in the ticket, and stays within 30 words. Each failure gives a reason: missing refund, invented number 49393, too long.
3. **Is the scorer right?** (a person decides, math checks). A person grades 20 summaries by hand (in this sample the grades are made up to stand in for a person's). The tool measures how often the scorer agrees with them (17 of 20) and Cohen's kappa, which discounts the agreement you'd get by luck (0.625). If kappa drops below the cutoff in `rubric.json` (0.6), no claim can be SUPPORTED, because the scorer itself isn't trusted.
4. **Regression check** (plain rules). Lists every ticket the old version passed and the new one fails. Refund tickets are marked must-pass, and a regression on one fails the release.
5. **Verdicts** (plain math). Each claim in `claims.json` names its metric:
   - Pass rates use a 95% range (the Wilson interval). SUPPORTED if the whole range clears the bar, NOT SUPPORTED if the whole range is below it, UNSURE if the bar falls inside. Small samples give wide ranges, so a claim about 6 Spanish tickets lands on UNSURE whatever the result.
   - Speed uses the time 95% of responses come in under, not the average, so a slow tail shows up.
   - A never claim can't be SUPPORTED by any finite test. Zero failures in 24 tickets still allows a true rate up to about 13%.
   - Better than the last version uses an exact test on the tickets where the two versions disagree.
   - A claim the test set doesn't measure, like handle time, is UNSURE and says what study would measure it.
6. **Honest wording** (plain rules). Every verdict comes with a sentence the numbers support.

## How it was tested

`python3 -m pytest -q` runs 19 tests. All 19 pass.

- On the sample data: 2 claims SUPPORTED, 2 NOT SUPPORTED, 3 UNSURE.
- The new version passes 14 of 16 dev tickets (88%) but 18 of 24 held-out tickets (75%). That gap is why claims use the held-out set.
- The new version fixed 9 held-out tickets and broke 2. A gap like that has a 6.5% chance of being luck, above the 5% bar, so the claim that it is more accurate is UNSURE even though it went from 11 to 18.
- The scorer disagreed with the person on 3 of 20 tickets. Two were paraphrases it missed (billed two times instead of charged twice), so it failed good summaries. One was a made-up detail with no number in it, which it passed. Those are the scorer's known blind spots, listed below.
- Other tests check the statistics against known values, the word limit, whole-number matching, that an untrusted scorer turns SUPPORTED into UNSURE, that the sample data rebuilds byte for byte, and that `check.js` gives the identical report.

## What it can't do yet

- The scorer matches phrases. It misses correct paraphrases it wasn't given and made-up details that contain no number. The agreement check exists to measure exactly this.
- It scores recorded outputs. It doesn't call the feature, so a new run means recording new outputs first.
- 40 tickets is enough to show the method, not to back a real launch. The ranges in the report say how far each result can be trusted.
- The hand labels are sample data generated with the tickets to stand in for a person's grades.

## How it was made

Built with Claude from Mei's PMM process.
