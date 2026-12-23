// The same checks as release_notes_check.py, for the browser. Both read rules.json.
// One difference: Python parses code samples with its own parser (ast). The browser
// can't, so for Python samples it checks brackets, quotes and block colons only.
const VERSION = /\b\d+\.\d+\.\d+\b/g;
const REF = /#(\d+)\b/g;

function lines(text) { return text.split(/\r?\n/); }

function parseChangelog(text) {
  const releases = [];
  let current = null;
  for (const line of lines(text)) {
    const head = line.match(/^##\s+(\d+\.\d+\.\d+)/);
    if (head) { current = { version: head[1], entries: [] }; releases.push(current); continue; }
    const item = line.trim().match(/^[-*]\s+(\w+):\s+(BREAKING\s+)?#(\d+)\s+(.*)$/);
    if (item && current) current.entries.push({ id: item[3], type: item[1].toLowerCase(), breaking: !!item[2], text: item[4].trim() });
  }
  if (!releases.length) throw new Error("No '## x.y.z' release found in the changelog");
  return [releases[0].version, releases[0].entries, releases.slice(1).map((r) => r.version)];
}

function parseNotes(text) {
  let title = "", section = "", fence = null, current = null;
  const bullets = [], blocks = [];
  for (const line of lines(text)) {
    if (fence !== null) {
      if (line.trim().startsWith("```")) {
        blocks.push(fence);
        if (current !== null) current.extra.push(fence.code);
        fence = null;
      } else fence.code += line + "\n";
      continue;
    }
    if (line.trim().startsWith("```")) { fence = { lang: line.trim().slice(3).trim().toLowerCase(), code: "" }; continue; }
    if (line.startsWith("#")) {
      const heading = line.replace(/^#+/, "").trim();
      if (line.startsWith("# ") && !title) title = heading;
      section = heading; current = null; continue;
    }
    const bullet = line.match(/^[-*]\s+(.*)$/);
    if (bullet) { current = { text: bullet[1].trim(), section, extra: [] }; bullets.push(current); }
    else if (current !== null && line.trim() && (line[0] === " " || line[0] === "\t")) current.extra.push(line.trim());
    else if (!line.trim()) continue;
    else current = null;
  }
  return [title, bullets, blocks];
}

function words(text, rules) {
  const out = new Set();
  for (const raw of text.toLowerCase().match(/[a-z0-9_]+/g) || []) {
    let w = rules.synonyms[raw] || raw;
    if (w.length > 4 && w.endsWith("ies")) w = w.slice(0, -3) + "y";
    else if (w.length > 3 && w.endsWith("s") && !w.endsWith("ss")) w = w.slice(0, -1);
    w = rules.synonyms[w] || w;
    if (!rules.stopwords.includes(w) && !/^\d+$/.test(w)) out.add(w);
  }
  return out;
}

function bestMatch(text, entries, rules) {
  const refs = [...text.matchAll(REF)].map((m) => m[1]);
  if (refs.length) {
    const known = refs.filter((r) => entries.some((e) => e.id === r));
    return known.length ? [known[0], "ref"] : [null, "unknown_ref:" + refs[0]];
  }
  const mine = words(text, rules);
  let best = null, bestScore = 0;
  for (const e of entries) {
    const theirs = words(e.text, rules);
    let shared = 0;
    for (const w of mine) if (theirs.has(w)) shared++;
    if (!mine.size || !theirs.size || shared < rules.match.min_shared_words) continue;
    const score = shared / Math.min(mine.size, theirs.size);
    if (score > bestScore) { best = e.id; bestScore = score; }
  }
  return best !== null && bestScore >= rules.match.min_overlap ? [best, "words"] : [null, "none"];
}

function pythonLooksValid(code) {
  const stack = [], pairs = { ")": "(", "]": "[", "}": "{" };
  let i = 0, quote = null;
  while (i < code.length) {
    const c = code[i];
    if (quote) {
      if (c === "\\") { i += 2; continue; }
      if (code.startsWith(quote, i)) { i += quote.length; quote = null; continue; }
      if (c === "\n" && quote.length === 1) return false;
      i++; continue;
    }
    if (c === "#") { while (i < code.length && code[i] !== "\n") i++; continue; }
    if (c === "'" || c === '"') { quote = code.startsWith(c.repeat(3), i) ? c.repeat(3) : c; i += quote.length; continue; }
    if ("([{".includes(c)) stack.push(c);
    if (")]}".includes(c) && stack.pop() !== pairs[c]) return false;
    i++;
  }
  if (quote || stack.length) return false;
  for (const raw of lines(code)) {
    const line = raw.replace(/#.*$/, "").trim();
    if (/^(def|class|if|elif|else|for|while|with|try|except|finally)\b/.test(line) && !line.endsWith(":")) return false;
  }
  return true;
}

function jsonParses(code) { try { JSON.parse(code); return true; } catch (e) { return false; } }

function checkNotes(changelogText, notesText, rules) {
  const [version, entries, earlier] = parseChangelog(changelogText);
  const shipped = entries.filter((e) => rules.user_facing_types.includes(e.type));
  const [title, bullets, blocks] = parseNotes(notesText);
  const issues = [], covered = {};
  const issue = (kind, message) => issues.push({ kind, severity: rules.severity[kind], message });

  const t = (title || "").match(/\b\d+\.\d+\.\d+\b/);
  if (!t) issue("version_mismatch", "Title has no version number; this release is " + version);
  else if (t[0] !== version) issue("version_mismatch", "Title says " + t[0] + " but the changelog's newest release is " + version);

  for (const b of bullets) {
    const [found, how] = bestMatch(b.text, shipped, rules);
    if (found === null) {
      if (how.startsWith("unknown_ref:")) issue("unknown_ref", "Line cites #" + how.split(":")[1] + ", which is not a shipped change in " + version + ": " + b.text);
      else issue("invented", "Not in the changelog: " + b.text);
      continue;
    }
    (covered[found] ||= []).push(b);
  }

  for (const e of shipped) {
    const ls = covered[e.id];
    if (!ls) {
      issue(e.breaking ? "breaking_not_called_out" : "missing",
        (e.breaking ? "Breaking change missing from the notes" : "Shipped change missing from the notes") + ": #" + e.id + " " + e.text);
      continue;
    }
    if (e.breaking) {
      if (!ls.some((b) => (b.section + " " + b.text).toLowerCase().includes("breaking")))
        issue("breaking_not_called_out", "#" + e.id + " is breaking but its line is not under a Breaking changes heading");
      const body = ls.map((b) => b.text + " " + b.extra.join(" ")).join(" ").toLowerCase();
      if (!rules.migration_words.some((w) => body.includes(w)))
        issue("breaking_no_migration", "#" + e.id + " is breaking but the notes give no migration step");
    }
  }

  blocks.forEach((block, idx) => {
    const n = idx + 1;
    if ((block.lang === "python" || block.lang === "py") && !pythonLooksValid(block.code))
      issue("code_does_not_parse", "Code sample " + n + " (python) does not parse");
    if (block.lang === "json" && !jsonParses(block.code)) issue("code_does_not_parse", "Code sample " + n + " (json) does not parse");
    for (const m of block.code.matchAll(/(?:==|@|"version":\s*")(\d+\.\d+\.\d+)/g))
      if (m[1] !== version) issue("version_mismatch", "Code sample " + n + " pins " + m[1] + " but this release is " + version);
  });

  const allowed = new Set([version, ...earlier]);
  for (const e of entries) for (const v of e.text.match(VERSION) || []) allowed.add(v);
  for (const v of notesText.match(VERSION) || []) if (!allowed.has(v)) issue("version_mismatch", "Version " + v + " is not in the changelog");

  for (const w of rules.placeholders) if (new RegExp("\\b" + w + "\\b").test(notesText)) issue("placeholder", "Placeholder left in the notes: " + w);

  const sev = new Set(issues.map((i) => i.severity));
  const verdict = sev.has("BLOCK") ? "BLOCK" : sev.has("FIX") ? "FIX" : "SHIP";
  return { version, shipped: shipped.length, covered: Object.keys(covered).length, issues, verdict };
}

if (typeof module !== "undefined") module.exports = { checkNotes };
