# ROI case builder

Builds a buyer ROI case from numbers a rep can fill in, and refuses to print one headline number when the range is too wide or an input has no source.

[Try it in your browser](https://xmeiloox.github.io/work/tool-roi-case-builder.html)

![ROI case builder running on made-up sample data](docs/demo.png)

```
$ python3 roi_case.py examples/willowmarch-animal-clinic.json
Willowmarch Animal Clinic, 2 locations (sample)

                          Conservative      Expected     Best case
Yearly benefit                  $4,380       $29,866       $85,330
First-year cost                $40,476       $37,136       $37,026
First-year net value          -$36,096       -$7,270       $48,304
Payback (months)                 never          22.5           2.9

What moves the answer most (one input low to high, the rest expected):
  Share of no-shows prevented                       $24,576  31%
  Share of that time saved                          $20,020  25%
  Hours per staff per week on booking calls         $15,288  19%
  Share of missed visits never rebooked              $5,990  7%
  Share of appointments missed today                 $3,686  5%

  - Range too wide: -$36,096 to $48,304 is 11.6x the expected value (limit 1.5x). Narrow share of no-shows prevented first.
  - The conservative case loses money in year one (-$36,096).
UNSURE: No single number. First-year net value is somewhere from -$36,096 to $48,304.
```

The product (Pawvine Desk, appointment scheduling and reminder software for veterinary clinic groups), its prices and all three buyers are made up.

## Who it's for

Vertical SaaS and enterprise PMMs who give sales an ROI calculator. Most calculators print one big number from the vendor's best assumptions. A buyer's finance team then finds the one input nobody can back up, and the deal loses trust. This version shows the range, names the input that moves it most, and makes the rep source each number before a headline appears.

## Run it

```
python3 roi_case.py examples/fernhollow-veterinary.json      # READY
python3 roi_case.py examples/sorrelbrook-pet-hospital.json           # FIX: three inputs have no source
python3 roi_case.py examples/willowmarch-animal-clinic.json   # UNSURE: range too wide
python3 roi_case.py examples/fernhollow-veterinary.json --json
```

Python 3, nothing to install. Exit code 0 only for READY, so a script can stop a deck from going out.

## How it works

1. **Inputs (a person).** The rep copies an example file and fills in each input as low, expected and high, plus where the number came from (a time study, an invoice, a pilot). One file per buyer.
2. **Math (formulas).** First-year numbers:
   - staff time saved = staff x hours per week on booking calls x 52 x share saved x loaded hourly cost
   - no-shows avoided = locations x appointments per month x 12 x no-show rate x share prevented, each worth the follow-up cost plus the share never rebooked x the average visit
   - plus current tools replaced
   - cost = price x locations x 12, plus implementation and training time
   - payback = one-time cost / (monthly benefit minus monthly subscription)
3. **Scenarios (rule).** The tool tries every mix of low and high ends and keeps the worst one for the buyer as the conservative case and the best one as the best case. It tries them all because one input can push both ways: a higher hourly cost raises the value of time saved and also the cost of training time.
4. **Sensitivity (rule).** Each input moves from low to high with the rest at expected. The biggest swing goes on top. That row is what the rep should pin down next.
5. **Verdict (rule).**
   - UNSURE if the gap between conservative and best is more than 1.5 times the expected value, the conservative case loses money, or payback runs past 24 months. No single number is printed, only the range.
   - FIX if any input's source is blank or a placeholder like assumed, TBD or rep estimate. Inputs in the top 3 drivers are marked.
   - READY otherwise, with one headline, its range and payback.
6. **Send (a person).** The rep decides what goes in the deck. Limits and weak-source words live in `model.json`.

No AI. A finance team needs to rerun the math and get the same answer.

`roi.js` runs the same math in a browser, and `demo.html` lets a rep change any input or source and watch the verdict change. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## How it was tested

```
python3 -m pytest -q
15 passed, 6 subtests passed in 0.59s
```

- The expected case for Fernhollow is checked against numbers worked by hand: $81,536 in staff time, $51,609.60 in no-shows avoided, $43,152 in subscription, $16,568 one-time, $77,625.60 first-year net value, payback 2.1 months.
- Conservative never beats expected and expected never beats best on any example. The conservative case for Willowmarch is checked against the worst of all 4,096 mixes of ends (-$36,096), which catches the hourly cost pushing both ways. Price and training push the answer down, time saved pushes it up, and fixed inputs stay out of the sensitivity table.
- The three samples get READY, FIX and UNSURE. Widening one input on the READY buyer (time saved from 45 to 55% into 10 to 80%) flips it to UNSURE. A price that makes the conservative case lose money flips it to UNSURE even though the range is narrow.
- An UNSURE case never prints the expected number. Weak sources are caught regardless of case or spaces.
- One test runs `roi.js` on all three examples and fails if any verdict, headline, flag, sensitivity order or scenario differs from Python.

These tests show the math and rules work as written. The sample sources are made up, so they don't show any real buyer's return.

## What it can't do yet

- First year only. No multi-year view, discounting or price increases.
- The model is built for one made-up product. Another product needs its own formulas in `compute()` and `roi.js`.
- Conservative and best cases stack the inputs' extremes at once, which is wider than real life. That is on purpose for a buyer-facing number, and it is why the limit is 1.5 and not 1.
- It checks that a source is written down, not that the source is right.

## How it was made

Built with Claude from Mei's PMM process.
