"""Check developer release notes against the engineering changelog before they ship.

    python3 release_notes_check.py examples/changelog.md examples/notes-draft.md
    python3 release_notes_check.py examples/changelog.md --draft          # offline draft, no key needed
    python3 release_notes_check.py examples/changelog.md --draft --llm    # asks Claude, key from ANTHROPIC_API_KEY

Checks five things with plain rules from rules.json: every shipped change is covered, nothing
in the notes is missing from the changelog, breaking changes are called out with a migration
step, code samples parse, and version numbers match. Exit code: 0 SHIP, 1 FIX, 2 BLOCK.
"""
import argparse
import ast
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
RULES = json.loads((HERE / "rules.json").read_text(encoding="utf-8"))
VERSION = re.compile(r"\b\d+\.\d+\.\d+\b")
REF = re.compile(r"#(\d+)\b")
EXIT = {"SHIP": 0, "FIX": 1, "BLOCK": 2}


# ---------- reading the two documents ----------

def parse_changelog(text):
    """Return (release version, its entries, earlier versions) from the newest '## x.y.z' block."""
    releases, current = [], None
    for line in text.splitlines():
        head = re.match(r"^##\s+(\d+\.\d+\.\d+)", line)
        if head:
            current = {"version": head.group(1), "entries": []}
            releases.append(current)
            continue
        item = re.match(r"^[-*]\s+(\w+):\s+(BREAKING\s+)?#(\d+)\s+(.*)$", line.strip())
        if item and current:
            current["entries"].append({"id": item.group(3), "type": item.group(1).lower(),
                                       "breaking": bool(item.group(2)), "text": item.group(4).strip()})
    if not releases:
        raise ValueError("No '## x.y.z' release found in the changelog")
    return releases[0]["version"], releases[0]["entries"], [r["version"] for r in releases[1:]]


def parse_notes(text):
    """Split notes into a title, bullets (with their section and the lines under them) and code blocks."""
    title, section, bullets, blocks = "", "", [], []
    fence, current = None, None
    for line in text.splitlines():
        if fence is not None:
            if line.strip().startswith("```"):
                blocks.append(fence)
                if current is not None:
                    current["extra"].append(fence["code"])
                fence = None
            else:
                fence["code"] += line + "\n"
            continue
        if line.strip().startswith("```"):
            fence = {"lang": line.strip()[3:].strip().lower(), "code": ""}
            continue
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            if line.startswith("# ") and not title:
                title = heading
            section, current = heading, None
            continue
        bullet = re.match(r"^[-*]\s+(.*)$", line)
        if bullet:
            current = {"text": bullet.group(1).strip(), "section": section, "extra": []}
            bullets.append(current)
        elif current is not None and line.strip() and line[:1] in (" ", "\t"):
            current["extra"].append(line.strip())
        elif not line.strip():
            continue
        else:
            current = None
    return title, bullets, blocks


# ---------- matching notes to changelog entries ----------

def words(text, rules):
    out = set()
    for raw in re.findall(r"[a-z0-9_]+", text.lower()):
        word = rules["synonyms"].get(raw, raw)
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        word = rules["synonyms"].get(word, word)
        if word not in rules["stopwords"] and not word.isdigit():
            out.add(word)
    return out


def best_match(bullet_text, entries, rules):
    """Return (entry id or None, reason). An explicit (#id) wins; otherwise shared words decide."""
    refs = REF.findall(bullet_text)
    if refs:
        known = [r for r in refs if any(e["id"] == r for e in entries)]
        return (known[0], "ref") if known else (None, "unknown_ref:" + refs[0])
    mine = words(bullet_text, rules)
    best, best_score = None, 0.0
    for entry in entries:
        theirs = words(entry["text"], rules)
        shared = len(mine & theirs)
        if not mine or not theirs or shared < rules["match"]["min_shared_words"]:
            continue
        score = shared / min(len(mine), len(theirs))
        if score > best_score:
            best, best_score = entry["id"], score
    if best is not None and best_score >= rules["match"]["min_overlap"]:
        return best, "words"
    return None, "none"


