/* ✉️ Mail: an inbox across every chat. Each conversation belongs to one chat (its world). */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const store = {get(k) {try {return localStorage.getItem(k);} catch (_) {return null;}}, set(k, v) {try {localStorage.setItem(k, v);} catch (_) { /* this visit only */ }}};

  async function call(body) {
    const r = await fetch(TG_CFG.mail_api, body ? {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)} : {});
    let data; try {data = await r.json();} catch (_) {throw new Error("Mail didn't answer. Try again.");}
    if (!r.ok) throw new Error(data.error || "Something went wrong.");
    return data;
  }
  function when(iso, ts) {
    const d = ts ? new Date(ts * 1000) : new Date(iso);
    if (Number.isNaN(+d)) return "";
    const today = new Date().toDateString() === d.toDateString();
    return today ? d.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) : d.toLocaleDateString([], {day: "numeric", month: "short"});
  }
  function longWhen(ts) {
    const d = new Date(ts * 1000);
    return Number.isNaN(+d) || !ts ? "" : d.toLocaleString([], {weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
  }

  const MAIL = {
    data: null, open: null, view: "list", filter: "all", chat: +store.get("mail-chat") || 0, busy: "", error: "",
    draft: {}, attach: [], sources: null, expanded: new Set(), settings: false,

    root() {return document.getElementById("screenMailRoot");},
    async init() {
      const root = this.root(); if (!root) return;
      if (!root.dataset.bound) {
        root.dataset.bound = "1";
        root.addEventListener("click", (e) => {
          const b = e.target.closest("[data-act]"); if (!b) return;
          if (b.tagName !== "INPUT") e.preventDefault();
          this.act(b.dataset.act, b);
        });
        root.addEventListener("input", (e) => {if (e.target.dataset.draft) this.draft[e.target.dataset.draft] = e.target.value;});
        root.addEventListener("change", (e) => {
          if (e.target.id === "mailFile") this.upload(e.target);
          if (e.target.id === "mailChat") {this.chat = +e.target.value || 0; store.set("mail-chat", String(this.chat)); this.render();}
          if (e.target.id === "mailToChat") {this.draft.thread = +e.target.value; this.draft.to = []; this.render();}
        });
      }
      this.render();
      try {this.data = await call(); this.error = "";} catch (err) {this.error = err.message;}
      this.render();
      if (this.view === "read" && this.conv(this.open)?.unread) {try {this.data = await call({action: "read", id: this.open}); this.render(); this.badge();} catch (_) { /* stays unread */ }}
    },
    onUnread(n) {if (this.data && n !== this.data.unread && document.body.dataset.screenApp === "mail" && !this.busy) this.refresh();},
    async refresh() {
      if (this.root()?.contains(document.activeElement) && /TEXTAREA|INPUT/.test(document.activeElement.tagName)) return;  // not while writing
      try {this.data = await call(); this.render();} catch (_) { /* next time */ }
    },

    chatOf(id) {return (this.data?.chats || []).find((c) => c.id === id);},
    conv(id) {return (this.data?.mail || []).find((m) => m.id === id);},
    who(slug) {
      if (slug === "user") return this.data.me;
      for (const c of this.data.chats) {const m = c.members.find((x) => x.slug === slug); if (m) return m;}
      return {name: "Someone", avatar: ""};
    },
    avatar(p, cls = "") {
      return p?.avatar ? `<img class="ml-av ${cls}" src="${esc(p.avatar)}" alt="">` : `<span class="ml-av ml-av-letter ${cls}" aria-hidden="true">${esc((p?.name || "?").trim()[0] || "?")}</span>`;
    },
    them(c) {  // who the conversation is with
      const ch = this.chatOf(c.thread_id);
      const slugs = c.to.length ? c.to : (ch?.members || []).map((m) => m.slug);
      return slugs.map((s) => this.who(s));
    },

    render() {
      const root = this.root(); if (!root) return;
      if (!this.data) {root.innerHTML = `<div class="ml-shell"><p class="ml-empty">${esc(this.error || "Opening your mail…")}</p></div>`; return;}
      const reading = this.view === "read" && this.conv(this.open), composing = this.view === "new";
      root.innerHTML = `${OS.head("mail", {sub: "For what doesn't fit in a text. They answer in their own time, and the chat remembers.", actions: `<button type="button" class="ml-btn ml-primary" data-act="new">✏️ New letter</button>`})}
        <div class="ml-shell ${reading || composing ? "is-reading" : ""}">
        <aside class="ml-list">${this.listView()}</aside>
        <section class="ml-pane">${this.error ? `<div class="ml-alert" role="alert">${esc(this.error)}</div>` : ""}
          ${this.settings ? this.settingsView() : composing ? this.composeView() : reading ? this.readView(reading) : this.emptyPane()}</section></div>`;
      if (this.busy) root.querySelectorAll(".ml-pane button, .ml-pane textarea, .ml-pane input").forEach((el) => {if (!el.closest(".ml-keep")) el.disabled = true;});
      const box = root.querySelector(".ml-letters"); if (box && this._scroll) {box.lastElementChild?.scrollIntoView({block: "nearest"}); this._scroll = false;}
    },

    listView() {
      const chats = this.data.chats;
      let items = this.data.mail.filter((c) => !this.chat || c.thread_id === this.chat);
      if (this.filter === "unread") items = items.filter((c) => c.unread);
      if (this.filter === "starred") items = items.filter((c) => c.starred);
      const chip = (id, label) => `<button type="button" class="ml-chip ${this.filter === id ? "is-on" : ""}" data-act="filter" data-v="${id}">${label}</button>`;
      return `<div class="ml-filters">${chip("all", "Inbox")}${chip("unread", "Unread" + (this.data.unread ? ` · ${this.data.unread}` : ""))}${chip("starred", "★")}
          ${chats.length > 1 ? `<select id="mailChat" class="ml-select" aria-label="Which chat"><option value="0">All chats</option>${chats.map((c) => `<option value="${c.id}" ${this.chat === c.id ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select>` : ""}</div>
        <div class="ml-rows">${items.length ? items.map((c) => this.row(c)).join("") : `<p class="ml-empty">${this.data.mail.length ? "Nothing here." : "No mail yet. Write to someone, or wait: they write when there's something to say."}</p>`}</div>
        <button type="button" class="ml-link ml-settings-link" data-act="settings">⚙ Letters on their own</button>`;
    },
    row(c) {
      const last = c.letters[c.letters.length - 1];
      const people = this.them(c), lead = people[0] || {};
      const att = c.letters.some((l) => l.attachments.length);
      return `<button type="button" class="ml-row ${c.unread ? "is-unread" : ""} ${this.open === c.id && this.view === "read" ? "is-open" : ""}" data-act="open" data-id="${c.id}">
        ${this.avatar(lead)}
        <span class="ml-row-main"><span class="ml-row-top"><b>${esc(people.map((p) => p.name).join(", "))}</b><span class="ml-time">${last ? esc(when(last.at, last.ts)) : ""}</span></span>
          <span class="ml-subject">${c.starred ? "★ " : ""}${esc(c.subject)}${att ? " 📎" : ""}</span>
          <span class="ml-snippet">${c.writing.length && !last ? "✍️ writing…" : last ? esc((last.sender_slug === "user" ? "You: " : "") + last.body.replace(/\s+/g, " ").slice(0, 90)) : ""}</span></span>
        ${c.unread ? `<span class="ml-dot" aria-label="unread"></span>` : ""}</button>`;
    },
    emptyPane() {
      return `<div class="ml-blank"><div class="ml-blank-ico">✉</div><p>Pick a conversation, or write a new letter.</p>
        <p class="ml-muted">Mail is for what doesn't fit in a text: they answer in their own time, and the chat remembers.</p></div>`;
    },

    readView(c) {
      const ch = this.chatOf(c.thread_id);
      const n = c.letters.length;
      const letters = c.letters.map((l, i) => i >= n - 2 || this.expanded.has(l.id) ? this.letter(c, l) : this.folded(l)).join("");
      return `<header class="ml-read-head">
          <button type="button" class="ml-btn ml-back ml-keep" data-act="back" aria-label="Back to the inbox">←</button>
          <div class="ml-read-title"><h2>${esc(c.subject)}</h2><span class="ml-muted">with ${esc(this.them(c).map((p) => p.name).join(", "))}${ch ? ` · 💬 ${esc(ch.title)}` : ""}</span></div>
          <div class="ml-tools">
            <button type="button" class="ml-icon ${c.starred ? "is-on" : ""}" data-act="star" title="${c.starred ? "Unstar" : "Star"}">★</button>
            <button type="button" class="ml-icon" data-act="forward" title="Forward to the chat">↪</button>
            <button type="button" class="ml-icon" data-act="delete" title="Delete">🗑</button></div></header>
        <div class="ml-letters">${letters}
          ${c.writing.length ? `<div class="ml-writing">✍️ ${esc(c.writing.join(", "))} ${c.writing.length > 1 ? "are" : "is"} writing back… <button type="button" class="ml-link" data-act="now">Don't wait</button></div>` : ""}</div>
        ${this.replyBox(c)}`;
    },
    folded(l) {
      const p = this.who(l.sender_slug);
      return `<button type="button" class="ml-folded" data-act="unfold" data-id="${esc(l.id)}">${this.avatar(p, "ml-av-sm")}<b>${esc(l.sender)}</b>
        <span>${esc(l.body.replace(/\s+/g, " ").slice(0, 80))}</span><span class="ml-time">${esc(when(l.at, l.ts))}</span></button>`;
    },
    letter(c, l) {
      const p = this.who(l.sender_slug), mine = l.sender_slug === "user";
      const to = mine ? (l.to || []).map((s) => this.who(s).name).join(", ") || "them" : "you";
      return `<article class="ml-letter ${mine ? "is-mine" : ""}">
        <header>${this.avatar(p)}<div><b>${esc(mine ? "You" : l.sender)}</b><span class="ml-muted"> to ${esc(to)}</span></div><span class="ml-time">${esc(longWhen(l.ts) || l.at)}</span></header>
        <div class="ml-body">${esc(l.body)}</div>
        ${l.attachments.length ? `<div class="ml-atts">${l.attachments.map((a, i) => this.attachment(c, l, a, i)).join("")}</div>` : ""}</article>`;
    },
    attachment(c, l, a, i) {
      if (a.kind === "photo") {
        if (a.url) return `<img class="ml-photo" src="${esc(a.url)}" alt="${esc(a.prompt || "photo")}" loading="lazy" onclick="TG.viewImage?.(this.src)">`;
        return `<div class="ml-photo-wait"><span>📷 ${esc(a.prompt)}</span><button type="button" class="ml-btn" data-act="draw" data-letter="${esc(l.id)}" data-i="${i}">Draw it (1 picture)</button></div>`;
      }
      return `<details class="ml-file"><summary>📄 ${esc(a.name)}</summary><pre>${esc(a.content)}</pre></details>`;
    },

    attachRow() {
      return `${this.attach.length ? `<div class="ml-atts ml-atts-out">${this.attach.map((a, i) => `<span class="ml-att-chip">${a.kind === "photo" ? `<img src="${esc(a.url)}" alt="">` : a.kind === "doc" ? "🗂" : "📄"} ${esc(a.name || a.caption || "photo")}
          <button type="button" class="ml-x" data-act="unattach" data-i="${i}" aria-label="Remove">×</button></span>`).join("")}</div>` : ""}
        ${this.sources ? `<div class="ml-sources">${this.sources.length ? this.sources.map((s, i) => `<button type="button" class="ml-source" data-act="pick" data-i="${i}">${s.kind === "photo" ? `<img src="${esc(s.url)}" alt="">` : s.kind === "doc" ? "🗂" : "📄"}<span>${esc(s.name || s.caption || "photo")}</span>${s.sender ? `<small>${esc(s.sender)}</small>` : ""}</button>`).join("") : `<p class="ml-muted">Nothing shared in this chat yet.</p>`}</div>` : ""}`;
    },
    tools() {
      return `<div class="ml-compose-tools">
        <label class="ml-btn ml-keep" title="Attach a photo or a text file">📎 Upload<input type="file" id="mailFile" accept="image/*,.txt,.md,.csv,.json" hidden></label>
        <button type="button" class="ml-btn" data-act="sources" title="Photos, files and documents from this chat">🗂 From the chat</button>
        <button type="button" class="ml-btn" data-act="write" title="Type a rough draft (or nothing) and Bulba writes a proper letter">✍️ Write for me</button>
        <span class="ml-grow"></span>
        <button type="button" class="ml-btn ml-primary" data-act="${this.view === "new" ? "send-new" : "send"}">${this.busy === "send" ? "Sending…" : "Send"}</button></div>`;
    },
    replyBox(c) {
      return `<div class="ml-reply">
        <textarea class="ml-input" data-draft="reply" rows="4" placeholder="Write back…">${esc(this.draft.reply || "")}</textarea>
        ${this.attachRow()}${this.tools()}
        ${this.busy && this.busy !== "send" ? `<p class="ml-muted ml-status">${esc({write: "Bulba is writing…", now: "They're writing back…", draw: "Drawing…", sources: "Looking through the chat…", upload: "Uploading…"}[this.busy] || "…")}</p>` : ""}</div>`;
    },

    composeView() {
      const chats = this.data.chats;
      if (!chats.length) return `<p class="ml-empty">Start a TeleChat conversation first: every letter goes to someone from a chat.</p>`;
      const d = this.draft, ch = this.chatOf(d.thread) || chats[0]; d.thread = ch.id;
      const to = d.to?.length ? d.to : ch.members.slice(0, 1).map((m) => m.slug);
      return `<header class="ml-read-head"><button type="button" class="ml-btn ml-back ml-keep" data-act="back" aria-label="Back">←</button><div class="ml-read-title"><h2>New letter</h2></div></header>
        <div class="ml-form">
          <label class="ml-field">Chat <span class="ml-muted">(the letter belongs to this chat's story)</span>
            <select id="mailToChat" class="ml-select">${chats.map((c) => `<option value="${c.id}" ${c.id === ch.id ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select></label>
          ${ch.members.length > 1 ? `<div class="ml-field">To <div class="ml-to">${ch.members.map((m) => `<button type="button" class="ml-chip ${to.includes(m.slug) ? "is-on" : ""}" data-act="to" data-slug="${esc(m.slug)}">${esc(m.name)}</button>`).join("")}</div></div>`
            : `<div class="ml-field">To <span class="ml-to-one">${this.avatar(ch.members[0], "ml-av-sm")} ${esc(ch.members[0]?.name || "")}</span></div>`}
          <label class="ml-field">Subject<input class="ml-input" data-draft="subject" maxlength="200" value="${esc(d.subject || "")}"></label>
          <textarea class="ml-input ml-big" data-draft="body" rows="10" placeholder="Dear…">${esc(d.body || "")}</textarea>
          ${this.attachRow()}
          <label class="ml-check"><input type="checkbox" id="mailAsk" ${d.noReply ? "" : "checked"}> They write back (in their own time)</label>
          ${this.tools()}
          ${this.busy && this.busy !== "send" ? `<p class="ml-muted ml-status">${esc({write: "Bulba is writing…", sources: "Looking through the chat…", upload: "Uploading…"}[this.busy] || "…")}</p>` : ""}</div>`;
    },

    settingsView() {
      return `<header class="ml-read-head"><button type="button" class="ml-btn ml-back ml-keep" data-act="back" aria-label="Back">←</button><div class="ml-read-title"><h2>Letters on their own</h2>
          <span class="ml-muted">When a chat goes quiet after something happened (or after an episode), someone in it may write you a letter. At most ${this.data.cap} a day across all chats; today: ${this.data.today}.</span></div></header>
        <div class="ml-form">${this.data.chats.map((c) => `<label class="ml-check ml-chat-row"><input type="checkbox" data-act="live" data-id="${c.id}" ${c.live ? "checked" : ""}>
          <span>${esc(c.title)}</span><span class="ml-muted">${esc(c.members.map((m) => m.name).join(", "))}</span></label>`).join("") || `<p class="ml-muted">No chats yet.</p>`}
          <p class="ml-muted">Separately, in any chat they can promise an email ("I'll send you the details") and it arrives here.</p></div>`;
    },

    threadNow() {return this.view === "new" ? this.draft.thread : this.conv(this.open)?.thread_id;},

    async run(busy, body, after) {
      if (this.busy) return;
      this.busy = busy; this.error = ""; this.render();
      try {const res = await call(body); if (res.mail) this.data = res; await after?.(res);}
      catch (err) {this.error = err.message;}
      this.busy = ""; this.render();
    },

    async act(act, el) {
      const c = this.conv(this.open);
      if (act === "filter") {this.filter = el.dataset.v; return this.render();}
      if (act === "new") {this.view = "new"; this.settings = false; this.draft = {thread: this.chat || this.data.chats[0]?.id}; this.attach = []; this.sources = null; return this.render();}
      if (act === "settings") {this.settings = true; return this.render();}
      if (act === "back") {this.view = "list"; this.settings = false; this.sources = null; return this.render();}
      if (act === "open") {
        const id = +el.dataset.id;
        if (this.open !== id) {this.draft = {}; this.attach = []; this.sources = null; this.expanded.clear();}
        this.open = id; this.view = "read"; this.settings = false; this._scroll = true; this.render();
        if (this.conv(id)?.unread) {try {this.data = await call({action: "read", id}); this.render(); this.badge();} catch (_) { /* stays unread */ }}
        return;
      }
      if (act === "unfold") {this.expanded.add(el.dataset.id); return this.render();}
      if (act === "to") {const s = el.dataset.slug, to = new Set(this.draft.to?.length ? this.draft.to : [this.chatOf(this.draft.thread)?.members[0]?.slug]); to.has(s) && to.size > 1 ? to.delete(s) : to.add(s); this.draft.to = [...to]; return this.render();}
      if (act === "unattach") {this.attach.splice(+el.dataset.i, 1); return this.render();}
      if (act === "pick") {const s = this.sources[+el.dataset.i]; if (s && this.attach.length < 6) this.attach.push(s); this.sources = null; return this.render();}
      if (act === "sources") {
        if (this.sources) {this.sources = null; return this.render();}
        return this.run("sources", {action: "sources", thread_id: this.threadNow()}, (r) => {this.sources = r.sources;});
      }
      if (act === "live") return this.run("live", {action: "live", thread_id: +el.dataset.id, on: el.checked});
      if (act === "write") {
        const hint = this.view === "new" ? this.draft.body || this.draft.subject || "" : this.draft.reply || "";
        return this.run("write", {action: "write_for_me", ...(this.view === "new" ? {thread_id: this.draft.thread} : {id: this.open}), hint}, (r) => {
          if (this.view === "new") {this.draft.body = r.body; if (!this.draft.subject) this.draft.subject = r.subject;} else this.draft.reply = r.body;
        });
      }
      if (act === "send-new") {
        const d = this.draft;
        const to = d.to?.length ? d.to : [this.chatOf(d.thread)?.members[0]?.slug];
        const ask = document.getElementById("mailAsk")?.checked !== false;
        return this.run("send", {action: "compose", thread_id: d.thread, to, subject: d.subject || "", body: d.body || "", attachments: this.attach, ask_reply: ask}, (r) => {
          this.draft = {}; this.attach = []; this.sources = null; this.open = r.open; this.view = "read"; this._scroll = true;
        });
      }
      if (!c) return;
      if (act === "send") return this.run("send", {action: "reply", id: c.id, body: this.draft.reply || "", attachments: this.attach}, () => {this.draft = {}; this.attach = []; this.sources = null; this._scroll = true;});
      if (act === "now") return this.run("now", {action: "reply_now", id: c.id}, () => {this._scroll = true; this.badge();});
      if (act === "star") return this.run("star", {action: "star", id: c.id, on: !c.starred});
      if (act === "draw") return this.run("draw", {action: "draw", id: c.id, letter: el.dataset.letter, index: +el.dataset.i});
      if (act === "forward") {
        if (!confirm("Share this conversation in the chat, as a file?")) return;
        return this.run("forward", {action: "forward", id: c.id}, () => {this.toast("Forwarded to the chat.");});
      }
      if (act === "delete") {
        if (!confirm("Delete this conversation? It's gone for good (whoever read it still remembers).")) return;
        return this.run("delete", {action: "delete", id: c.id}, () => {this.open = null; this.view = "list";});
      }
    },

    async upload(input) {
      const f = input.files?.[0]; input.value = "";
      if (!f) return;
      if (this.attach.length >= 6) {this.error = "Up to 6 attachments."; return this.render();}
      if (!f.type.startsWith("image/")) {  // a text file goes in as text
        if (f.size > 200000) {this.error = "That file is too big to attach (text files up to 200 KB)."; return this.render();}
        this.attach.push({kind: "file", name: f.name, content: await f.text()});
        return this.render();
      }
      this.busy = "upload"; this.render();
      try {
        const fd = new FormData(); fd.append("kind", "image"); fd.append("file", f);
        const r = await fetch(TG_CFG.api, {method: "POST", headers: {"X-CSRFToken": TG_CFG.csrf}, body: fd});
        const res = await r.json();
        if (!r.ok || !res.url) throw new Error(res.error || "The picture didn't upload.");
        this.attach.push({kind: "photo", url: res.url, caption: f.name});
      } catch (err) {this.error = err.message;}
      this.busy = ""; this.render();
    },
    badge() {
      const b = document.getElementById("mailDockBadge"); if (!b || !this.data) return;
      b.style.display = this.data.unread ? "inline-flex" : "none"; b.textContent = this.data.unread;
    },
    toast(msg) {const el = document.getElementById("screenAppStatus"); if (!el) return; el.hidden = false; el.textContent = msg; clearTimeout(this._t); this._t = setTimeout(() => {el.hidden = true;}, 5000);},
    openConversation(id) {this.open = +id; this.view = "read"; this._scroll = true; TG.switchApp("mail");},
  };
  window.MAIL = MAIL;
  window.addEventListener("screen-app-changed", (e) => {if (e.detail?.app === "mail") MAIL.init();});
})();
