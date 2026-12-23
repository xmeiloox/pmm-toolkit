// The same rule-based pipeline as signal_to_play.py (dedupe, score, fit, play, cap, eval), for the browser.
// Drafts in the browser always use the template. The LLM option lives only in the Python version.

function stable(value) {
  if (Array.isArray(value)) return "[" + value.map(stable).join(",") + "]";
  if (value && typeof value === "object")
    return "{" + Object.keys(value).sort().map((k) => JSON.stringify(k) + ":" + stable(value[k])).join(",") + "}";
  return JSON.stringify(value);
}

const cleanDomain = (d) => { d = d.trim().toLowerCase(); return d.startsWith("www.") ? d.slice(4) : d; };

function dedupe(accounts, signals) {
  const keep = new Map(), alias = {};
  for (const a of accounts) {
    const key = cleanDomain(a.domain);
    if (keep.has(key)) alias[a.id] = keep.get(key).id;
    else keep.set(key, { ...a, domain: key });
  }
  const seen = new Set(), clean = [];
  for (const s0 of signals) {
    const s = { ...s0, account_id: alias[s0.account_id] || s0.account_id };
    const fp = stable(s);
    if (!seen.has(fp)) { seen.add(fp); clean.push(s); }
  }
  return [[...keep.values()], clean, { merged_accounts: Object.keys(alias).length, dropped_signals: signals.length - clean.length }];
}

// Signals carry days_ago (0 = the day the data was pulled). today moves the review that many days later.
const ageDays = (sig, today) => sig.days_ago + (today || 0);

function scoreAccount(signals, today, rules) {
  let total = 0;
  const reasons = [], counted = [];
  for (const [kind, rule] of Object.entries(rules.signals)) {
    const mine = signals.filter((s) => s.type === kind).sort((a, b) => a.days_ago - b.days_ago);
    let used = 0;
    for (const sig of mine) {
      const age = ageDays(sig, today), d = sig.detail;
      if (age > rules.max_age_days || used >= rule.max_count) continue;
      if (rule.only_roles && !rule.only_roles.includes(d.role)) continue;
      if ((rule.skip_rounds || []).includes(d.round)) continue;
      if (rule.only_if_was_champion && !d.was_champion) continue;
      let points = rule.points;
      if ("min_users_involved" in rule && (d.users_involved || 0) < rule.min_users_involved) points = rule.points_if_fewer_users;
      const earned = points * 0.5 ** (age / rules.half_life_days);
      total += earned; used += 1; counted.push(sig);
      reasons.push(`${kind} ${age}d ago +${earned.toFixed(1)}`);
    }
  }
  return [Number(total.toFixed(1)), reasons, counted];
}

function fitProblem(a, rules) {
  const fit = rules.fit;
  if (a.employees < fit.min_employees) return `held: under ${fit.min_employees} employees`;
  if (fit.excluded_domain_endings.some((e) => a.domain.endsWith(e))) return "held: excluded domain";
  if (fit.suppress_open_opportunity && a.open_opportunity) return "held: open opportunity, owner already working it";
  return null;
}

function pickPlay(a, counted, rules) {
  const types = new Set(counted.map((s) => s.type));
  for (const play of rules.plays) {
    const when = play.when;
    if (!types.has(when.has_signal)) continue;
    if ("is_customer" in when && a.is_customer !== when.is_customer) continue;
    const sig = counted.find((s) => s.type === when.has_signal);
    const fill = { company: a.name, users: sig.detail.users_involved ?? "", role: sig.detail.role ?? "" };
    return { play: play.name, channel: play.channel, owner: rules.owners[a.region][play.owner_role],
      message: play.message.replace(/\{(\w+)\}/g, (_, k) => fill[k]) };
  }
  return null;
}

function plan(accounts0, signals0, today, rules) {
  const [accounts, signals, stats] = dedupe(accounts0, signals0);
  const byAccount = {};
  for (const s of signals) (byAccount[s.account_id] ||= []).push(s);
  const eligible = [], held = [];
  for (const a of accounts) {
    const [score, reasons, counted] = scoreAccount(byAccount[a.id] || [], today, rules);
    const problem = fitProblem(a, rules);
    const row = { id: a.id, account: a.name, score, reasons };
    if (problem) held.push({ ...row, why: problem });
    else if (score >= rules.act_threshold) {
      const play = pickPlay(a, counted, rules);
      if (play) eligible.push({ ...row, ...play }); else held.push({ ...row, why: "held: no play matches" });
    } else held.push({ ...row, why: "below threshold" });
  }
  eligible.sort((x, y) => y.score - x.score || (x.id < y.id ? -1 : 1));
  const queue = eligible.slice(0, rules.daily_cap), waiting = eligible.slice(rules.daily_cap);
  for (const w of waiting) w.why = `over the daily cap of ${rules.daily_cap}`;
  return { queue, waiting, held, ranked: eligible, stats, signals };
}

const templateDraft = (item) => `Hi ${item.account} team,\n\n${item.message}\n\nWould a short call next week help?\n\n${item.owner.split(" ")[0]}`;

function precisionAt(rankedIds, labels, k = 20, holdout = true) {
  const pool = rankedIds.filter((i) => i in labels && (Number(i.slice(1)) % 2 === 1) === holdout);
  const top = pool.slice(0, k);
  return top.filter((i) => labels[i]).length / top.length;
}

if (typeof module !== "undefined") module.exports = { dedupe, scoreAccount, fitProblem, pickPlay, plan, templateDraft, precisionAt };
