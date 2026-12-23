// The same eval as feature_eval.py, for the browser. evaluate() takes the parsed JSON files.
// A test runs both on the examples and fails if they disagree on any number, verdict or sentence.
const NUMBER = /\d+(?:[.,]\d+)*/g;
const r4 = (x) => Math.floor(x * 1e4 + 0.5) / 1e4;
const pct = (x) => `${Math.floor(x * 100 + 0.5)}%`;

function score(c, output, rubric) {
  const summary = output.summary, text = summary.toLowerCase();
  const reasons = c.key_facts.filter((f) => !f.some((p) => text.includes(p.toLowerCase()))).map((f) => `missing: ${f[0]}`);
  const inTicket = new Set(c.ticket.match(NUMBER) || []);
  for (const n of summary.match(NUMBER) || []) if (!inTicket.has(n)) reasons.push(`invented number: ${n}`);
  const words = summary.trim().split(/\s+/).length;
  if (words > rubric.max_words) reasons.push(`too long: ${words} words`);
  return { pass: !reasons.length, reasons, invented: reasons.some((r) => r.startsWith("invented")) };
}

function wilson(k, n, z) {
  if (n === 0) return [0, 1];
  const p = k / n;
  const centre = (p + (z * z) / (2 * n)) / (1 + (z * z) / n);
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / (1 + (z * z) / n);
  return [Math.max(0, centre - half), Math.min(1, centre + half)];
}

function comb(n, k) {
  let r = 1;
  for (let i = 1; i <= k; i++) r = (r * (n - k + i)) / i;
  return Math.round(r);
}

function signTest(wins, losses) {
  const n = wins + losses;
  if (n === 0) return 1;
  let tail = 0;
  for (let i = 0; i <= Math.min(wins, losses); i++) tail += comb(n, i);
  return Math.min(1, (2 * tail) / 2 ** n);
}

function kappa(pairs) {
  const n = pairs.length;
  const agree = pairs.filter(([a, b]) => a === b).length / n;
  const yesA = pairs.filter(([a]) => a).length / n, yesB = pairs.filter(([, b]) => b).length / n;
  const chance = yesA * yesB + (1 - yesA) * (1 - yesB);
  return [agree, chance < 1 ? (agree - chance) / (1 - chance) : 1];
}

function p95(values) {
  const ordered = [...values].sort((a, b) => a - b);
  return ordered[Math.ceil(0.95 * ordered.length) - 1];
}

function judge(claim, ctx) {
  const z = ctx.rubric.confidence_z, subset = claim.subset || {};
  const ids = ctx.heldout.filter((c) => Object.entries(subset).every(([k, v]) => c[k] === v)).map((c) => c.id);
  const v2 = ctx.scores.v2;
  if (claim.metric === "pass_rate") {
    const k = ids.filter((i) => v2[i].pass).length, n = ids.length, t = claim.threshold;
    const [low, high] = wilson(k, n, z);
    let verdict = low >= t ? "SUPPORTED" : high < t ? "NOT SUPPORTED" : "UNSURE", note = "";
    if (verdict === "SUPPORTED" && !ctx.agreement.trusted) {
      verdict = "UNSURE";
      note = " The scorer doesn't agree with the person's grades closely enough to trust it.";
    }
    const where = subset.lang === "es" ? " Spanish" : "";
    const evidence = `${k} of ${n}${where} held-out tickets passed (${pct(k / n)}). The 95% range is ${pct(low)} to ${pct(high)}, against the ${pct(t)} the claim needs.${note}`;
    let honest = `In testing, Recap got the key facts right in ${k} of ${n}${where} support tickets.`;
    if (verdict === "UNSURE" && n < 10) honest += " That's too few tickets to promise more.";
    return [verdict, evidence, honest, { k, n, low: r4(low), high: r4(high) }];
  }
  if (claim.metric === "latency_p95") {
    const times = ids.map((i) => ctx.outputs.v2[i].latency_ms), value = p95(times), worst = Math.max(...times);
    return [value <= claim.threshold ? "SUPPORTED" : "NOT SUPPORTED",
      `95% of ${times.length} held-out summaries took ${value} ms or less. The slowest took ${worst} ms.`,
      `95% of summaries arrive within ${(Math.floor(value / 100 + 0.5) / 10).toFixed(1)} seconds in testing.`,
      { p95_ms: value, max_ms: worst }];
  }
  if (claim.metric === "zero_invented") {
    const bad = ids.filter((i) => v2[i].invented);
    if (bad.length) return ["NOT SUPPORTED",
      `${bad.length} of ${ids.length} held-out summaries added a number that wasn't in the ticket (${bad.join(", ")}).`,
      "Recap writes from the ticket, and the agent should check numbers before acting on them.",
      { invented: bad.length, n: ids.length }];
    return ["UNSURE",
      `No made-up numbers in ${ids.length} held-out summaries. With that many tests the true rate could still be as high as ${pct(3 / ids.length)}, and the scorer only catches made-up numbers.`,
      `We saw no made-up numbers in ${ids.length} test tickets.`, { invented: 0, n: ids.length }];
  }
  if (claim.metric === "better_than") {
    const old = ctx.scores[claim.baseline];
    const wins = ids.filter((i) => v2[i].pass && !old[i].pass).length;
    const losses = ids.filter((i) => old[i].pass && !v2[i].pass).length;
    const a = ids.filter((i) => old[i].pass).length, b = ids.filter((i) => v2[i].pass).length, p = signTest(wins, losses);
    const verdict = p >= ctx.rubric.significance ? "UNSURE" : wins > losses ? "SUPPORTED" : "NOT SUPPORTED";
    return [verdict,
      `Old version ${a} of ${ids.length}, new version ${b} of ${ids.length}. The new one fixed ${wins} tickets and broke ${losses}. Chance of a gap this size by luck: ${r4(p).toFixed(4)}.`,
      `The new Recap got ${b} of ${ids.length} test tickets right, up from ${a}.`,
      { old: a, new: b, wins, losses, p: r4(p) }];
  }
  return ["UNSURE", "This eval doesn't measure it.", `Don't make this claim until there is ${claim.needs}.`, {}];
}

