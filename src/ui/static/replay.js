// Investigation replay: reveals the recorded steps in order. It never makes a request; without this script every
// step is visible as plain HTML. Delays follow the recorded gaps between steps, compressed to 0.6-2.4 s.
(function () {
  var root = document.querySelector("[data-replay]");
  if (!root) return;
  var steps = Array.prototype.slice.call(root.querySelectorAll("[data-steps] > li"));
  var after = root.querySelector("[data-after]"), controls = root.querySelector("[data-controls]");
  var progress = root.querySelector("[data-progress]"), playBtn = root.querySelector('[data-act="play"]');
  var shown = 0, timer = null;
  if (!steps.length || !controls) return;
  controls.hidden = false;

  function render() {
    steps.forEach(function (li, i) { li.classList.toggle("rhidden", i >= shown); li.classList.toggle("rcurrent", i === shown - 1); });
    if (after) after.classList.toggle("rhidden", shown < steps.length);
    progress.textContent = shown >= steps.length ? "Replay complete · " + steps.length + " recorded steps"
      : "Step " + shown + " of " + steps.length;
    playBtn.textContent = timer ? "❚❚ Pause" : (shown >= steps.length ? "▶ Replay again" : (shown > 1 ? "▶ Resume" : "▶ Start replay"));
  }
  function delay(i) {
    var a = parseFloat(steps[i - 1] && steps[i - 1].getAttribute("data-offset")), b = parseFloat(steps[i] && steps[i].getAttribute("data-offset"));
    var gap = (isNaN(a) || isNaN(b)) ? 1 : Math.max(0, b - a);
    return Math.min(2400, Math.max(600, 600 + gap * 120));
  }
  function stop() { if (timer) clearTimeout(timer); timer = null; }
  function next() {
    if (shown < steps.length) { shown += 1; render(); var cur = steps[shown - 1]; if (cur.scrollIntoView) cur.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    if (shown >= steps.length) { stop(); render(); }
  }
  function tick() { next(); if (timer !== null && shown < steps.length) timer = setTimeout(tick, delay(shown)); }
  root.addEventListener("click", function (ev) {
    var act = ev.target && ev.target.getAttribute && ev.target.getAttribute("data-act");
    if (!act) return;
    if (act === "play") {
      if (timer) { stop(); render(); return; }
      if (shown >= steps.length) shown = 0;
      timer = 0; tick(); render();
    } else if (act === "step") { stop(); next(); render(); }
    else if (act === "all") { stop(); shown = steps.length; render(); }
    else if (act === "reset") { stop(); shown = 1; render(); window.scrollTo({ top: 0, behavior: "smooth" }); }
  });
  shown = 1; render();
})();
