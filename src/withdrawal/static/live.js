"use strict";
/* Talks to the running app. The public site uses recorded.js instead, which makes no requests. */
const TOKEN = document.querySelector("meta[name=token]").content;
window.DOOMSDAY = async (path, body) => {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Doomsday-Token": TOKEN }, body: JSON.stringify(body) } : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "The request failed. Try again.");
  return d;
};
