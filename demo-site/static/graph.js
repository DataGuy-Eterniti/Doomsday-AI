// Evidence graph interaction. Progressive enhancement: without this script every node is a link to its first
// citing claim. Served from the same origin, so the page CSP (default-src 'self') needs no inline-script exception.
(function () {
  "use strict";
  var graph = document.getElementById("evidence-graph");
  if (!graph) return;
  var panel = document.getElementById("graph-panel");
  var nodes = graph.querySelectorAll(".gnode");
  var edges = graph.querySelectorAll(".gedge");
  var rows = document.querySelectorAll("tr[data-claim]");
  var selected = null;

  function claimsOf(el) { return (el.getAttribute("data-claims") || "").split(" ").filter(Boolean); }

  function clear() {
    selected = null;
    graph.classList.remove("focus");
    nodes.forEach(function (n) { n.classList.remove("on", "near"); });
    edges.forEach(function (e) { e.classList.remove("on"); });
    rows.forEach(function (r) { r.classList.remove("hl"); });
    if (panel) panel.hidden = true;
  }

  function select(node) {
    if (selected === node) { clear(); return; }
    clear();
    selected = node;
    var key = node.getAttribute("data-key");
    graph.classList.add("focus");
    node.classList.add("on");
    edges.forEach(function (e) {
      var src = e.getAttribute("data-src"), dst = e.getAttribute("data-dst");
      if (src === key || dst === key) {
        e.classList.add("on");
        var other = graph.querySelector('.gnode[data-key="' + (src === key ? dst : src) + '"]');
        if (other) other.classList.add("near");
      }
    });
    var claims = claimsOf(node);
    rows.forEach(function (r) { if (claims.indexOf(r.getAttribute("data-claim")) >= 0) r.classList.add("hl"); });
    if (!panel) return;
    panel.hidden = false;
    panel.querySelector("[data-f=kind]").textContent = node.getAttribute("data-kind");
    panel.querySelector("[data-f=status]").textContent = node.getAttribute("data-status");
    panel.querySelector("[data-f=status]").className = "badge " + node.getAttribute("data-status");
    panel.querySelector("[data-f=full]").textContent = node.getAttribute("data-full");
    var facts = panel.querySelector("[data-f=facts]");
    facts.textContent = "";
    var src = document.getElementById("facts-" + node.getAttribute("data-idx"));
    if (src) facts.appendChild(src.content.cloneNode(true));
    var list = panel.querySelector("[data-f=claims]");
    list.textContent = "";
    claims.forEach(function (c) {
      var a = document.createElement("a");
      a.href = "#claim-" + c; a.textContent = c; a.className = "chip";
      list.appendChild(a);
    });
    var link = panel.querySelector("[data-f=link]");
    var href = node.getAttribute("data-link");
    link.hidden = !href;
    if (href) link.href = href;
  }

  nodes.forEach(function (n) {
    n.addEventListener("click", function (ev) { ev.preventDefault(); select(n); });
    n.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(n); }
      if (ev.key === "Escape") clear();
    });
  });
  document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") clear(); });
  var closer = document.getElementById("graph-close");
  if (closer) closer.addEventListener("click", clear);

  // Edge-kind filters.
  document.querySelectorAll("[data-filter]").forEach(function (box) {
    box.addEventListener("change", function () {
      graph.classList.toggle("hide-" + box.getAttribute("data-filter"), !box.checked);
    });
  });
})();
