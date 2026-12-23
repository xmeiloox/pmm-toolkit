// The rules half of coverage.py, for the browser (no AI pass here). Both read rules.json.
// analyzeCalls(house, calls, rules) and makeQuiz(house, rules) return the same objects as the Python.
function fnv1a(text) {
  let h = 2166136261;
  for (const byte of new TextEncoder().encode(text)) h = Math.imul(h ^ byte, 16777619) >>> 0;
  return h;
}

function normalize(text) {
  let t = text.toLowerCase().replaceAll("\u2019", "'");
  t = t.replace(/\.(?!\d)/g, " ").replace(/[^a-z0-9$.' ]/g, " ");
  return " " + t.split(/\s+/).filter(Boolean).join(" ") + " ";
}

const says = (text, phrases) => { const t = normalize(text); return phrases.some(p => t.includes(normalize(p))); };
const ruleMatch = (text, items) => { for (const i of items) if (says(text, i.phrases)) return i.id; return null; };

function repValueProp(text, house) {
  const hit = ruleMatch(text, house.value_props);
  if (hit) return hit;
  const pp = ruleMatch(text, house.proof_points);
  const p = house.proof_points.find(x => x.id === pp);
  return p ? p.supports : null;
}

const isPushback = (text, rules) => { const t = " " + text.toLowerCase().replaceAll("\u2019", "'") + " "; return rules.pushback_cues.some(c => t.includes(c)); };

function words(text, rules) {
  const out = new Set();
  for (let w of normalize(text).split(" ").filter(Boolean)) {
    w = w.replace(/^[.'$]+|[.'$]+$/g, "");
    if (w.length < 2 || rules.stopwords.includes(w) || /^\d+$/.test(w)) continue;
    out.add(w.endsWith("s") && w.length > 3 ? w.slice(0, -1) : w);
  }
  return out;
}

function groupUnanswered(lines, rules) {
  let left = [...lines];
  const groups = [];
  while (left.length) {
    const perWord = new Map();
    for (const l of left) for (const w of words(l.text, rules)) {
      if (!perWord.has(w)) perWord.set(w, new Set());
      perWord.get(w).add(l.call);
    }
    const best = [...perWord.entries()].sort((a, b) => b[1].size - a[1].size || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    if (!best.length || best[0][1].size < 2) break;
    const word = best[0][0], hit = left.filter(l => words(l.text, rules).has(word));
    groups.push({ topic: word, calls: [...new Set(hit.map(l => l.call))].sort(), lines: hit });
    left = left.filter(l => !hit.includes(l));
  }
  return [groups, left];
}

// A proof point carries age_days (its age on the check day), or as_of with the house's check_date (YYYY-MM-DD).
function stale(p, checkDate) {
  const age = "age_days" in p ? p.age_days : Math.round((Date.parse(checkDate) - Date.parse(p.as_of)) / 86400000);
  return [age > p.max_age_days, age];
}

function analyzeCalls(house, calls, rules) {
  const vp = Object.fromEntries(house.value_props.map(v => [v.id, new Set()]));
  const pc = Object.fromEntries(house.proof_points.map(p => [p.id, new Set()]));
  const ob = Object.fromEntries(house.objections.map(o => [o.id, { heard: 0, on_message: 0, calls: [] }]));
  const byOb = Object.fromEntries(house.objections.map(o => [o.id, o]));
  const unplaced = [];
  for (const call of calls) {
    call.turns.forEach((turn, i) => {
      const text = turn.text;
      if (turn.speaker === "rep") {
        const hit = repValueProp(text, house), pp = ruleMatch(text, house.proof_points);
        if (pp) pc[pp].add(call.id);
        if (hit) vp[hit].add(call.id);
        return;
      }
      const hit = ruleMatch(text, house.objections);
      if (hit === null) {
        if (isPushback(text, rules)) unplaced.push({ call: call.id, rep: call.rep, text });
        return;
      }
      const next = call.turns[i + 1];
      const reply = next && next.speaker === "rep" ? next.text : "";
      ob[hit].heard++;
      ob[hit].calls.push(call.id);
      if (says(reply, byOb[hit].answer_phrases)) ob[hit].on_message++;
    });
  }
  const [groups, oneOffs] = groupUnanswered(unplaced, rules);
  const proof = house.proof_points.map(p => {
    const [old, age] = stale(p, house.check_date);
    return { id: p.id, claim: p.claim, supports: p.supports, age_days: age, stale: old, cited_in: [...pc[p.id]].sort() };
  });
  return {
    product: house.product, calls: calls.length, check_date: house.check_date || "today",
    value_props: house.value_props.map(v => ({ id: v.id, text: v.text, said_in: [...vp[v.id]].sort(),
      current_proof: proof.filter(p => p.supports === v.id && !p.stale).map(p => p.id) })),
    objections: house.objections.map(o => ({ id: o.id, objection: o.objection, ...ob[o.id] })),
    unanswered: groups, one_offs: oneOffs, proof_points: proof, needs_person: [], llm_lines: 0,
  };
}

function makeQuiz(house, rules) {
  const n = rules.quiz_distractors, qs = [];
  const byHash = key => (a, b) => fnv1a(key + a) - fnv1a(key + b);
  for (const o of house.objections) {
    const wrong = house.objections.filter(x => x.id !== o.id).map(x => x.answer).sort(byHash(o.id));
    qs.push({ id: `Q-${o.id}`, ask: `A buyer says: ${o.objection}. Which answer is approved?`, right: o.answer, options: [o.answer, ...wrong.slice(0, n)] });
  }
  const vps = Object.fromEntries(house.value_props.map(v => [v.id, v]));
  for (const p of house.proof_points.filter(p => p.supports && !stale(p, house.check_date)[0])) {
    const wrong = house.proof_points.filter(x => x.id !== p.id).map(x => x.claim).sort(byHash(p.id));
    qs.push({ id: `Q-${p.id}`, ask: `Which proof point backs this value prop: ${vps[p.supports].text}?`, right: p.claim, options: [p.claim, ...wrong.slice(0, n)] });
  }
  const current = house.proof_points.filter(p => !stale(p, house.check_date)[0]).map(p => p.claim);
  for (const p of house.proof_points) {
    if (stale(p, house.check_date)[0] && current.length >= n) {
      const wrong = [...current].sort(byHash(p.id));
      qs.push({ id: `Q-old-${p.id}`, ask: "Which proof point is out of date and should not be used on calls?", right: p.claim, options: [p.claim, ...wrong.slice(0, n)] });
    }
  }
  return qs.map(q => {
    const options = [...q.options].sort((a, b) => fnv1a(q.id + ":" + a) - fnv1a(q.id + ":" + b));
    return { id: q.id, ask: q.ask, options, key: "ABCD"[options.indexOf(q.right)] };
  });
}

if (typeof module !== "undefined") module.exports = { analyzeCalls, makeQuiz, fnv1a };
