// The same replay as journey_check.py, for the browser.
// checkJourney(program, csvText) returns the same object as: python3 journey_check.py PROGRAM LOG --json
function fnv1a(text) {
  let h = 2166136261;
  for (const byte of new TextEncoder().encode(text)) h = Math.imul(h ^ byte, 16777619) >>> 0;
  return h;
}

const inHoldout = (user, m) => fnv1a(`${user}:${m.id}`) % 100 < m.holdout_pct;

function parseCsv(text) {
  const lines = text.replace(/^\uFEFF/, "").trim().split(/\r?\n/);
  const head = lines[0].split(",");
  return lines.slice(1).map(l => { const v = l.split(","); return Object.fromEntries(head.map((h, i) => [h, v[i]])); });
}

function firstTimes(rows) {
  const users = {};
  for (const r of rows) {
    const seen = users[r.user_id] || (users[r.user_id] = {});
    const hour = parseFloat(r.hour);
    if (!(r.event in seen) || hour < seen[r.event]) seen[r.event] = hour;
  }
  return users;
}

function simulate(program, users, logEnd) {
  const win = program.goal_window_hours, stats = {}, sends = {};
  const ids = Object.keys(users).sort();
  for (const m of program.messages) {
    const s = stats[m.id] = { due: 0, skipped: 0, sent: 0, held: 0, already_did: 0,
                              sent_conv: 0, sent_base: 0, held_conv: 0, held_base: 0, collisions: 0 };
    for (const user of ids) {
      const ev = users[user];
      if (!(m.trigger in ev)) continue;
      const t = ev[m.trigger] + m.delay_hours;
      if (t > logEnd) continue;
      s.due++;
      if (m.skip_if_done.some(e => e in ev && ev[e] < t)) { s.skipped++; continue; }
      const held = inHoldout(user, m), goal = m.goal in ev ? ev[m.goal] : null;
      if (held) s.held++;
      else {
        s.sent++;
        (sends[user] || (sends[user] = [])).push([t, m.id]);
        if (goal !== null && goal < t) s.already_did++;
      }
      if ((goal !== null && goal < t) || t + win > logEnd) continue;
      const arm = held ? "held" : "sent";
      s[arm + "_base"]++;
      if (goal !== null && goal <= t + win) s[arm + "_conv"]++;
    }
  }
  let crowded = 0;
  for (const user of Object.keys(sends).sort()) {
    const times = sends[user].sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
    let hit = false;
    for (let i = 1; i < times.length; i++) {
      if (times[i][0] - times[i - 1][0] < program.quiet_hours) { stats[times[i][1]].collisions++; hit = true; }
    }
    if (hit) crowded++;
  }
  return [stats, crowded];
}

function lift(s) {
  if (!s.sent_base || !s.held_base) return [null, null, null];
  const p1 = s.sent_conv / s.sent_base, p2 = s.held_conv / s.held_base;
  const se = Math.sqrt(p1 * (1 - p1) / s.sent_base + p2 * (1 - p2) / s.held_base);
  return [p1 - p2, p1 - p2 - 1.96 * se, p1 - p2 + 1.96 * se];
}

const pct0 = x => `${Math.round(x * 100)}%`;
const signed = x => (x >= 0 ? "+" : "") + (x * 100).toFixed(1);

function verdict(m, s, rules) {
  const [, low, high] = lift(s);
  const already = s.sent ? s.already_did / s.sent : 0, crowdedShare = s.sent ? s.collisions / s.sent : 0;
  const problems = [];
  if (already > rules.max_issue_share) problems.push(`${pct0(already)} of sends go to people who already did ${m.goal}; add it to skip_if_done`);
  if (crowdedShare > rules.max_issue_share) problems.push(`${pct0(crowdedShare)} of sends land within the quiet window of another message`);
  if (s.due === 0) return ["UNSURE", [`never fires: nobody in the log did ${m.trigger}`]];
  if (m.holdout_pct === 0) return ["FIX", ["no holdout, so lift can't be measured; hold out at least 10%", ...problems]];
  if (s.held_base < rules.min_holdout_users) return ["UNSURE", [`only ${s.held_base} holdout users; need ${rules.min_holdout_users}`, ...problems]];
  if (high < rules.min_lift) return ["CUT", [`lift is at most ${signed(high)} pts, below the ${Math.round(rules.min_lift * 100)} pt bar`, ...problems]];
  if (problems.length) return ["FIX", problems];
  if (low > 0) return ["KEEP", ["beats its holdout"]];
  return ["UNSURE", ["lift isn't clear yet; let it run longer"]];
}

function deadEnds(program, users) {
  const triggers = new Set(program.messages.map(m => m.trigger)), found = [], all = Object.values(users);
  for (const m of program.messages) {
    const g = m.goal;
    if (program.exit_events.includes(g) || triggers.has(g) || found.some(f => f.goal === g)) continue;
    if (all.some(ev => m.trigger in ev)) found.push({ goal: g, after: m.id, users: all.filter(ev => g in ev).length });
  }
  return found;
}

function checkJourney(program, csvText) {
  const rows = parseCsv(csvText), users = firstTimes(rows);
  const logEnd = Math.max(...rows.map(r => parseFloat(r.hour)));
  const [stats, crowded] = simulate(program, users, logEnd);
  const messages = program.messages.map(m => {
    const s = stats[m.id], [est, low, high] = lift(s), [v, why] = verdict(m, s, program.rules);
    return { id: m.id, ...s, lift: est, low, high, verdict: v, why };
  });
  return { program: program.name, users: Object.keys(users).length, log_end_hour: logEnd,
           users_crowded: crowded, dead_ends: deadEnds(program, users), messages };
}

if (typeof module !== "undefined") module.exports = { checkJourney, fnv1a };
