/* 🔔 Alerts: everything waiting for you across the Screen, in one panel that opens over any app. */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const store = {
    get() {try {return JSON.parse(localStorage.getItem("na-alerts-cleared") || "[]");} catch (_) {return [];}},
    set(keys) {try {localStorage.setItem("na-alerts-cleared", JSON.stringify(keys.slice(-300)));} catch (_) { /* this visit only */ }},
  };
  const APP = {chat: "messenger", call: "messenger", mail: "mail", subtext: "subtext", moments: "moments", plan: "desk"};
  const ago = (ts, now) => {
    const s = Math.round(now - ts), f = s < 0;
    const a = Math.abs(s);
    const t = a < 60 ? "now" : a < 3600 ? Math.round(a / 60) + " min" : a < 86400 ? Math.round(a / 3600) + " h" : Math.round(a / 86400) + " d";
    return t === "now" ? "now" : f ? "in " + t : t + " ago";
  };
  const clock = (ts) => new Date(ts * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});

  const A = {
    data: null, open: false, busy: false, error: "", cleared: new Set(store.get()), back: null,
    el() {
      let el = document.getElementById("alertsPanel");
      if (!el) {
        el = document.createElement("aside"); el.id = "alertsPanel"; el.className = "al-panel"; el.hidden = true;
        el.setAttribute("role", "dialog"); el.setAttribute("aria-label", "Alerts"); el.tabIndex = -1;
        const shade = document.createElement("div"); shade.className = "al-shade"; shade.hidden = true; shade.id = "alertsShade";
        shade.addEventListener("click", () => this.close());
        document.body.append(shade, el);
        el.addEventListener("click", (e) => {const b = e.target.closest("[data-al]"); if (b) {e.preventDefault(); e.stopPropagation(); this.act(b.dataset.al, b);}});
        document.addEventListener("keydown", (e) => {if (e.key === "Escape" && this.open) this.close();});
      }
      return el;
    },
    toggle() {return this.open ? this.close() : this.show();},
    async show() {
      this.back = document.activeElement; this.open = true;
      const el = this.el(); el.hidden = false; document.getElementById("alertsShade").hidden = false;
      document.querySelectorAll(".al-dock").forEach((b) => {b.classList.add("active"); b.setAttribute("aria-expanded", "true");});
      this.render(); el.focus();
      await this.load();
    },
    close() {
      this.open = false; const el = this.el(); el.hidden = true; document.getElementById("alertsShade").hidden = true;
      document.querySelectorAll(".al-dock").forEach((b) => {b.classList.remove("active"); b.setAttribute("aria-expanded", "false");});
      if (this.back && document.contains(this.back)) this.back.focus();
    },
    async load() {
      this.busy = true; this.render();
      try {
        const r = await fetch(TG_CFG.alerts_api, {credentials: "same-origin"});
        const out = await r.json(); if (!r.ok) throw new Error(out.error || "Couldn't load alerts.");
        this.data = out; this.error = ""; this._t0 = Date.now() / 1000;
        // forget cleared keys that aren't around any more
        const live = new Set([...out.now, ...out.items].map((i) => i.key));
        this.cleared = new Set([...this.cleared].filter((k) => live.has(k))); store.set([...this.cleared]);
      } catch (err) {this.error = err.message || "Couldn't load alerts.";}
      this.busy = false; this.render(); this.badge();
    },
    visible(list) {return (list || []).filter((i) => !this.cleared.has(i.key));},
    badge() {
      const b = document.getElementById("alertsDockBadge"); if (!b || !this.data) return;
      const n = this.visible(this.data.items).reduce((s, i) => s + (i.count || 1), 0) + this.visible(this.data.now).filter((i) => i.kind === "call").length;
      b.textContent = n > 99 ? "99+" : n; b.style.display = n ? "inline-flex" : "none";
    },
    setCount(n) {  // from the poll: before the first look, its count; after, a fresh look when something changed
      const changed = n !== this._n; this._n = n;
      if (this.data) {if (changed && !this.busy) this.load(); return;}
      const b = document.getElementById("alertsDockBadge"); if (!b) return;
      b.textContent = n > 99 ? "99+" : n; b.style.display = n ? "inline-flex" : "none";
    },
    icon(i) {
      if (i.avatar) return `<img class="al-av" src="${esc(i.avatar)}" alt="">`;
      const id = APP[i.kind] || "home";
      return `<span class="al-av al-av-app" style="--os-tile:${OS.APPS[id].tile}">${OS.svg(i.kind === "call" ? "messenger" : id, 17)}</span>`;
    },
    line(i, now) {
      const app = OS.APPS[APP[i.kind]]?.name || "";
      const what = {
        chat: `${i.count > 1 ? i.count + " new messages" : "New message"}`,
        call: i.ringing ? "is calling you" : "called you",
        mail: `${i.subject ? "“" + i.subject + "”" : "New mail"}`,
        subtext: i.what || "",
        moments: i.what || "",
        plan: i.call ? "A call" : i.at < now ? "Started" : "Coming up",
      }[i.kind] || "";
      const acts = i.kind === "call"
        ? `<span class="al-acts">${i.ringing ? `<button type="button" class="al-btn al-go" data-al="answer" data-key="${esc(i.key)}">Answer</button>` : `<button type="button" class="al-btn" data-al="callback" data-key="${esc(i.key)}">Call back</button>`}</span>` : "";
      return `<li class="al-item is-${i.kind}">
        <button type="button" class="al-open" data-al="open" data-key="${esc(i.key)}">${this.icon(i)}
          <span class="al-text"><span class="al-top"><b>${esc(i.title)}</b> <span class="al-what">${esc(what)}</span></span>
            ${i.text ? `<span class="al-body">${esc(i.text)}</span>` : ""}
            <span class="al-meta"><span class="al-app" style="--os-accent:${OS.APPS[APP[i.kind]]?.accent}">${esc(app)}</span> · ${i.kind === "plan" ? (i.story_clock ? "story time · " : "") + esc(clock(i.at)) + " · " + esc(ago(i.at, now)) : esc(ago(i.at, now))}</span></span></button>
        ${acts}<button type="button" class="al-x" data-al="clear" data-key="${esc(i.key)}" aria-label="Clear this" title="Clear">✕</button></li>`;
    },
    render() {
      if (!this.open) return;
      const el = this.el(), d = this.data, now = d ? d.server_time + (Date.now() / 1000 - this._t0) : Date.now() / 1000;
      const soon = d ? this.visible(d.now) : [], items = d ? this.visible(d.items) : [];
      const body = !d ? `<p class="al-empty">${this.error ? esc(this.error) : "Looking…"}</p>`
        : !soon.length && !items.length ? `<div class="al-blank"><span>${OS.svg("alerts", 30, 1.3)}</span><p>Nothing waiting for you.</p><small>New messages, calls, mail and Subtext show up here.</small></div>`
        : `${soon.length ? `<h3>Now and soon</h3><ul>${soon.map((i) => this.line(i, now)).join("")}</ul>` : ""}
           ${items.length ? `<h3>New</h3><ul>${items.map((i) => this.line(i, now)).join("")}</ul>` : ""}`;
      el.innerHTML = `<header class="al-head" style="--os-tile:${OS.APPS.alerts.tile}"><span class="os-tile">${OS.svg("alerts", 19)}</span><h2>Alerts</h2>
          ${items.length || soon.length ? `<button type="button" class="al-link" data-al="clear-all">Clear all</button>` : ""}
          <button type="button" class="al-x al-close" data-al="close" aria-label="Close">✕</button></header>
        ${this.error && d ? `<p class="al-error" role="alert">${esc(this.error)}</p>` : ""}
        ${d?.failed?.length ? `<p class="al-error">Couldn't check ${esc(d.failed.join(", "))} just now.</p>` : ""}
        <div class="al-list" aria-busy="${this.busy}">${body}</div>
        <footer class="al-foot"><button type="button" class="al-link" data-al="settings">Notification settings</button>
          ${d && this.cleared.size ? `<button type="button" class="al-link" data-al="restore">Show cleared (${this.cleared.size})</button>` : ""}</footer>`;
    },
    find(key) {return this.data && [...this.data.now, ...this.data.items].find((i) => i.key === key);},
    async act(a, b) {
      const i = b.dataset.key ? this.find(b.dataset.key) : null;
      if (a === "close") return this.close();
      if (a === "clear" && i) {this.cleared.add(i.key); store.set([...this.cleared]); this.render(); this.badge(); return;}
      if (a === "clear-all" && this.data) {[...this.data.now, ...this.data.items].forEach((x) => this.cleared.add(x.key)); store.set([...this.cleared]); this.render(); this.badge(); return;}
      if (a === "restore") {this.cleared.clear(); store.set([]); this.render(); this.badge(); return;}
      if (a === "settings") {this.close(); TG.switchApp("messenger"); return TG.openDrawer("me");}
      if (a === "answer" && i) {this.close(); return CALL.start({thread_id: i.thread_id, slug: i.slug, about: i.text, incoming: true});}
      if (a === "callback" && i) {this.close(); return CALL.start({thread_id: i.thread_id, slug: i.slug, about: i.text});}
      if (a === "open" && i) {this.close(); return this.go(i);}
    },
    async go(i) {
      if (i.kind === "chat" || i.kind === "call") {TG.switchApp("messenger"); return TG.selectThread(i.thread_id);}
      if (i.kind === "mail") return MAIL.openConversation(i.id);
      if (i.kind === "plan") return TG.switchApp("desk");
      if (i.kind === "moments") return MOMENTS.openPost(i.post);
      if (i.kind === "subtext") {
        TG.switchApp("subtext");
        for (let n = 0; n < 30 && !window.SUBTEXT?.data; n++) await new Promise((r) => setTimeout(r, 100));
        if (!SUBTEXT.data) return;
        if (i.post && SUBTEXT.post?.(i.post)) {SUBTEXT.go("notes"); SUBTEXT.go("feed"); return SUBTEXT.openPost(i.post);}  // (seen, then the post itself)
        return SUBTEXT.go("notes");
      }
    },
  };
  window.ALERTS = A;
})();
