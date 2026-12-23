// The same ROI math and verdict rules as roi_case.py, for the browser.

const whole = (x) => Math.floor(x + 0.5);
const money = (x) => { const n = whole(x); return (n < 0 ? "-$" : "$") + Math.abs(n).toLocaleString("en-US"); };
const r2 = (x) => Math.round(x * 100) / 100;

function compute(v) {
  const labor = v.front_desk_staff * v.hours_per_week_booking * 52 * v.time_saved_pct * v.loaded_hourly_cost;
  const noShowsPrevented = v.locations * v.appointments_per_month * 12 * v.no_show_rate * v.no_show_reduction_pct;
  const missed = noShowsPrevented * (v.rebook_cost_per_no_show + v.unfilled_share * v.avg_visit_value);
  const tools = v.tools_replaced_per_month * 12;
  const benefit = labor + missed + tools;
  const subscription = v.price_per_location_month * v.locations * 12;
  const oneTime = v.implementation_one_time + v.training_hours_per_staff * v.front_desk_staff * v.loaded_hourly_cost;
  const cost = subscription + oneTime, net = benefit - cost, monthlyGain = (benefit - subscription) / 12;
  return { labor_savings: labor, no_show_savings: missed, tool_savings: tools, benefit, subscription, one_time: oneTime,
    cost, net, roi: cost ? net / cost : null, payback_months: monthlyGain > 0 ? oneTime / monthlyGain : null };
}

const values = (inputs, which) => Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i[which]]));

function direction(inputs) {
  const base = values(inputs, "expected"), out = {};
  for (const [k, i] of Object.entries(inputs)) {
    if (i.low === i.high) { out[k] = 0; continue; }
    out[k] = compute({ ...base, [k]: i.high }).net >= compute({ ...base, [k]: i.low }).net ? 1 : -1;
  }
  return out;
}

function scenarios(inputs) {
  // Every mix of low and high ends is tried, since one input can push both ways.
  const base = values(inputs, "expected"), ranged = Object.keys(inputs).filter((k) => inputs[k].low !== inputs[k].high);
  let worst = null, best = null;
  for (let mask = 0; mask < 2 ** ranged.length; mask++) {
    const v = { ...base };
    ranged.forEach((k, n) => { v[k] = inputs[k][(mask >> n) & 1 ? "high" : "low"]; });
    const r = compute(v);
    if (worst === null || r.net < worst.net) worst = r;
    if (best === null || r.net > best.net) best = r;
  }
  return { conservative: worst, expected: compute(base), best };
}

function sensitivity(inputs) {
  const base = values(inputs, "expected"), rows = [];
  for (const [k, i] of Object.entries(inputs)) {
    if (i.low === i.high) continue;
    const lo = compute({ ...base, [k]: i.low }).net, hi = compute({ ...base, [k]: i.high }).net;
    rows.push({ input: k, net_at_low: lo, net_at_high: hi, swing: Math.abs(hi - lo) });
  }
  rows.sort((a, b) => b.swing - a.swing || (a.input < b.input ? -1 : 1));
  const total = rows.reduce((s, r) => s + r.swing, 0) || 1;
  rows.forEach((r) => r.share = r.swing / total);
  return rows;
}

const unsourced = (inputs, model) => Object.keys(inputs).filter((k) => model.weak_sources.includes((inputs[k].source || "").trim().toLowerCase()));

function buildCase(c, model) {
  const inputs = c.inputs, sc = scenarios(inputs), sens = sensitivity(inputs), weak = unsourced(inputs, model);
  const lo = sc.conservative.net, mid = sc.expected.net, hi = sc.best.net;
  const ratio = mid ? (hi - lo) / Math.abs(mid) : Infinity;
  const flags = [];
  if (ratio > model.max_range_ratio)
    flags.push(`Range too wide: ${money(lo)} to ${money(hi)} is ${ratio.toFixed(1)}x the expected value ` +
      `(limit ${model.max_range_ratio.toFixed(1)}x). Narrow ${model.labels[sens[0].input].toLowerCase()} first.`);
  if (lo < 0) flags.push(`The conservative case loses money in year one (${money(lo)}).`);
  const pay = sc.expected.payback_months;
  if (pay === null || pay > model.max_payback_months_for_headline)
    flags.push(`Expected payback is longer than ${model.max_payback_months_for_headline} months.`);
  const top3 = new Set(sens.slice(0, 3).map((r) => r.input));
  for (const k of weak) flags.push(`No real source: ${model.labels[k].toLowerCase()}` + (top3.has(k) ? " (a top 3 driver)" : ""));
  let verdict, headline;
  if (flags.some((f) => !f.startsWith("No real source"))) {
    verdict = "UNSURE";
    headline = `No single number. First-year net value is somewhere from ${money(lo)} to ${money(hi)}.`;
  } else if (weak.length) {
    verdict = "FIX";
    headline = `Add sources before sending. Draft headline: ${money(mid)} first-year net value.`;
  } else {
    verdict = "READY";
    headline = `${money(mid)} first-year net value (range ${money(lo)} to ${money(hi)}), pays back in ${(whole(pay * 10) / 10).toFixed(1)} months.`;
  }
  return { customer: c.customer, verdict, headline, flags, range_ratio: Math.round(ratio * 1000) / 1000, scenarios: sc,
    sensitivity: sens.map((r) => ({ ...r, swing: r2(r.swing), share: Math.round(r.share * 10000) / 10000 })) };
}

if (typeof module !== "undefined") module.exports = { compute, scenarios, sensitivity, buildCase, money };
