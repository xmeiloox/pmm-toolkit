# Store listing check

Checks App Store and Google Play listings in every language, plus the LiveOps calendar, before a store update goes out.

[Try it in your browser](https://xmeiloox.github.io/work/tool-store-listing-check.html)

![Store listing check running on made-up sample data](docs/demo.png)

```
$ python3 store_listing_check.py examples/listings.json examples/liveops.json
  ...
  [FIX] apple en-US keywords: Listed twice: routine
  [BLOCK] apple en-US description: Claim with no source on file: #1
  [BLOCK] apple de-DE subtitle: 35 characters, limit is 30 (5 over)
  ...
  [FIX] apple es-MX whats_new: Same text as the base locale: Fresh Start challenge and faster widgets.
  ...
  [FIX] apple ja-JP: Target keyword not in title, subtitle, keywords: 習慣
  ...
  [BLOCK] google de-DE short_description: 95 characters, limit is 80 (15 over)
  [FIX] calendar day 9: Fresh Start challenge and Weekend streak boost start 4 days apart; big events need 7
  [BLOCK] calendar day 45: No store update scheduled in the 14 days before Buddy streaks week
  [BLOCK] calendar day 83: Store update 3.5.0 lands 1 day before Routine reset week; leave 2 days for store review
  ...
BLOCK: 17 issues across 6 listings
```

## Who it's for

Consumer and mobile PMMs who own store listings across locales and line them up with in-app events. Most listing mistakes are small and boring: a German subtitle five characters too long, a Spanish what's-new left in English, a seasonal event whose store screens never got submitted. Each one costs a review cycle or a launch week.

## How to run it

```
python3 store_listing_check.py examples/listings.json examples/liveops.json
python3 store_listing_check.py examples/listings-clean.json examples/liveops-clean.json
python3 store_listing_check.py examples/listings.json --limits my-limits.json --json
python3 -m http.server   # then open http://localhost:8000/demo.html
```

Python 3 standard library only. Exit code 0 is SHIP, 1 is FIX, 2 is BLOCK. Calendar days are written day 1, day 2 and so on from the start of the plan; calendar dates (YYYY-MM-DD) work too, one style per calendar.

## How it works

1. **Plain rules.** Field lengths per store come from `limits.json` (title 30, subtitle 30, keywords 100, short description 80 and so on). Stores change these, so the limits live in that file with a note on where they came from. Characters are counted as characters, so Japanese and emoji count the same in Python and the browser. Screenshot captions get a house limit of 40.
2. **Plain rules.** Keywords: spaces around commas, keywords listed twice, and single words already in the title or subtitle all waste the 100-character field. Each listing's target keywords must appear in the fields that store searches.
3. **Plain rules.** Any localized field or caption that is identical to the base locale (en-US) is flagged as untranslated, unless it is only the brand name.
4. **Plain rules.** Claims like #1, best, award-winning, a star rating, user counts or percentages are flagged unless `claims_sources` in the listing file has a source for that exact claim.
5. **Plain rules.** Calendar: two big events starting fewer than 7 days apart collide. An event that needs new store screens must have a store update scheduled 2 to 14 days before it starts, so store review can finish in time.
6. **A person decides.** Length overflows, unsourced claims and missing store updates are BLOCK. Everything else is FIX, so a person can choose to ship a known keyword gap. Severities are set in `limits.json`.

No AI is used. Every check here has a yes or no answer.

## How it was tested

`python3 -m pytest -q` runs 22 tests. All 22 pass.

- Sample data for a made-up habit app (Sunvel Habits): 6 listings across 2 stores and 4 languages, and a 5-event LiveOps calendar. The planted files produce 17 issues across 10 kinds of check: 2 fields over the store limit, 2 captions over the house limit, 5 keyword waste problems, 1 missing target keyword, 2 untranslated strings, 2 unsourced claims, 1 event collision and 2 events with no store update in time. The fixed files pass with 0 issues. While building the sample, the checker also found two keyword problems that weren't planted on purpose (gewohnheiten and hábitos repeated from the subtitle); both were fixed in the clean file.
- Boundary tests: 31 characters is blocked, 30 passes, and a 30-character Japanese subtitle passes.
- Changing one limit in a copy of `limits.json` (Google short description to 60) flags exactly the two listings over it, with no code change.
- Adding a source for a claim clears it. Small events never collide. A store update 31 days early doesn't count.
- `check.js` runs the same checks in the browser. One test runs it under Node on all four sample pairings and fails if any result differs from Python.

These tests show the rules work as written. They don't show the limits in `limits.json` are current; check the stores' own help pages.

## What it can't do yet

- It doesn't read listings from App Store Connect or the Play Console. You export them to JSON.
- Untranslated means identical to English. A half-translated string passes.
- It can't judge whether a translation is good or whether a keyword is worth ranking for.
- Claim detection is a list of patterns. A claim worded some other way gets through.

## How it was made

Built with Claude from Mei's PMM process.
