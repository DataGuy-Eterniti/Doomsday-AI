"use strict";
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const TOKEN = document.querySelector("meta[name=token]").content;
const short = a => a.slice(0, 8) + "…" + a.slice(-6);
const btc = s => (s / 1e8).toLocaleString("en", { maximumFractionDigits: 8 }) + " BTC";
let STATUS = { sample: false }, current = null;

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Doomsday-Token": TOKEN }, body: JSON.stringify(body) } : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "The request failed. Try again.");
  return d;
}

/* ---- map: rings are steps from the destination ---- */
const map = (() => {
  const c = $("map"), x = c.getContext("2d"), still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let W = 0, H = 0, cx = 0, cy = 0, R = 0, pts = [], links = [], stars = [], hover = null, queued = false;
  function size() {
    const b = c.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 2);
    W = b.width; H = b.height; c.width = W * d; c.height = H * d; x.setTransform(d, 0, 0, d, 0, 0);
    const wide = innerWidth > 860;
    cx = wide ? W * .5 + Math.min(W * .245, 330) : W / 2; cy = wide ? H * .5 : H * .46;
    R = wide ? Math.min(W * .22, H * .4, 310) : Math.min(W * .43, H * .4);
    stars = Array.from({ length: Math.round(W * H / 7000) }, (_, i) => [((i * 7919) % 9973) / 9973 * W, ((i * 6101) % 9949) / 9949 * H, (i % 5) / 5]);
    draw();
  }
  function place(g) {
    const old = new Map(pts.map(p => [p.id, p])), by = new Map(g.nodes.map(n => [n.id, n]));
    const parent = id => { const k = g.links.find(l => (l.src === id || l.dst === id) && by.get(l.src === id ? l.dst : l.src).depth < by.get(id).depth); return k ? (k.src === id ? k.dst : k.src) : "N0"; };
    const ang = { N0: 0 }, one = g.nodes.filter(n => n.depth === 1);
    one.forEach((n, i) => ang[n.id] = -1.2 + i / Math.max(one.length, 1) * Math.PI * 2);
    const kids = {};
    g.nodes.filter(n => n.depth > 1).forEach(n => (kids[parent(n.id)] ||= []).push(n));
    const slot = Math.PI * 2 / Math.max(one.length, 1);
    for (const [p, list] of Object.entries(kids)) list.forEach((n, i) => { const w = Math.min(slot * .8, 1.9); ang[n.id] = (ang[p] || 0) + (list.length > 1 ? (i / (list.length - 1) - .5) * w : 0); });
    pts = g.nodes.map(n => { const o = old.get(n.id), r = n.depth === 0 ? 0 : n.depth === 1 ? .52 : 1; return { ...n, a: ang[n.id], r, born: o ? o.born : performance.now() }; });
    links = g.links; draw();
  }
  const pos = (p, t) => { const g = still ? 1 : Math.min(1, (t - p.born) / 600), e = 1 - (1 - g) ** 3; return [cx + Math.cos(p.a) * p.r * R * e, cy + Math.sin(p.a) * p.r * R * e, g]; };
  function draw() { if (!queued) { queued = true; requestAnimationFrame(frame); } }
  function frame(t) {
    queued = false; x.clearRect(0, 0, W, H);
    const glow = x.createRadialGradient(cx, cy, 0, cx, cy, R * 1.5);
    glow.addColorStop(0, "#7c3aed80"); glow.addColorStop(.35, "#5b21b638"); glow.addColorStop(1, "#08070c00");
    x.fillStyle = glow; x.fillRect(0, 0, W, H);
    for (const s of stars) { x.fillStyle = `rgba(200,185,255,${.12 + s[2] * .4})`; x.fillRect(s[0], s[1], 1.4, 1.4); }
    x.lineWidth = 1;
    for (const r of [.52, 1]) { x.beginPath(); x.arc(cx, cy, R * r, 0, 7); x.strokeStyle = r < 1 ? "#a78bfa66" : "#a78bfa38"; x.stroke(); }
    const at = new Map(); let moving = false;
    for (const p of pts) { const q = pos(p, t); at.set(p.id, q); if (q[2] < 1) moving = true; }
    const byId = new Map(pts.map(p => [p.id, p]));
    const chain = new Set();
    for (const p of pts) if (p.listed) { let id = p.id; for (let i = 0; i < 4 && id !== "N0"; i++) { const k = links.find(l => (l.src === id || l.dst === id) && byId.get(l.src === id ? l.dst : l.src).depth < byId.get(id).depth); if (!k) break; chain.add(k); id = k.src === id ? k.dst : k.src; } }
    for (const k of links) { const a = at.get(k.src), b = at.get(k.dst); if (!a || !b) continue; x.beginPath(); x.moveTo(a[0], a[1]); x.lineTo(b[0], b[1]); x.strokeStyle = chain.has(k) ? "#fb7185" : "#a78bfa5c"; x.lineWidth = chain.has(k) ? 2.4 : 1; x.stroke(); }
    if (!pts.length) { x.beginPath(); x.arc(cx, cy, 13, 0, 7); x.fillStyle = "#ede9fe"; x.shadowColor = "#a78bfa"; x.shadowBlur = 50; x.fill(); x.shadowBlur = 0; }
    for (const p of pts) {
      const [px, py] = at.get(p.id), col = p.listed ? "#fb7185" : p.id === "N0" ? "#ffffff" : p.opened ? "#a78bfa" : "#8f88a8";
      x.beginPath(); x.arc(px, py, p.id === "N0" ? 13 : p.listed ? 9 : p.opened ? 7 : 4.5, 0, 7);
      x.fillStyle = col; x.shadowColor = col; x.shadowBlur = p.id === "N0" || p.listed ? 34 : p.opened ? 16 : 0; x.fill(); x.shadowBlur = 0;
      if (hover === p.id) { x.beginPath(); x.arc(px, py, 17, 0, 7); x.strokeStyle = "#fff"; x.lineWidth = 1.5; x.stroke(); }
    }
    if (moving) draw();
  }
  c.addEventListener("pointermove", e => {
    const b = c.getBoundingClientRect(), mx = e.clientX - b.left, my = e.clientY - b.top, now = performance.now();
    const hit = pts.find(p => { const q = pos(p, now); return Math.hypot(q[0] - mx, q[1] - my) < 16; }), tip = $("tip"), id = hit ? hit.id : null;
    if (id !== hover) { hover = id; draw(); }
    tip.hidden = !hit;
    if (hit) {
      const h = $("check").getBoundingClientRect();
      tip.textContent = hit.address + (hit.listed ? "\nSanctions list: " + hit.listing.join(", ") : hit.opened ? `\n${hit.tx_count.toLocaleString("en")} transactions, ${btc(hit.balance_sats)}` : "\nNot opened");
      tip.style.whiteSpace = "pre-line";
      tip.style.left = Math.min(e.clientX - h.left + 16, h.width - 300) + "px"; tip.style.top = e.clientY - h.top + 16 + "px";
    }
  });
  c.addEventListener("pointerleave", () => { hover = null; $("tip").hidden = true; draw(); });
  addEventListener("resize", size); size();
  return { place, clear() { pts = []; links = []; draw(); } };
})();

