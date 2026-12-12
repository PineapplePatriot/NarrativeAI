/* ✉️ Mail: an email client across every chat. Each conversation belongs to one chat (its world), shown as a label. */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const store = {get(k) {try {return localStorage.getItem(k);} catch (_) {return null;}}, set(k, v) {try {localStorage.setItem(k, v);} catch (_) { /* this visit only */ }}};
  const DOMAIN = "telechat.mail";  // (not a real domain: the addresses only live here)
  const LABELS = ["#7cc3e3", "#e8c48a", "#e0b0da", "#9db4f5", "#a3d9a5", "#f0a6a6", "#c4a6f5", "#9ccbe8"];

  async function call(body) {
    const r = await fetch(TG_CFG.mail_api, body ? {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)} : {});
    let data; try {data = await r.json();} catch (_) {throw new Error("Mail didn't answer. Try again.");}
    if (!r.ok) throw new Error(data.error || "Something went wrong.");
    return data;
  }
  function when(iso, ts) {
    const d = ts ? new Date(ts * 1000) : new Date(iso);
    if (Number.isNaN(+d)) return "";
    const now = new Date();
    if (now.toDateString() === d.toDateString()) return d.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    return d.toLocaleDateString([], now.getFullYear() === d.getFullYear() ? {day: "numeric", month: "short"} : {day: "numeric", month: "short", year: "numeric"});
  }
  function longWhen(ts, iso) {
    const d = ts ? new Date(ts * 1000) : new Date(iso);
    return Number.isNaN(+d) ? "" : d.toLocaleString([], {weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"});
  }
  const FOLDERS = [["inbox", "Inbox", "M3 13h5l1 3h6l1-3h5 M3 13l3-8h12l3 8v6H3z"], ["starred", "Starred", "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"],
    ["sent", "Sent", "M3 11l18-8-8 18-2-8z M11 13l10-10"], ["all", "All mail", "M3 5h18v14H3z M3 6l9 7 9-7"]];
  const icon = (d, n = 17) => `<svg aria-hidden="true" width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"><path d="${d}"/></svg>`;

  const MAIL = {
    data: null, open: null, view: "list", folder: store.get("mail-folder") || "inbox", chat: +store.get("mail-chat") || 0, q: "",
    busy: "", error: "", draft: {}, attach: [], sources: null, expanded: new Set(), settings: false, replying: false,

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
        root.addEventListener("input", (e) => {
          if (e.target.dataset.draft) this.draft[e.target.dataset.draft] = e.target.value;
          if (e.target.id === "mailSearch") {this.q = e.target.value; this.renderList();}
        });
        root.addEventListener("keydown", (e) => {if (e.target.id === "mailSearch" && e.key === "Escape") {this.q = ""; e.target.value = ""; this.renderList();}});
        root.addEventListener("change", (e) => {
          if (e.target.id === "mailFile") this.upload(e.target);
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
      if (slug === "user") return {...this.data.me, slug: "user"};
      for (const c of this.data.chats) {const m = c.members.find((x) => x.slug === slug); if (m) return m;}
      return {name: "Someone", avatar: "", slug};
    },
    addr(p) {
      const base = String(p?.handle || p?.name || "someone").replace(/^@/, "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9._-]+/g, ".").replace(/^\.+|\.+$/g, "") || "someone";
      return base + "@" + DOMAIN;
    },
    avatar(p, cls = "") {
      return p?.avatar ? `<img class="ml-av ${cls}" src="${esc(p.avatar)}" alt="">` : `<span class="ml-av ml-av-letter ${cls}" aria-hidden="true">${esc((p?.name || "?").trim()[0] || "?")}</span>`;
    },
    them(c) {  // who the conversation is with
      const ch = this.chatOf(c.thread_id);
      const slugs = c.to.length ? c.to : (ch?.members || []).map((m) => m.slug);
      return slugs.map((s) => this.who(s));
    },
    labelColor(id) {const i = (this.data?.chats || []).findIndex((c) => c.id === id); return LABELS[(i < 0 ? 0 : i) % LABELS.length];},
    label(id) {const ch = this.chatOf(id); return ch ? `<span class="ml-label" style="--lb:${this.labelColor(id)}">${esc(ch.title)}</span>` : "";},

    /* which conversations a folder shows */
    inFolder(c, f) {
      const theirs = c.letters.some((l) => l.sender_slug !== "user") || c.writing.length;
      if (f === "inbox") return theirs;
      if (f === "starred") return c.starred;
      if (f === "sent") return c.letters.some((l) => l.sender_slug === "user");
      return true;
    },
    listed() {
      const q = this.q.trim().toLowerCase();
      let items = this.data.mail.filter((c) => this.inFolder(c, this.folder) && (!this.chat || c.thread_id === this.chat));
      if (q) items = items.filter((c) => [c.subject, ...c.letters.map((l) => l.sender + " " + l.body), ...this.them(c).map((p) => p.name)].join(" ").toLowerCase().includes(q));
      const last = (c) => {const ls = this.folder === "sent" ? c.letters.filter((l) => l.sender_slug === "user") : c.letters; return (ls[ls.length - 1] || {}).ts || 0;};
      return items.sort((a, b) => last(b) - last(a));
    },
    count(f) {return this.data.mail.filter((c) => this.inFolder(c, f) && (f !== "inbox" || c.unread)).reduce((s, c) => s + (f === "inbox" ? c.unread : 1), 0);},

    render() {
      const root = this.root(); if (!root) return;
      if (!this.data) {root.innerHTML = `<div class="ml-shell"><p class="ml-empty">${esc(this.error || "Opening your mail…")}</p></div>`; return;}
      const reading = this.view === "read" && this.conv(this.open), composing = this.view === "new";
      const keep = root.querySelector(".ml-rows")?.scrollTop || 0;
      root.innerHTML = `${OS.head("mail", {sub: "Email with the people from your chats. They answer in their own time, and the chat remembers."})}
        <div class="ml-shell ${reading || composing || this.settings ? "is-reading" : ""}">
          <nav class="ml-nav" aria-label="Mail folders">${this.navView()}</nav>
          <section class="ml-list" aria-label="Messages">${this.listView()}</section>
          <section class="ml-pane" aria-label="${composing ? "New message" : "Message"}">${this.error ? `<div class="ml-alert" role="alert">${esc(this.error)}</div>` : ""}
            ${this.settings ? this.settingsView() : composing ? this.composeView() : reading ? this.readView(reading) : this.emptyPane()}</section></div>`;
      if (this.busy) root.querySelectorAll(".ml-pane button, .ml-pane textarea, .ml-pane input").forEach((el) => {if (!el.closest(".ml-keep")) el.disabled = true;});
      const rows = root.querySelector(".ml-rows"); if (rows) rows.scrollTop = keep;
      const box = root.querySelector(".ml-letters"); if (box && this._scroll) {box.querySelector(".ml-letter:last-of-type")?.scrollIntoView({block: "nearest"}); this._scroll = false;}
      if (this._focus) {root.querySelector(this._focus)?.focus(); this._focus = null;}
    },
    renderList() {  // while searching: only the list, so the search box keeps its caret
      const box = this.root()?.querySelector(".ml-rows"); if (box) box.innerHTML = this.rowsView();
    },

    navView() {
      const chats = this.data.chats;
      return `<button type="button" class="ml-compose" data-act="new">${icon("M4 20h4L19 9l-4-4L4 16z M14 6l4 4")} Compose</button>
        <div class="ml-folders">${FOLDERS.map(([id, name, d]) => {const n = id === "inbox" || id === "starred" ? this.count(id) : 0;
          return `<button type="button" class="ml-folder ${this.folder === id && !this.chat ? "is-on" : ""}" data-act="folder" data-v="${id}" ${this.folder === id && !this.chat ? 'aria-current="true"' : ""}>${icon(d)}<span>${name}</span>${n ? `<b>${n}</b>` : ""}</button>`;}).join("")}</div>
        ${chats.length ? `<div class="ml-nav-sub">Chats</div><div class="ml-folders ml-chats">${chats.map((c) => {
          const n = this.data.mail.filter((m) => m.thread_id === c.id).reduce((s, m) => s + m.unread, 0);
          return `<button type="button" class="ml-folder ${this.chat === c.id ? "is-on" : ""}" data-act="chat" data-id="${c.id}" title="${esc(c.members.map((m) => m.name).join(", "))}"><span class="ml-dot-lb" style="--lb:${this.labelColor(c.id)}"></span><span>${esc(c.title)}</span>${n ? `<b>${n}</b>` : ""}</button>`;}).join("")}</div>` : ""}
        <button type="button" class="ml-link ml-settings-link" data-act="settings">${icon("M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M19 12l2-1-1-3-2 .3-1.4-1.4.3-2-3-1-1 2h-2l-1-2-3 1 .3 2L6 7.3 4 7 3 10l2 1v2l-2 1 1 3 2-.3 1.4 1.4-.3 2 3 1 1-2h2l1 2 3-1-.3-2 1.4-1.4 2 .3 1-3-2-1z", 15)} Emails on their own</button>`;
    },
    listView() {
      const title = this.chat ? (this.chatOf(this.chat)?.title || "Chat") : FOLDERS.find((f) => f[0] === this.folder)?.[1] || "Inbox";
      return `<div class="ml-list-head"><h2>${esc(title)}</h2>
          <label class="ml-search">${icon("M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14z M20 20l-4-4", 15)}<input id="mailSearch" type="search" placeholder="Search mail" value="${esc(this.q)}" aria-label="Search mail" autocomplete="off"></label>
          <button type="button" class="ml-icon" data-act="refresh" title="Check for new mail" aria-label="Check for new mail">${icon("M20 11a8 8 0 1 0-2.3 5.7 M20 4v7h-7", 16)}</button></div>
        <div class="ml-rows">${this.rowsView()}</div>`;
    },
    rowsView() {
      const items = this.listed();
      if (!items.length) return `<p class="ml-empty">${this.q ? "Nothing matches." : !this.data.mail.length ? "No mail yet. Write to someone, or wait: they email when there's something to say." : this.folder === "starred" ? "Nothing starred." : this.folder === "sent" ? "Nothing sent yet." : "Nothing here."}</p>`;
      return items.map((c) => this.row(c)).join("");
    },
    row(c) {
      const last = c.letters[c.letters.length - 1];
      const people = this.them(c), sent = this.folder === "sent";
      const names = sent ? "To: " + people.map((p) => p.name).join(", ") : [...new Set(c.letters.map((l) => l.sender_slug === "user" ? "me" : l.sender))].join(", ") || people.map((p) => p.name).join(", ");
      const att = c.letters.some((l) => l.attachments.length);
      const snippet = c.writing.length && !last ? "writing…" : last ? last.body.replace(/\s+/g, " ").slice(0, 140) : "";
      return `<div class="ml-row ${c.unread ? "is-unread" : ""} ${this.open === c.id && this.view === "read" ? "is-open" : ""}">
        <button type="button" class="ml-star ${c.starred ? "is-on" : ""}" data-act="star-row" data-id="${c.id}" aria-label="${c.starred ? "Unstar" : "Star"}" aria-pressed="${c.starred}">${c.starred ? "★" : "☆"}</button>
        <button type="button" class="ml-row-open" data-act="open" data-id="${c.id}">
          <span class="ml-row-top"><b>${esc(names)}</b>${c.letters.length > 1 ? `<span class="ml-n">${c.letters.length}</span>` : ""}<span class="ml-time">${last ? esc(when(last.at, last.ts)) : ""}</span></span>
          <span class="ml-row-line"><span class="ml-subject">${esc(c.subject || "(no subject)")}</span><span class="ml-snippet"> — ${esc(snippet)}</span></span>
          <span class="ml-row-tags">${this.chat ? "" : this.label(c.thread_id)}${att ? `<span class="ml-clip" title="Has attachments">${icon("M20 12l-8 8a5 5 0 0 1-7-7l9-9a3 3 0 0 1 4 4l-9 9a1 1 0 0 1-1-1l8-8", 13)}</span>` : ""}${c.writing.length ? `<span class="ml-writing-tag">✍️ ${esc(c.writing.join(", "))} writing</span>` : ""}</span>
        </button></div>`;
    },
    emptyPane() {
      const n = this.count("inbox");
      return `<div class="ml-blank">${icon("M3 5h18v14H3z M3 6l9 7 9-7", 40)}<p>${n ? `${n} unread` : "You're all caught up."}</p>
        <p class="ml-muted">Pick a message, or compose a new one. Characters email when there's something that doesn't fit in a text.</p></div>`;
    },

    readView(c) {
      const n = c.letters.length;
      const letters = c.letters.map((l, i) => i === n - 1 || this.expanded.has(l.id) || (l.sender_slug !== "user" && !l.read) ? this.letter(c, l, i === n - 1) : this.folded(l)).join("");
      return `<header class="ml-read-head">
          <button type="button" class="ml-btn ml-back ml-keep" data-act="back" aria-label="Back to the list">←</button>
          <div class="ml-read-title"><h2>${esc(c.subject || "(no subject)")}</h2><div>${this.label(c.thread_id)}</div></div>
          <div class="ml-tools">
            <button type="button" class="ml-icon ${c.starred ? "is-on" : ""}" data-act="star" title="${c.starred ? "Unstar" : "Star"}" aria-pressed="${c.starred}">${c.starred ? "★" : "☆"}</button>
            <button type="button" class="ml-icon" data-act="forward" title="Share the whole conversation in the chat, as a file" aria-label="Share in the chat">${icon("M15 5l6 6-6 6 M21 11H9a6 6 0 0 0-6 6v2", 16)}</button>
            <button type="button" class="ml-icon" data-act="delete" title="Delete" aria-label="Delete">${icon("M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13", 16)}</button></div></header>
        <div class="ml-letters">${letters}
          ${c.writing.length ? `<div class="ml-writing">✍️ ${esc(c.writing.join(", "))} ${c.writing.length > 1 ? "are" : "is"} writing back… <button type="button" class="ml-link" data-act="now">Don't wait</button></div>` : ""}
          ${this.replying ? this.replyBox(c) : `<div class="ml-reply-acts"><button type="button" class="ml-btn" data-act="reply">${icon("M9 14L4 9l5-5 M4 9h11a5 5 0 0 1 5 5v5", 15)} Reply${this.them(c).length > 1 ? " all" : ""}</button></div>`}</div>`;
    },
    folded(l) {
      const p = this.who(l.sender_slug);
      return `<button type="button" class="ml-folded" data-act="unfold" data-id="${esc(l.id)}">${this.avatar(p, "ml-av-sm")}<b>${esc(l.sender_slug === "user" ? "me" : l.sender)}</b>
        <span>${esc(l.body.replace(/\s+/g, " ").slice(0, 100))}</span><span class="ml-time">${esc(when(l.at, l.ts))}</span></button>`;
    },
    letter(c, l, last) {
      const p = this.who(l.sender_slug), mine = l.sender_slug === "user";
      const to = mine ? (l.to || []).map((s) => this.who(s)) : [{...this.data.me, slug: "user"}];
      const toText = mine ? to.map((x) => x.name).join(", ") || "them" : "me";
      return `<article class="ml-letter ${mine ? "is-mine" : ""}">
        <header>${this.avatar(p)}<div class="ml-from"><span><b>${esc(mine ? this.data.me.name : l.sender)}</b> <span class="ml-addr">&lt;${esc(this.addr(p))}&gt;</span></span>
            <details class="ml-to-line"><summary>to ${esc(toText)}</summary><dl><dt>from</dt><dd>${esc(mine ? this.data.me.name : l.sender)} &lt;${esc(this.addr(p))}&gt;</dd>
              <dt>to</dt><dd>${to.map((x) => `${esc(x.name)} &lt;${esc(this.addr(x))}&gt;`).join(", ")}</dd><dt>date</dt><dd>${esc(longWhen(l.ts, l.at))}</dd>
              <dt>subject</dt><dd>${esc(c.subject)}</dd>${this.chatOf(c.thread_id) ? `<dt>chat</dt><dd>${esc(this.chatOf(c.thread_id).title)}</dd>` : ""}</dl></details></div>
          <span class="ml-time" title="${esc(longWhen(l.ts, l.at))}">${esc(when(l.at, l.ts))}</span>
          ${last && !this.replying ? `<button type="button" class="ml-icon" data-act="reply" title="Reply" aria-label="Reply">${icon("M9 14L4 9l5-5 M4 9h11a5 5 0 0 1 5 5v5", 16)}</button>` : ""}</header>
        <div class="ml-body">${esc(l.body)}</div>
        ${l.attachments.length ? `<div class="ml-atts"><div class="ml-atts-head">${l.attachments.length} ${l.attachments.length === 1 ? "attachment" : "attachments"}</div>${l.attachments.map((a, i) => this.attachment(c, l, a, i)).join("")}</div>` : ""}</article>`;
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
      const isNew = this.view === "new";
      return `<div class="ml-compose-tools">
        <button type="button" class="ml-btn ml-primary" data-act="${isNew ? "send-new" : "send"}">${this.busy === "send" ? "Sending…" : "Send"}</button>
        <label class="ml-icon ml-keep" title="Attach a photo or a text file" aria-label="Attach a file">${icon("M20 12l-8 8a5 5 0 0 1-7-7l9-9a3 3 0 0 1 4 4l-9 9a1 1 0 0 1-1-1l8-8", 17)}<input type="file" id="mailFile" accept="image/*,.txt,.md,.csv,.json" hidden></label>
        <button type="button" class="ml-icon" data-act="sources" title="Attach photos, files and documents from this chat" aria-label="Attach from the chat">${icon("M3 6V4h7l2 3h9v13H3V6z", 17)}</button>
        <button type="button" class="ml-btn" data-act="write" title="Type a rough draft (or nothing) and Penafora writes a proper email">✍️ Write for me</button>
        <span class="ml-grow"></span>
        <button type="button" class="ml-icon" data-act="discard" title="Discard" aria-label="Discard draft">${icon("M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13", 16)}</button></div>
        ${this.busy && this.busy !== "send" ? `<p class="ml-muted ml-status">${esc({write: "Penafora is writing…", now: "They're writing back…", draw: "Drawing…", sources: "Looking through the chat…", upload: "Uploading…"}[this.busy] || "…")}</p>` : ""}`;
    },
    replyBox(c) {
      const to = this.them(c);
      return `<div class="ml-reply">
        <div class="ml-reply-to">${icon("M9 14L4 9l5-5 M4 9h11a5 5 0 0 1 5 5v5", 15)} ${to.map((p) => `<span class="ml-to-chip">${this.avatar(p, "ml-av-xs")}${esc(p.name)} <span class="ml-addr">&lt;${esc(this.addr(p))}&gt;</span></span>`).join("")}</div>
        <textarea class="ml-input ml-big" id="mailReply" data-draft="reply" rows="6" aria-label="Your reply">${esc(this.draft.reply || "")}</textarea>
        ${this.attachRow()}${this.tools()}</div>`;
    },

    composeView() {
      const chats = this.data.chats;
      if (!chats.length) return `<p class="ml-empty">Start a TeleChat conversation first: every email goes to someone from a chat.</p>`;
      const d = this.draft, ch = this.chatOf(d.thread) || chats[0]; d.thread = ch.id;
      const to = d.to?.length ? d.to : ch.members.slice(0, 1).map((m) => m.slug);
      return `<header class="ml-read-head ml-compose-head"><button type="button" class="ml-btn ml-back ml-keep" data-act="back" aria-label="Back">←</button><div class="ml-read-title"><h2>New message</h2></div>
          <button type="button" class="ml-icon ml-keep" data-act="discard" aria-label="Close">✕</button></header>
        <div class="ml-form">
          <div class="ml-field-row"><span class="ml-field-name">From</span><span class="ml-to-one">${esc(this.data.me.name)} <span class="ml-addr">&lt;${esc(this.addr(this.data.me))}&gt;</span></span></div>
          <div class="ml-field-row"><span class="ml-field-name">To</span><div class="ml-to">${ch.members.map((m) => `<button type="button" class="ml-to-chip ${to.includes(m.slug) ? "is-on" : ""}" data-act="to" data-slug="${esc(m.slug)}" aria-pressed="${to.includes(m.slug)}">${this.avatar(m, "ml-av-xs")}${esc(m.name)} <span class="ml-addr">&lt;${esc(this.addr(m))}&gt;</span></button>`).join("")}</div></div>
          ${chats.length > 1 ? `<label class="ml-field-row"><span class="ml-field-name">Chat</span><select id="mailToChat" class="ml-select" title="The email belongs to this chat's story">${chats.map((c) => `<option value="${c.id}" ${c.id === ch.id ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select></label>` : ""}
          <label class="ml-field-row"><span class="ml-field-name">Subject</span><input class="ml-input ml-plain" id="mailSubject" data-draft="subject" maxlength="200" value="${esc(d.subject || "")}"></label>
          <textarea class="ml-input ml-big ml-plain" data-draft="body" rows="12" aria-label="Message">${esc(d.body || "")}</textarea>
          ${this.attachRow()}
          <label class="ml-check"><input type="checkbox" id="mailAsk" ${d.noReply ? "" : "checked"}> They write back (in their own time)</label>
          ${this.tools()}</div>`;
    },

    settingsView() {
      return `<header class="ml-read-head"><button type="button" class="ml-btn ml-back ml-keep" data-act="back" aria-label="Back">←</button><div class="ml-read-title"><h2>Emails on their own</h2>
          <span class="ml-muted">When a chat goes quiet after something happened (or after an episode), someone in it may email you. At most ${this.data.cap} a day across all chats; today: ${this.data.today}.</span></div></header>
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
      if (act === "folder") {this.folder = el.dataset.v; this.chat = 0; store.set("mail-folder", this.folder); store.set("mail-chat", "0"); if (this.view !== "new") this.view = "list"; this.settings = false; return this.render();}
      if (act === "chat") {this.chat = +el.dataset.id; this.folder = "all"; store.set("mail-chat", String(this.chat)); if (this.view !== "new") this.view = "list"; this.settings = false; return this.render();}
      if (act === "refresh") return this.run("refresh", null).then(() => this.badge());
      if (act === "new") {this.view = "new"; this.settings = false; this.draft = {thread: this.chat || this.data.chats[0]?.id}; this.attach = []; this.sources = null; this._focus = "#mailSubject"; return this.render();}
      if (act === "settings") {this.settings = true; return this.render();}
      if (act === "back") {this.view = "list"; this.settings = false; this.sources = null; this.replying = false; return this.render();}
      if (act === "discard") {
        const typed = this.view === "new" ? (this.draft.body || this.draft.subject) : this.draft.reply;
        if (typed && !confirm("Discard this draft?")) return;
        this.draft = {}; this.attach = []; this.sources = null; this.replying = false;
        if (this.view === "new") this.view = c ? "read" : "list";
        return this.render();
      }
      if (act === "open") {
        const id = +el.dataset.id;
        if (this.open !== id) {this.draft = {}; this.attach = []; this.sources = null; this.expanded.clear(); this.replying = false;}
        this.open = id; this.view = "read"; this.settings = false; this._scroll = true; this.render();
        if (this.conv(id)?.unread) {try {this.data = await call({action: "read", id}); this.render(); this.badge();} catch (_) { /* stays unread */ }}
        return;
      }
      if (act === "star-row") {const x = this.conv(+el.dataset.id); if (x) return this.run("star", {action: "star", id: x.id, on: !x.starred});}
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
          this.draft = {}; this.attach = []; this.sources = null; this.open = r.open; this.view = "read"; this._scroll = true; this.replying = false;
        });
      }
      if (!c) return;
      if (act === "reply") {this.replying = true; this._focus = "#mailReply"; this.render(); return this.root()?.querySelector(".ml-reply")?.scrollIntoView({block: "nearest"});}
      if (act === "send") return this.run("send", {action: "reply", id: c.id, body: this.draft.reply || "", attachments: this.attach}, () => {this.draft = {}; this.attach = []; this.sources = null; this._scroll = true; this.replying = false;});
      if (act === "now") return this.run("now", {action: "reply_now", id: c.id}, () => {this._scroll = true; this.badge();});
      if (act === "star") return this.run("star", {action: "star", id: c.id, on: !c.starred});
      if (act === "draw") return this.run("draw", {action: "draw", id: c.id, letter: el.dataset.letter, index: +el.dataset.i});
      if (act === "forward") {
        if (!confirm("Share this whole conversation in the chat, as a file?")) return;
        return this.run("forward", {action: "forward", id: c.id}, () => {this.toast("Shared in the chat.");});
      }
      if (act === "delete") {
        if (!confirm("Delete this conversation? It's gone for good (whoever read it still remembers).")) return;
        return this.run("delete", {action: "delete", id: c.id}, () => {this.open = null; this.view = "list"; this.replying = false;});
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
    openConversation(id) {this.open = +id; this.view = "read"; this._scroll = true; this.replying = false; TG.switchApp("mail");},
  };
  window.MAIL = MAIL;
  window.addEventListener("screen-app-changed", (e) => {if (e.detail?.app === "mail") MAIL.init();});
})();
