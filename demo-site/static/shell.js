// Workspace shell: remembers the collapsed sidebar, makes the toggles keyboard-operable, Escape closes the drawer.
// The page works without this script (CSS checkbox toggles); it adds persistence and keyboard support only.
(function () {
  var rail = document.getElementById("rail"), drawer = document.getElementById("drawer");
  try { if (rail && localStorage.getItem("dd.rail") === "1") rail.checked = true; } catch (e) {}
  if (rail) rail.addEventListener("change", function () {
    try { localStorage.setItem("dd.rail", rail.checked ? "1" : "0"); } catch (e) {}
  });
  document.querySelectorAll("[data-toggle]").forEach(function (el) {
    el.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        var box = document.getElementById(el.getAttribute("data-toggle"));
        box.checked = !box.checked; box.dispatchEvent(new Event("change"));
      }
    });
  });
  document.addEventListener("keydown", function (ev) { if (ev.key === "Escape" && drawer) drawer.checked = false; });
})();
