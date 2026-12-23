// The same scoring as partner_fit.py, for the browser. Both read weights.json.
const r1 = (x) => Math.floor(x * 10 + 0.5) / 10;
const fmt = (x) => String(r1(x));
const pct = (w) => Math.floor(w * 100 + 0.5);
const label = (factor) => factor.replaceAll("_", " ");

function factorScores(p, totalCustomers, s) {
  const overlap = (p.shared_customers / totalCustomers / s.overlap_full_at) * 100;
  const useCases = Math.min(p.shared_use_cases, s.max_shared_use_cases);
  const fit = s.integration_points[p.integration] + useCases * s.points_per_shared_use_case +
    (p.same_buyer ? s.same_buyer_points : 0);
  let ready = 0;
  for (const [item, points] of Object.entries(s.readiness_points)) if (p.readiness[item]) ready += points;
  let history = 0;
  for (const result of p.campaigns) history += s.campaign_points[result];
  return {
    customer_overlap: Math.min(100, overlap),
    product_fit: Math.min(100, fit),
    readiness: Math.min(100, ready),
    comarketing_history: Math.max(0, Math.min(100, history)),
  };
}

function normalize(weights) {
  let total = 0;
  for (const w of Object.values(weights)) total += w;
  const out = {};
  for (const [f, w] of Object.entries(weights)) out[f] = w / total;
  return out;
}

function weightedTotal(scores, weights) {
  let total = 0;
  for (const f of Object.keys(weights)) total += weights[f] * scores[f];
  return total;
}

function tierFor(total, scores, config) {
  const names = config.tiers.map((t) => t.name).concat([config.fallback_tier]);
  const hit = config.tiers.find((t) => total >= t.min);
  const byScore = hit ? hit.name : config.fallback_tier;
  let tier = byScore, blocked = null, changed = true;
  while (changed) {
    changed = false;
    for (const gate of config.gates) {
      if (gate.tier === tier && scores[gate.factor] < gate.min) {
        blocked = blocked || gate;
        tier = names[names.indexOf(tier) + 1];
        changed = true;
      }
    }
  }
  return [byScore, tier, blocked];
}

function explain(scores, weights, total, byScore, tier, gate, partner, config) {
  const lines = ["Scored " + fmt(total) + " of 100: " + Object.keys(weights).map(
    (f) => label(f) + " " + fmt(scores[f]) + " (weight " + pct(weights[f]) + "%)").join(", ")];
  if (gate) {
    lines.push("Score alone puts it in " + byScore + ", but " + label(gate.factor) + " is " +
      fmt(scores[gate.factor]) + " and " + gate.tier + " needs " + gate.min + ": " + gate.why);
  }
  const names = config.tiers.map((t) => t.name);
  if (names.indexOf(tier) === 0) {
    lines.push("Top tier.");
  } else {
    const up = names.includes(tier) ? names[names.indexOf(tier) - 1] : names[names.length - 1];
    const need = config.tiers.find((t) => t.name === up).min;
    if (total < need) lines.push(fmt(need - total) + " points short of " + up + ".");
    let weakest = null;
    for (const f of Object.keys(weights)) if (weakest === null || scores[f] < scores[weakest]) weakest = f;
    lines.push("Weakest factor: " + label(weakest) + " at " + fmt(scores[weakest]) + ".");
  }
  const missing = Object.keys(config.scoring.readiness_points).filter((i) => !partner.readiness[i]).map(label);
  if (missing.length) lines.push("Readiness gaps: " + missing.join(", ") + ".");
  return lines;
}

function tiersWith(partners, totalCustomers, weights, config) {
  const out = {};
  for (const p of partners) {
    const scores = factorScores(p, totalCustomers, config.scoring);
    out[p.name] = tierFor(weightedTotal(scores, weights), scores, config)[1];
  }
  return out;
}

function sensitivity(partners, totalCustomers, config) {
  const baseW = normalize(config.weights);
  const base = tiersWith(partners, totalCustomers, baseW, config);
  const step = config.sensitivity.step;
  const results = [];
  for (const factor of Object.keys(baseW)) {
    for (const sign of [1, -1]) {
      const old = baseW[factor];
      const nw = Math.max(0, Math.min(1, old + sign * step));
      if (nw === old || old === 1) continue;
      const scale = (1 - nw) / (1 - old);
      const weights = {};
      for (const [f, w] of Object.entries(baseW)) weights[f] = f === factor ? nw : w * scale;
      const tiers = tiersWith(partners, totalCustomers, weights, config);
      const flips = Object.keys(base).filter((n) => tiers[n] !== base[n])
        .map((n) => ({ name: n, from: base[n], to: tiers[n] }));
      results.push({ change: label(factor) + " weight " + pct(old) + "% to " + pct(nw) + "%", flips });
    }
  }
  return results;
}

function scorePartners(data, config, approvals) {
  const decisions = (approvals || {}).decisions || {};
  const weights = normalize(config.weights);
  const totalCustomers = data.our_customer_total;
  const sens = sensitivity(data.partners, totalCustomers, config);
  const flipsByName = {};
  for (const sc of sens) for (const f of sc.flips) (flipsByName[f.name] ||= []).push(sc.change + ": " + f.to);

  const rows = data.partners.map((p) => {
    const scores = factorScores(p, totalCustomers, config.scoring);
    const total = weightedTotal(scores, weights);
    const [byScore, tier, gate] = tierFor(total, scores, config);
    const decision = decisions[p.name] || null;
    if (decision && !(decision.tier in config.plans)) throw new Error("Unknown tier in decision for " + p.name);
    const final = decision ? decision.tier : tier;
    const rounded = {};
    for (const [f, s] of Object.entries(scores)) rounded[f] = r1(s);
    return {
      name: p.name, type: p.type, scores: rounded, total: r1(total), _raw: total, tier,
      why: explain(scores, weights, total, byScore, tier, gate, p, config),
      flips: flipsByName[p.name] || [], fragile: p.name in flipsByName,
      decision, final_tier: final, plan: config.plans[final],
    };
  });
  rows.sort((a, b) => b._raw - a._raw || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  for (const row of rows) delete row._raw;

  const order = config.tiers.map((t) => t.name).concat([config.fallback_tier]);
  const byTier = {};
  for (const tier of order) {
    const names = rows.filter((r) => r.final_tier === tier).map((r) => r.name);
    byTier[tier] = { partners: names, mdf_total: config.plans[tier].mdf * names.length };
  }
  const open = rows.filter((r) => r.fragile && !r.decision).map((r) => r.name);
  return { partners: rows, sensitivity: sens, plan_by_tier: byTier, needs_decision: open,
    verdict: open.length ? "UNSURE" : "READY" };
}

if (typeof module !== "undefined") module.exports = { scorePartners };