/* ---- running a check ---- */
function step(ev) {
  const cls = { fallback: "warn", override: "warn", reply_rejected: "warn", open_failed: "warn" }[ev.kind] || ((ev.listed || []).length ? "hit" : ev.kind === "gate" ? (ev.blocked ? "warn" : "ok") : "");
  const li = el("li", cls); li.append(el("div", "", ev.text));
  if (ev.why) li.append(el("small", "", (ev.by === "model" ? "Model’s reason for looking: " : "Rule: ") + ev.why));
  $("steps").append(li);
  if (ev.graph) { map.place(ev.graph); $("key").hidden = false; }
}
function begin() { $("steps").replaceChildren(); $("note").hidden = true; $("work").hidden = false; $("problem").textContent = ""; map.clear(); }

async function check(address) {
  begin(); $("go").disabled = true; $("go").textContent = "Checking…"; let id;
  try { id = (await api("/api/checks", { address })).id; }
  catch (e) { $("work").hidden = true; $("problem").textContent = e.message; return done(); }
  current = id; let after = 0, misses = 0;
  const wait = el("li", "wait"); wait.append(el("div", "", "Working…")); $("steps").append(wait);
  while (current === id) {
    let d;
    try { d = await api(`/api/checks/${id}?after=${after}`); misses = 0; }
    catch (e) { if (++misses > 5) { wait.remove(); $("problem").textContent = "Lost contact with the app. Check that it is still running."; break; } await new Promise(r => setTimeout(r, 1000)); continue; }
    after += d.events.length; wait.remove(); d.events.forEach(step);
    if (d.state === "error") { const li = el("li", "hit"); li.append(el("div", "", d.error)); $("steps").append(li); break; }
    if (d.saved) { note(d.saved); recent(); break; }
    $("steps").append(wait); await new Promise(r => setTimeout(r, 350));
  }
  done();
}
function done() { $("go").disabled = false; $("go").textContent = "Check address"; }

