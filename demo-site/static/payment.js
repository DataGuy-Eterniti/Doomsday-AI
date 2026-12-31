"use strict";
const $ = id => document.getElementById(id), api = window.DOOMSDAY;
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const s = (tag, at, text) => { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in at) e.setAttribute(k, at[k]); if (text != null) e.textContent = text; return e; };
const naira = k => "₦" + (k / 100).toLocaleString("en-NG", { minimumFractionDigits: k % 100 ? 2 : 0, maximumFractionDigits: 2 });
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches, nap = ms => new Promise(r => setTimeout(r, ms));
const clock = t => new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const NAMES = { reader: "Reader", tracer: "Tracer", hunter: "Hunter", defender: "Defender", gate: "Gate", writer: "Writer", futureagi: "Future AGI" }, ORDER = Object.keys(NAMES);
const ENDS = { bank: "Other banks", cash: "Cash", spent: "Spent", fees: "Fees", returned: "Back to customer", unrecorded: "Unexplained", unknown: "Unknown type" };
const COLOR = { held: "#7ff0c3", bank: "#a78bfa", cash: "#fbbf24", spent: "#5b9bd5", fees: "#8a9b96", returned: "#2f9c78", unrecorded: "#fb7185", unknown: "#d46a9a" };
let STATUS = {}, csv = "", current = null, follow = true, flow = null, rule = "fifo", last = null;
for (const e of ["wheel", "touchmove"]) addEventListener(e, () => { follow = false; }, { passive: true });
const goTo = (n, block = "start") => { if (follow) n.scrollIntoView({ behavior: calm ? "auto" : "smooth", block }); };

