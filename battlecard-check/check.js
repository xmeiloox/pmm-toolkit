// The same checks as battlecard_check.py, for the browser. Both read rules.json.
const ORDER = ["contradicted", "unsourced", "undated", "stale", "unchecked", "theme without proof", "theme on weak proof"];

function parseCheck(text) {
  text = text.trim();
  if (!text) return null;
  const at = text.lastIndexOf("=");
  const words = text.slice(0, at).split(/\s+/).filter(Boolean), value = text.slice(at + 1).trim();
  const kind = words.length ? words[0].toLowerCase() : "";
  if (kind === "price" && words.length === 2) return { kind: "price", plan: words[1], value: Number(value.replace(/^\$+/, "")) };
  if (kind === "limit" && words.length === 3)
    return { kind: "limit", plan: words[1], limit: words[2], value: value.toLowerCase() === "unlimited" ? null : Number(value) };
  if (kind === "feature" && words.length >= 2) {
    const plan = words.length > 2 && /^[A-Z]/.test(words[1]) ? words[1] : null;
    return { kind: "feature", plan, feature: (plan ? words.slice(2) : words.slice(1)).join(" "), value: ["yes", "true"].includes(value.toLowerCase()) };
  }
  throw new Error("Can't read check: " + text);
}

function parseMarkdown(text) {
  const card = { competitor: "", claims: [], themes: [] };
  let section = null;
  const split = (s) => { const i = s.indexOf(":"); return i < 0 ? [s, ""] : [s.slice(0, i), s.slice(i + 1)]; };
  for (let line of text.split(/\r?\n/)) {
    line = line.trim();
    if (line.toLowerCase().startsWith("competitor:")) card.competitor = split(line)[1].trim();
    else if (line.startsWith("## ")) section = line.slice(3).trim().toLowerCase();
    else if (line.startsWith("- ") && section === "claims") {
      const parts = line.slice(2).split("|").map((p) => p.trim());
      const [cid, claim] = split(parts[0]);
      const fields = {};
      for (const p of parts.slice(1)) { const [k, v] = split(p); fields[k.trim().toLowerCase()] = v.trim(); }
      card.claims.push({ id: cid.trim(), text: claim.trim(), source: fields.source || "", date: fields.date || "", check: parseCheck(fields.check || "") });
    } else if (line.startsWith("- ") && section === "win themes") {
      const [name, proof] = split(line.slice(2));
      card.themes.push({ name: name.trim(), proof: proof.split(",").map((p) => p.trim()).filter(Boolean) });
    }
  }
  return card;
}

// A day as a number, today = 0: a number, "today", "today-5", "today+3", "5 days ago" or YYYY-MM-DD.
function dayNumber(value) {
  if (typeof value === "number") return Math.trunc(value);
  const text = String(value).trim().toLowerCase();
  let m = text.match(/^(\d+) days? ago$/);
  if (m) return -Number(m[1]);
  m = text.match(/^today\s*(?:([+-])\s*(\d+))?$/);
  if (m) return (m[1] === "-" ? -1 : 1) * Number(m[2] || 0);
  const now = new Date(), start = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((Date.parse(text + "T00:00:00Z") - start) / 86400000);
}
const daysBetween = (a, b) => dayNumber(b) - dayNumber(a);

function compare(check, snapshot) {
  const plans = snapshot.plans, when = snapshot.captured;
  if (check.plan && !(check.plan in plans)) return `unchecked: no ${check.plan} plan on the snapshot`;
  if (check.kind === "price") {
    const actual = plans[check.plan].price;
    return actual === check.value ? null : `says $${check.value}, the saved snapshot shows $${actual}`;
  }
  if (check.kind === "limit") {
    const limits = plans[check.plan].limits;
    if (!(check.limit in limits)) return `unchecked: no ${check.limit} limit on the snapshot`;
    const actual = limits[check.limit];
    if (actual === check.value) return null;
    const show = (v) => (v === null ? "unlimited" : String(v));
    return `says ${show(check.value)} ${check.limit}, the saved snapshot shows ${show(actual)}`;
  }
  const names = check.plan ? [check.plan] : Object.keys(plans);
  const has = names.filter((n) => plans[n].features.includes(check.feature));
  if ((has.length > 0) === check.value) return null;
  if (check.value) return `says ${check.plan || "a plan"} has ${check.feature}, the saved snapshot doesn't list it`;
  const where = check.plan ? `${check.plan} has` : "no plan has";
  return `says ${where} ${check.plan ? "no " : ""}${check.feature}, the saved snapshot lists it on ${has.join(", ")}`;
}

