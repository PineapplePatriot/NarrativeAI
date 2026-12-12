/* 🗂️ Desk: the chats' shared workspace. Calendar (chat events + plans), Drive (documents and chat files, written
   together with the characters) and Calls. One app; each tab belongs to a chat (the calendar can show all of them). */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const store = {get(k) {try {return localStorage.getItem(k);} catch (_) {return null;}}, set(k, v) {try {localStorage.setItem(k, v);} catch (_) { /* this visit only */ }}};

  async function req(url, body, query) {
    const u = query ? url + "?" + new URLSearchParams(query) : url;
    const r = await fetch(u, body ? {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)} : {});
    let data; try {data = await r.json();} catch (_) {throw new Error("The Desk didn't answer. Try again.");}
    if (!r.ok) {const e = new Error(data.error || "Something went wrong."); e.data = data; throw e;}
    return data;
  }
  const desk = (body, query) => req(TG_CFG.desk_api, body, query);
  const apps = (body) => req(TG_CFG.screen_apps_api, body);

  // ---- a line diff (what a co-author changed) -------------------------------------------------------------
  function diffLines(a, b) {
    const x = String(a || "").split("\n"), y = String(b || "").split("\n");
    let s = 0; while (s < x.length && s < y.length && x[s] === y[s]) s++;
    let e = 0; while (e < x.length - s && e < y.length - s && x[x.length - 1 - e] === y[y.length - 1 - e]) e++;
    const xs = x.slice(s, x.length - e), ys = y.slice(s, y.length - e), out = [];
    for (let i = Math.max(0, s - 2); i < s; i++) out.push(["same", x[i]]);
    if (xs.length * ys.length > 250000) {xs.forEach((l) => out.push(["del", l])); ys.forEach((l) => out.push(["add", l]));}
    else {
      const n = xs.length, m = ys.length, L = Array.from({length: n + 1}, () => new Int32Array(m + 1));
      for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = xs[i] === ys[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
      let i = 0, j = 0;
      while (i < n && j < m) {
        if (xs[i] === ys[j]) {out.push(["same", xs[i]]); i++; j++;}
        else if (L[i + 1][j] >= L[i][j + 1]) out.push(["del", xs[i++]]);
        else out.push(["add", ys[j++]]);
      }
      while (i < n) out.push(["del", xs[i++]]);
      while (j < m) out.push(["add", ys[j++]]);
    }
    for (let i = x.length - e; i < Math.min(x.length, x.length - e + 2); i++) out.push(["same", x[i]]);
    return out;
  }
  function diffHtml(a, b) {
    const rows = diffLines(a, b);
    if (!rows.some((r) => r[0] !== "same")) return '<p class="dk-muted">No changes.</p>';
    return '<div class="dk-diff">' + rows.map(([k, l]) => `<div class="dk-d-${k}"><span>${k === "add" ? "+" : k === "del" ? "−" : " "}</span>${esc(l) || "&nbsp;"}</div>`).join("") + "</div>";
  }
  window.DESK_DIFF = diffHtml;

  // ---- time --------------------------------------------------------------------------------------------------
  const dayKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const hm = (ts) => new Date(ts * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
  const longDay = (d) => d.toLocaleDateString([], {weekday: "long", day: "numeric", month: "long"});
  const localInput = (ts) => {const d = new Date(ts * 1000); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16);};
  const ago = (ts) => new Date(ts * 1000).toLocaleString([], {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});

  const D = {
    tab: store.get("desk-tab") || "calendar", thread: +store.get("desk-thread") || 0, chats: [], events: [], files: null, calls: [],
    month: new Date(new Date().getFullYear(), new Date().getMonth(), 1), day: null, form: null, doc: null, docDraft: null,
    ask: "", askSlug: "", busy: "", error: "", showPast: false, openCall: null, callForm: {},

    root() {return document.getElementById("screenDeskRoot");},
    chat(id) {return this.chats.find((c) => c.id === +id);},
    current() {
      if (this.thread && this.chat(this.thread)) return this.chat(this.thread);
      const active = TG.state.active_thread && this.chat(TG.state.active_thread.id);
      return active || this.chats[0] || null;
    },
    avatar(m, cls = "") {
      return m && m.avatar ? `<img class="dk-av ${cls}" src="${esc(m.avatar)}" alt="">` : `<span class="dk-av dk-av-letter ${cls}">${esc((m?.name || "?")[0])}</span>`;
    },

    async init(tab) {
      if (tab) this.tab = tab;
      const root = this.root(); if (!root) return;
      if (!root.dataset.bound) {
        root.dataset.bound = "1";
        root.addEventListener("click", (e) => {const b = e.target.closest("[data-act]"); if (b) {if (b.tagName !== "INPUT") e.preventDefault(); this.act(b.dataset.act, b);}});
        root.addEventListener("change", (e) => {
          const t = e.target;
          if (t.id === "dkChat") {this.thread = +t.value || 0; store.set("desk-thread", String(this.thread)); this.doc = null; this.load();}
          if (t.dataset.form) this.form[t.dataset.form] = t.type === "checkbox" ? t.checked : t.value;
          if (t.dataset.call) this.callForm[t.dataset.call] = t.type === "checkbox" ? t.checked : t.value;
          if (t.id === "dkAskWho") this.askSlug = t.value;
          if (t.id === "dkDocShared" && this.docDraft) this.docDraft.scope = t.checked ? "shared" : "private";
        });
        root.addEventListener("input", (e) => {
          const t = e.target;
          if (t.dataset.form) this.form[t.dataset.form] = t.value;
          if (t.dataset.call) this.callForm[t.dataset.call] = t.value;
          if (t.id === "dkAsk") this.ask = t.value;
          if (t.id === "dkDocTitle" && this.docDraft) this.docDraft.title = t.value;
          if (t.id === "dkDocBody" && this.docDraft) {this.docDraft.body = t.value; this.dirtyMark();}
        });
      }
      this.render();
      try {if (!this.chats.length) this.chats = (await desk(null, {what: "chats"})).chats;} catch (err) {this.error = err.message;}
      await this.load();
    },
    async load() {
      const c = this.current();
      try {
        if (this.tab === "calendar") {
          const q = {what: "calendar"}; if (this.thread) q.thread_id = this.thread;
          this.events = (await desk(null, q)).events;
        } else if (c && this.tab === "drive") {
          this.files = await desk(null, {what: "files", thread_id: c.id});
          if (this.doc && !this.docById(this.doc)) this.doc = null;
        } else if (c && this.tab === "calls") {
          this.calls = (await desk(null, {what: "calls", thread_id: c.id})).calls;
          this.files = await desk(null, {what: "files", thread_id: c.id});
        }
        this.error = "";
      } catch (err) {this.error = err.message;}
      this.render();
    },
    docById(id) {return (this.files?.documents || []).find((d) => d.id === +id);},
    dirtyMark() {
      const d = this.docById(this.doc), el = document.getElementById("dkDirty");
      if (el && d) el.hidden = !this.docDraft || (this.docDraft.body === d.body && this.docDraft.title === d.title && this.docDraft.scope === (d.data.scope || "private"));
    },

    // ---- render ---------------------------------------------------------------------------------------------
    render() {
      const root = this.root(); if (!root) return;
      const c = this.current();
      const tabs = [["calendar", "Calendar", "📅"], ["drive", "Drive", "📝"], ["calls", "Calls", "📞"]];
      const chatSel = `<select id="dkChat" class="dk-select" aria-label="Chat">${this.tab === "calendar" ? `<option value="0">All chats</option>` : ""}${this.chats.map((x) => `<option value="${x.id}" ${(this.tab === "calendar" ? this.thread : c?.id) === x.id ? "selected" : ""}>${esc(x.title)}</option>`).join("")}</select>`;
      let body = "";
      if (!this.chats.length) body = `<div class="dk-blank"><div class="dk-blank-ico">🗂️</div><p>${this.error ? esc(this.error) : "Start a chat first: the Desk is what you and the characters share."}</p></div>`;
      else if (this.tab === "calendar") body = this.calendarView();
      else if (this.tab === "drive") body = this.driveView(c);
      else body = this.callsView(c);
      root.innerHTML = `${OS.head("desk", {sub: "Plans, documents you write together, and calls.", actions: this.chats.length ? chatSel : ""})}<div class="dk-shell"><header class="dk-top"><nav class="dk-tabs" role="tablist">${tabs.map(([k, l, i]) => `<button type="button" role="tab" class="dk-tab ${this.tab === k ? "is-on" : ""}" aria-selected="${this.tab === k}" data-act="tab" data-tab="${k}"><span aria-hidden="true">${i}</span> ${l}</button>`).join("")}</nav></header>${this.error && this.chats.length ? `<div class="dk-alert">${esc(this.error)}</div>` : ""}${body}</div>`;
      this.dirtyMark();
    },

    calendarView() {
      const today = dayKey(new Date()), y = this.month.getFullYear(), mo = this.month.getMonth();
      const byDay = {};
      this.events.forEach((e) => {(byDay[dayKey(new Date(e.at * 1000))] ||= []).push(e);});
      const first = (new Date(y, mo, 1).getDay() + 6) % 7, days = new Date(y, mo + 1, 0).getDate();
      let cells = "";
      for (let i = 0; i < first; i++) cells += '<span class="dk-cell is-out"></span>';
      for (let d = 1; d <= days; d++) {
        const k = dayKey(new Date(y, mo, d)), list = byDay[k] || [];
        cells += `<button type="button" class="dk-cell ${k === today ? "is-today" : ""} ${k === this.day ? "is-on" : ""}" data-act="day" data-day="${k}" aria-label="${d}${list.length ? ", " + list.length + " events" : ""}"><span>${d}</span><i>${list.slice(0, 4).map((e) => `<b class="${e.call ? "is-call" : e.source === "plan" ? "is-plan" : ""} ${e.done ? "is-done" : ""}"></b>`).join("")}</i></button>`;
      }
      const now = Date.now() / 1000;
      let list, heading;
      if (this.day) {
        list = byDay[this.day] || [];
        heading = longDay(new Date(this.day + "T12:00"));
      } else {
        list = this.events.filter((e) => e.at + e.minutes * 60 >= now && !e.done).slice(0, 30);
        heading = "Coming up";
      }
      const past = this.day ? [] : this.events.filter((e) => e.at + e.minutes * 60 < now || e.done).slice(-15).reverse();
      const month = this.month.toLocaleDateString([], {month: "long", year: "numeric"});
      return `<div class="dk-cal">
        <section class="dk-card dk-month"><div class="dk-month-head"><button type="button" class="dk-icon" data-act="month" data-step="-1" aria-label="Previous month">‹</button><h2>${esc(month)}</h2><button type="button" class="dk-icon" data-act="month" data-step="1" aria-label="Next month">›</button></div>
          <div class="dk-week">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => `<span>${d}</span>`).join("")}</div><div class="dk-grid">${cells}</div>
          <p class="dk-legend"><span><b></b> chat event</span><span><b class="is-plan"></b> plan</span><span><b class="is-call"></b> call</span></p></section>
        <section class="dk-card dk-agenda">${this.form ? this.eventForm() : `
          <div class="dk-agenda-head"><h2>${esc(heading)}</h2><div>${this.day ? '<button type="button" class="dk-link" data-act="day" data-day="">Show what\'s coming</button>' : ""}<button type="button" class="dk-btn dk-primary" data-act="new-event">+ Event</button></div></div>
          ${list.length ? list.map((e) => this.eventRow(e)).join("") : `<p class="dk-empty">${this.day ? "Nothing on this day." : "Nothing coming up. Set something in a chat (“remind me at 8”), or add it here."}</p>`}
          ${past.length ? `<button type="button" class="dk-fold" data-act="past">${this.showPast ? "▾" : "▸"} Earlier (${past.length})</button>${this.showPast ? past.map((e) => this.eventRow(e)).join("") : ""}` : ""}`}
        </section></div>`;
    },
    eventRow(e) {
      const d = new Date(e.at * 1000), chat = this.chat(e.thread_id);
      const tags = [e.call ? '<span class="dk-tag is-call">📞 call</span>' : "", e.source === "plan" ? `<span class="dk-tag is-plan">plan · ${esc(e.status || "planned")}</span>` : "", e.story_clock ? '<span class="dk-tag" title="On the chat\'s story clock">story time</span>' : "", e.done ? '<span class="dk-tag">done</span>' : ""].join("");
      const acts = e.source === "chat"
        ? `<button type="button" class="dk-link" data-act="edit-event" data-key="${esc(e.key)}">Edit</button><button type="button" class="dk-link" data-act="done-event" data-key="${esc(e.key)}">${e.done ? "Not done" : "Done"}</button><button type="button" class="dk-link" data-act="plan-event" data-key="${esc(e.key)}" title="Give it a place, invitations and a scene">Make it a plan</button><button type="button" class="dk-link is-danger" data-act="del-event" data-key="${esc(e.key)}">Delete</button>`
        : `<button type="button" class="dk-link" data-act="open-plan" data-key="${esc(e.key)}">Open plan</button>`;
      const callNow = e.call && !e.done && chat && !chat.group ? `<button type="button" class="dk-btn dk-small" data-act="call-from-event" data-key="${esc(e.key)}">📞 Call now</button>` : "";
      return `<article class="dk-event ${e.done ? "is-done" : ""}"><div class="dk-when"><b>${hm(e.at)}</b><small>${this.day ? e.minutes + " min" : d.toLocaleDateString([], {day: "numeric", month: "short"})}</small></div>
        <div class="dk-event-main"><strong>${esc(e.title)}</strong><small>${esc(chat?.title || e.chat)}${e.by && e.by !== "you" ? " · set by " + esc(e.by) : ""}${e.location ? " · " + esc(e.location) : ""}</small>${e.notes ? `<p>${esc(e.notes)}</p>` : ""}<div class="dk-tags">${tags}</div><div class="dk-acts">${callNow}${acts}</div></div></article>`;
    },
    eventForm() {
      const f = this.form, chats = this.chats;
      return `<div class="dk-agenda-head"><h2>${f.id ? "Edit event" : "New event"}</h2><button type="button" class="dk-icon" data-act="cancel-event" aria-label="Close">✕</button></div>
        <div class="dk-form">
          <label>Chat<select data-form="thread_id" class="dk-select" ${f.id ? "disabled" : ""}>${chats.map((c) => `<option value="${c.id}" ${+f.thread_id === c.id ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select></label>
          <label>What<input data-form="title" value="${esc(f.title || "")}" maxlength="120" placeholder="Dinner at hers, the deadline, a call…"></label>
          <div class="dk-row"><label>When<input type="datetime-local" data-form="when" value="${esc(f.when || "")}"></label><label class="dk-short">Minutes<input type="number" min="5" max="240" step="5" data-form="minutes" value="${esc(f.minutes || 30)}"></label></div>
          <label>Notes<textarea data-form="notes" rows="3" maxlength="240" placeholder="Anything they should remember">${esc(f.notes || "")}</textarea></label>
          <label class="dk-check"><input type="checkbox" data-form="call" ${f.call ? "checked" : ""}> 📞 It's a call: they ring you at this time</label>
          <p class="dk-muted">When it's due, ${f.call ? "they call you (answer from the chat)" : "they text you about it, their way"}.</p>
          <div class="dk-acts"><button type="button" class="dk-btn dk-primary" data-act="save-event" ${this.busy ? "disabled" : ""}>${this.busy === "event" ? "Saving…" : "Save"}</button><button type="button" class="dk-btn" data-act="cancel-event">Cancel</button></div>
        </div>`;
    },

    driveView(c) {
      if (!c) return "";
      if (!this.files) return '<p class="dk-empty">Loading…</p>';
      const docs = this.files.documents, pending = {};
      this.files.proposals.forEach((p) => {(pending[p.document_id] ||= []).push(p);});
      const chatFiles = this.files.chat_files, mailFiles = this.files.mail_files || [];
      const list = `<aside class="dk-card dk-files ${this.doc ? "is-behind" : ""}">
        <div class="dk-agenda-head"><h2>Documents</h2><button type="button" class="dk-btn dk-primary" data-act="new-doc" ${this.busy ? "disabled" : ""}>+ New</button></div>
        ${docs.length ? docs.map((d) => `<button type="button" class="dk-file ${this.doc === d.id ? "is-on" : ""}" data-act="open-doc" data-id="${d.id}"><span class="dk-file-ico">📝</span><span><b>${esc(d.title)}</b><small>${d.data.scope === "shared" ? "Shared with the chat" : "Private"}${d.data.from_mail ? " · from mail" : d.data.from_message ? " · from the chat" : ""} · ${esc(new Date(d.updated).toLocaleDateString([], {day: "numeric", month: "short"}))}</small></span>${pending[d.id] ? `<i class="dk-pill">✍️ ${pending[d.id].length}</i>` : ""}</button>`).join("") : '<p class="dk-empty">No documents yet. Start one, or open a file from the chat.</p>'}
        <h3 class="dk-sub">From the chat</h3>
        ${chatFiles.length ? chatFiles.map((f) => this.chatFile(f)).join("") : '<p class="dk-empty">Files, photos and voice notes sent in the chat show up here.</p>'}
        <h3 class="dk-sub">From mail</h3>
        ${mailFiles.length ? mailFiles.map((f) => this.chatFile(f)).join("") : '<p class="dk-empty">Photos and files sent by email in this chat show up here.</p>'}
      </aside>`;
      return `<div class="dk-drive">${list}<section class="dk-card dk-editor ${this.doc ? "is-front" : ""}">${this.editor(c, pending)}</section></div>`;
    },
    chatFile(f) {
      const who = f.sender === "user" ? "You" : f.sender;
      const when = f.source === "mail"
        ? `${f.ts ? new Date(f.ts * 1000).toLocaleDateString([], {day: "numeric", month: "short"}) + " · " : ""}📧 ${f.subject || "(no subject)"}`
        : f.time || "";
      const meta = `${esc(who)} · ${esc(when)}`;
      if (f.kind === "photo") {
        if (f.url) return `<div class="dk-file is-static"><img class="dk-thumb" src="${esc(f.url)}" alt="" onclick="TG.viewImage(this.src)" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'dk-thumb is-blank',textContent:'📷'}))"><span><b>${esc(f.name || "Photo")}</b><small>${meta}</small></span></div>`;
        const blank = `<span class="dk-thumb is-blank" aria-hidden="true">📷</span><span><b>${esc(f.name || "Photo")}</b><small>${meta} · not drawn yet${f.source === "mail" ? " — draw it in Mail" : ""}</small></span>`;
        return f.source === "mail"
          ? `<button type="button" class="dk-file" data-act="open-mail" data-id="${f.mail_id}" title="Open the email to draw it">${blank}</button>`
          : `<div class="dk-file is-static" title="This photo hasn't been drawn">${blank}</div>`;
      }
      if (f.kind === "voice") return `<div class="dk-file is-static"><span class="dk-file-ico">🎙️</span><span><b>Voice note</b><small>${esc(who)} · ${esc(f.time || "")}</small>${f.transcript ? `<em>“${esc(f.transcript.slice(0, 120))}”</em>` : ""}</span></div>`;
      return `<button type="button" class="dk-file" data-act="import" data-id="${esc(f.message_id)}" title="${f.doc ? "Open the document" : "Open it to work on together"}"><span class="dk-file-ico">📄</span><span><b>${esc(f.name)}</b><small>${meta} · ${f.doc ? "open" : "open to edit together"}</small></span></button>`;
    },
    editor(c, pending) {
      const d = this.docById(this.doc);
      if (!d) return `<div class="dk-blank"><div class="dk-blank-ico">📝</div><p>Open a document to write it together.</p><p class="dk-muted">Ask ${esc(c.members.map((m) => m.name).join(" or "))} to take a pass, see exactly what they changed, keep it or not. Or call them and work on it live.</p></div>`;
      const dr = this.docDraft;
      const mine = pending[d.id] || [], shared = dr.scope === "shared";
      const who = c.members.find((m) => m.slug === this.askSlug) || c.members[0];
      const proposals = mine.map((p) => `<div class="dk-proposal"><div class="dk-proposal-head"><b>✍️ ${esc(p.character)}'s edit</b><span class="dk-muted">${p.base_revision === d.revision ? "" : "· written for an older version"}</span><span class="dk-grow"></span><button type="button" class="dk-btn dk-primary dk-small" data-act="accept" data-id="${p.id}">Keep it</button><button type="button" class="dk-btn dk-small" data-act="reject" data-id="${p.id}">Discard</button></div>${diffHtml(p.before, p.after)}</div>`).join("");
      return `<div class="dk-doc-head"><button type="button" class="dk-btn dk-back" data-act="close-doc">←</button><input id="dkDocTitle" class="dk-doc-title" value="${esc(dr.title)}" maxlength="200" aria-label="Title"><span id="dkDirty" class="dk-dirty" hidden>unsaved</span><button type="button" class="dk-btn dk-primary" data-act="save-doc" ${this.busy ? "disabled" : ""}>${this.busy === "save" ? "Saving…" : "Save"}</button><button type="button" class="dk-icon" data-act="delete-doc" title="Delete" aria-label="Delete">🗑</button></div>
        ${proposals}
        <textarea id="dkDocBody" class="dk-doc-body" spellcheck="true" placeholder="Start writing…">${esc(dr.body)}</textarea>
        <div class="dk-coauthor">
          <label class="dk-check"><input type="checkbox" id="dkDocShared" ${shared ? "checked" : ""}> Shared with the chat</label>
          ${shared ? `<div class="dk-ask">${c.members.length > 1 ? `<select id="dkAskWho" class="dk-select">${c.members.map((m) => `<option value="${esc(m.slug)}" ${m.slug === who.slug ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select>` : ""}<input id="dkAsk" value="${esc(this.ask)}" maxlength="400" placeholder="Ask ${esc(who.name)} to… (or leave empty: their turn)"><button type="button" class="dk-btn" data-act="ask" ${this.busy ? "disabled" : ""}>${this.busy === "ask" ? "✍️ Writing…" : "✍️ Ask"}</button><button type="button" class="dk-btn" data-act="call-doc" title="Call them and work on it together">📞 Work on it together</button></div>`
          : '<p class="dk-muted">Private: only you see it. Share it with the chat to write it together.</p>'}
        </div>`;
    },

    callsView(c) {
      if (!c) return "";
      const f = this.callForm, person = c.members.find((m) => m.slug === f.slug) || c.members[0];
      const docs = this.files?.documents || [];
      const start = `<section class="dk-card dk-call-start"><div class="dk-call-hero">${this.avatar(person, "dk-av-xl")}<div><h2>Call ${esc(person?.name || "")}</h2><p class="dk-muted">A short call: about ${TURNS_HINT} things each. What they say shows as captions; turn on voice to hear them.</p></div></div>
        <div class="dk-form">
          ${c.members.length > 1 ? `<label>Who<select data-call="slug" class="dk-select">${c.members.map((m) => `<option value="${esc(m.slug)}" ${m.slug === person.slug ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select></label>` : ""}
          <label>About <span class="dk-muted">(optional)</span><input data-call="about" value="${esc(f.about || "")}" maxlength="200" placeholder="the plan for Saturday, just to hear them…"></label>
          <label>Share your screen <span class="dk-muted">(optional)</span><select data-call="doc" class="dk-select"><option value="">Nothing</option>${docs.map((d) => `<option value="${d.id}" ${+f.doc === d.id ? "selected" : ""}>📝 ${esc(d.title)}</option>`).join("")}</select></label>
          <label class="dk-check"><input type="checkbox" data-call="voice" ${f.voice ? "checked" : ""}> 🔊 Voice (costs more than captions)</label>
          <div class="dk-acts"><button type="button" class="dk-btn dk-call-btn" data-act="call-start">📞 Call</button></div>
        </div></section>`;
      const hist = this.calls.length ? this.calls.map((k) => {
        const m = c.members.find((x) => x.slug === k.slug);
        const open = this.openCall === k.id;
        return `<article class="dk-call-row"><button type="button" class="dk-call-line" data-act="toggle-call" data-id="${k.id}">${this.avatar(m)}<span><b>${k.incoming ? "↙" : "↗"} ${esc(m?.name || k.slug)}${k.about ? " · " + esc(k.about) : ""}</b><small>${ago(k.started)} · ${k.status === "live" ? "on the call now" : (k.minutes || 1) + " min"}${k.doc ? " · 🖥 shared a document" : ""}</small></span></button>
          ${open ? `<div class="dk-transcript">${k.lines.map((l) => l.who === "system" ? `<p class="dk-muted">${esc(l.text)}</p>` : `<p><b>${l.who === "user" ? "You" : esc(m?.name || l.who)}:</b> ${esc(l.text)}</p>`).join("")}</div>` : ""}</article>`;
      }).join("") : '<p class="dk-empty">No calls yet.</p>';
      return `<div class="dk-calls">${start}<section class="dk-card"><h2>Recent calls</h2>${hist}</section></div>`;
    },

    // ---- actions --------------------------------------------------------------------------------------------
    keyed(key) {return this.events.find((e) => e.key === key);},
    async act(act, el) {
      const c = this.current();
      try {
        if (act === "tab") {this.tab = el.dataset.tab; store.set("desk-tab", this.tab); this.form = null; this.render(); return this.load();}
        if (act === "month") {this.month = new Date(this.month.getFullYear(), this.month.getMonth() + +el.dataset.step, 1); return this.render();}
        if (act === "day") {this.day = el.dataset.day === this.day ? null : el.dataset.day || null; this.form = null; return this.render();}
        if (act === "past") {this.showPast = !this.showPast; return this.render();}
        if (act === "new-event") {
          const base = this.day ? new Date(this.day + "T19:00") : new Date(Date.now() + 3600e3);
          if (!this.day) base.setMinutes(0, 0, 0);
          this.form = {thread_id: this.thread || c?.id, title: "", when: localInput(base / 1000), minutes: 30, notes: "", call: false};
          return this.render();
        }
        if (act === "edit-event") {const e = this.keyed(el.dataset.key); this.form = {id: e.id, thread_id: e.thread_id, title: e.title, when: localInput(e.at), minutes: e.minutes, notes: e.notes, call: e.call}; return this.render();}
        if (act === "cancel-event") {this.form = null; return this.render();}
        if (act === "save-event") {
          const f = this.form, at = new Date(f.when).getTime() / 1000;
          if (!f.title?.trim()) throw new Error("Give it a title.");
          if (!at) throw new Error("Choose a date and time.");
          this.busy = "event"; this.render();
          await desk({action: "event_save", thread_id: +f.thread_id, id: f.id, title: f.title, at, minutes: +f.minutes || 30, notes: f.notes, call: !!f.call});
          this.form = null; this.day = dayKey(new Date(at * 1000)); this.month = new Date(new Date(at * 1000).getFullYear(), new Date(at * 1000).getMonth(), 1);
          return this.load();
        }
        if (act === "done-event" || act === "del-event" || act === "plan-event") {
          const e = this.keyed(el.dataset.key);
          if (act === "del-event" && !confirm(`Delete “${e.title}”?`)) return;
          const out = await desk({action: {"done-event": "event_done", "del-event": "event_delete", "plan-event": "event_to_plan"}[act], thread_id: e.thread_id, id: e.id, done: !e.done});
          if (act === "plan-event") return ScreenHome.openPulse(out.plan, e.thread_id);
          return this.load();
        }
        if (act === "open-plan") {const e = this.keyed(el.dataset.key); return ScreenHome.openPulse(e.id, e.thread_id);}
        if (act === "call-from-event") {
          const e = this.keyed(el.dataset.key), chat = this.chat(e.thread_id);
          return CALL.start({thread_id: e.thread_id, slug: chat.members[0].slug, about: e.notes || e.title.replace(/^Call:\s*/i, "")});
        }
        // Drive
        if (act === "open-doc") return this.openDoc(+el.dataset.id);
        if (act === "close-doc") {if (!this.leaveDoc()) return; this.doc = null; return this.render();}
        if (act === "new-doc") {
          this.busy = "new"; this.render();
          const out = await apps({action: "create", kind: "document", thread_id: c.id, title: "Untitled", body: "", data: {scope: "shared"}});
          await this.load(); return this.openDoc(out.entry.id);
        }
        if (act === "open-mail") {
          return MAIL.openConversation(+el.dataset.id);
        }
        if (act === "import") {
          const f = [...this.files.chat_files, ...(this.files.mail_files || [])].find((x) => x.message_id === el.dataset.id);
          if (f?.doc) return this.openDoc(f.doc);
          const out = await desk({action: "import_file", thread_id: c.id, message_id: el.dataset.id});
          this.files = {documents: out.documents, chat_files: out.chat_files, mail_files: out.mail_files, proposals: out.proposals};
          return this.openDoc(out.document);
        }
        if (act === "save-doc") return this.saveDoc();
        if (act === "delete-doc") {
          const d = this.docById(this.doc);
          if (!confirm(`Delete “${d.title}”? This can't be undone.`)) return;
          await apps({action: "delete", thread_id: c.id, id: d.id, revision: d.revision});
          this.doc = null; return this.load();
        }
        if (act === "ask") {
          if (!(await this.saveDoc(true))) return;
          const d = this.docById(this.doc), slug = this.askSlug || c.members[0].slug;
          this.busy = "ask"; this.render();
          await apps({action: "draft_document", thread_id: c.id, id: d.id, revision: d.revision, direction: this.ask.trim(), character_slug: slug});
          this.ask = ""; return this.load();
        }
        if (act === "accept" || act === "reject") {
          const d = this.docById(this.doc);
          if (act === "accept" && this.docDraft.body !== d.body && !confirm("Your unsaved changes will be replaced by their version. Keep their edit?")) return;
          try {await apps({action: act === "accept" ? "apply_proposal" : "reject_proposal", thread_id: c.id, id: d.id, revision: d.revision, proposal_id: +el.dataset.id});}
          catch (err) {if (err.data?.current) {await this.load(); this.openDoc(d.id);} throw err;}
          await this.load(); return this.openDoc(d.id, true);
        }
        if (act === "call-doc") {
          if (!(await this.saveDoc(true))) return;
          const d = this.docById(this.doc);
          return CALL.start({thread_id: c.id, slug: this.askSlug || c.members[0].slug, about: d.title, doc: d.id});
        }
        // Calls
        if (act === "call-start") {
          const f = this.callForm;
          return CALL.start({thread_id: c.id, slug: f.slug || c.members[0].slug, about: f.about || "", doc: f.doc || null, voice: !!f.voice});
        }
        if (act === "toggle-call") {this.openCall = this.openCall === +el.dataset.id ? null : +el.dataset.id; return this.render();}
      } catch (err) {
        this.error = err.message; this.render();
        setTimeout(() => {if (this.error === err.message) {this.error = ""; this.render();}}, 6000);
      } finally {
        if (this.busy) {this.busy = ""; this.render();}
      }
    },
    leaveDoc() {
      const d = this.docById(this.doc);
      return !d || !this.docDraft || (this.docDraft.body === d.body && this.docDraft.title === d.title) || confirm("Leave without saving your changes?");
    },
    openDoc(id, fresh) {
      if (this.doc !== id && !fresh && !this.leaveDoc()) return;
      const d = this.docById(id); if (!d) return;
      this.doc = id; this.docDraft = {title: d.title, body: d.body, scope: d.data.scope || "private"};
      this.render();
    },
    async saveDoc(quiet) {
      const c = this.current(), d = this.docById(this.doc), dr = this.docDraft;
      if (!d) return false;
      if (dr.title === d.title && dr.body === d.body && dr.scope === (d.data.scope || "private")) return true;
      this.busy = "save"; this.render();
      try {
        const out = await apps({action: "save", thread_id: c.id, id: d.id, revision: d.revision, title: dr.title.trim() || "Untitled", body: dr.body, data: {...d.data, scope: dr.scope}});
        Object.assign(d, out.entry);
        if (!quiet) this.flash("Saved");
        return true;
      } catch (err) {
        if (err.data?.current) {Object.assign(d, err.data.current); throw new Error("It changed meanwhile (a co-author's edit was kept?). Your text is still here: copy what you need, then reopen it.");}
        throw err;
      } finally {this.busy = ""; this.render();}
    },
    flash(text) {const el = document.getElementById("dkDirty"); if (el) {el.hidden = false; el.textContent = text; el.classList.add("is-ok"); setTimeout(() => {el.classList.remove("is-ok"); el.textContent = "unsaved"; this.dirtyMark();}, 1500);}},
    refreshIfOpen() {if (document.body.dataset.screenApp === "desk" && !this.form && !(this.root()?.contains(document.activeElement) && /TEXTAREA|INPUT/.test(document.activeElement.tagName))) this.load();},
  };
  const TURNS_HINT = 10;

  window.DESK = D;
  window.addEventListener("screen-app-changed", (e) => {if (e.detail?.app === "desk") D.init();});
})();
