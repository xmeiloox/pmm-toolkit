# Lifecycle journey check

Replays a lifecycle program over your event log and tells you, message by message, whether to keep it, fix it, cut it, or wait for more users.

[Try it in your browser](https://xmeiloox.github.io/work/tool-lifecycle-journey-check.html)

![Lifecycle journey check running on made-up sample data](docs/demo.png)

```
$ python3 journey_check.py examples/program.json examples/events.csv
Taskmoor trial onboarding (sample program): 2000 users, log runs to hour 655

KEEP    welcome: sent 1777, held out 223, skipped 0
        lift +11.8 pts [+4.9 to +18.7] (991/1777 vs 98/223)
        - beats its holdout
FIX     day1_nudge: sent 1329, held out 160, skipped 511
        lift +9.0 pts [+1.2 to +16.7] (551/1329 vs 52/160)
        - 87% of sends land within the quiet window of another message
FIX     invite_team: sent 1156, held out 0, skipped 0
        - no holdout, so lift can't be measured; hold out at least 10%
        - 75% of sends land within the quiet window of another message
CUT     feature_tour: sent 872, held out 857, skipped 271
        lift -0.8 pts [-2.9 to +1.3] (41/872 vs 47/857)
        - lift is at most +1.3 pts, below the 3 pt bar
UNSURE  team_upgrade: sent 390, held out 17, skipped 16
        lift +9.2 pts [-2.5 to +21.0] (59/390 vs 1/17)
        - only 17 holdout users; need 100
        - 11% of sends land within the quiet window of another message
UNSURE  calendar_tip: sent 0, held out 0, skipped 0
        - never fires: nobody in the log did connected_calendar
FIX     trial_ending: sent 1798, held out 202, skipped 0
        lift +10.6 pts [+8.4 to +12.8] (187/1600 vs 2/178)
        - 11% of sends go to people who already did upgraded; add it to skip_if_done

1704 users got two messages inside the quiet window.
Dead end: after feature_tour, 380 users did used_template and the program has nothing next.
Verdicts: 1 KEEP, 3 FIX, 1 CUT, 2 UNSURE
```

## Who it's for

Lifecycle and retention marketers who build journeys in a customer messaging tool. The journey canvas shows the logic you meant. It doesn't show what happens when real users move through it at real speeds: two messages stacking up on day one, a reminder going to someone who already did the thing, a branch nobody ever reaches.

## Why it exists

Lifecycle messages often get judged on open and click rates, and a message with a great click rate can still change nothing. The honest test is a holdout: a slice of users who don't get the message, compared with those who do. Programs often skip the holdout, or set one so small it can never give an answer. This check makes both visible before anyone reports results.

## How to run it

```
python3 journey_check.py examples/program.json examples/events.csv          # readable report
python3 journey_check.py examples/program.json examples/events.csv --json   # for other tools
python3 eval_truth.py                                                       # score verdicts against the planted truth
python3 make_sample.py                                                      # rebuild the sample log
```

Python 3 and nothing to install. It exits with 1 when any message needs fixing or cutting, so it can stop a script before a program goes live.

The program is JSON (see `examples/program.json`): a quiet window, a goal window, exit events, the verdict cutoffs, and for each message its trigger, delay, goal, the events that should skip it, and the holdout share. The log is a CSV of `user_id`, `hour`, `event`.

`demo.html` and `check.js` run the same check in a browser. To open the demo, run `python3 -m http.server` in this folder and go to http://localhost:8000/demo.html. The page loads the sample files, and browsers block that when the file is opened directly.

## How it works

All of it is plain rules and statistics. No AI.

1. **Rule.** For each user and message, the message is due at the trigger's first time plus the delay. It's skipped if the user already did a skip event. Messages due after the log ends are left out.
2. **Rule.** Holdouts are picked by a fixed hash of user and message, so the same users are held out every run, in Python and in the browser.
3. **Rule.** Flags: two sends to one user inside the quiet window (counted against the later message), sends to people who already did the goal, goals that are neither an exit nor the trigger for anything next (a dead end), and triggers nobody in the log ever does.
4. **Statistics.** Lift is the goal rate within 72 hours for users who got the message minus users held out, with a 95% interval. It only counts users who hadn't already done the goal and whose 72 hours fit inside the log.
5. **Rule.** Verdicts, in order. UNSURE if it never fires. FIX if there's no holdout. UNSURE if the holdout has fewer than 100 users. CUT if the top of the interval is under a 3 point lift. FIX if more than 10% of sends collide or go to people who already acted. KEEP if the whole interval is above zero. Otherwise UNSURE.
6. **A person decides.** The verdict is a recommendation with its reason. The cutoffs live in the program file, so the team that owns the program sets them.

## How it was tested

The sample is a made-up project app called Taskmoor: 2,000 trial users and 11,381 events over 27 days. `make_sample.py` plants a true effect for each message: welcome, day1_nudge, invite_team, team_upgrade and trial_ending really work, feature_tour does nothing, and calendar_tip's trigger never happens. The program carries planted mistakes: a push 20 hours after the welcome email, no holdout on invite_team, a 5% holdout on team_upgrade, and no skip on trial_ending for people who already upgraded.

- On the sample file all 7 verdicts match the planted truth, and the one dead end is found.
- `eval_truth.py` rebuilds the log with 30 seeds. 205 of 210 verdicts matched. The misses: welcome came out UNSURE instead of KEEP in 3 samples (its holdout of about 200 users gives a wide interval), and feature_tour and trial_ending each missed once.
- 15 tests (`python3 -m pytest tests`) cover the sample verdicts, each rule on a small hand-written log (quiet window, skip events, dead ends, the goal window edge, sends after the log ends, holdout stability), and a check that the browser version returns exactly the same result as Python.

These tests show the rules catch the problems planted in the sample. A real program has things the sample doesn't, like frequency caps set inside the sending tool.

## What it can't do yet

- It uses each event's first time only. Programs that re-enter users, like a weekly digest, need repeat handling.
- It knows nothing about channel rules in the sending tool, such as send-time limits or frequency caps, so a collision it flags may already be blocked there.
- It measures one goal per message over one window. A message can help a later goal it doesn't name.
- Lift uses a normal approximation, which gets rough when a goal is very rare or a holdout is tiny.
- Branches inside a single message (if this, send version A) aren't modeled yet; write them as separate messages with skip events.

## How it was made

Built with Claude from Mei's PMM process.
