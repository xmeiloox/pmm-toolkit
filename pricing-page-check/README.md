# Pricing page check

Checks a SaaS pricing page against a buyer price survey before it goes live: price range, tier fences and price jumps.

[Try it in your browser](https://xmeiloox.github.io/work/tool-pricing-page-check.html)

![Pricing page check running on made-up sample data](docs/demo.png)

```
$ python3 pricing_check.py examples/planmoor.json examples/survey.json
Planmoor project tracker (sample pricing page)
  Free       $0       0 answers  free
  Starter    $19     72 answers  buyers accept $18 to $25, best $20
  Team       $49     68 answers  buyers accept $41 to $57, best $48
  Business   $149    62 answers  buyers accept $78 to $108, best $88
  - Business at $149 is above what buyers accept ($78 to $108)
  - Starter is enough for 57% of Team buyers; fences that barely pull: seats
  - Team to Business costs 3.04x more, but buyers value it 1.83x more
BLOCK: 3 reasons
```

## Who it's for

Pricing and packaging PMMs. A tiering proposal needs three answers before anyone signs off: what each tier can charge, whether the fences between tiers make buyers move up, and whether each step up in price buys a matching step up in value. This checks all three against a willingness to pay survey and gives one verdict a pricing committee can argue with.

## How to run it

```
python3 pricing_check.py examples/planmoor.json examples/survey.json        # original page
python3 pricing_check.py examples/planmoor-fixed.json examples/survey.json  # revised page: SHIP
python3 pricing_check.py --planted examples/survey.json                     # planted error test
```

Python 3, nothing to install. It exits with 1 on FIX or BLOCK, so it can stop a build. `demo.html` runs the same check in a browser with `check.js`. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## How it works

1. **Price range per tier (plain rules).** Each survey answer has the four Van Westendorp prices: too cheap, cheap, expensive, too expensive. For each tier the tool walks a whole dollar grid and finds where the curves cross: the low end (fewer people call it too cheap than expensive), the best price (too expensive overtakes too cheap) and the high end (too expensive overtakes cheap). A price above the high end is a BLOCK. Below the low end is a FIX, since buyers read it as cheap.
2. **Fence leaks (plain rules).** Each respondent also says what they need: seats, projects and features. For each pair of tiers, the tool counts how many buyers of the higher tier would be fully served by the lower one. At 50% that is a FIX, at 70% a BLOCK. It also scores each fence by how many higher tier buyers it actually pulls up and names any that pull under 25%.
3. **Price jump against value jump (plain rules).** The ratio of list prices between tiers is compared with the ratio of the best prices buyers gave. If the price jump is more than 1.25 times the value jump, the step up is a FIX.
4. **Verdict (plain rules).** BLOCK beats FIX beats UNSURE beats SHIP. A tier with fewer than 30 answers gets UNSURE instead of a range.
5. **A person decides.** The tool never edits the page. The pricing owner reads the reasons and chooses what to change. All thresholds live in `rules.json`, so a team can set its own.

No step uses AI. Pricing math is arithmetic, so it stays in plain code where anyone can check it.

## How it was tested

`python3 -m pytest` runs 11 tests. All 11 pass.

- **Sample survey:** 202 made-up answers across Starter (72), Team (68) and Business (62), written by `examples/make_sample.py` with a fixed seed.
- **Two sample pages:** the original page gets BLOCK for 3 reasons. The revised page (Starter capped at 5 seats and 15 projects, time tracking moved to Team, Business at $99) gets SHIP.
- **Planted errors:** 11 copies of the revised page, 8 with leaks planted on purpose (9 leaks in all) and 3 controls with small changes that should not leak. The check caught 9 of 9 planted leaks with 0 false alarms. The weakest catch was a leak where the lower tier was enough for 57% of higher tier buyers.
- **Worked by hand:** a four person survey whose crossing points were worked out on paper.
- **Same answers in the browser:** one test runs `check.js` in Node on both pages and the planted set and fails if any result differs from Python.

The planted errors were written alongside the rules, so they show the rules work as written. They don't measure how it would do on a real company's survey.

## What it can't do yet

- It reads one survey per tier from people who picked that tier. It doesn't run conjoint or estimate demand at each price.
- When answers barely overlap, the best price sits at the first price where nobody calls it too cheap or too expensive. With real, noisier answers this is rarer, but small samples can still land there.
- Value jump uses the survey's best price as the stand in for value. It doesn't weigh individual features.
- Prices are flat per workspace. Per seat and usage pricing aren't modeled yet.

## How it was made

Built with Claude from Mei's PMM process.
