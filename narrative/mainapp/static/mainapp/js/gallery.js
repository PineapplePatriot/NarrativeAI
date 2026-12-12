/* 🖼️ Gallery: the phone's picture storage. Chat photos (by chat and by who sent them, grouped by day), and everyone's
   pictures: profile pictures and references, chat expressions, and each episode look's moods. */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const store = {get(k) {try {return localStorage.getItem(k);} catch (_) {return null;}}, set(k, v) {try {localStorage.setItem(k, v);} catch (_) { /* this visit only */ }}};
  async function phone(body) {
    const r = await fetch(TG_CFG.api, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)});
    const data = await r.json().catch(() => ({}));
    if (!r.ok || data.error) throw new Error(data.error || "The gallery didn't load.");
    return data;
  }
  const day = (ts) => {
    const d = new Date(ts * 1000), now = new Date();
    if (!ts) return "Earlier";
    if (d.toDateString() === now.toDateString()) return "Today";
    const y = new Date(now); y.setDate(now.getDate() - 1);
    if (d.toDateString() === y.toDateString()) return "Yesterday";
    return d.toLocaleDateString([], {weekday: "long", day: "numeric", month: "long", ...(d.getFullYear() !== now.getFullYear() ? {year: "numeric"} : {})});
  };

  const G = {
    tab: store.get("gallery-tab") || "photos", chat: "", from: "", photos: null, people: null, who: "", error: "",
    root() {return document.getElementById("galleryRoot");},
    async init() {
      const root = this.root(); if (!root) return;
      if (!root.dataset.bound) {
        root.dataset.bound = "1";
        root.addEventListener("click", (e) => {const b = e.target.closest("[data-act]"); if (b) {e.preventDefault(); this.act(b.dataset.act, b);}});
        root.addEventListener("change", (e) => {
          if (e.target.id === "glChat") {this.chat = e.target.value; this.render();}
        });
      }
      this.render();
      await this.load();
    },
    async load() {
      try {
        if (this.tab === "photos") this.photos = (await phone({action: "gallery"})).photos || [];
        else this.people = (await phone({action: "gallery_people"})).people || [];
        this.error = "";
      } catch (err) {this.error = err.message;}
      this.render();
    },
    head() {
      return OS.head("gallery", {sub: "The phone's pictures: every photo from your chats, and everyone's pictures, from profile pictures to the looks drawn for episodes."});
    },
    render() {
      const root = this.root(); if (!root) return;
      const tabs = `<nav class="gl-tabs" aria-label="Gallery">
        <button type="button" class="${this.tab === "photos" ? "is-on" : ""}" data-act="tab" data-tab="photos">Chat photos</button>
        <button type="button" class="${this.tab === "people" ? "is-on" : ""}" data-act="tab" data-tab="people">Characters</button></nav>`;
      const body = this.error ? `<p class="gl-empty" role="alert">${esc(this.error)}</p>` : this.tab === "photos" ? this.photosView() : this.peopleView();
      root.innerHTML = this.head() + tabs + body;
    },
    photosView() {
      if (!this.photos) return '<p class="gl-empty">Loading…</p>';
      if (!this.photos.length) return '<p class="gl-empty">No photos yet. Ask them for a selfie, or send one with 🎨 in a chat.</p>';
      const chats = [...new Map(this.photos.map((p) => [String(p.thread_id), p.chat])).entries()];
      const inChat = this.photos.filter((p) => !this.chat || String(p.thread_id) === this.chat);
      const senders = [...new Map(inChat.map((p) => [p.sender || p.from, p.from])).entries()];
      if (this.from && !senders.some(([k]) => k === this.from)) this.from = "";
      const shown = inChat.filter((p) => !this.from || (p.sender || p.from) === this.from);
      const groups = [];
      shown.forEach((p) => {const d = day(p.ts); if (groups.at(-1)?.d !== d) groups.push({d, items: []}); groups.at(-1).items.push(p);});
      return `<div class="gl-bar">
          <label class="gl-select">Chat <select id="glChat"><option value="">All chats</option>${chats.map(([id, t]) => `<option value="${esc(id)}" ${this.chat === id ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
          <div class="gl-chips" role="group" aria-label="Sent by">
            <button type="button" class="gl-chip ${!this.from ? "is-on" : ""}" data-act="from" data-key="">Everyone</button>
            ${senders.map(([k, n]) => `<button type="button" class="gl-chip ${this.from === k ? "is-on" : ""}" data-act="from" data-key="${esc(k)}">${esc(n)}</button>`).join("")}
          </div>
          <span class="gl-count">${shown.length} ${shown.length === 1 ? "photo" : "photos"}</span>
        </div>
        ${groups.map((g) => `<h3 class="gl-day">${esc(g.d)}</h3><div class="gl-grid">${g.items.map((p) => `
          <figure class="gl-item">
            <button type="button" class="gl-pic" data-act="view" data-url="${esc(p.url)}" aria-label="${esc(p.caption || "Open the photo")}"><img src="${esc(p.url)}" alt="${esc(p.caption)}" loading="lazy" onerror="this.closest('.gl-item').classList.add('is-broken')"></button>
            <figcaption><b>${esc(p.from)}</b>${!this.chat && p.chat && p.chat !== p.from ? `<span class="gl-chat">${esc(p.chat)}</span>` : ""}
              ${p.caption ? `<span class="gl-cap">${esc(p.caption)}</span>` : ""}
              <span class="gl-acts"><button type="button" class="gl-mini" data-act="chat" data-thread="${esc(p.thread_id)}" data-msg="${esc(p.message_id)}" title="Open in the chat">💬</button>
              <a class="gl-mini" href="${esc(p.url)}" download title="Save">⤓</a></span></figcaption>
          </figure>`).join("")}</div>`).join("")}`;
    },
    peopleView() {
      if (!this.people) return '<p class="gl-empty">Loading…</p>';
      const who = this.people.find((p) => p.key === this.who) || this.people.find((p) => p.groups.length) || this.people[0];
      if (!who) return '<p class="gl-empty">No characters yet.</p>';
      const count = (p) => p.groups.reduce((n, g) => n + g.items.length, 0);
      return `<div class="gl-people">
        <nav class="gl-who" aria-label="Whose pictures">${this.people.map((p) => `
          <button type="button" class="gl-person ${p.key === who.key ? "is-on" : ""}" data-act="who" data-key="${esc(p.key)}">
            <span class="gl-av">${p.avatar ? `<img src="${esc(p.avatar)}" alt="">` : esc(p.name.slice(0, 1))}</span><span><b>${esc(p.key === "user" ? p.name + " (you)" : p.name)}</b><small>${count(p)} pictures</small></span></button>`).join("")}</nav>
        <section class="gl-shelf">
          <h2>${esc(who.name)}</h2>
          ${who.groups.length ? who.groups.map((g) => `<div class="gl-group">
            <h3>${esc(g.title)}${g.setting ? ` <small>${esc(g.setting)}</small>` : ""}</h3>${g.note ? `<p class="gl-note">${esc(g.note)}</p>` : ""}
            <div class="gl-grid ${g.kind !== "profile" ? "is-sprites" : ""}">${g.items.map((i) => `
              <figure class="gl-item ${g.kind !== "profile" ? "is-sprite" : ""}">
                <button type="button" class="gl-pic" data-act="view" data-url="${esc(i.url)}" aria-label="${esc(i.label)}"><img src="${esc(i.url)}" alt="${esc(i.label)}" loading="lazy" onerror="this.closest('.gl-item').classList.add('is-broken')"></button>
                <figcaption><span class="gl-cap">${esc(i.label)}</span><span class="gl-acts"><a class="gl-mini" href="${esc(i.url)}" download title="Save">⤓</a></span></figcaption>
              </figure>`).join("")}</div></div>`).join("")
          : `<p class="gl-empty">No pictures of ${esc(who.name)} yet. Profile pictures, chat expressions and episode looks show up here once they're made.</p>`}
        </section></div>`;
    },
    act(a, el) {
      if (a === "tab") {this.tab = el.dataset.tab; store.set("gallery-tab", this.tab); this.render(); return this.load();}
      if (a === "from") {this.from = el.dataset.key; return this.render();}
      if (a === "who") {this.who = el.dataset.key; return this.render();}
      if (a === "view") return TG.viewImage(el.dataset.url);
      if (a === "chat") return TG.openFromGallery(+el.dataset.thread, el.dataset.msg);
    },
  };
  window.GALLERY = G;
  window.addEventListener("screen-app-changed", (e) => {if (e.detail?.app === "gallery") G.init();});
})();
