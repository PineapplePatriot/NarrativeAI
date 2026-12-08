/* The Screen's shared look: one icon set, one colour per app, one header. Loaded before the apps. */
(() => {
  "use strict";
  // tile: the icon tile (as on Home); accent: links and selection inside the app; strong: its buttons (white text on it)
  const APPS = {
    home: {name: "Home", tile: "#5f6787", accent: "#a5b0d8", strong: "#4f5b8a", icon: "M4 11l8-7 8 7v9h-5v-6h-6v6H4z"},
    messenger: {name: "TeleChat", tile: "#387795", accent: "#7cc3e3", strong: "#2c6f90", icon: "M4 5h16v11H9l-5 4V5z M8 9h8 M8 12h5"},
    scenes: {name: "Scenes", tile: "#9a5aa6", accent: "#f0a6e0", strong: "#9d3d8f", icon: "M4 8h16v12H4z M4 8V4h16v4 M8 4l-2 4 M14 4l-2 4 M20 4l-2 4 M10 12l5 3-5 3z"},
    stories: {name: "Stories", tile: "#8a6a4f", accent: "#e3b98c", strong: "#8f5e30", icon: "M4 5c3-1 6-1 8 1 2-2 5-2 8-1v14c-3-1-6-1-8 1-2-2-5-2-8-1z M12 6v14"},
    subtext: {name: "Subtext", tile: "#53699b", accent: "#9db4f5", strong: "#4a64cf", icon: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M3 12h18 M12 3c-5 5-5 13 0 18 M12 3c5 5 5 13 0 18"},
    desk: {name: "Desk", tile: "#b9935b", accent: "#e8c48a", strong: "#946624", icon: "M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4 M8 14h4 M8 17h7"},
    mail: {name: "Mail", tile: "#708bb2", accent: "#a9c2ea", strong: "#3f66a6", icon: "M3 5h18v14H3z M3 6l9 7 9-7"},
    wave: {name: "Wave", tile: "#967b95", accent: "#e0b0da", strong: "#8a4d86", icon: "M4 14v-3a8 8 0 0 1 16 0v3 M4 12h3v8H4z M17 12h3v8h-3z"},
    moments: {name: "Moments", tile: "#9b778f", accent: "#eaaccf", strong: "#96477a", icon: "M12 3l3 6 6 3-6 3-3 6-3-6-6-3 6-3z"},
    gallery: {name: "Gallery", tile: "#64869e", accent: "#9ccbe8", strong: "#356f93", icon: "M3 5h18v14H3z M3 16l5-5 4 4 3-3 6 5 M15 9.5a1.5 1.5 0 1 0 0-.01"},
    files: {name: "Drive", tile: "#6b7a8f", accent: "#b2c0d4", strong: "#4f6077", icon: "M3 6V4h7l2 3h9v13H3V6z M3 10h18"},
    pulse: {name: "Plans", tile: "#6b7a8f", accent: "#b2c0d4", strong: "#4f6077", icon: "M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4 M8 14h1 M12 14h1 M16 14h1 M8 18h1 M12 18h1"},
    alerts: {name: "Alerts", tile: "#6b7a8f", accent: "#b2c0d4", strong: "#4f6077", icon: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4z M10 20a2 2 0 0 0 4 0"},
  };
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const svg = (id, size = 22, weight = 1.5) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${weight}" stroke-linejoin="round" stroke-linecap="round"><path d="${(APPS[id] || APPS.home).icon}"></path></svg>`;
  const vars = (id) => {const a = APPS[id] || APPS.home; return `--os-tile:${a.tile};--os-accent:${a.accent};--os-strong:${a.strong}`;};

  /* the header every app starts with: its tile, its name, one line, and the app's own buttons on the right */
  const head = (id, {title = "", sub = "", actions = "", sub_html = ""} = {}) =>
    `<header class="os-head" style="${vars(id)}"><span class="os-tile">${svg(id, 22)}</span>
      <div class="os-head-text"><h1>${esc(title || APPS[id]?.name || "")}</h1>${sub_html || (sub ? `<p>${esc(sub)}</p>` : "")}</div>
      ${actions ? `<div class="os-actions">${actions}</div>` : ""}</header>`;

  function decorate() {
    // each app view carries its colours, so the app's own styles pick them up
    Object.keys(APPS).forEach((id) => {const v = document.getElementById("app-" + id); if (v) {v.dataset.os = id; v.style.cssText += ";" + vars(id);}});
    // the rail: the same line icons as Home, in each app's colour
    document.querySelectorAll(".screen-dock .dock-app-btn").forEach((b) => {
      const id = b.dataset.app || (b.getAttribute("onclick") || "").includes("openDrawer") && "alerts";
      const ico = b.querySelector(".dock-ico");
      if (!id || !APPS[id] || !ico) return;
      ico.innerHTML = svg(id, 21, 1.6); b.style.cssText += ";" + vars(id);
    });
    // a small name tag (tile and name) for apps with a bar of their own, like Scenes
    document.querySelectorAll("[data-os-mini]").forEach((el) => {
      const id = el.dataset.osMini; el.style.cssText += ";" + vars(id);
      el.innerHTML = `<span class="os-tile">${svg(id, 17)}</span><b>${esc(APPS[id]?.name || "")}</b>`;
    });
    // static headers written in the page: <header data-os-head="moments" data-sub="…"><div class="os-actions">…</div></header>
    document.querySelectorAll("[data-os-head]").forEach((el) => {
      const actions = el.querySelector(".os-actions")?.innerHTML || "";
      el.outerHTML = head(el.dataset.osHead, {title: el.dataset.title, sub: el.dataset.sub, actions});
    });
  }

  window.OS = {APPS, svg, head, esc};
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", decorate); else decorate();
})();
