"""Pre-review check for fintech marketing copy. It flags; it never approves.

    python3 precheck.py examples/savings-landing.md
    python3 precheck.py examples/loan-email.md --out review.md

The first line of a copy file names the product: savings, personal_loan, investing or card.
Rules live in rules.json and are meant to be set with the company's compliance team.
Writes a marked-up list for the compliance reviewer. Exit code 1 when there are flags.
This is a writing aid, not legal advice. check.js runs the same rules in a browser.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
RULES = json.loads((ROOT / "rules.json").read_text(encoding="utf-8"))


def split_copy(text):
    """Returns the product type and the copy lines (1-based numbering counts the product line)."""
    lines = text.splitlines()
    first = lines[0] if lines else ""
    match = re.match(r"^\s*product:\s*(\w+)\s*$", first, re.I)
    if not match:
        raise ValueError("first line must be 'product: savings' (or personal_loan, investing, card)")
    return match.group(1).lower(), lines


def has_any(text, patterns):
    return any(re.search(p, text, re.I | re.M) for p in patterns)


def check(text, rules=RULES):
    product, lines = split_copy(text)
    if product not in rules["product_disclosures"]:
        raise ValueError(f"unknown product '{product}'")
    flags = []
    body = "\n".join(lines[1:])
    # 1. risky phrases, line by line
    for number, line in enumerate(lines[1:], start=2):
        for rule in rules["risky_phrases"]:
            for m in re.finditer(rule["pattern"], line, re.I):
                flags.append({"kind": "RISKY", "rule": rule["id"], "line": number, "text": m.group(0),
                              "why": f"{rule['category']}. {rule['explain']}", "fix": rule["suggest"]})
    # 2. claims with no evidence link
    ev = rules["evidence"]
    for number, line in enumerate(lines[1:], start=2):
        if re.search(ev["marker"], line, re.I) or has_any(line, ev["skip_lines_with"]):
            continue
        for pattern in ev["claim_patterns"]:
            m = re.search(pattern, line, re.I)
            if m:
                flags.append({"kind": "NO EVIDENCE", "rule": "evidence-link", "line": number, "text": m.group(0),
                              "why": ev["explain"], "fix": "Add [evidence: source, date] the reviewer can check."})
                break
    # 3. disclosures the copy triggers, then disclosures the product always needs
    for rule in rules["conditional_disclosures"]:
        hits = [n for n, line in enumerate(lines[1:], start=2) if re.search(rule["if"], line, re.I)]
        if hits and not has_any(body, rule["require_any"]):
            flags.append({"kind": "MISSING", "rule": rule["id"], "line": hits[0], "text": "",
                          "why": rule["explain"], "fix": "Add the disclosure near the claim."})
    for rule in rules["product_disclosures"][product]:
        if not has_any(body, rule["require_any"]):
            flags.append({"kind": "MISSING", "rule": rule["id"], "line": 0, "text": "",
                          "why": rule["explain"], "fix": "Add the disclosure to the copy."})
    return product, flags


def verdict(flags):
    if flags:
        return f"FIX, THEN SEND TO COMPLIANCE REVIEW: {len(flags)} flag{'s' if len(flags) != 1 else ''}"
    return "NO FLAGS FOUND. Still send to compliance review: this check never approves copy."


def markup(path, text, product, flags, rules=RULES):
    """The file a reviewer gets: the copy with flagged lines marked, then every flag explained."""
    _, lines = split_copy(text)
    flagged = {f["line"] for f in flags}
    out = [f"# Pre-review: {Path(path).name}", "", f"For: {rules['reviewer']}", f"Product: {product}",
           "Status: not approved. This list is a writing aid, not legal advice.", "", "## Copy", ""]
    for n, line in enumerate(lines[1:], start=2):
        out.append(f"{'>>' if n in flagged else '  '} {n:>3}  {line}")
    out += ["", "## Flags", ""]
    for i, f in enumerate(flags, 1):
        where = f"line {f['line']}" if f["line"] else "whole copy"
        quote = f": `{f['text']}`" if f["text"] else ""
        out.append(f"{i}. {f['kind']} ({f['rule']}, {where}){quote}\n   {f['why']}\n   Suggested fix: {f['fix']}")
    out += ["", verdict(flags)]
    return "\n".join(out) + "\n"


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    path = Path(argv[1])
    try:
        text = path.read_text(encoding="utf-8-sig")
        product, flags = check(text)
    except (OSError, ValueError) as problem:
        sys.exit(f"Can't check {path}: {problem}")
    for f in flags:
        where = f"line {f['line']:>2}" if f["line"] else "whole  "
        print(f"  {f['kind']:<11} {where}  {f['rule']:<22} {f['text']}")
    print(verdict(flags))
    if "--out" in argv:
        target = Path(argv[argv.index("--out") + 1])
        target.write_text(markup(path, text, product, flags), encoding="utf-8")
        print(f"Wrote {target} for {RULES['reviewer']}")
    sys.exit(1 if flags else 0)


if __name__ == "__main__":
    main(sys.argv)