function evaluate(data, rubric, claims) {
  const cases = data.test_set, outputs = { v1: data.outputs_v1, v2: data.outputs_v2 };
  const scores = {};
  for (const v of ["v1", "v2"]) {
    scores[v] = {};
    for (const c of cases) scores[v][c.id] = score(c, outputs[v][c.id], rubric);
  }
  const split = { dev: cases.filter((c) => c.split === "dev"), heldout: cases.filter((c) => c.split === "heldout") };
  const human = data.hand_labels, graded = Object.keys(human.labels).sort();
  const pairs = graded.map((i) => [scores[human.version][i].pass, human.labels[i] === "pass"]);
  const [raw, k] = kappa(pairs);
  const agreement = {
    n: pairs.length, agree: pairs.filter(([a, b]) => a === b).length, raw: r4(raw), kappa: r4(k),
    trusted: k >= rubric.min_kappa, min_kappa: rubric.min_kappa,
    disagreements: graded.map((id, j) => [id, pairs[j]]).filter(([, [a, b]]) => a !== b)
      .map(([id, [a, b]]) => ({ id, scorer: a ? "pass" : "fail", person: b ? "pass" : "fail" })),
  };
  const broke = cases.filter((c) => scores.v1[c.id].pass && !scores.v2[c.id].pass).map((c) => c.id);
  const must = broke.filter((i) => cases.find((c) => c.id === i).must_pass);
  const detail = {};
  for (const i of broke) detail[i] = scores.v2[i].reasons;
  const regressions = { cases: broke, must_pass: must, verdict: must.length ? "FAIL" : "PASS", detail };
  const ctx = { rubric, scores, outputs, heldout: split.heldout, agreement };
  const rate = (ids, s) => {
    const passed = ids.filter((i) => s[i].pass).length;
    return { passed, total: ids.length, rate: ids.length ? r4(passed / ids.length) : 0 };
  };
  const rates = {};
  for (const v of ["v1", "v2"]) rates[v] = { dev: rate(split.dev.map((c) => c.id), scores[v]), heldout: rate(split.heldout.map((c) => c.id), scores[v]) };
  return {
    rates, agreement, regressions,
    claims: claims.map((claim) => {
      const [verdict, evidence, honest, numbers] = judge(claim, ctx);
      return { id: claim.id, text: claim.text, verdict, evidence, honest, numbers };
    }),
    cases: cases.map((c) => ({ id: c.id, split: c.split, lang: c.lang, must_pass: c.must_pass, v1: scores.v1[c.id], v2: scores.v2[c.id] })),
  };
}

if (typeof module !== "undefined") module.exports = { evaluate };
