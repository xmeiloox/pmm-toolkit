// The same analysis as activation_finder.py, for the browser. Both read config.json.
// analyzeCsv(csvText, config) returns the same summary as: python3 activation_finder.py FILE --json
function fnv1a(text) {
  let h = 2166136261;
  for (const byte of new TextEncoder().encode(text)) h = Math.imul(h ^ byte, 16777619) >>> 0;
  return h;
}

function normalCdf(z) {
  const x = Math.abs(z) / Math.sqrt(2);
  const t = 1 / (1 + 0.3275911 * x);
  const poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))));
  const erf = 1 - poly * Math.exp(-x * x);
  return z >= 0 ? 0.5 * (1 + erf) : 0.5 * (1 - erf);
}

function zFor(p) {
  let lo = 0, hi = 10;
  for (let i = 0; i < 60; i++) {
    const mid = (lo + hi) / 2;
    if (2 * (1 - normalCdf(mid)) > p) lo = mid; else hi = mid;
  }
  return hi;
}

function parseCsv(text) {
  const lines = text.replace(/^\uFEFF/, "").trim().split(/\r?\n/);
  const head = lines[0].split(",");
  return lines.slice(1).map(l => { const v = l.split(","); return Object.fromEntries(head.map((h, i) => [h, v[i]])); });
}

function loadUsers(rows, c) {
  const users = {};
  for (const row of rows) {
    const id = row.user_id, day = parseInt(row.day, 10), ev = row.event;
    const u = users[id] || (users[id] = { id, counts: {}, days: new Set(), retained: false });
    if (day < c.first_days) {
      u.counts[ev] = (u.counts[ev] || 0) + 1;
      if (ev === c.engagement_measure) u.days.add(day);
    }
    if (day >= c.retained_from_day && day <= c.retained_to_day) u.retained = true;
  }
  return Object.keys(users).sort().map(k => {
    const u = users[k];
    u.active_days = u.days.size;
    u.test = fnv1a(u.id) % 100 < c.test_share_pct;
    return u;
  });
}

const kept = list => list.reduce((s, u) => s + (u.retained ? 1 : 0), 0);

function compare(group, did) {
  const a = group.filter(did), b = group.filter(u => !did(u));
  const out = { doers: a.length, others: b.length, doers_kept: kept(a), others_kept: kept(b) };
  if (!a.length || !b.length) return { ...out, rate_doers: null, rate_others: null, diff: null, z: 0, low: null, high: null };
  const p1 = out.doers_kept / a.length, p2 = out.others_kept / b.length;
  const pooled = (out.doers_kept + out.others_kept) / group.length;
  const sePooled = Math.sqrt(pooled * (1 - pooled) * (1 / a.length + 1 / b.length));
  const se = Math.sqrt(p1 * (1 - p1) / a.length + p2 * (1 - p2) / b.length);
  return { ...out, rate_doers: p1, rate_others: p2, diff: p1 - p2, z: sePooled ? (p1 - p2) / sePooled : 0,
           low: p1 - p2 - 1.96 * se, high: p1 - p2 + 1.96 * se };
}

function activityLevel(u, event, c) {
  let other = 0;
  for (const [ev, n] of Object.entries(u.counts)) if (ev !== event && ev !== c.engagement_measure && ev !== "signed_up") other += n;
  return u.active_days + other;
}

function adjustedDiff(group, did, event, c) {
  const levels = new Map();
  for (const u of group) {
    const l = activityLevel(u, event, c);
    if (!levels.has(l)) levels.set(l, []);
    levels.get(l).push(u);
  }
  let total = 0, weighted = 0;
  for (const l of [...levels.keys()].sort((x, y) => x - y)) {
    const s = levels.get(l), a = s.filter(did), b = s.filter(u => !did(u));
    if (a.length < c.min_stratum_users || b.length < c.min_stratum_users) continue;
    weighted += (kept(a) / a.length - kept(b) / b.length) * s.length;
    total += s.length;
  }
  return total ? weighted / total : null;
}

function verdict(r, zNeeded, c) {
  const tr = r.train, te = r.test;
  if (r.reach * 100 < c.min_reach_pct) return "TOO RARE";
  if (r.reach * 100 > c.max_reach_pct) return "TOO COMMON";
  if (tr.diff === null || tr.diff <= 0 || tr.z < zNeeded) return "NO LIFT";
  if (te.low === null || te.low <= 0) return "DIDN'T HOLD";
  if (r.event === c.engagement_measure) return "ENGAGEMENT SIGN";
  if (r.adjusted_diff === null || r.adjusted_diff < c.proxy_ratio * tr.diff) return "ENGAGEMENT SIGN";
  return "AHA CANDIDATE";
}

function analyzeCsv(text, c) {
  const users = loadUsers(parseCsv(text), c);
  const train = users.filter(u => !u.test), test = users.filter(u => u.test);
  const zNeeded = zFor(c.alpha / c.candidates.length);
  const results = c.candidates.map(([event, times]) => {
    const did = event === c.engagement_measure ? u => u.active_days >= times : u => (u.counts[event] || 0) >= times;
    const tr = compare(train, did), te = compare(test, did);
    const r = { action: times > 1 ? `${event} x${times}` : event, event, reach: tr.doers / train.length, train: tr, test: te,
                adjusted_diff: event === c.engagement_measure ? null : adjustedDiff(train, did, event, c),
                lift: tr.rate_others ? tr.rate_doers / tr.rate_others : null };
    r.verdict = verdict(r, zNeeded, c);
    return r;
  });
  const order = { "AHA CANDIDATE": 0, "ENGAGEMENT SIGN": 1, "DIDN'T HOLD": 2, "TOO COMMON": 3, "TOO RARE": 4, "NO LIFT": 5 };
  results.sort((x, y) => order[x.verdict] - order[y.verdict] || -(x.train.diff || 0) + (y.train.diff || 0));
  return {
    users: users.length, train_users: train.length, test_users: test.length,
    results: results.map(r => ({ action: r.action, reach: r.reach, lift: r.lift, adjusted_diff: r.adjusted_diff, verdict: r.verdict,
                                 train_diff: r.train.diff, test_diff: r.test.diff, test_low: r.test.low })),
  };
}

if (typeof module !== "undefined") module.exports = { analyzeCsv, fnv1a };
