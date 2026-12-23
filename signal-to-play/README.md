# Signal to play

Turns account signals into a ranked list of plays (which message, which channel, which owner) and stops at a human approval queue before anything would reach the CRM.

[Try it in your browser](https://xmeiloox.github.io/work/tool-signal-to-play.html)

![Signal to play running on made-up sample data](docs/demo.png)

```
$ python3 signal_to_play.py run
25 accounts queued for approval, 79 waiting (daily cap), 196 held or below threshold
  A253   57.1  Seat growth          Ines Cho    Zephrane Freight
  A254   55.9  Seat growth          Ines Cho    Quellmont Clinics
  ...
  A185   50.8  Champion reunion     Dana Ruiz   Zellmark Labs
  ...
  A027   47.4  Pricing questions    Ravi Dunn   Merrowgate Health
  ...
  A016   45.6  New team build-out   Maya Quist  Zellmark Analytics
  ...
Nothing has gone to the CRM. Approve with: python3 signal_to_play.py approve <ids>

$ python3 signal_to_play.py eval
Precision at top 20, held-out accounts:  rules 100%   most signals first 45%
Precision at top 20, tuning accounts:    rules 100%
Held-out misses in the top 20: none
All 53 held-out accounts over the threshold: 91% precision, 98% of the 49 worth acting on found
```

Sample data only: 300 made-up accounts, 764 made-up signals, a made-up billing software seller and made-up reps.

## Who it's for

Marketing and GTM engineers, and the PMMs who write the plays they run. The hard part of signal-based selling is not collecting signals. It is deciding which ones mean a person should act, routing them to the right owner with the right message, and keeping a bad rule from emailing 300 accounts by lunch.

## Run it

```
python3 signal_to_play.py run                         # score, route, draft, queue
python3 signal_to_play.py approve A253 A185 --reject A027 --by "Dana Ruiz"
python3 signal_to_play.py export                      # outbox/crm_ready.csv, approved rows only
python3 signal_to_play.py eval
python3 make_data.py                                  # rebuild the sample data (same seed)
```

Python 3, nothing to install. To have an LLM write the drafts, set `ANTHROPIC_API_KEY` and add `--live`. Without both, drafts come from templates and nothing touches the network.

## How it works

1. **Dedupe (rule).** Accounts that share a domain are merged (`www.Zellmark.example` and `zellmark.example` are one company), and signals the source sent twice are dropped. The sample data has 6 duplicate companies and 40 signals sent twice on purpose. The step drops 49 signals: those 40 plus 9 that were already identical in the generated data. Without this step the same company would get two reps.
2. **Score (rule).** Each signal type has points in `rules.json`. Points halve every 30 days and stop counting after 60. A usage spike from one person scores 3, not 35, because one admin importing data is not team growth. Hiring only counts for roles that would use the product. Seed rounds don't count. Every score comes with its reasons.
3. **Fit (rule).** Under 10 employees, school domains and accounts already in an open deal are held, with the reason written down.
4. **Play (rule).** The first matching play in `rules.json` wins: seat growth for customers with a team-wide spike, champion reunion for a past champion's job change, new team build-out for funding, then pricing questions, then hiring. The owner comes from the account's region.
5. **Daily cap (rule).** Only the top 25 move today. The rest wait with the reason `over the daily cap`.
6. **Draft (template by default, AI if you ask).** With `--live`, an LLM writes the first touch from the play message and the signals. Every draft is checked: under 90 words, names the company, no unfilled blanks, no banned claims. If the call fails it retries twice, then falls back to the template. Each failure is logged.
7. **Approval (a person).** Everything lands in `outbox/queue.json` as pending. A person approves or rejects by account ID, and their name is saved with each decision. Approvals also stop at the cap.
8. **Export (a person).** `export` writes only approved rows to a CSV a person imports. This tool has no CRM credentials and makes no CRM calls.

Every step writes to `outbox/audit.jsonl`: what was merged, how many were held, each approval and who made it, each draft retry.

## What the tool may touch

| Action | Allowed | Why |
|---|---|---|
| Read the sample accounts and signals | Yes | Needed to score |
| Call an LLM | Only with `--live` and a key in the environment | Optional; the key is read at call time and never written anywhere |
| Write to `outbox/` | Yes | Queue, audit log, export file |
| Approve anything | No | Only a person, by ID |
| Write to a CRM or send email | No | Not built in, on purpose |

## How it was tested

```
python3 -m pytest -q
27 passed in 0.18s
```

- The eval uses `examples/labels.json`: one label per account from the rubric in `evals/RUBRIC.md`, which says which accounts a good rep would act on this week. Odd-numbered accounts are held out. The weights were tuned on even-numbered accounts only, then the held-out set was scored.
- Held-out precision at top 20 is 100%, against 45% for ranking by the number of signals. Across all 53 held-out accounts over the threshold, precision is 91%, and 48 of the 49 held-out accounts worth acting on are found (98%).
- The 5 wrong picks are all job seekers: accounts that look like buyers (pricing visits plus hiring) but whose visits came from candidates. The rules can't see that, and a test keeps it visible so nobody tunes it away. The one buyer it missed (A045) had two pricing visits and one hiring post, which scored 23 against a threshold of 25.
- Other tests: duplicates merge, repeated signals count once, decay halves at 30 days, the one-person spike stays under the threshold, the cap holds the rest, a broken LLM is retried and falls back, a draft with a banned claim is thrown out, approvals stop at the cap, unknown IDs are logged, and export writes only approved rows.
- One test runs `demo.js` on the same data and fails if its ranking, scores, held list or precision differ from Python.

The labels come from the same account types that generated the data, so the eval shows the rules match the rubric. It does not show the rubric matches what wins deals. A real team should label 50 to 100 of its own accounts from past outcomes and rerun `eval`.

## What it can't do yet

- The `--live` LLM drafts have only been tested with stand-in responses (a good draft, a failing call, a draft with a banned claim). They have not been run against the real API yet.
- No live enrichment or signal collection. It reads files.
- No cost tracking per draft yet.
- One play per account. It doesn't plan a sequence.
- Owners come from region only, with no check on how many accounts each person already has.

## How it was made

Built with Claude from Mei's PMM process.