/* ---- the money map: ribbon width is the amount of stolen money ---- */
const NOTE = { fifo: "Counting rule: the first money into an account is the first to leave.", lifo: "Counting rule: the last money into an account is the first to leave.", shares: "Counting rule: every payment out carries the same share of stolen money as the account holds." };
function drawFlow() {
  const svg = $("flow"); svg.replaceChildren(); $("rules").replaceChildren(); if (!flow) { $("rulenote").textContent = ""; return; }
  for (const r of flow.rules) { const b = el("button", "", r.name); b.type = "button"; b.setAttribute("aria-pressed", r.key === rule); b.onclick = () => { rule = r.key; drawFlow(); if (last) total(last); }; $("rules").append(b); }
  $("rulenote").textContent = NOTE[rule];
  const R = flow.rules.find(r => r.key === rule), ends = Object.keys(ENDS).filter(k => k !== "fees" && R.ends[k]);
  const acc = flow.accounts.filter(a => a.id === "C" || R.held[a.id] || R.moves.some(m => m.from === a.id || m.to === a.id));
  const hops = [...new Set(acc.map(a => a.hop))].sort((a, b) => a - b), W = 760, bw = 13, left = 26, cols = hops.length + (ends.length ? 1 : 0), dx = cols > 1 ? (W - left - 158) / (cols - 1) : 0;
  const merged = {}; for (const m of R.moves) { const k = m.from + ">" + m.to; (merged[k] ||= { ...m, stolen: 0 }).stolen += m.stolen; }
  const links = Object.values(merged), into = {}, out = {};
  for (const l of links) { into[l.to] = (into[l.to] || 0) + l.stolen; out[l.from] = (out[l.from] || 0) + l.stolen; }
  const nodes = {}, col = [];
  acc.forEach(a => { const c = hops.indexOf(a.hop); (col[c] ||= []).push(nodes[a.id] = { id: a.id, c, v: a.id === "C" ? out.C || R.total : into[a.id] || 0, held: R.held[a.id] || 0, name: a.id === "C" ? "Customer" : a.id, sub: "••" + a.last4 }); });
  ends.forEach(k => (col[hops.length] ||= []).push(nodes[k] = { id: k, c: hops.length, v: R.ends[k], end: true, name: ENDS[k], sub: naira(R.ends[k]) }));
  const most = Math.max(...col.map(c => c.length)), H = Math.max(330, most * 104 + 20), tall = Math.max(...col.map(c => c.reduce((t, n) => t + n.v, 0)));
  const k = Math.min(...col.map(c => (H - 40 - c.length * 58) / c.reduce((t, n) => t + n.v, 0)), (H * .62) / tall);
  for (const c of col) { const hs = c.map(n => n.h = Math.max(5, n.v * k)), gap = (H - 20 - hs.reduce((a, b) => a + b, 0)) / (c.length + 1); let y = 6; c.forEach(n => { y += gap; n.x = left + n.c * dx; n.y = y; n.i = n.o = y; y += n.h; }); }
  svg.setAttribute("viewBox", `0 0 ${W} ${H + 24}`);
  links.sort((a, b) => (nodes[a.to]?.y ?? 0) - (nodes[b.to]?.y ?? 0));
  const place = {}; for (const l of links) { const f = nodes[l.from], w = Math.max(1.5, l.stolen * k); place[l.from + l.to] = { a: f.o + w / 2, w }; f.o += w; }
  for (const l of [...links].sort((a, b) => nodes[a.from].y - nodes[b.from].y)) {
    const f = nodes[l.from], t = nodes[l.to], p = place[l.from + l.to]; if (!t) continue; const y2 = t.i + p.w / 2; t.i += p.w;
    const x1 = f.x + bw, x2 = t.x, m = (x1 + x2) / 2, g = s("path", { class: "rib", d: `M${x1} ${p.a}C${m} ${p.a} ${m} ${y2} ${x2} ${y2}`, stroke: t.end ? COLOR[t.id] : "#d9e6e1", "stroke-opacity": t.end ? .42 : .2, "stroke-width": p.w });
    g.append(s("title", {}, `${f.name} to ${t.name}: ${naira(l.stolen)}`)); svg.append(g);
  }
  for (const n of Object.values(nodes)) {
    const g = s("g", { class: "node" }); g.append(s("rect", { x: n.x, y: n.y, width: bw, height: n.h, rx: 3, fill: n.end ? COLOR[n.id] : n.id === "C" ? "#ffffff" : "#5d736d" }));
    if (n.held) { const h = Math.max(4, n.held * k); g.append(s("rect", { x: n.x, y: n.y + n.h - h, width: bw, height: h, rx: 3, fill: COLOR.held })); }
    const tx = n.x + bw + 8, ty = n.y + n.h / 2; const halo = { stroke: "#0f1718", "stroke-width": 5, "paint-order": "stroke", "stroke-linejoin": "round" };
    g.append(s("text", { x: tx, y: ty - 3, "font-size": 15, "font-weight": 620, ...halo }, n.name)); g.append(s("text", { class: "sub", x: tx, y: ty + 14, "font-size": 12.5, ...halo }, n.sub));
    if (n.held) { const t = s("text", { x: tx, y: ty + 31, "font-size": 13.5, "font-weight": 620, ...halo }, naira(n.held) + " here"); t.style.fill = COLOR.held; g.append(t); }
    svg.append(g);
  }
}

/* ---- the team ---- */
function stage(who, off = []) { const at = ORDER.indexOf(who); for (const li of $("team").children) { const i = ORDER.indexOf(li.dataset.w); li.className = off.includes(li.dataset.w) ? "off" : i === at ? "now" : i < at || at < 0 ? "was" : ""; } }
function step(ev) {
  const li = el("li", ev.who === "futureagi" ? "fagi" : ev.tone || ""), d = el("div"); d.append(el("span", "by", NAMES[ev.who] || "Customer")); d.append(ev.text); li.append(d);
  if (ev.why) li.append(el("small", "", "Its reason: " + ev.why)); $("steps").append(li); if (NAMES[ev.who]) stage(ev.who); if (ev.flow) { flow = ev.flow; drawFlow(); } return li;
}
function begin() { $("steps").replaceChildren(); $("case").hidden = $("choose").hidden = true; $("work").hidden = false; $("problem").textContent = ""; flow = last = null; rule = "fifo"; drawFlow(); stage("reader"); }
const busy = on => { $("go").disabled = on; $("go").textContent = on ? "Tracing…" : "Trace the money"; };

