/* Keeps the visible text plain: turns calendar dates into relative days or weeks and
   field names into words. Rules come from window.CLEAN, set by the page. */
(function () {
  var cfg = window.CLEAN || {};
  var rules = (cfg.rules || []).concat([[/([A-Za-z])_(?=[A-Za-z])/g, "$1 "]]);
  var iso = /\b(\d{4})-(\d{2})-(\d{2})\b/g;
  var MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  var md = /\b(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})(?:st|nd|rd|th)?\b(?:,? (\d{4})\b)?/g;
  function mdWord(m, mon, day, year) {
    if (!cfg.anchor) return "a set day";
    var mm = ("0" + (MONTHS.indexOf(mon) + 1)).slice(-2), dd = ("0" + day).slice(-2);
    return dateWord((year || cfg.anchor.slice(0, 4)) + "-" + mm + "-" + dd);
  }
  function days(a, b) { return Math.round((Date.UTC(+a.slice(0,4), +a.slice(5,7)-1, +a.slice(8,10)) - Date.UTC(+b.slice(0,4), +b.slice(5,7)-1, +b.slice(8,10))) / 864e5); }
  function dateWord(m) {
    if (!cfg.anchor) return "";
    var d = days(m, cfg.anchor);
    if (cfg.mode === "ago") return d === 0 ? "today" : d < 0 ? (-d) + (d === -1 ? " day ago" : " days ago") : "in " + d + " days";
    if (cfg.mode === "day") return "day " + (d + 1);
    return "week " + (Math.floor(d / 7) + 1);
  }
  function fix(t) {
    var o = t;
    t = t.replace(iso, dateWord).replace(md, mdWord);
    for (var i = 0; i < rules.length; i++) t = t.replace(rules[i][0], rules[i][1]);
    return t === o ? null : t;
  }
  function node(n) {
    var p = n.parentNode;
    if (!p || p.closest("script,style,textarea,pre[data-raw]")) return;
    var t = fix(n.nodeValue); if (t !== null) n.nodeValue = t;
  }
  function walk(r) {
    if (r.nodeType === 3) return node(r);
    if (r.nodeType !== 1) return;
    if (r.hasAttribute && r.hasAttribute("title")) { var t = fix(r.getAttribute("title")); if (t !== null) r.setAttribute("title", t); }
    var w = document.createTreeWalker(r, NodeFilter.SHOW_TEXT), n, a = [];
    while ((n = w.nextNode())) a.push(n);
    a.forEach(node);
    if (r.querySelectorAll) r.querySelectorAll("[title]").forEach(function (e) { var t = fix(e.getAttribute("title")); if (t !== null) e.setAttribute("title", t); });
  }
  new MutationObserver(function (ms) {
    ms.forEach(function (m) {
      if (m.type === "characterData") node(m.target);
      else m.addedNodes.forEach(walk);
    });
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  walk(document.body);
  if (cfg.autorun) setTimeout(function () { var b = document.querySelector(cfg.autorun); if (b) b.click(); }, 400);
})();