# ---------- code samples ----------

def python_parses(code):
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


def json_parses(code):
    try:
        json.loads(code)
        return True
    except ValueError:
        return False


# ---------- the check ----------

def issue(kind, message, rules):
    return {"kind": kind, "severity": rules["severity"][kind], "message": message}


def check(changelog_text, notes_text, rules=RULES):
    version, entries, earlier = parse_changelog(changelog_text)
    shipped = [e for e in entries if e["type"] in rules["user_facing_types"]]
    title, bullets, blocks = parse_notes(notes_text)
    issues, covered = [], {}

    if not VERSION.search(title or ""):
        issues.append(issue("version_mismatch", "Title has no version number; this release is " + version, rules))
    elif VERSION.search(title).group(0) != version:
        issues.append(issue("version_mismatch", "Title says " + VERSION.search(title).group(0)
                            + " but the changelog's newest release is " + version, rules))

    for bullet in bullets:
        found, how = best_match(bullet["text"], shipped, rules)
        if found is None:
            if how.startswith("unknown_ref:"):
                issues.append(issue("unknown_ref", "Line cites #" + how.split(":")[1]
                                    + ", which is not a shipped change in " + version + ": " + bullet["text"], rules))
            else:
                issues.append(issue("invented", "Not in the changelog: " + bullet["text"], rules))
            continue
        covered.setdefault(found, []).append(bullet)

    for entry in shipped:
        lines = covered.get(entry["id"])
        if not lines:
            kind = "breaking_not_called_out" if entry["breaking"] else "missing"
            what = "Breaking change missing from the notes" if entry["breaking"] else "Shipped change missing from the notes"
            issues.append(issue(kind, what + ": #" + entry["id"] + " " + entry["text"], rules))
            continue
        if entry["breaking"]:
            called_out = any("breaking" in (b["section"] + " " + b["text"]).lower() for b in lines)
            if not called_out:
                issues.append(issue("breaking_not_called_out", "#" + entry["id"]
                                    + " is breaking but its line is not under a Breaking changes heading", rules))
            body = " ".join(b["text"] + " " + " ".join(b["extra"]) for b in lines).lower()
            if not any(w in body for w in rules["migration_words"]):
                issues.append(issue("breaking_no_migration", "#" + entry["id"]
                                    + " is breaking but the notes give no migration step", rules))

    for n, block in enumerate(blocks, 1):
        if block["lang"] in ("python", "py") and not python_parses(block["code"]):
            issues.append(issue("code_does_not_parse", "Code sample " + str(n) + " (python) does not parse", rules))
        if block["lang"] == "json" and not json_parses(block["code"]):
            issues.append(issue("code_does_not_parse", "Code sample " + str(n) + " (json) does not parse", rules))
        for pin in re.findall(r"(?:==|@|\"version\":\s*\")(\d+\.\d+\.\d+)", block["code"]):
            if pin != version:
                issues.append(issue("version_mismatch", "Code sample " + str(n) + " pins " + pin
                                    + " but this release is " + version, rules))

    allowed = {version, *earlier}
    for entry in entries:
        allowed.update(VERSION.findall(entry["text"]))
    for found in VERSION.findall(notes_text):
        if found not in allowed:
            issues.append(issue("version_mismatch", "Version " + found + " is not in the changelog", rules))

    for word in rules["placeholders"]:
        if re.search(r"\b" + word + r"\b", notes_text):
            issues.append(issue("placeholder", "Placeholder left in the notes: " + word, rules))

    severities = {i["severity"] for i in issues}
    verdict = "BLOCK" if "BLOCK" in severities else "FIX" if "FIX" in severities else "SHIP"
    return {"version": version, "shipped": len(shipped), "covered": len(covered),
            "issues": issues, "verdict": verdict}


