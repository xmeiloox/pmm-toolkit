# Activation finder

Finds the first-week actions that separate users who stay from users who leave, and warns when an action is only a sign of a user who was already engaged.

[Try it in your browser](https://xmeiloox.github.io/work/tool-activation-finder.html)

![Activation finder running on made-up sample data](docs/demo.png)

```
$ python3 activation_finder.py examples/events.csv
3000 users, 32.5% active in days 28 to 34. Tested on 2099, checked on 901 held out.

AHA CANDIDATE    invited_teammate
    ...
    holds on held-out users and survives the engagement check
AHA CANDIDATE    connected_chat
    reach 15%, kept 51% vs 28% (1.84x); held-out gap +16.6 pts [+7.6 pts to +25.5 pts]; same-activity gap +19.5 pts
    holds on held-out users and survives the engagement check
...
ENGAGEMENT SIGN  opened_mobile_app
    reach 25%, kept 40% vs 29% (1.38x); held-out gap +16.3 pts [+8.7 pts to +23.9 pts]; same-activity gap -0.4 pts
    among users equally active in week one, only 0% of the gap remains
...
TOO COMMON       commented
    reach 96%, kept 32% vs 12% (2.76x); ...
    96% of users do it, so it only singles out the few who barely showed up
...
Aha candidates to test next: invited_teammate, connected_chat
These are correlations. Prove cause with an experiment, such as prompting half of new users to do the action.
```

## Who it's for

PLG and self-serve product marketers who own activation: the onboarding emails, the empty states, the in-app checklist. Before you point all of that at one action, you want to know the action matters and isn't just something busy people happen to do.

## Why it exists

Ranking actions by retention lift is the usual way to find an aha moment, and it misleads. In this sample the biggest raw lift belongs to leaving a comment (2.76x). Almost everyone comments, so the 4% who don't are people who never really showed up. Next comes being active three days in week one, which describes an engaged user rather than making one. If you built onboarding around either, nothing would change. The two actions that really move retention in this made-up data rank third and fourth by raw lift.

## How to run it

```
python3 activation_finder.py examples/events.csv          # readable report
python3 activation_finder.py examples/events.csv --json   # for other tools
python3 eval_truth.py                                     # score it against the hidden truth
python3 make_sample.py                                    # rebuild the sample file
```

Python 3 and nothing to install. Your own file needs three columns: `user_id`, `day` (0 is signup day) and `event`. Settings live in `config.json`: the candidate actions and how many times each must happen, the retention window, the held-out share and the cutoffs.

`activation.sql` is the first look in SQL (SQLite): retention for doers versus non-doers of each action. The tests check it returns the same counts as the Python.

`demo.html` and `demo.js` run the same analysis in a browser. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## How it works

All of it is plain statistics. No AI.

1. **Rule.** Each user is split into a training group (70%) or a held-out group (30%) by a fixed hash of their ID, so the split never changes between runs or between Python and the browser.
2. **Rule.** A user counts as retained if they show up on any day from 28 to 34. For each candidate action, it compares retention for users who did it in days 0 to 6 against users who didn't, on the training group only.
3. **Rule.** Actions done by under 3% of users are too rare to trust. Actions done by over 90% are too common to mean anything.
4. **Statistics.** With 12 candidates, one will look good by luck. So each needs to clear a higher bar on the training group (a Bonferroni correction: z of 2.87 instead of 1.96).
5. **Statistics.** Survivors are checked again on held-out users. The gap has to be above zero across the whole 95% interval, or the verdict is DIDN'T HOLD.
6. **Statistics.** The engagement check: it compares doers and non-doers among users who were equally busy in week one (active days plus all their other actions). If less than half the gap survives, the action is an ENGAGEMENT SIGN.
7. **A person decides.** The output is a short list of candidates to test, never a finding. The next step is an experiment, such as prompting half of new users to invite a teammate and comparing retention.

## How it was tested

The sample is a made-up app called Gatherloom with made-up signups and events. `make_sample.py` gives each user a hidden engagement level the finder never sees. Only two actions truly raise retention: inviting a teammate and connecting a chat app. Opening the mobile app, commenting and creating a board only track engagement. Using a template and exporting a PDF do nothing. Viewing pricing lowers retention a little.

- On the sample file it names exactly the two real drivers and flags all six engagement-only candidates.
- `eval_truth.py` rebuilds the sample with 50 different seeds and scores each run against the truth. Inviting a teammate was named in 50 of 50 runs, connecting a chat app in 46 of 50. An engagement-only action was wrongly named as a candidate in some runs: creating a board 4 times, commenting 4 times, opening the mobile app 2 times. 37 of 50 runs were exactly right.
- An earlier version adjusted for active days alone. It wrongly named commenting in 10 of 20 runs, which is why the check now counts all week-one activity.
- 15 tests (`python3 -m pytest tests`) cover the verdicts on the sample, the statistics helpers, the retention window edges, and two version checks: the browser version returns the same numbers as Python, and the SQL returns the same counts.

These tests show the method recovers a truth planted in the sample. Real products have messier data and confounders the sample doesn't have.

## What it can't do yet

- It finds correlation. It can't prove an action causes retention. Only an experiment can.
- The engagement check only adjusts for activity it can see in week one. Something outside the log, like company size or how the user found you, can still fool it.
- If an action itself makes people more active in week one, the check can wrongly call it an engagement sign, because it controls for the very activity the action caused.
- It looks at one action at a time, not combinations like invited a teammate and connected a chat app.
- It reads a whole file into memory. That's fine for thousands of users, slow for millions.

## How it was made

Built with Claude from Mei's PMM process.
