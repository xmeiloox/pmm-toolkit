"""Check app store listings and the LiveOps calendar before a store update goes out.

    python3 store_listing_check.py examples/listings.json examples/liveops.json
    python3 store_listing_check.py examples/listings-clean.json examples/liveops-clean.json --json

Plain rules only, all in limits.json: field lengths per store, keyword waste and coverage,
strings left in the base language, claims with no source, and calendar collisions.
Exit code: 0 SHIP, 1 FIX, 2 BLOCK.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
LIMITS = json.loads((HERE / "limits.json").read_text(encoding="utf-8"))
EXIT = {"SHIP": 0, "FIX": 1, "BLOCK": 2}


def day(text):
    """A calendar day as a number: "day 12" (counted from the start of the plan) or YYYY-MM-DD. Use one style per calendar."""
    text = str(text).strip().lower()
    if text.startswith("day "):
        return int(text[4:])
    return date.fromisoformat(text).toordinal()


def tokens(text):
    return re.findall(r"[^\W]+", text.lower())


def add(issues, limits, check, where, message):
    issues.append({"check": check, "severity": limits["severity"][check], "where": where, "message": message})


def check_lengths(listing, limits, issues):
    where = listing["store"] + " " + listing["locale"]
    caps = limits["stores"][listing["store"]]
    for field, value in listing["fields"].items():
        if field in caps and len(value) > caps[field]:
            add(issues, limits, "too_long", where + " " + field,
                f"{len(value)} characters, limit is {caps[field]} ({len(value) - caps[field]} over)")
    cap = limits["house_rules"]["screenshot_caption"]
    for n, caption in enumerate(listing["fields"].get("screenshot_captions", []), 1):
        if len(caption) > cap:
            add(issues, limits, "caption_too_long", where + " caption " + str(n),
                f"{len(caption)} characters, house limit is {cap}")


def check_keywords(listing, limits, issues):
    where = listing["store"] + " " + listing["locale"]
    fields = listing["fields"]
    if "keywords" in fields:
        raw = fields["keywords"].split(",")
        spaces = sum(len(k) - len(k.lstrip()) + len(k) - len(k.rstrip()) for k in raw)
        if spaces:
            add(issues, limits, "keyword_spaces", where + " keywords",
                f"{spaces} character{'s' if spaces != 1 else ''} spent on spaces around commas")
        seen = set()
        shown = set(tokens(fields.get("title", "") + " " + fields.get("subtitle", "")))
        for keyword in (k.strip().lower() for k in raw if k.strip()):
            if keyword in seen:
                add(issues, limits, "keyword_duplicate", where + " keywords", "Listed twice: " + keyword)
            seen.add(keyword)
            if " " not in keyword and keyword in shown:
                add(issues, limits, "keyword_in_title", where + " keywords",
                    keyword + " is already in the title or subtitle, so it uses keyword space for nothing")
    searchable = " ".join(fields.get(f, "") for f in limits["keyword_fields"][listing["store"]]).lower()
    for target in listing.get("target_keywords", []):
        if target.lower() not in searchable:
            add(issues, limits, "keyword_missing", where,
                "Target keyword not in " + ", ".join(limits["keyword_fields"][listing["store"]]) + ": " + target)


def check_translation(listing, base, brand_terms, limits, issues):
    if base is None or listing is base:
        return
    where = listing["store"] + " " + listing["locale"]
    brands = [b.lower() for b in brand_terms]

    def left_in_base(value, base_value):
        if value != base_value or len(value) < limits["untranslated_min_length"]:
            return False
        rest = value.lower()
        for brand in brands:
            rest = rest.replace(brand, "")
        return bool(re.search(r"[^\W\d_]{3,}", rest))

    for field, value in listing["fields"].items():
        if isinstance(value, str):
            if left_in_base(value, base["fields"].get(field)):
                add(issues, limits, "untranslated", where + " " + field, "Same text as the base locale: " + value)
        else:
            base_list = base["fields"].get(field, [])
            for n, item in enumerate(value, 1):
                if n <= len(base_list) and left_in_base(item, base_list[n - 1]):
                    add(issues, limits, "untranslated", where + " caption " + str(n), "Same text as the base locale: " + item)


def check_claims(listing, sources, limits, issues):
    where = listing["store"] + " " + listing["locale"]
    backed = [s["claim"].lower() for s in sources]
    for field, value in listing["fields"].items():
        for text in ([value] if isinstance(value, str) else value):
            low = text.lower()
            for pattern in limits["claim_patterns"]:
                for match in re.finditer(pattern, low):
                    found = match.group(0)
                    if not any(found in claim and claim in low for claim in backed):
                        add(issues, limits, "claim_without_source", where + " " + field,
                            "Claim with no source on file: " + found.strip())


def check_calendar(calendar, limits, issues):
    rules = limits["calendar"]
    big = sorted((e for e in calendar["events"] if e["size"] in rules["big_sizes"]), key=lambda e: (day(e["start"]), e["name"]))
    for first, second in zip(big, big[1:]):
        gap = day(second["start"]) - day(first["start"])
        if gap < rules["min_days_between_big_starts"]:
            add(issues, limits, "big_events_collide", "calendar " + second["start"],
                f"{first['name']} and {second['name']} start {gap} days apart; big events need "
                f"{rules['min_days_between_big_starts']}")
    for event in calendar["events"]:
        if not event.get("needs_store_update"):
            continue
        start = day(event["start"])
        ok = [u for u in calendar["store_updates"]
              if start - rules["update_window_days"] <= day(u["date"]) <= start - rules["review_buffer_days"]]
        if ok:
            continue
        late = [u for u in calendar["store_updates"] if start - rules["review_buffer_days"] < day(u["date"]) <= start]
        if late:
            message = (f"Store update {late[0]['version']} lands {start - day(late[0]['date'])} {'day' if start - day(late[0]['date']) == 1 else 'days'} before "
                       f"{event['name']}; leave {rules['review_buffer_days']} days for store review")
        else:
            message = (f"No store update scheduled in the {rules['update_window_days']} days before {event['name']}")
        add(issues, limits, "event_without_store_update", "calendar " + event["start"], message)


def check(listings, calendar=None, limits=LIMITS):
    issues = []
    bases = {}
    for listing in listings["listings"]:
        if listing["locale"] == listings["base_locale"]:
            bases.setdefault(listing["store"], listing)
    for listing in listings["listings"]:
        check_lengths(listing, limits, issues)
        check_keywords(listing, limits, issues)
        check_translation(listing, bases.get(listing["store"]), listings.get("brand_terms", []), limits, issues)
        check_claims(listing, listings.get("claims_sources", []), limits, issues)
    if calendar:
        check_calendar(calendar, limits, issues)
    severities = {i["severity"] for i in issues}
    verdict = "BLOCK" if "BLOCK" in severities else "FIX" if "FIX" in severities else "SHIP"
    return {"listings": len(listings["listings"]), "issues": issues, "verdict": verdict}


def report(result):
    out = [f"  [{i['severity']}] {i['where']}: {i['message']}" for i in result["issues"]]
    n = len(result["issues"])
    out.append(f"{result['verdict']}: {n} issue{'s' if n != 1 else ''} across {result['listings']} listings"
               if n else f"SHIP: {result['listings']} listings and the calendar pass")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("listings")
    parser.add_argument("calendar", nargs="?")
    parser.add_argument("--limits", help="a limits.json of your own")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        listings = json.loads(Path(args.listings).read_text(encoding="utf-8"))
        calendar = json.loads(Path(args.calendar).read_text(encoding="utf-8")) if args.calendar else None
        limits = json.loads(Path(args.limits).read_text(encoding="utf-8")) if args.limits else LIMITS
    except (OSError, ValueError) as problem:
        sys.exit(f"Can't read input: {problem}")
    result = check(listings, calendar, limits)
    print(json.dumps(result, indent=2, ensure_ascii=False) if args.json else report(result))
    return EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