async function run(body) {
  busy(true); $("problem").textContent = ""; let id;
  try { id = (await api("/api/payments", body)).id; } catch (e) { $("problem").textContent = e.message; $("problem").scrollIntoView({ block: "center" }); return busy(false); }
  document.activeElement.blur(); follow = true; current = id; begin(); goTo($("work")); let after = 0, misses = 0;
  const wait = el("li", "wait"); wait.append(el("div", "", "Working…")); $("steps").append(wait);
  while (current === id) {
    let d; try { d = await api(`/api/payments/${id}?after=${after}`); misses = 0; } catch (e) { if (++misses > 5) { wait.remove(); $("problem").textContent = "Lost contact with the app. Check that it is still running."; break; } await nap(1000); continue; }
    after += d.events.length;
    for (const ev of d.events) { if (current !== id) return; wait.remove(); const li = step(ev); if (li.getBoundingClientRect().bottom > innerHeight - 40) goTo(li, "end"); $("steps").append(wait); if (!calm) await nap(650); }
    if (d.state === "error") { wait.remove(); const li = el("li", "hit"); li.append(el("div", "", d.error)); $("steps").append(li); break; }
    if (d.state === "choose") { wait.remove(); choose(d.choose, body); break; }
    if (d.saved) { wait.remove(); show(d.saved); recent(); goTo($("case")); break; }
    await nap(400);
  }
  busy(false);
}
function choose(c, body) {
  const n = $("choose"); n.replaceChildren(el("h2", "", "Which payment was stolen?"), el("p", "said", c.question)); n.hidden = false;
  const u = el("ul", "pickone");
  for (const x of c.choices) { const li = el("li"), l = el("label"), i = el("input"); i.type = "checkbox"; i.value = x.id; l.append(i, el("b", "", naira(x.amount)), el("span", "", x.narration || x.type), el("span", "", clock(x.at))); li.append(l); u.append(li); }
  const b = el("button", "", "Trace these payments"), err = el("p", "problem"); b.type = "button";
  b.onclick = () => { const picked = [...u.querySelectorAll("input:checked")].map(i => i.value); if (!picked.length) { err.textContent = "Tick at least one payment."; return; } run({ ...body, stolen: picked }); };
  n.append(u, b, err); goTo(n);
}

