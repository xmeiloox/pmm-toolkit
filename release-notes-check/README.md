# Release notes check

Compares developer release notes to the engineering changelog and blocks the notes when they promise something that didn't ship, skip something that did, or hide a breaking change.

[Try it in your browser](https://xmeiloox.github.io/work/tool-release-notes-check.html)

![Release notes check running on made-up sample data](docs/demo.png)

```
$ python3 release_notes_check.py examples/changelog.md examples/notes-draft.md
  [BLOCK] Not in the changelog: Instant payouts to debit cards are now available in all regions.
  [BLOCK] #807 is breaking but its line is not under a Breaking changes heading
  [BLOCK] #807 is breaking but the notes give no migration step
  [FIX] Shipped change missing from the notes: #801 python SDK `Client.list_invoices` pagination skipped last page
  [FIX] Shipped change missing from the notes: #810 `GET /v3/reports` scheduled for removal in 5.0.0
  [BLOCK] Code sample 1 pins 4.1.3 but this release is 4.2.0
  [BLOCK] Code sample 2 (python) does not parse
  [BLOCK] Code sample 3 (json) does not parse
4 of 6 shipped changes covered in the notes
BLOCK: 8 issues
```

## Who it's for

Technical and developer PMMs who turn engineering changelogs into release notes, changelog posts and upgrade guides. Developers stop trusting notes the first time a code sample fails or a rename breaks their build with no warning.

## How to run it

```
python3 release_notes_check.py examples/changelog.md examples/notes-draft.md   # check a draft
python3 release_notes_check.py examples/changelog.md --draft                    # offline draft, no key
ANTHROPIC_API_KEY=... python3 release_notes_check.py examples/changelog.md --draft --llm
python3 -m http.server   # then open http://localhost:8000/demo.html
```

Python 3 standard library only. Exit code 0 is SHIP, 1 is FIX, 2 is BLOCK, so it can stop a publish step.

## How it works

1. **Plain rules.** Read the newest release in the changelog. Each line has a type, an optional BREAKING mark and a PR number. Internal entries (dependency bumps, refactors) don't need notes.
2. **Plain rules.** Match each bullet in the notes to a changelog entry: by an explicit `(#812)` reference if there is one, otherwise by shared words, after a small synonym list in `rules.json` (twice and double, route and endpoint). A bullet with no match is flagged as not in the changelog. A reference to a PR that didn't ship in this release is flagged too.
3. **Plain rules.** Every shipped entry with no matching bullet is flagged as missing.
4. **Plain rules.** A breaking entry must sit under a Breaking changes heading, and its bullet must give a migration step (words like migrate, replace, update your).
5. **Plain rules.** Python samples must parse (Python's own parser), JSON samples must parse, install pins must match the release version, and every version number in the notes must appear in the changelog.
6. **AI, optional.** `--draft --llm` asks Claude for plain-language notes. The key comes from `ANTHROPIC_API_KEY` and is never stored. The model is `claude-sonnet-5-6` unless `RELEASE_NOTES_MODEL` says otherwise. Without `--llm`, `--draft` writes a literal draft from fixed rules, with no network call.
7. **Plain rules.** Every drafted line must trace back to a changelog entry. Lines that don't are printed as UNTRACED, and the draft then goes through the full check.
8. **A person decides.** The offline draft leaves a TODO where the migration step goes, so it can never pass on its own. A person writes that step and reruns the check before publishing.

## How it was tested

`python3 -m pytest -q` runs 25 tests. All 25 pass.

- Three sample notes for a made-up invoicing API (Billcrest 4.2.0) against one changelog with 6 user-facing changes and 2 internal ones. The draft has 8 planted problems and the check finds all 8 with nothing extra. The fixed notes pass with 6 of 6 changes covered. A third file that leaves out one fix and one deprecation gets FIX, not BLOCK.
- 12 more planted errors, one at a time, in otherwise clean notes: an invented feature, a reference to a PR that didn't ship, a dropped fix, a breaking change moved out of its heading, a deleted migration step, a Python sample missing a colon, a Python bracket left open, a JSON trailing comma, JSON with single quotes, an old version pinned, a wrong version in the title and a TBD left in. Each one is caught, and only that one.
- The LLM step is tested with a stand-in reply that includes one made-up line. The trace check flags that line and passes the two real ones. A test also confirms the tool refuses to call out without a key and says which variable to set.
- `check.js` runs the same checks in the browser. One test runs it under Node on all 16 note texts (3 samples, 12 planted errors, the offline draft) and fails if any result differs from Python.

These tests show the rules catch the errors that were planted. They don't measure how often word matching mislabels a line in a real team's notes.

## What it can't do yet

- Word matching can miss a line that is rewritten with none of the changelog's words. Adding `(#812)` to the line fixes that.
- It reads bullets only. A claim made in an intro paragraph isn't checked.
- In the browser demo, Python samples get a lighter check (brackets, quotes, block colons). The command line uses Python's own parser.
- It checks that samples parse, not that they run against the real API.
- It expects changelog lines shaped like `- fixed: #799 text`.
- The `--llm` draft has only been tested with a stand-in reply. No live model call was made in this build, so how often a real draft passes the trace check is not measured yet.

## How it was made

Built with Claude from Mei's PMM process.
