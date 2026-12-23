# Partner fit score

Ranks integration and channel partners with weights you can see and change, then shows which tiers would flip if you weighted things a little differently.

[Try it in your browser](https://xmeiloox.github.io/work/tool-partner-fit-score.html)

![Partner fit score running on made-up sample data](docs/demo.png)

```
$ python3 partner_fit.py examples/partners.json
Tendripay: 95.5 -> Tier 1
...
Oxmere CRM: 75.3 -> Tier 2
  ...
  - Score alone puts it in Tier 1, but readiness is 25 and Tier 1 needs 50: a joint launch needs a partner who can sell it on day one
...
Wayfarrow: 73.9 -> Tier 1  NEEDS A PERSON: tier flips when weights move
  ...
  ~ flips under comarketing history weight 15% to 25%: Tier 2
...
Co-marketing plan by tier:
  Tier 1 (2, MDF $30,000): Tendripay, Wayfarrow
  Tier 2 (4, MDF $20,000): Oxmere CRM, Whitlorn Trade Group, Ledgerfen, Dellmarch Payroll
  ...
UNSURE: a person should set the tier for Wayfarrow, Whitlorn Trade Group, Crewlark, Textvale SMS, Stockmere Inventory
```

## Who it's for

Partner and ecosystem PMMs who decide each quarter which partners get a joint launch, which get a blog post and which wait. Tiering usually lives in a spreadsheet where nobody can tell why a partner landed where it did, or whether a small change in priorities would reshuffle the list.

## How to run it

```
python3 partner_fit.py examples/partners.json                                      # tiers, reasons, plan
python3 partner_fit.py examples/partners.json --approvals examples/approvals.json  # with a person's decisions
python3 partner_fit.py examples/partners.json --weights examples/weights-readiness-first.json
python3 partner_fit.py examples/partners.json --json                               # full result
python3 -m http.server   # then open http://localhost:8000/demo.html to move the weights with sliders
```

Python 3 standard library only. Exit code 0 means every fragile tier has a decision (READY), 1 means a person still has to decide (UNSURE).

## How it works

1. **Plain rules.** Each partner's raw facts become four scores from 0 to 100, with points set in `weights.json`: customer overlap (shared customers as a share of ours, full marks at 20%), product fit (integration live or in beta, shared use cases, same buyer), readiness (signed agreement, named partner manager, trained sales team, marketplace listing) and co-marketing history (delivered campaigns add points, missed ones take them away).
2. **Plain rules.** A weighted total sets the tier. Gates can hold a partner back: Tier 1 needs readiness of 50 or more, Tier 2 needs product fit of 50 or more. When a gate moves a partner down, the reason says so.
3. **Plain rules.** Every partner gets a short reason: the score breakdown, how far it is from the next tier, its weakest factor and its readiness gaps.
4. **Plain rules.** The sensitivity check moves each weight up and down by 10 points, rebalances the others, and recomputes every tier. Any partner whose tier changes in one of those eight runs is marked fragile.
5. **A person decides.** Fragile tiers go to a person, who records the call in `approvals.json` with a name and a note. The run stays UNSURE until every fragile tier has a decision.
6. **Plain rules.** The co-marketing plan per tier (what each tier gets, what we ask of the partner, MDF per partner) comes from `weights.json` and is totaled for the final tiers.

No AI is used. Tiering a partner is a judgment call, so the tool shows its arithmetic and hands the close calls to a person.

## How it was tested

`python3 -m pytest -q` runs 19 tests. All 19 pass.

- 12 made-up partners for a made-up company (Dispatchwell, scheduling software for home service teams). With the default weights the tiers come out 2 in Tier 1, 4 in Tier 2, 5 in Tier 3 and 1 Not now, and 5 of the 12 partners are fragile.
- Four partners (Tendripay, Oxmere CRM, Yewcrest Reviews, Formhollow) were worked out by hand and match: for example Tendripay is 0.35 x 100 + 0.30 x 100 + 0.20 x 100 + 0.15 x 70 = 95.5.
- Both gates are tested: Oxmere CRM scores 75.3 and is held at Tier 2 by readiness; Yewcrest Reviews scores 59.2 and is held at Tier 3 by product fit.
- A second weights file (readiness first) produces a different answer key, which shows the weights in JSON drive the result without code changes.
- With the sample decisions in `approvals.json`, the run turns READY and the MDF totals follow the final tiers ($30,000 for Tier 1, $20,000 for Tier 2).
- `check.js` runs the same scoring in the browser. One test runs it under Node on three setups (default weights, readiness-first weights, default plus decisions) and fails if any field differs from Python.

These tests show the rules work as written. They don't show the weights are the right ones for a real partner program.

## What it can't do yet

- It only knows what you type into `partners.json`. It doesn't pull shared customers from a CRM or partner portal.
- Readiness and fit are yes or no items. A half-trained sales team counts as not trained.
- The sensitivity check moves one weight at a time. It doesn't try two weights moving together.
- It doesn't track sourced or influenced pipeline after the program runs.

## How it was made

Built with Claude from Mei's PMM process.