function checkCard(card, snapshot, today, rules) {
  const issues = [], flagged = new Set();
  const add = (kind, id, detail, action) => {
    issues.push({ kind, id, detail, action });
    if (["contradicted", "unsourced", "undated", "stale"].includes(kind)) flagged.add(id);
  };
  const snapshotAge = daysBetween(snapshot.captured, today);
  for (const c of card.claims) {
    if (!c.source) add("unsourced", c.id, c.text, "Find a source or take the claim off the card");
    if (c.date === "" || c.date == null) add("undated", c.id, c.text, "Add the date the claim was last checked");
    else {
      const age = daysBetween(c.date, today);
      if (age > rules.stale_days) add("stale", c.id, `${c.text} Last checked ${age} days ago.`, "Re-check it against a current source");
    }
    if (c.check) {
      if (snapshotAge > rules.snapshot_stale_days) {
        add("unchecked", c.id, `snapshot is ${snapshotAge} days old`, "Save a fresh copy of the competitor page");
        continue;
      }
      const result = compare(c.check, snapshot);
      if (result && result.startsWith("unchecked")) add("unchecked", c.id, result.slice("unchecked: ".length), "A person checks this by hand");
      else if (result) add("contradicted", c.id, `${c.text} The card ${result}.`, "Correct or remove before sales uses it");
    }
  }
  const ids = new Set(card.claims.map((c) => c.id));
  for (const t of card.themes) {
    if (!t.proof.length) { add("theme without proof", t.name, "No proof point listed.", "Add a sourced claim, customer quote or metric"); continue; }
    const weak = t.proof.filter((p) => flagged.has(p) || !ids.has(p));
    if (weak.length) add("theme on weak proof", t.name, `Rests on ${weak.join(", ")}.`, "Fix those claims or swap in stronger proof");
  }
  issues.sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
  const total = card.claims.length, good = card.claims.filter((c) => !flagged.has(c.id)).length;
  const score = total ? Math.floor((100 * good) / total + 0.5) : 0;
  const kinds = new Set(issues.map((i) => i.kind));
  const verdict = kinds.has("contradicted") ? "BLOCK" : issues.length || score < rules.ship_score ? "FIX" : "SHIP";
  return { competitor: card.competitor, claims: total, good, score, snapshot_age: snapshotAge, verdict, issues };
}

function scorePlanted(report, key) {
  const kinds = { unsourced: "unsourced", undated: "undated", stale: "stale", contradicted: "contradicted",
    themes_without_proof: "theme without proof", themes_on_weak_proof: "theme on weak proof" };
  const rows = [];
  let caught = 0, planted = 0, extra = 0;
  for (const [name, kind] of Object.entries(kinds)) {
    const found = report.issues.filter((i) => i.kind === kind).map((i) => i.id);
    const hits = key[name].filter((x) => found.includes(x));
    caught += hits.length; planted += key[name].length;
    extra += found.filter((x) => !key[name].includes(x)).length;
    rows.push({ kind, expected: key[name].length, caught: hits.length });
  }
  return { caught, planted, false_alarms: extra, rows };
}

function loadCard(text, isJson) {
  if (!isJson) return parseMarkdown(text);
  const card = JSON.parse(text);
  for (const c of card.claims) { c.source = c.source || ""; c.date = c.date == null ? "" : c.date; c.check = c.check || null; }
  return card;
}

if (typeof module !== "undefined") module.exports = { checkCard, parseMarkdown, scorePlanted, loadCard, dayNumber };