# ---------- drafting ----------

def draft_offline(changelog_text, rules=RULES):
    """Write plain notes from the changelog with fixed rules. Every line keeps its (#id)."""
    version, entries, _ = parse_changelog(changelog_text)
    sections = {}
    for entry in entries:
        if entry["type"] not in rules["user_facing_types"]:
            continue
        text = entry["text"]
        for tech, plain in rules["glossary"].items():
            text = text.replace(tech, plain)
        text = text[0].upper() + text[1:]
        if entry["breaking"]:
            sections.setdefault("Breaking changes", []).append(
                "- " + text + ". TODO: a person writes how to move existing code over. (#" + entry["id"] + ")")
        else:
            sections.setdefault(rules["section_for_type"][entry["type"]], []).append(
                "- " + text + ". (#" + entry["id"] + ")")
    out = ["# Release notes " + version, ""]
    for name, lines in sections.items():
        out += ["## " + name] + lines + [""]
    return "\n".join(out)


def draft_with_llm(changelog_text, rules=RULES, call=None):
    """Ask a model for plain-language notes. `call` can be swapped for a stub in tests."""
    prompt = ("Rewrite this changelog's newest release as release notes for developers. Plain words, "
              "one bullet per user-facing change, skip internal entries, put breaking changes under "
              "'## Breaking changes' with a migration step, and end every bullet with its (#id). "
              "Do not add anything that is not in the changelog.\n\n" + changelog_text)
    return (call or call_claude)(prompt, rules)


def call_claude(prompt, rules):
    key = os.environ.get(rules["llm"]["env_key"])
    if not key:
        raise RuntimeError("Set " + rules["llm"]["env_key"] + " to use --llm, or leave it off for the offline draft")
    body = json.dumps({"model": os.environ.get(rules["llm"]["env_model"], rules["llm"]["default_model"]),
                       "max_tokens": rules["llm"]["max_tokens"],
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    request = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        reply = json.loads(response.read())
    return "".join(part.get("text", "") for part in reply["content"])


def trace(changelog_text, draft_text, rules=RULES):
    """Every drafted bullet must trace to a shipped changelog entry. Returns the lines that don't."""
    _, entries, _ = parse_changelog(changelog_text)
    shipped = [e for e in entries if e["type"] in rules["user_facing_types"]]
    _, bullets, _ = parse_notes(draft_text)
    return [b["text"] for b in bullets if best_match(b["text"], shipped, rules)[0] is None]


# ---------- command line ----------

def report(result):
    lines = [f"  [{i['severity']}] {i['message']}" for i in result["issues"]]
    lines.append(f"{result['covered']} of {result['shipped']} shipped changes covered in the notes")
    lines.append(f"{result['verdict']}: {len(result['issues'])} issue{'s' if len(result['issues']) != 1 else ''}"
                 if result["issues"] else "SHIP: notes match the changelog")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("changelog")
    parser.add_argument("notes", nargs="?")
    parser.add_argument("--draft", action="store_true", help="draft notes from the changelog, then trace them")
    parser.add_argument("--llm", action="store_true", help="draft with Claude (needs ANTHROPIC_API_KEY)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        changelog = Path(args.changelog).read_text(encoding="utf-8")
        if args.draft:
            draft = draft_with_llm(changelog) if args.llm else draft_offline(changelog)
            untraced = trace(changelog, draft)
            print(draft)
            for line in untraced:
                print("  [UNTRACED] " + line)
            result = check(changelog, draft)
        elif args.notes:
            result = check(changelog, Path(args.notes).read_text(encoding="utf-8"))
        else:
            parser.error("give a notes file, or --draft")
    except (OSError, ValueError, RuntimeError) as problem:
        sys.exit(f"Can't run: {problem}")
    print(json.dumps(result, indent=2) if args.json else report(result))
    return EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
