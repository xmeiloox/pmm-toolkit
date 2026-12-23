// The same rules and offline similarity pass as themes.py, for the browser. Both read rules.json.
// The live model pass stays in Python, so no API key ever sits in a web page.
function keywordHits(note, rules) {
  const text = note.toLowerCase(), hits = {};
  for (const [theme, words] of Object.entries(rules.themes)) hits[theme] = words.filter((k) => text.includes(k)).length;
  return hits;
}

function rulePlace(deal, rules) {
  const hits = keywordHits(deal.note, rules);
  const top = Math.max(...Object.values(hits));
  const leaders = Object.keys(hits).filter((t) => hits[t] === top && top > 0);
  const field = rules.field_map[deal.crm_loss_reason || ""] || null;
  if (leaders.length === 1) {
    const theme = leaders[0];
    if (field && field !== theme) return [null, null, `note says ${theme}, CRM field says ${field}`];
    return [theme, top >= 2 || field === theme ? "high" : "medium", "keywords" + (field ? " and CRM field" : "")];
  }
  if (leaders.length > 1) {
    if (leaders.includes(field)) return [field, "medium", "CRM field broke a keyword tie"];
    return [null, null, `keywords tie: ${leaders.join(", ")}`];
  }
  if (field) return [field, "medium", "CRM field only"];
  return [null, null, "no keyword and no usable CRM field"];
}

function words(text, rules) {
  return new Set((text.toLowerCase().match(/[a-z]+/g) || []).filter((w) => w.length >= 3 && !rules.stopwords.includes(w)));
}

function similarPlace(deal, placed, rules) {
  const mine = words(deal.note, rules);
  let best = 0, theme = null, near = null;
  for (const other of placed) {
    const theirs = words(other.note, rules);
    const both = [...mine].filter((w) => theirs.has(w)).length;
    const either = new Set([...mine, ...theirs]).size;
    const score = either ? both / either : 0;
    if (score > best) [best, theme, near] = [score, other.theme, other.id];
  }
  return [theme, best, near];
}

function placeAll(deals, mode, rules) {
  const rows = [], waiting = [];
  for (const d of deals) {
    if (d.outcome !== "loss") continue;
    const [theme, confidence, why] = rulePlace(d, rules);
    const row = { id: d.id, segment: d.segment, amount: d.amount, note: d.note, theme, stage: theme ? "rules" : null, confidence, why };
    rows.push(row);
    if (!theme) waiting.push(row);
  }
  const placed = rows.filter((r) => r.theme);
  for (const row of waiting) {
    if (mode === "similar") {
      const [theme, score, near] = similarPlace(row, placed, rules);
      if (theme && score >= rules.similar_min)
        Object.assign(row, { theme, stage: "similar", confidence: Math.floor(score * 100 + 0.5) + "%", why: `closest placed note is ${near}` });
    }
    if (!row.theme) row.stage = "person";
  }
  return rows;
}

function band(amount, rules) {
  for (const [low, high, name] of rules.size_bands) if (amount >= low && (high === null || amount < high)) return name;
  return "unknown";
}

function summarize(deals, rows, rules) {
  const segments = ["SMB", "Mid-market", "Enterprise"].filter((s) => deals.some((d) => d.segment === s));
  const bands = rules.size_bands.map((b) => b[2]);
  const themes = [];
  for (const theme of Object.keys(rules.themes)) {
    const mine = rows.filter((r) => r.theme === theme);
    const bySegment = {}, bySize = {};
    for (const s of segments) bySegment[s] = mine.filter((r) => r.segment === s).length;
    for (const b of bands) bySize[b] = mine.filter((r) => band(r.amount, rules) === b).length;
    const cells = { ...bySegment, ...bySize };
    themes.push({ theme, deals: mine.length, status: mine.length >= rules.min_deals ? "OK" : "UNSURE",
      by_segment: bySegment, by_size: bySize, strong_cells: Object.keys(cells).filter((k) => cells[k] >= rules.min_deals) });
  }
  themes.sort((a, b) => b.deals - a.deals);
  const winRate = {};
  for (const s of segments) {
    const won = deals.filter((d) => d.segment === s && d.outcome === "win").length;
    winRate[s] = `${won} of ${deals.filter((d) => d.segment === s).length}`;
  }
  const stages = {};
  for (const k of ["rules", "similar", "llm", "person"]) stages[k] = rows.filter((r) => r.stage === k).length;
  return { losses: rows.length, stages, themes, win_rate: winRate,
    person_queue: rows.filter((r) => r.stage === "person").map((r) => ({ id: r.id, note: r.note, why: r.why })) };
}

function evaluate(heldout, mode, train, rules) {
  const deals = heldout.deals.map((d) => ({ ...d, outcome: "loss" }));
  const rows = placeAll([...(train || []), ...deals], mode, rules);
  const ids = {};
  for (const d of heldout.deals) ids[d.id] = d.label;
  const mine = rows.filter((r) => r.id in ids), out = {};
  for (const stage of ["rules", "similar"]) {
    const got = mine.filter((r) => r.stage === stage);
    out[stage] = { placed: got.length, agree: got.filter((r) => r.theme === ids[r.id]).length };
  }
  out.total = mine.length;
  out.agree = mine.filter((r) => r.theme && r.theme === ids[r.id]).length;
  out.person = mine.filter((r) => r.stage === "person").length;
  out.misses = mine.filter((r) => r.theme && r.theme !== ids[r.id]).map((r) => ({ id: r.id, label: ids[r.id], got: r.theme, stage: r.stage }));
  return out;
}

if (typeof module !== "undefined") module.exports = { placeAll, summarize, evaluate };
