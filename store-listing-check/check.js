// The same checks as store_listing_check.py, for the browser. Both read limits.json.
// Lengths count characters the way Python does ([...s].length), so emoji and Japanese match.
const len = (s) => [...s].length;
// A calendar day as a number: "day 12" (counted from the start of the plan) or YYYY-MM-DD. Use one style per calendar.
const day = (text) => {
  text = String(text).trim().toLowerCase();
  if (text.startsWith("day ")) return Number(text.slice(4));
  return Date.UTC(+text.slice(0, 4), +text.slice(5, 7) - 1, +text.slice(8, 10)) / 86400000;
};
const tokens = (text) => text.toLowerCase().match(/[\p{L}\p{N}_]+/gu) || [];

function add(issues, limits, check, where, message) {
  issues.push({ check, severity: limits.severity[check], where, message });
}

function checkLengths(listing, limits, issues) {
  const where = listing.store + " " + listing.locale;
  const caps = limits.stores[listing.store];
  for (const [field, value] of Object.entries(listing.fields)) {
    if (field in caps && len(value) > caps[field])
      add(issues, limits, "too_long", where + " " + field,
        `${len(value)} characters, limit is ${caps[field]} (${len(value) - caps[field]} over)`);
  }
  const cap = limits.house_rules.screenshot_caption;
  (listing.fields.screenshot_captions || []).forEach((c, i) => {
    if (len(c) > cap) add(issues, limits, "caption_too_long", where + " caption " + (i + 1), `${len(c)} characters, house limit is ${cap}`);
  });
}

function checkKeywords(listing, limits, issues) {
  const where = listing.store + " " + listing.locale;
  const f = listing.fields;
  if ("keywords" in f) {
    const raw = f.keywords.split(",");
    let spaces = 0;
    for (const k of raw) spaces += len(k) - len(k.trimStart()) + len(k) - len(k.trimEnd());
    if (spaces) add(issues, limits, "keyword_spaces", where + " keywords",
      `${spaces} character${spaces !== 1 ? "s" : ""} spent on spaces around commas`);
    const seen = new Set();
    const shown = new Set(tokens((f.title || "") + " " + (f.subtitle || "")));
    for (const kw of raw.filter((k) => k.trim()).map((k) => k.trim().toLowerCase())) {
      if (seen.has(kw)) add(issues, limits, "keyword_duplicate", where + " keywords", "Listed twice: " + kw);
      seen.add(kw);
      if (!kw.includes(" ") && shown.has(kw))
        add(issues, limits, "keyword_in_title", where + " keywords", kw + " is already in the title or subtitle, so it uses keyword space for nothing");
    }
  }
  const names = limits.keyword_fields[listing.store];
  const searchable = names.map((n) => f[n] || "").join(" ").toLowerCase();
  for (const t of listing.target_keywords || [])
    if (!searchable.includes(t.toLowerCase())) add(issues, limits, "keyword_missing", where, "Target keyword not in " + names.join(", ") + ": " + t);
}

function checkTranslation(listing, base, brandTerms, limits, issues) {
  if (!base || listing === base) return;
  const where = listing.store + " " + listing.locale;
  const brands = brandTerms.map((b) => b.toLowerCase());
  const leftInBase = (value, baseValue) => {
    if (value !== baseValue || len(value) < limits.untranslated_min_length) return false;
    let rest = value.toLowerCase();
    for (const b of brands) rest = rest.replaceAll(b, "");
    return /[\p{L}\p{Nl}\p{No}]{3,}/u.test(rest);
  };
  for (const [field, value] of Object.entries(listing.fields)) {
    if (typeof value === "string") {
      if (leftInBase(value, base.fields[field])) add(issues, limits, "untranslated", where + " " + field, "Same text as the base locale: " + value);
    } else {
      const baseList = base.fields[field] || [];
      value.forEach((item, i) => {
        if (i < baseList.length && leftInBase(item, baseList[i]))
          add(issues, limits, "untranslated", where + " caption " + (i + 1), "Same text as the base locale: " + item);
      });
    }
  }
}

function checkClaims(listing, sources, limits, issues) {
  const where = listing.store + " " + listing.locale;
  const backed = sources.map((s) => s.claim.toLowerCase());
  for (const [field, value] of Object.entries(listing.fields)) {
    for (const text of typeof value === "string" ? [value] : value) {
      const low = text.toLowerCase();
      for (const pattern of limits.claim_patterns) {
        for (const m of low.matchAll(new RegExp(pattern, "g"))) {
          const found = m[0];
          if (!backed.some((c) => c.includes(found) && low.includes(c)))
            add(issues, limits, "claim_without_source", where + " " + field, "Claim with no source on file: " + found.trim());
        }
      }
    }
  }
}

function checkCalendar(calendar, limits, issues) {
  const r = limits.calendar;
  const big = calendar.events.filter((e) => r.big_sizes.includes(e.size))
    .sort((a, b) => day(a.start) - day(b.start) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  for (let i = 1; i < big.length; i++) {
    const gap = day(big[i].start) - day(big[i - 1].start);
    if (gap < r.min_days_between_big_starts)
      add(issues, limits, "big_events_collide", "calendar " + big[i].start,
        `${big[i - 1].name} and ${big[i].name} start ${gap} days apart; big events need ${r.min_days_between_big_starts}`);
  }
  for (const e of calendar.events) {
    if (!e.needs_store_update) continue;
    const start = day(e.start);
    const ok = calendar.store_updates.filter((u) => start - r.update_window_days <= day(u.date) && day(u.date) <= start - r.review_buffer_days);
    if (ok.length) continue;
    const late = calendar.store_updates.filter((u) => start - r.review_buffer_days < day(u.date) && day(u.date) <= start);
    let message;
    if (late.length) {
      const d = start - day(late[0].date);
      message = `Store update ${late[0].version} lands ${d} ${d === 1 ? "day" : "days"} before ${e.name}; leave ${r.review_buffer_days} days for store review`;
    } else message = `No store update scheduled in the ${r.update_window_days} days before ${e.name}`;
    add(issues, limits, "event_without_store_update", "calendar " + e.start, message);
  }
}

function checkStore(listings, calendar, limits) {
  const issues = [];
  const bases = {};
  for (const l of listings.listings) if (l.locale === listings.base_locale && !(l.store in bases)) bases[l.store] = l;
  for (const l of listings.listings) {
    checkLengths(l, limits, issues);
    checkKeywords(l, limits, issues);
    checkTranslation(l, bases[l.store], listings.brand_terms || [], limits, issues);
    checkClaims(l, listings.claims_sources || [], limits, issues);
  }
  if (calendar) checkCalendar(calendar, limits, issues);
  const sev = new Set(issues.map((i) => i.severity));
  return { listings: listings.listings.length, issues, verdict: sev.has("BLOCK") ? "BLOCK" : sev.has("FIX") ? "FIX" : "SHIP" };
}

if (typeof module !== "undefined") module.exports = { checkStore };
