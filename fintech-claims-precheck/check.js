// The same checks as precheck.py, for the browser. Both read rules.json.
// A writing aid, not legal advice. It never approves copy.

function splitCopy(text) {
  const lines = text.split(/\r?\n/);
  if (lines.length && lines[lines.length - 1] === "") lines.pop();
  const m = /^\s*product:\s*(\w+)\s*$/i.exec(lines[0] || "");
  if (!m) throw new Error("first line must be 'product: savings' (or personal_loan, investing, card)");
  return [m[1].toLowerCase(), lines];
}

const hasAny = (text, patterns) => patterns.some((p) => new RegExp(p, "im").test(text));

function check(text, rules) {
  const [product, lines] = splitCopy(text);
  if (!(product in rules.product_disclosures)) throw new Error(`unknown product '${product}'`);
  const flags = [], body = lines.slice(1).join("\n"), copy = lines.slice(1);
  copy.forEach((line, i) => {
    for (const rule of rules.risky_phrases)
      for (const m of line.matchAll(new RegExp(rule.pattern, "gi")))
        flags.push({ kind: "RISKY", rule: rule.id, line: i + 2, text: m[0], why: `${rule.category}. ${rule.explain}`, fix: rule.suggest });
  });
  const ev = rules.evidence;
  copy.forEach((line, i) => {
    if (new RegExp(ev.marker, "i").test(line) || hasAny(line, ev.skip_lines_with)) return;
    for (const p of ev.claim_patterns) {
      const m = new RegExp(p, "i").exec(line);
      if (m) {
        flags.push({ kind: "NO EVIDENCE", rule: "evidence-link", line: i + 2, text: m[0], why: ev.explain,
          fix: "Add [evidence: source, date] the reviewer can check." });
        break;
      }
    }
  });
  for (const rule of rules.conditional_disclosures) {
    const hits = copy.map((line, i) => (new RegExp(rule.if, "i").test(line) ? i + 2 : 0)).filter(Boolean);
    if (hits.length && !hasAny(body, rule.require_any))
      flags.push({ kind: "MISSING", rule: rule.id, line: hits[0], text: "", why: rule.explain, fix: "Add the disclosure near the claim." });
  }
  for (const rule of rules.product_disclosures[product])
    if (!hasAny(body, rule.require_any))
      flags.push({ kind: "MISSING", rule: rule.id, line: 0, text: "", why: rule.explain, fix: "Add the disclosure to the copy." });
  return [product, flags];
}

function verdict(flags) {
  if (flags.length) return `FIX, THEN SEND TO COMPLIANCE REVIEW: ${flags.length} flag${flags.length !== 1 ? "s" : ""}`;
  return "NO FLAGS FOUND. Still send to compliance review: this check never approves copy.";
}

if (typeof module !== "undefined") module.exports = { check, verdict };
