/* 📞 A call: one-on-one, cameras off. Their avatar, a timer, captions (or their voice), your mic or keyboard, and a
   shared screen (a Drive document you both work on). Short on purpose. */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  async function req(url, body) {
    const r = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)});
    let data; try {data = await r.json();} catch (_) {throw new Error("The line went quiet. Try again.");}
    if (!r.ok) {const e = new Error(data.error || "Something went wrong."); e.data = data; throw e;}
    return data;
  }
  const api = (body) => req(TG_CFG.calls_api, body);
  const PHONE = '<svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><path fill="currentColor" d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z"/></svg>';
  const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

  function person(threadId, slug) {
    const t = (TG.state.threads || []).find((x) => x.id === +threadId) || (TG.state.active_thread?.id === +threadId ? TG.state.active_thread : null);
    const m = (t?.members || []).find((x) => x.slug === slug) || (t?.members || [])[0] || {};
    return {name: m.display_name || m.name || t?.title || "Them", avatar: m.avatar_url || t?.avatar_url || "", chat: t?.title || ""};
  }

  const CALL = {
    call: null, who: null, doc: null, proposal: null, state: "idle", text: "", error: "", showLog: false, docs: null,
    shareOpen: false, timer: null, rec: null, docDirty: false, ringing: null,

    el() {
      let el = document.getElementById("callOverlay");
      if (!el) {
        el = document.createElement("div"); el.id = "callOverlay"; el.className = "cl-overlay"; el.hidden = true;
        el.setAttribute("role", "dialog"); el.setAttribute("aria-label", "Call");
        document.body.appendChild(el);
        el.addEventListener("click", (e) => {const b = e.target.closest("[data-act]"); if (b) {e.preventDefault(); this.act(b.dataset.act, b);}});
        el.addEventListener("input", (e) => {
          if (e.target.id === "clText") this.text = e.target.value;
          if (e.target.id === "clDoc") {this.docDirty = true; const s = document.getElementById("clDocState"); if (s) s.textContent = "your edits go with what you say next";}
        });
        el.addEventListener("keydown", (e) => {if (e.target.id === "clText" && e.key === "Enter" && !e.shiftKey) {e.preventDefault(); this.act("send");}});
      }
      return el;
    },

    // ☎️ ringing: they call you
    ring(threadId, ring) {
      if (this.state !== "idle" || this.ringing) return;
      this.ringing = {thread_id: threadId, ...ring};
      this.who = person(threadId, ring.slug);
      this.state = "ringing"; this.render();
      this._ringTimeout = setTimeout(() => {if (this.state === "ringing") {this.ringing = null; this.close();}}, 45000);
    },
    async start(opts) {
      if (this.state === "connecting" || this.state === "live") return;
      clearTimeout(this._ringTimeout);
      this.who = person(opts.thread_id, opts.slug);
      this.call = null; this.doc = null; this.proposal = null; this.error = ""; this.text = ""; this.docs = null; this.showLog = false;
      this.state = "connecting"; this.render();
      try {
        const out = await api({action: "start", thread_id: opts.thread_id, slug: opts.slug || "", about: opts.about || "", doc: opts.doc || null, voice: !!opts.voice, incoming: !!opts.incoming});
        this.call = out.call; this.state = "live";
        if (this.call.doc) await this.loadDoc();
        this.tick(); this.timer = setInterval(() => this.tick(), 1000);
        this.render(); this.play();
      } catch (err) {this.state = "failed"; this.error = err.message; this.render();}
    },
    async loadDoc() {
      const out = await api({action: "voice", id: this.call.id, on: this.call.voice});  // (returns the shared document)
      this.doc = out.doc; this.docDirty = false;
    },
    tick() {
      const t = document.getElementById("clTimer");
      if (t && this.call) t.textContent = mmss(Date.now() / 1000 - this.call.started);
    },

    last(who) {return [...(this.call?.lines || [])].reverse().find((l) => (who === "them" ? l.who !== "user" && l.who !== "system" : l.who === who));},
    render() {
      const el = this.el();
      if (this.state === "idle") {el.hidden = true; el.innerHTML = ""; document.body.classList.remove("cl-open"); return;}
      el.hidden = false; document.body.classList.add("cl-open");
      const w = this.who || {}, av = w.avatar ? `<img src="${esc(w.avatar)}" alt="">` : `<span>${esc((w.name || "?")[0])}</span>`;
      if (this.state === "ringing") {
        el.className = "cl-overlay is-ringing";
        el.innerHTML = `<div class="cl-stage"><div class="cl-person"><div class="cl-avatar is-ring">${av}</div><h2>${esc(w.name)}</h2><p>is calling you…${this.ringing.about ? `<br><small>${esc(this.ringing.about)}</small>` : ""}</p></div>
          <div class="cl-answer"><button type="button" class="cl-round is-red" data-act="decline" aria-label="Decline">${PHONE}</button><button type="button" class="cl-round is-green" data-act="answer" aria-label="Answer">${PHONE}</button></div></div>`;
        return;
      }
      const c = this.call, ended = c?.status === "ended";
      el.className = "cl-overlay" + (this.doc ? " has-doc" : "") + (ended ? " is-ended" : "");
      const them = this.last("them"), me = this.last("user");
      const status = this.state === "connecting" ? "calling…" : this.state === "failed" ? "couldn't connect" : this.state === "thinking" ? "…" : ended ? `call ended · ${c.minutes || 1} min` : `<span id="clTimer">0:00</span>`;
      const captions = c ? `<div class="cl-captions" aria-live="polite">${me && this.state === "thinking" ? `<p class="is-me">${esc(me.text)}</p>` : ""}${them ? `<p>${esc(them.text)}</p>` : ""}</div>` : "";
      const log = this.showLog && c ? `<div class="cl-log">${c.lines.map((l) => l.who === "system" ? `<p class="cl-sys">${esc(l.text)}</p>` : `<p class="${l.who === "user" ? "is-me" : ""}"><b>${l.who === "user" ? "You" : esc(w.name)}</b> ${esc(l.text)}</p>`).join("")}</div>` : "";
      const share = this.shareOpen ? `<div class="cl-share"><b>Share your screen</b>${this.docs === null ? "<p>Loading…</p>" : this.docs.length ? this.docs.map((d) => `<button type="button" data-act="share-doc" data-id="${d.id}">📝 ${esc(d.title)}</button>`).join("") : "<p>No documents in this chat yet: start one in Desk → Drive.</p>"}${this.doc ? '<button type="button" data-act="share-doc" data-id="">⏹ Stop sharing</button>' : ""}</div>` : "";
      const doc = this.doc ? `<section class="cl-doc"><header><b>🖥 ${esc(this.doc.title)}</b><small id="clDocState">${this.docDirty ? "your edits go with what you say next" : "you're both looking at this"}</small></header>
        ${this.proposal ? `<div class="cl-proposal"><div><b>✍️ ${esc(w.name)} changed it</b><span></span><button type="button" class="cl-btn is-primary" data-act="keep">Keep</button><button type="button" class="cl-btn" data-act="undo">Undo</button></div>${window.DESK_DIFF ? window.DESK_DIFF(this.proposal.before, this.proposal.after) : ""}</div>` : ""}
        <textarea id="clDoc" spellcheck="true" ${ended ? "readonly" : ""}>${esc(this.doc.body)}</textarea></section>` : "";
      const controls = ended || this.state === "failed"
        ? `<div class="cl-row"><button type="button" class="cl-btn" data-act="log">${this.showLog ? "Hide" : "Read"} the transcript</button><button type="button" class="cl-btn is-primary" data-act="close">Back to the chat</button></div>`
        : `<div class="cl-input"><button type="button" class="cl-round is-mic ${this.rec ? "is-rec" : ""}" data-act="mic" aria-label="${this.rec ? "Stop and send" : "Talk"}" title="${this.rec ? "Tap to send" : "Hold the line: tap to talk"}">${this.rec ? "⏹" : "🎤"}</button><input id="clText" value="${esc(this.text)}" maxlength="1500" placeholder="${this.state === "thinking" ? esc(w.name) + " is talking…" : "Say something…"}" ${this.state !== "live" ? "disabled" : ""} autocomplete="off"><button type="button" class="cl-round" data-act="send" aria-label="Send" ${this.state !== "live" ? "disabled" : ""}>➤</button></div>
          <div class="cl-row"><button type="button" class="cl-tool ${this.doc ? "is-on" : ""}" data-act="share"><span>🖥</span>Share</button><button type="button" class="cl-tool ${c?.voice ? "is-on" : ""}" data-act="voice"><span>${c?.voice ? "🔊" : "🔈"}</span>${c?.voice ? "Voice" : "Captions"}</button><button type="button" class="cl-tool ${this.showLog ? "is-on" : ""}" data-act="log"><span>💬</span>Transcript</button><button type="button" class="cl-round is-red" data-act="hangup" aria-label="Hang up">${PHONE}</button></div>
          ${c ? `<p class="cl-left">${c.turns_left} ${c.turns_left === 1 ? "thing" : "things"} left to say · short calls keep it cheap</p>` : ""}`;
      el.innerHTML = `<div class="cl-stage"><header class="cl-top"><span>🔒 ${esc(w.chat || "")}</span></header>
        <div class="cl-person"><div class="cl-avatar ${this.state === "connecting" ? "is-ring" : this.state === "thinking" ? "is-wait" : this.speaking ? "is-talk" : ""}">${av}</div><h2>${esc(w.name)}</h2><p>${status}</p></div>
        ${captions}${this.error ? `<p class="cl-error">${esc(this.error)}</p>` : ""}${log}${share}<footer class="cl-controls">${controls}</footer></div>${doc}`;
      this.tick();
      const log2 = el.querySelector(".cl-log"); if (log2) log2.scrollTop = log2.scrollHeight;
    },
    play() {
      const l = this.last("them");
      if (!this.call?.voice || !l?.audio) return;
      try {
        this._audio?.pause();
        this._audio = new Audio(l.audio);
        this.speaking = true; this.render();
        this._audio.onended = this._audio.onerror = () => {this.speaking = false; if (this.state !== "idle") this.render();};
        this._audio.play().catch(() => {this.speaking = false;});
      } catch (_) { /* captions are there */ }
    },

    async act(act, el) {
      try {
        if (act === "answer") {const r = this.ringing; this.ringing = null; return this.start({thread_id: r.thread_id, slug: r.slug, about: r.about, incoming: true});}
        if (act === "decline") {
          const r = this.ringing; this.ringing = null; clearTimeout(this._ringTimeout); this.close();
          await api({action: "decline", thread_id: r.thread_id, slug: r.slug, about: r.about});
          return this.refreshChat(r.thread_id);
        }
        if (act === "send") return this.say(this.text);
        if (act === "mic") return this.mic();
        if (act === "log") {this.showLog = !this.showLog; return this.render();}
        if (act === "share") {
          this.shareOpen = !this.shareOpen; this.render();
          if (this.shareOpen && this.docs === null) {
            const r = await fetch(TG_CFG.desk_api + "?" + new URLSearchParams({what: "files", thread_id: this.call.thread_id}));
            this.docs = ((await r.json()).documents || []); this.render();
          }
          return;
        }
        if (act === "share-doc") {
          const out = await api({action: "share", id: this.call.id, doc: el.dataset.id || null});
          this.call = out.call; this.doc = out.doc; this.proposal = null; this.shareOpen = false; this.docDirty = false;
          return this.render();
        }
        if (act === "voice") {const out = await api({action: "voice", id: this.call.id, on: !this.call.voice}); this.call = out.call; return this.render();}
        if (act === "keep" || act === "undo") {
          const p = this.proposal, d = this.doc;
          const out = await req(TG_CFG.screen_apps_api, {action: act === "keep" ? "apply_proposal" : "reject_proposal", thread_id: this.call.thread_id, id: d.id, revision: d.revision, proposal_id: p.id});
          this.doc = out.entry; this.proposal = null; this.docDirty = false;
          return this.render();
        }
        if (act === "hangup") {
          this.stopMic(true);
          const out = await api({action: "end", id: this.call.id});
          this.call = out.call; this.ended(); return;
        }
        if (act === "close") {const tid = this.call?.thread_id; this.close(); if (tid) this.refreshChat(tid, true);}
      } catch (err) {this.error = err.message; this.render();}
    },
    async say(text) {
      text = String(text || "").trim();
      const docEl = document.getElementById("clDoc"), body = this.doc && this.docDirty && docEl ? docEl.value : null;
      if ((!text && body === null) || this.state !== "live") return;
      this.text = ""; this.error = "";
      if (text) this.call.lines = [...this.call.lines, {who: "user", text, ts: Date.now() / 1000}];
      if (body !== null) this.doc = {...this.doc, body};
      this.state = "thinking"; this._audio?.pause(); this.render();
      try {
        const out = await api({action: "turn", id: this.call.id, text, doc_body: body});
        this.call = out.call; this.docDirty = false;
        if (out.doc) this.doc = out.doc;
        if (out.proposal) this.proposal = out.proposal;
        this.state = "live";
        if (this.call.status === "ended") return this.ended();
        this.render(); this.play();
        document.getElementById("clText")?.focus();
      } catch (err) {
        this.state = "live"; this.error = err.message;
        if (text) {this.call.lines = this.call.lines.slice(0, -1); this.text = text;}
        this.render();
      }
    },
    ended() {
      clearInterval(this.timer); this.state = "live"; this.render(); this.play();
      if (window.DESK) DESK.refreshIfOpen();
    },
    close() {
      clearInterval(this.timer); this.stopMic(true); this._audio?.pause();
      this.state = "idle"; this.call = null; this.doc = null; this.proposal = null; this.shareOpen = false; this.render();
    },
    refreshChat(tid, open) {
      if (TG.state.active_thread?.id === +tid) TG.selectThread(+tid);
      else if (open && document.body.dataset.screenApp === "messenger") TG.selectThread(+tid);
    },

    // 🎤 talk: recorded, turned into words, said
    mic() {
      if (this.rec) return this.stopMic(false);
      if (!navigator.mediaDevices || !window.MediaRecorder) {this.error = "No microphone here: type instead."; return this.render();}
      navigator.mediaDevices.getUserMedia({audio: true}).then((stream) => {
        const chunks = [], rec = new MediaRecorder(stream);
        this.rec = rec; this._stream = stream;
        rec.ondataavailable = (e) => {if (e.data?.size) chunks.push(e.data);};
        rec.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop());
          const cancel = this._cancelRec; this.rec = null; this._cancelRec = false; this.render();
          if (cancel || !chunks.length) return;
          const type = rec.mimeType || "audio/webm", ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
          const fd = new FormData(); fd.append("kind", "voice_rec"); fd.append("file", new Blob(chunks, {type}), "call." + ext);
          this.state = "thinking"; this.render();
          try {
            const r = await fetch(TG_CFG.api, {method: "POST", headers: {"X-CSRFToken": TG_CFG.csrf}, body: fd});
            const res = await r.json();
            if (res.error || !res.transcript) throw new Error(res.error || "Didn't catch that. Say it again?");
            this.state = "live"; await this.say(res.transcript);
          } catch (err) {this.state = "live"; this.error = err.message; this.render();}
        };
        rec.start(); this.render();
      }).catch(() => {this.error = "The microphone is blocked: type instead."; this.render();});
    },
    stopMic(cancel) {if (this.rec) {this._cancelRec = !!cancel; try {this.rec.stop();} catch (_) { /* already */ }}},
  };

  window.CALL = CALL;
  document.addEventListener("keydown", (e) => {if (e.key === "Escape" && CALL.state === "ringing") CALL.act("decline");});
})();