/* ---- the case note ---- */
const WORDS = { release: "Release", hold: "Hold", escalate: "Escalate" };
const PAST = { release: "released", hold: "held", escalate: "escalated" };
function cites(list) {
  const s = el("small");
  for (const c of list) {
    if (STATUS.sample) { s.append(el("span", "", (c.kind === "tx" ? "Transaction " : "Address ") + short(c.id) + "  ")); continue; }
    const a = el("a", "", short(c.id)); a.href = `https://blockstream.info/${c.kind === "tx" ? "tx" : "address"}/${encodeURIComponent(c.id)}`; a.target = "_blank"; a.rel = "noreferrer"; s.append(a);
  }
  return s;
}
function note(c) {
  const r = c.result, n = $("note"); n.replaceChildren(); n.hidden = false; map.place(r.graph); $("key").hidden = false;
  n.append(h2("Case ", "note"));
  const v = el("div", "verdict " + r.advice); v.append(el("b", "", WORDS[r.advice]));
  v.append(el("p", "", r.advice_reason || (r.model_advice === r.advice && r.advice !== "release" ? "The agent asked for more caution than the rules require." : "Nothing on the sanctions list was found within the addresses checked.")));
  if (r.advice_overridden) v.append(el("p", "", `The model advised “${r.model_advice}”. Code raised it.`));
  v.append(el("p", "addr", r.address)); n.append(v);

  n.append(el("h3", "", `Findings checked against the evidence (${r.findings.length})`));
  const f = el("ul", "facts");
  for (const x of r.findings) { const li = el("li"); li.append(el("div", "", x.text)); li.append(cites(x.cites)); if (x.origin === "code" && r.planner === "model") li.append(el("small", "", "Added by code. The model did not report it.")); f.append(li); }
  n.append(f);
  if (r.blocked.length) {
    n.append(el("h3", "", `Blocked (${r.blocked.length})`));
    const b = el("ul", "facts blocked");
    for (const x of r.blocked) { const li = el("li"); li.append(el("code", "", JSON.stringify(x.finding))); li.append(el("div", "", x.reason)); b.append(li); }
    n.append(b);
  }
  if (r.explanation) { n.append(el("h3", "", "The model’s explanation")); n.append(el("p", "said", r.explanation.status === "shown" ? r.explanation.text : "Withheld. " + r.explanation.reason)); }
  n.append(el("h3", "", "What this check cannot tell you"));
  const u = el("ul", "plain"); r.limits.forEach(t => u.append(el("li", "", t))); n.append(u);
  n.append(c.decision ? decided(c.decision) : decide(c));
  const p = el("p", "run", `${r.model ? "Planned by " + r.model + (r.planner === "model+rules" ? ", finished by fixed rules" : "") : "Planned by fixed rules, with no AI model"}. ${r.seconds} s, data requests: ${r.requests}, addresses screened: ${r.graph.addresses_screened}. Sanctions list: ${r.list_date || "date unknown"}. `);
  if (r.trace_id) { p.append("Future AGI trace "); p.append(el("code", "", r.trace_id)); }
  n.append(p);
}
function h2(a, b) { const h = el("h2", "", a); h.append(el("span", "", b)); return h; }
function decided(d) { const b = el("div", "decide"); b.append(el("h3", "", `${d.officer} ${PAST[d.decision]} this withdrawal`)); b.append(el("p", "said", d.reason)); b.append(el("p", "run", new Date(d.at).toLocaleString())); return b; }
function decide(c) {
  const b = el("div", "decide"); b.append(el("h3", "", "Your decision"));
  const mk = (id, label, tag) => { const r = el("div", "row"), l = el("label", "", label), i = el(tag); l.htmlFor = i.id = id; if (tag === "textarea") i.rows = 2; r.append(l, i); b.append(r); return i; };
  const who = mk("who", "Your name", "input"), why = mk("why", "Reason", "textarea"); who.maxLength = 80; why.maxLength = 500;
  const pick = el("div", "pick"), err = el("p", "problem"); err.setAttribute("role", "alert");
  for (const k of ["release", "hold", "escalate"]) {
    const t = el("button", k + "-b", WORDS[k]); t.type = "button";
    t.onclick = async () => { const all = [...pick.children]; all.forEach(x => x.disabled = true); err.textContent = "";
      try { note(await api(`/api/checks/${c.id}/decision`, { officer: who.value, decision: k, reason: why.value })); recent(); }
      catch (e) { err.textContent = e.message; all.forEach(x => x.disabled = false); } };
    pick.append(t);
  }
  b.append(pick, err); b.append(el("p", "run", "This records your decision. It does not move any funds.")); return b;
}
async function recent() {
  STATUS = await api("/api/status"); $("recent").hidden = !STATUS.recent.length; $("rows").replaceChildren();
  for (const r of STATUS.recent) {
    const tr = el("tr"), t = el("td"), b = el("button", "", short(r.address)); b.type = "button";
    b.onclick = async () => { current = r.id; begin(); const d = await api("/api/checks/" + r.id); d.events.forEach(step); if (!d.events.length) $("steps").append(el("li", "", "The steps of older checks are in the Future AGI trace.")); note(d.saved); $("work").scrollIntoView(); };
    t.append(b); tr.append(t, el("td", "", WORDS[r.advice]), el("td", "", r.decision ? `${WORDS[r.decision]}, ${r.officer}` : "Waiting"), el("td", "", new Date(r.at).toLocaleString())); $("rows").append(tr);
  }
}
$("form").addEventListener("submit", e => { e.preventDefault(); const a = $("address").value.trim(); if (!a) { $("problem").textContent = "Paste a Bitcoin address first."; return; } check(a); });
recent().then(() => {
  $("mode").textContent = STATUS.sample ? "Sample data, not real" : "Live Bitcoin data"; if (STATUS.sample) $("mode").classList.add("sample");
  $("setup").textContent = `Planner: ${STATUS.planner}. Future AGI tracing: ${STATUS.tracing === "configured" ? "on" : "off"}.`;
  if (STATUS.samples.length) { const s = $("samples"); s.hidden = false; for (const k of STATUS.samples) { const b = el("button", "", k.title); b.type = "button"; b.onclick = () => { $("address").value = k.address; if (!$("go").disabled) check(k.address); }; s.append(b); } }
}).catch(() => { $("problem").textContent = "The app did not answer. Reload the page."; });
