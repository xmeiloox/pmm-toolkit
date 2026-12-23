// The same tiering, calendar and flags as launch_tiering.py, for the browser. Both read rules.json.
// A test runs both on the example quarter and fails if they disagree.
// Days are "day 1", "day 2"... from the first day of the quarter (rules.quarter.day_1_weekday names its weekday),
// or YYYY-MM-DD. Both become the same ordinal numbers launch_tiering.py uses: ordinal 1 is a Monday.
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
function day(value, rules) {
  const text = String(value).trim().toLowerCase();
  if (text.startsWith("day ")) return WEEKDAYS.indexOf(rules.quarter.day_1_weekday || "Monday") + Number(text.slice(4));
  return Math.round(Date.parse(text + "T00:00:00Z") / 86400000) + 719163;
}
const monday = (n) => n - ((n - 1) % 7);
const money = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");

function tierLaunch(l, rules) {
  const p = rules.points;
  const impact = p.customer_impact[l.customer_impact], risk = p.risk[l.risk];
  const rev = p.revenue_at_stake.find(([floor]) => l.revenue_at_stake >= floor);
  const revenue = rev ? rev[1] : 0, score = impact + risk + revenue;
  const why = [`impact ${l.customer_impact} +${impact}`, `revenue $${money(l.revenue_at_stake)} +${revenue}`, `risk ${l.risk} +${risk}`];
  let tier = rules.tier_cutoffs.find(([cutoff]) => score >= cutoff)[1];
  for (const rule of rules.overrides) {
    if (l[rule.field] === rule.equals && tier > rule.at_least_tier) {
      tier = rule.at_least_tier;
      why.push(rule.why);
    }
  }
  return [tier, score, why];
}

function plan(data, rules, signoffs = {}) {
  const launches = {};
  for (const src of data.launches) {
    const l = { ...src };
    [l.tier, l.score, l.why] = tierLaunch(l, rules);
    l.flags = [];
    launches[l.id] = l;
  }
  const all = Object.values(launches);
  const start = day(rules.quarter.start, rules), end = day(rules.quarter.end, rules);
  const firstMonday = monday(Math.min(start, ...all.map((l) => day(l.date, rules))));
  const week = (n) => `week ${Math.floor((monday(n) - firstMonday) / 7) + 1}`;
  for (const l of all) l.week_of = week(day(l.date, rules));
  for (const l of all) {
    const when = day(l.date, rules);
    if (when < start || when > end) l.flags.push(`Outside ${rules.quarter.name} (${l.date})`);
    for (const w of rules.blackouts)
      if (day(w.start, rules) <= when && when <= day(w.end, rules) && w.tiers.includes(l.tier))
        l.flags.push(`Lands in a blackout: ${w.name} (${w.start} to ${w.end})`);
    for (const dep of l.depends_on) {
      if (!(dep in launches)) l.flags.push(`Depends on ${dep}, which is not on the calendar`);
      else if (day(launches[dep].date, rules) > when)
        l.flags.push(`Depends on ${dep} (${launches[dep].name}), which ships later on ${launches[dep].date}`);
    }
  }
  const weeks = [];
  const order = (a, b) => day(launches[a].date, rules) - day(launches[b].date, rules) || (a < b ? -1 : a > b ? 1 : 0);
  let cursor = firstMonday;
  const last = Math.max(end, ...all.map((l) => day(l.date, rules)));
  while (cursor <= last) {
    const ids = all.filter((l) => l.week_of === week(cursor)).map((l) => l.id).sort(order);
    const tier1 = ids.filter((i) => launches[i].tier === 1);
    if (tier1.length > rules.max_tier1_per_week)
      for (const i of tier1) launches[i].flags.push(`Another tier 1 launch the same week: ${tier1.filter((x) => x !== i).join(", ")}`);
    const blackouts = rules.blackouts.filter((w) => day(w.start, rules) <= cursor + 6 && day(w.end, rules) >= cursor).map((w) => w.name);
    weeks.push({ week_of: week(cursor), launches: ids, blackouts });
    cursor += 7;
  }
  for (const l of all) {
    const checklist = rules.checklists[String(l.tier)], done = signoffs[l.id] || [];
    l.checklist = checklist.map((item) => ({ ...item, signed: done.includes(item.signs) }));
    const missing = checklist.filter((item) => !done.includes(item.signs)).map((item) => item.signs);
    l.status = l.flags.length ? "FIX" : missing.length ? "NOT SIGNED" : "READY";
    l.missing_signoffs = missing;
  }
  const ordered = all.sort((a, b) => order(a.id, b.id));
  const tier_counts = {};
  for (const t of [1, 2, 3]) tier_counts[String(t)] = ordered.filter((l) => l.tier === t).length;
  return {
    quarter: rules.quarter, launches: ordered, weeks, tier_counts,
    flag_count: ordered.reduce((n, l) => n + l.flags.length, 0),
    flagged: ordered.filter((l) => l.flags.length).map((l) => l.id),
  };
}

if (typeof module !== "undefined") module.exports = { plan };
