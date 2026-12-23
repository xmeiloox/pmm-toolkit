# Launch tiering

Tiers a quarter of launches with rules you can edit, puts them on a calendar, flags collisions and lists who signs off on what.

[Try it in your browser](https://xmeiloox.github.io/work/tool-launch-tiering.html)

![Launch tiering running on made-up sample data](docs/demo.png)

```
$ python3 launch_tiering.py examples/sample-quarter.json --signoffs examples/signoffs.json
L01  day 14  tier 1  score 6  FIX         Reply Assist GA
      - Depends on L02 (Help center sync API), which ships later on day 21
      - Another tier 1 launch the same week: L03
L03  day 15  tier 1  score 3  FIX         New Pro plan pricing
      - Another tier 1 launch the same week: L01
L02  day 21  tier 3  score 2  NOT SIGNED  Help center sync API
L04  day 28  tier 2  score 5  FIX         SSO for the Team plan
      - Lands in a blackout: Earnings quiet period (day 26 to day 30)
L05  day 35  tier 3  score 0  READY       Mobile dark mode
L06  day 48  tier 1  score 6  NOT SIGNED  Recap summaries GA
...
13 launches: 4 tier 1, 5 tier 2, 4 tier 3. 8 flags on 7 launches.
```

`demo.html` draws the quarter as a calendar in the browser. Click a launch for its score, flags and checklist, or edit the rules and run again. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## Who it's for

PMM operations and launch leads who run a quarter of launches across several product teams. Tiering decides how much of the company each launch gets: a tier 1 launch gets press, enablement, legal review and a go or no-go meeting, a tier 3 gets a release note. When tiers are argued launch by launch, everything becomes tier 1. Written rules end that argument, and the calendar shows the clashes nobody sees in a spreadsheet.

The quarter is sample data: 13 made-up launches for Deskmere, a made-up help desk company, across one quarter. Days are written day 1, day 2 and so on from the first day of the quarter, and `rules.json` names the weekday of day 1 so the calendar weeks start on Monday. Calendar dates (YYYY-MM-DD) work too; use one style per plan.

## Run it

```
python3 launch_tiering.py examples/sample-quarter.json                                  # tiers and flags
python3 launch_tiering.py examples/sample-quarter.json --signoffs examples/signoffs.json  # plus who has signed
python3 launch_tiering.py examples/sample-quarter.json --checklist L01                    # one launch's owner checklist
python3 launch_tiering.py examples/sample-quarter.json --json                             # the full plan for a dashboard
python3 -m pytest -q
```

Python 3.8 or newer, nothing to install. It exits with 1 when any launch has a flag, so a planning script can stop on it.

## How it works

1. **Score each launch** (plain rules). Points for customer impact (all, most, some, few), revenue at stake and risk, all set in `rules.json`. Every tier shows its working, for example: impact most +2, revenue $640,000 +3, risk medium +1.
2. **Map the score to a tier** (plain rules). 6 or more is tier 1, 3 or more is tier 2, the rest tier 3.
3. **Apply overrides** (plain rules). A pricing change is always tier 1, because it touches every customer's bill even when the score is low. A high-risk launch is at least tier 2. Overrides are listed in the tier's reasons.
4. **Build the calendar** (plain rules). Week by week, Monday start, from the first launch to the end of the quarter.
5. **Flag collisions** (plain rules):
   - two tier 1 launches in one week, since they compete for the same press, sales attention and support staff
   - a launch inside a blackout window, where each window says which tiers it blocks (the customer conference week blocks tiers 2 and 3 so tier 1 launches get the stage)
   - a launch that depends on something shipping after it
   - a dependency that isn't on the calendar at all
   - a launch outside the quarter
6. **Owner checklist** (plain rules). Each tier has its list of tasks, who does each one and who signs off: 8 items for tier 1, 5 for tier 2, 2 for tier 3.
7. **Sign-off** (people decide). A launch is READY only when it has no flags and every sign-off on its checklist is in. Flags beat sign-offs: a fully signed launch in a blackout is still FIX. Moving a date or changing a rule is a person's call; the tool only shows what breaks.

## How it was tested

`python3 -m pytest -q` runs 19 tests. All 19 pass.

- On the sample quarter: 4 tier 1, 5 tier 2 and 4 tier 3 launches, with 8 flags on 7 of the 13 launches. Each flag type is caught at least once.
- Two launches are READY, four are NOT SIGNED, seven need a fix.
- Moving the pricing launch to the week before clears both collision flags it caused, and only those.
- Changing the tier cutoffs in a copy of the rules changes the tiers, with no code change.
- `check.js` produces the identical plan to the Python on the sample quarter, so the browser calendar shows what the command line says.

## What it can't do yet

- It doesn't move launches for you. It flags the clash and a person picks the new date.
- It doesn't track team capacity, so it won't notice one PMM carrying three launches in a week.
- Revenue at stake and customer impact are typed in. The tool can't check them.
- Blackouts and dependencies are by day only, not by time of day or time zone.

## How it was made

Built with Claude from Mei's PMM process.
