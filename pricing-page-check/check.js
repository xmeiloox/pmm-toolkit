// The same checks as pricing_check.py, for the browser. Both read rules.json.
const pct = (share) => Math.floor(share * 100 + 0.5) + "%";
const round2 = (x) => Math.floor(x * 100 + 0.5) / 100;

function vanWestendorp(prices) {
  const top = Math.max(...prices.map((p) => p.too_expensive)) + 1;
  let low = null, high = null, best = null;
  const count = (test) => prices.filter(test).length;
  for (let price = 1; price <= top; price++) {
    const tooCheap = count((p) => p.too_cheap >= price);
    const cheap = count((p) => p.cheap >= price);
    const expensive = count((p) => p.expensive <= price);
    const tooExpensive = count((p) => p.too_expensive <= price);
    if (low === null && tooCheap <= expensive) low = price;
    if (best === null && tooExpensive >= tooCheap) best = price;
    if (high === null && tooExpensive >= cheap) high = price;
  }
  return { low, best, high };
}

function fits(needs, tier) {
  for (const [name, need] of Object.entries(needs)) {
    if (name === "features") {
      if (!need.every((f) => tier.features.includes(f))) return false;
    } else {
      const limit = tier.limits[name];
      if (limit !== null && limit !== undefined && need > limit) return false;
    }
  }
  return true;
}

function fences(lower, upper) {
  const found = [];
  for (const [name, limit] of Object.entries(lower.limits)) {
    const up = name in upper.limits ? upper.limits[name] : limit;
    if (limit !== null && up !== limit) found.push(["limit", name, limit]);
  }
  for (const f of upper.features) if (!lower.features.includes(f)) found.push(["feature", f, null]);
  return found;
}

function pulls(fence, needs) {
  const [kind, name, limit] = fence;
  return kind === "limit" ? (needs[name] || 0) > limit : needs.features.includes(name);
}

function checkPricing(plan, survey, rules) {
  const tiers = plan.tiers;
  const byTier = {};
  for (const t of tiers) byTier[t.name] = survey.responses.filter((r) => r.tier === t.name);
  const report = { tiers: [], leaks: [], jumps: [], reasons: [] };
  const block = [], fix = [], unsure = [];

  for (const tier of tiers) {
    const people = byTier[tier.name];
    const row = { name: tier.name, price: tier.price, responses: people.length, range: null, status: "ok" };
    if (tier.price === 0) row.status = "free";
    else if (people.length < rules.min_responses) {
      row.status = "thin";
      unsure.push(`${tier.name}: only ${people.length} survey answers, need ${rules.min_responses}`);
    } else {
      row.range = vanWestendorp(people.map((p) => p.prices));
      const { low, high } = row.range;
      if (tier.price > high) {
        row.status = "too high";
        block.push(`${tier.name} at $${tier.price} is above what buyers accept ($${low} to $${high})`);
      } else if (tier.price < low) {
        row.status = "too low";
        fix.push(`${tier.name} at $${tier.price} is below the range buyers trust ($${low} to $${high})`);
      }
    }
    report.tiers.push(row);
  }

  for (let i = 0; i + 1 < tiers.length; i++) {
    const lower = tiers[i], upper = tiers[i + 1], buyers = byTier[upper.name];
    if (!buyers.length) continue;
    const enough = buyers.filter((b) => fits(b.needs, lower)).length / buyers.length;
    const list = fences(lower, upper).map((f) => ({
      fence: f[1], kind: f[0], pull: buyers.filter((b) => pulls(f, b.needs)).length / buyers.length,
    }));
    list.sort((a, b) => a.pull - b.pull || (a.fence < b.fence ? -1 : a.fence > b.fence ? 1 : 0));
    const weak = list.filter((p) => p.pull < rules.weak_fence).map((p) => p.fence);
    if (enough >= rules.leak_fix) {
      report.leaks.push({ lower: lower.name, upper: upper.name, enough, weak, pulls: list });
      const line = `${lower.name} is enough for ${pct(enough)} of ${upper.name} buyers` +
        (weak.length ? `; fences that barely pull: ${weak.join(", ")}` : "");
      (enough >= rules.leak_block ? block : fix).push(line);
    }
  }

  const priced = tiers.map((t, i) => [t, report.tiers[i]]).filter(([t, r]) => r.range && t.price > 0);
  for (let i = 0; i + 1 < priced.length; i++) {
    const [loT, loR] = priced[i], [upT, upR] = priced[i + 1];
    const priceJump = upT.price / loT.price, valueJump = upR.range.best / loR.range.best;
    const jump = { lower: loT.name, upper: upT.name, price_jump: round2(priceJump), value_jump: round2(valueJump),
      flag: priceJump > valueJump * rules.jump_gap };
    report.jumps.push(jump);
    if (jump.flag) fix.push(`${loT.name} to ${upT.name} costs ${jump.price_jump}x more, but buyers value it ${jump.value_jump}x more`);
  }

  if (block.length) [report.verdict, report.reasons] = ["BLOCK", [...block, ...fix, ...unsure]];
  else if (fix.length) [report.verdict, report.reasons] = ["FIX", [...fix, ...unsure]];
  else if (unsure.length) [report.verdict, report.reasons] = ["UNSURE", unsure];
  else [report.verdict, report.reasons] = ["SHIP", []];
  return report;
}

function applyChanges(plan, changes) {
  plan = JSON.parse(JSON.stringify(plan));
  for (const change of changes) {
    const tier = plan.tiers.find((t) => t.name === change.tier);
    Object.assign(tier.limits, change.limits || {});
    for (const f of change.add || []) if (!tier.features.includes(f)) tier.features.push(f);
  }
  return plan;
}

function runPlanted(planted, base, survey, rules) {
  const rows = [];
  let caught = 0, total = 0, falseAlarms = 0;
  for (const c of planted.cases) {
    const report = checkPricing(applyChanges(base, c.changes), survey, rules);
    const found = report.leaks.map((l) => `${l.lower}>${l.upper}`);
    caught += c.leaks.filter((k) => found.includes(k)).length;
    total += c.leaks.length;
    falseAlarms += found.filter((k) => !c.leaks.includes(k)).length;
    rows.push({ name: c.name, expected: c.leaks, found, verdict: report.verdict });
  }
  return { caught, planted: total, false_alarms: falseAlarms, rows };
}

if (typeof module !== "undefined") module.exports = { checkPricing, runPlanted, vanWestendorp };