/* ---- the result ---- */
function total(r) {
  const R = r.flow.rules.find(x => x.key === rule), held = Object.values(R.held).reduce((a, b) => a + b, 0), parts = [["held", "Still in accounts you can act on", held], ...Object.keys(ENDS).filter(k => R.ends[k]).map(k => [k, { bank: "Left for other banks", cash: "Taken out as cash", spent: "Spent on bills or purchases", fees: "Transfer and cash fees", returned: "Back with the customer", unrecorded: "Not explained by this file", unknown: "Left by an unknown payment type" }[k], R.ends[k]])];
  const n = $("total"); n.replaceChildren(el("h2", "", held ? `${naira(held)} can still be held` : "Nothing is left to hold here"), el("p", "", `As of ${clock(r.until)}, the last payment in the file. Counted by “${R.name.toLowerCase()}”.`));
  const bar = el("div", "whole"); bar.setAttribute("aria-hidden", "true"); const u = el("ul", "sum");
  for (const [k, name, v] of parts) { if (!v) continue; const i = el("i", "f-" + k); i.style.flex = v; bar.append(i); const li = el("li"); li.append(el("i", "f-" + k), el("span", "", name), el("b", "", naira(v))); u.append(li); }
  const li = el("li", "all"); li.append(el("i"), el("span", "", "Adds up to the amount stolen"), el("b", "", naira(R.total))); u.append(li); n.append(bar, u);
}
function show(c) {
  const r = c.result, n = $("case"); last = r; flow = r.flow; drawFlow(); n.replaceChildren(); n.hidden = false;
  stage("", [...(r.ai_off || !r.model ? ["reader", "hunter", "defender", "writer"].filter(w => !(r.events || []).some(e => e.who === w)) : []), ...(r.summary.check ? [] : ["futureagi"])]);
  const t = el("div", "total"); t.id = "total"; n.append(t); total(r);
  if (r.made_up) n.append(el("p", "made-up", "Made-up case. These people, accounts and payments do not exist."));
  n.append(el("h3", "", "What to do with each account")); const acts = el("div", "acts"), rank = { hold: 0, call: 1, none: 2 };
  for (const a of [...r.actions].sort((x, y) => rank[x.action] - rank[y.action] || y.least - x.least)) {
    const b = el("article", "act " + a.action), h = el("header"); h.append(el("h4", "", a.title), el("span", "", `${a.account} ••${r.flow.accounts.find(x => x.id === a.account).last4}`)); b.append(h, el("p", "", a.why));
    const sides = el("div", "sides");
    for (const [side, name] of [["hunter", "For a hold"], ["defender", "For the owner"]]) {
      const d = el("div"), u = el("ul"), list = r.claims.filter(x => x.account === a.account && x.side === side); d.append(el("h5", "", name), u);
      if (!list.length) u.append(el("li", "nil", "Nothing in the file."));
      for (const x of list) { const li = el("li", x.ok ? "" : "no", x.text); li.append(el("small", "", (x.by === "model" ? `Filed by the ${NAMES[side]}` : "Found by code") + (x.txns.length ? ". " + x.txns.join(", ") : ""))); u.append(li); }
      sides.append(d);
    }
    b.append(sides); acts.append(b);
  }
  if (!r.actions.length) acts.append(el("p", "said", "The money left this platform straight away, so there is no account here to hold. Contact the receiving bank now."));
  n.append(acts);
  const stray = r.claims.filter(x => !x.ok && !r.actions.some(a => a.account === x.account)); if (stray.length) { n.append(el("h3", "", "Other blocked claims")); const u = el("ul", "plain"); stray.forEach(x => u.append(el("li", "", x.text))); n.append(u); }
  n.append(el("h3", "", "Case summary")); n.append(el("p", "said", r.summary.status === "shown" ? r.summary.text : "Withheld. " + r.summary.reason)); if (r.summary.judge) n.append(el("p", "run", "Future AGI’s reason: " + r.summary.judge));
  const dr = el("div"); n.append(el("h3", "", "Messages ready to send"), dr); drafts(c.id, dr);
  const row = el("div", "row2"), ev = el("a", "quiet", "Download the evidence (CSV)"); ev.href = "data:text/csv;charset=utf-8," + encodeURIComponent(evidence(r)); ev.download = `evidence-${r.stolen[0]}.csv`; ev.style.padding = "10px 15px"; row.append(ev); n.append(row);
  n.append(el("h3", "", "What this trace cannot tell you")); const u = el("ul", "plain"); r.limits.forEach(x => u.append(el("li", "", x))); n.append(u);
  n.append(c.decision ? decided(c.decision) : STATUS.recorded ? el("p", "decide said", "Recorded case. In the live app, a named officer approves the holds here.") : decide(c));
  const p = el("p", "run", `${r.model && !r.ai_off ? `Four AI agents on ${r.model}, ${count(r.calls.used, "reply", "replies")} used, ${r.calls.rejected} rejected` : "Worked by code only, with no AI"}. ${r.seconds} s. `); if (r.trace_sent) { p.append("Future AGI trace "); p.append(el("code", "", r.trace_id)); } else if (r.trace_sent === false) p.append("Future AGI could not be reached, so no trace was sent."); n.append(p);
}
async function drafts(id, box) {
  try { const list = await api(`/api/payments/${id}/drafts`, {}); const d = el("div", "drafts");
    for (const x of list) { const t = el("details"), b = el("button", "quiet", "Copy"); b.type = "button"; b.onclick = async () => { try { await navigator.clipboard.writeText(x.text); b.textContent = "Copied"; } catch { b.textContent = "Select the text to copy it"; } }; t.append(el("summary", "", x.title), el("pre", "", x.text), b); d.append(t); }
    box.replaceChildren(el("p", "run", "Written by code from the traced payments. Read each one before you send it. Nothing is sent from here."), d);
  } catch (e) { box.replaceChildren(el("p", "said", e.message)); }
}
function evidence(r) {
  const by = {}, q = v => { const t = String(v ?? ""); return '"' + (/^[=+\-@]/.test(t) ? "'" + t : t).replace(/"/g, '""') + '"'; };
  for (const R of r.flow.rules) for (const m of R.moves) { by[m.txn] ||= { ...m }; by[m.txn][R.key] = m.stolen; }
  return [["transaction_id", "time", "from", "to", ...r.flow.rules.map(R => `stolen_naira_${R.key}`)].join(",")].concat(Object.values(by).sort((a, b) => a.at < b.at ? -1 : 1).map(m => [m.txn, m.at, m.from, m.end ? ENDS[m.to] : m.to, ...r.flow.rules.map(R => ((m[R.key] || 0) / 100).toFixed(2))].map(q).join(","))).join("\r\n");
}
const DO = { hold: "Approve the holds", release: "Do not hold", escalate: "Escalate" }, DID = { hold: "approved the holds", release: "decided not to hold", escalate: "escalated this case" };
function decided(d) { const b = el("div", "decide"); b.append(el("h3", "", `${d.officer} ${DID[d.decision]}`), el("p", "said", d.reason), el("p", "run", new Date(d.at).toLocaleString())); return b; }
function decide(c) {
  const b = el("div", "decide"); b.append(el("h3", "", "Your decision"));
  const mk = (id, label, tag) => { const r = el("div", "row"), l = el("label", "", label), i = el(tag); l.htmlFor = i.id = id; if (tag === "textarea") i.rows = 2; r.append(l, i); b.append(r); return i; };
  const who = mk("who", "Your name", "input"), why = mk("why", "Reason", "textarea"), pick = el("div", "pick"), err = el("p", "problem"); who.maxLength = 80; why.maxLength = 500; err.setAttribute("role", "alert");
  for (const k of ["hold", "release", "escalate"]) { const t = el("button", { hold: "hold-b", release: "release-b", escalate: "escalate-b" }[k], DO[k]); t.type = "button";
    t.onclick = async () => { const all = [...pick.children]; all.forEach(x => x.disabled = true); err.textContent = ""; try { b.replaceWith(decided((await api(`/api/payments/${c.id}/decision`, { officer: who.value, decision: k, reason: why.value })).decision)); recent(); } catch (e) { err.textContent = e.message; all.forEach(x => x.disabled = false); } }; pick.append(t); }
  b.append(pick, err, el("p", "run", "This records your decision. It does not place a hold or move any money.")); return b;
}
async function recent() {
  const list = await api("/api/payments/recent"); $("recent").hidden = !list.length; $("rows").replaceChildren();
  for (const r of list) { const tr = el("tr"), t = el("td"), b = el("button", "", r.address.replace("Payment ", "")); b.type = "button";
    b.onclick = async () => { current = r.id; follow = true; begin(); const d = await api("/api/payments/" + r.id); (d.saved.result.events || []).forEach(step); show(d.saved); goTo($("case")); };
    t.append(b); tr.append(t, el("td", "", "Export"), el("td", "", { hold: "Hold", escalate: "Escalate", release: "No hold" }[r.advice]), el("td", "", r.decision ? `${DO[r.decision]}, ${r.officer}` : "Waiting"), el("td", "", new Date(r.at).toLocaleString())); $("rows").append(tr); }
}

/* ---- the form ---- */
async function load(file) {
  if (!file) return; $("problem").textContent = "";
  if (file.size > 5.5e6) { $("problem").textContent = "The file is larger than 5 MB. Export only the days you need."; return; }
  csv = await file.text(); $("filename").textContent = file.name; $("filehint").textContent = `${(csv.trim().split("\n").length - 1).toLocaleString("en")} payments. Click to change the file.`; $("drop").classList.add("ready");
}
$("file").addEventListener("change", e => load(e.target.files[0]));
for (const k of ["dragover", "dragleave", "drop"]) $("drop").addEventListener(k, e => { e.preventDefault(); $("drop").classList.toggle("over", k === "dragover"); if (k === "drop") load(e.dataTransfer.files[0]); });
$("go").addEventListener("click", () => run({ csv, account: $("account").value, message: $("message").value }));
(async () => {
  STATUS = await api("/api/status"); if (STATUS.recorded) { $("recorded").hidden = false; $("ask").hidden = true; $("setup").textContent = "Recorded cases. Nothing on this site runs live."; }
  else $("setup").textContent = `Agents: ${STATUS.planner === "fixed rules" ? "off, code only" : STATUS.planner}. Future AGI: ${STATUS.tracing === "configured" ? (STATUS.reachable ? "connected" : "keys set, but the server cannot be reached") : "off"}.`;
  for (const x of await api("/api/payments/samples")) { const b = el("button", "", x.title); b.type = "button"; b.onclick = () => { if ($("go").disabled) return; $("account").value = x.account; $("message").value = x.message; $("filename").textContent = "Made-up case: " + x.title; $("drop").classList.add("ready"); csv = ""; run({ sample: x.key }); }; $("samples").append(b); }
  await recent();
})().catch(() => { $("problem").textContent = "The app did not answer. Reload the page."; });
