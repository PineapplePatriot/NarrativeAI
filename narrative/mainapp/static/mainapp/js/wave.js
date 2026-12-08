/* 🎵 Wave: your playlist and each character's, songs shown in the chat with a comment, and listening together.
   The player floats over every app (a song keeps playing while you text). YouTube plays in YouTube's own player
   (it has to stay visible); without YouTube, iTunes previews (30 seconds) play as audio. */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const store = {get(k) {try {return localStorage.getItem(k);} catch (_) {return null;}}, set(k, v) {try {localStorage.setItem(k, v);} catch (_) { /* this visit only */ }}};
  async function req(body) {
    const r = await fetch(TG_CFG.wave_api, body ? {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)} : {});
    let data; try {data = await r.json();} catch (_) {throw new Error("Wave didn't answer. Try again.");}
    if (!r.ok) throw new Error(data.error || "Something went wrong.");
    return data;
  }
  const art = (t, cls = "") => t.art ? `<img class="wv-art ${cls}" src="${esc(t.art)}" alt="" loading="lazy">` : `<span class="wv-art wv-art-none ${cls}" aria-hidden="true">♪</span>`;
  const av = (p, cls = "") => p?.avatar ? `<img class="wv-av ${cls}" src="${esc(p.avatar)}" alt="">` : `<span class="wv-av wv-av-letter ${cls}">${esc((p?.name || "?")[0])}</span>`;
  const ytSearch = (t) => "https://www.youtube.com/results?search_query=" + encodeURIComponent(`${t.artist || ""} ${t.title}`.trim());

  // ---- the player (global) -----------------------------------------------------------------------------------
  let ytReady = null;
  function loadYT() {
    if (window.YT && window.YT.Player) return Promise.resolve(true);
    if (!ytReady) ytReady = new Promise((ok) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {prev && prev(); ok(true);};
      const s = document.createElement("script"); s.src = "https://www.youtube.com/iframe_api";
      s.onerror = () => {ytReady = null; s.remove(); ok(false);};  // (blocked or offline: say so, try again next time)
      document.head.appendChild(s);
    });
    return ytReady;
  }

  const P = {
    track: null, owner: "", yt: null, audio: null, session: null, shown: 0, said: [], tick: null, caption: "", ended: false, sayBusy: false,
    el() {
      let el = document.getElementById("wavePlayer");
      if (!el) {
        el = document.createElement("aside"); el.id = "wavePlayer"; el.className = "wv-player"; el.hidden = true;
        el.setAttribute("aria-label", "Now playing");
        document.body.appendChild(el);
        el.addEventListener("click", (e) => {const b = e.target.closest("[data-pact]"); if (b) this.act(b.dataset.pact);});
        el.addEventListener("keydown", (e) => {if (e.target.id === "wvSay" && e.key === "Enter") {e.preventDefault(); this.act("say");}});
      }
      return el;
    },
    person() {return this.session && W.person(this.session.slug);},
    async play(track, owner = "", session = null) {
      this.stop(false);
      this.track = track; this.owner = owner; this.session = session; this.shown = 0; this.said = []; this.caption = ""; this.ended = false;
      if (!track.yt && !track.preview && owner) {
        try {const out = await req({action: "resolve", owner, id: track.id}); Object.assign(track, out.track); W.render();} catch (_) { /* below */ }
      }
      this.render(); if (W.data) W.render();  // (the row that's playing shows it)
      if (track.yt) {
        if (!(await loadYT())) {this.problem = "YouTube didn't load here."; this.render(); return;}
        if (this.track !== track) return;
        this.yt = new YT.Player("wvVideo", {videoId: track.yt, width: "100%", height: "100%", playerVars: {autoplay: 1, playsinline: 1, rel: 0},
          events: {onStateChange: (e) => {if (e.data === YT.PlayerState.ENDED) this.finish(1);}, onError: () => {this.problem = "This video won't play here. Fix its link, or open it on YouTube."; this.render();}}});
      } else if (track.preview) {
        this.audio = document.getElementById("wvAudio");
        this.audio.src = track.preview; this.audio.play().catch(() => {});
        this.audio.onended = () => this.finish(1);
      }
      this.tick = setInterval(() => this.step(), 400);
    },
    progress() {
      try {
        if (this.yt && this.yt.getDuration) {const d = this.yt.getDuration(); return d ? this.yt.getCurrentTime() / d : 0;}
        if (this.audio && this.audio.duration) return this.audio.currentTime / this.audio.duration;
      } catch (_) { /* not ready */ }
      return 0;
    },
    step() {
      const s = this.session; if (!s || this.ended) return;
      const p = this.progress(), due = s.comments.filter((c) => c.at <= p);
      if (due.length > this.shown) {
        this.shown = due.length; this.caption = due[due.length - 1].text; this.said.push({who: "them", text: this.caption});
        this.render();
      }
    },
    async finish(heard) {
      if (this.ended) return;
      this.ended = true;
      const s = this.session;
      if (s) {
        if (heard > 0.8 && s.after) {this.caption = s.after; this.said.push({who: "them", text: s.after});}
        this.render();
        try {await req({action: "end", id: s.id, heard});} catch (_) { /* the chat misses it */ }
        W.refreshLater();
      } else this.render();
    },
    stop(close = true) {
      clearInterval(this.tick);
      if (this.session && !this.ended) this.finish(this.progress());
      try {this.yt && this.yt.destroy();} catch (_) { /* gone */ }
      this.yt = null;
      if (this.audio) {this.audio.pause(); this.audio.removeAttribute("src");}
      this.problem = "";
      if (close) {this.track = null; this.session = null; this.render(); if (W.data) W.render();}
    },
    async act(a) {
      if (a === "close") return this.stop(true);
      if (a === "mini") {this.mini = !this.mini; return this.render();}
      if (a === "open") return window.open(this.track.link || ytSearch(this.track), "_blank", "noopener");
      if (a === "fix") return W.fixLink(this.track, this.owner, () => this.play(this.track, this.owner, this.session));
      if (a === "say") {
        const inp = document.getElementById("wvSay"), text = inp?.value.trim();
        if (!text || this.sayBusy || !this.session) return;
        this.sayBusy = true; this.said.push({who: "you", text}); inp.value = ""; this.render();
        try {const out = await req({action: "say", id: this.session.id, text, at: this.progress()}); this.caption = out.say; this.said.push({who: "them", text: out.say});}
        catch (err) {this.said.push({who: "note", text: err.message});}
        this.sayBusy = false; this.render(); document.getElementById("wvSay")?.focus();
      }
    },
    render() {
      const el = this.el(), t = this.track;
      if (!t) {el.hidden = true; el.innerHTML = ""; document.body.classList.remove("wv-playing"); return;}
      el.hidden = false; document.body.classList.add("wv-playing"); el.classList.toggle("is-mini", !!this.mini);
      const who = this.person(), s = this.session;
      const keep = document.getElementById("wvVideo");  // (the YouTube player stays where it is between redraws)
      const keepAudio = document.getElementById("wvAudio");  // (and so does the preview, mid-song)
      const together = s ? `<div class="wv-together"><div class="wv-with">${av(who, "wv-av-sm")}<b>${esc(who?.name || "")}</b><span>${this.ended ? "listened with you" : "listening with you"}</span></div>
          <div class="wv-said" id="wvSaid">${this.said.map((l) => `<p class="is-${l.who}">${l.who === "you" ? "" : l.who === "note" ? "⚠ " : ""}${esc(l.text)}</p>`).join("") || `<p class="wv-quiet">…</p>`}</div>
          ${this.ended ? "" : `<div class="wv-sayrow"><input id="wvSay" maxlength="500" placeholder="${this.sayBusy ? esc(who?.name || "They") + " is answering…" : "Say something…"}" ${this.sayBusy ? "disabled" : ""} autocomplete="off"><button type="button" data-pact="say" aria-label="Say it">➤</button></div>`}</div>` : "";
      el.innerHTML = `<div class="wv-now">${art(t, "wv-art-sm")}<div class="wv-now-text"><b>${esc(t.title)}</b><span>${esc(t.artist || "")}</span></div>
          <button type="button" class="wv-x" data-pact="mini" aria-label="${this.mini ? "Show the player" : "Make it small"}" aria-expanded="${!this.mini}">${this.mini ? "▴" : "▾"}</button>
          <button type="button" class="wv-x" data-pact="close" aria-label="Stop and close">✕</button></div>
        ${t.yt ? `<div class="wv-video" id="wvVideoBox"></div>` : t.preview ? `<audio id="wvAudio" controls preload="auto"></audio><p class="wv-note">A 30-second preview. <button type="button" class="wv-link" data-pact="open">The whole song ↗</button></p>`
          : `<p class="wv-note">Couldn't find it to play here. <button type="button" class="wv-link" data-pact="open">Find it on YouTube ↗</button> and <button type="button" class="wv-link" data-pact="fix">paste its link</button>.</p>`}
        ${this.problem ? `<p class="wv-note">${esc(this.problem)} <button type="button" class="wv-link" data-pact="fix">Fix the link</button></p>` : ""}
        ${s && t.yt && this.caption && !this.ended ? `<div class="wv-caption" aria-live="polite">${esc(this.caption)}</div>` : ""}${together}`;
      const box = document.getElementById("wvVideoBox");
      if (box) {
        if (keep && keep.tagName === "IFRAME") box.appendChild(keep);
        else {const d = document.createElement("div"); d.id = "wvVideo"; box.appendChild(d);}
      }
      const fresh = document.getElementById("wvAudio");
      if (fresh && keepAudio && keepAudio !== fresh && keepAudio.getAttribute("src")) {fresh.replaceWith(keepAudio); this.audio = keepAudio;}
      const said = document.getElementById("wvSaid"); if (said) said.scrollTop = said.scrollHeight;
    },
  };

  // ---- the app ---------------------------------------------------------------------------------------------------
  const W = {
    data: null, sel: store.get("wave-sel") || "mine", q: "", results: null, busy: "", error: "", dlg: null, keyOpen: false,
    root() {return document.getElementById("screenWaveRoot");},
    person(slug) {return (this.data?.people || []).find((p) => p.slug === slug);},
    async init() {
      const root = this.root(); if (!root) return;
      if (!root.dataset.bound) {
        root.dataset.bound = "1";
        root.addEventListener("click", (e) => {const b = e.target.closest("[data-act]"); if (b) {e.preventDefault(); this.act(b.dataset.act, b);}});
        root.addEventListener("input", (e) => {
          if (e.target.id === "wvQ") this.q = e.target.value;
          if (e.target.dataset.dlg) this.dlg[e.target.dataset.dlg] = e.target.value;
        });
        root.addEventListener("change", (e) => {if (e.target.dataset.dlg) this.dlg[e.target.dataset.dlg] = e.target.value;});
        root.addEventListener("keydown", (e) => {if (e.target.id === "wvQ" && e.key === "Enter") {e.preventDefault(); this.act("search");}});
      }
      this.render();
      try {this.data = await req(); this.error = "";} catch (err) {this.error = err.message;}
      if (this.sel !== "mine" && !this.person(this.sel)) this.sel = "mine";
      this.render();
    },
    refreshLater() {if (document.body.dataset.screenApp === "wave") setTimeout(() => this.init(), 300);},
    list() {return this.sel === "mine" ? this.data.mine : (this.person(this.sel)?.tracks || []);},

    render() {
      const root = this.root(); if (!root) return;
      if (!this.data) {root.innerHTML = `<div class="wv-shell"><p class="wv-muted">${esc(this.error || "Loading…")}</p></div>`; return;}
      const d = this.data, mine = this.sel === "mine", p = mine ? null : this.person(this.sel);
      const side = `<aside class="wv-side ${this.sel ? "is-behind" : ""}">
        <button type="button" class="wv-who ${mine ? "is-on" : ""}" data-act="sel" data-sel="mine"><span class="wv-av wv-av-me">♫</span><span><b>Your playlist</b><small>${d.mine.length} ${d.mine.length === 1 ? "song" : "songs"}</small></span></button>
        <h3 class="wv-sub">Their playlists</h3>
        ${d.people.map((x) => `<button type="button" class="wv-who ${this.sel === x.slug ? "is-on" : ""}" data-act="sel" data-sel="${esc(x.slug)}">${av(x)}<span><b>${esc(x.name)}</b><small>${x.tracks.length ? esc(x.taste || x.tracks.length + " songs") : "no playlist yet"}</small></span></button>`).join("") || '<p class="wv-muted">Start a chat to see what they listen to.</p>'}
        <button type="button" class="wv-link wv-keylink" data-act="key">⚙ ${d.has_key ? "YouTube search is on" : "Search YouTube (needs a key)"}</button>
      </aside>`;
      let main;
      if (this.keyOpen) main = this.keyView();
      else if (!this.sel) main = "";
      else if (mine) main = `<header class="wv-head"><button type="button" class="wv-btn wv-back" data-act="sel" data-sel="">←</button><div><h2>Your playlist</h2><p class="wv-muted">Show them a song with a few words, or listen to it together.</p></div></header>
        <div class="wv-search"><input id="wvQ" value="${esc(this.q)}" placeholder="${d.has_key ? "Search YouTube, or paste a YouTube link" : "Search songs (30-second previews), or paste a YouTube link"}" autocomplete="off"><button type="button" class="wv-btn wv-primary" data-act="search" ${this.busy ? "disabled" : ""}>${this.busy === "search" ? "…" : "Find"}</button></div>
        ${this.results ? `<div class="wv-results"><div class="wv-results-head"><b>Found</b><button type="button" class="wv-link" data-act="clear">Close</button></div>${this.results.length ? this.results.map((t, i) => `<div class="wv-row">${art(t)}<div class="wv-row-text"><b>${esc(t.title)}</b><span>${esc(t.artist)}${t.yt ? " · YouTube" : t.preview ? " · preview" : ""}</span></div><div class="wv-row-acts"><button type="button" class="wv-icon" data-act="play-result" data-i="${i}" aria-label="Play">▶</button><button type="button" class="wv-btn" data-act="add" data-i="${i}">+ Add</button></div></div>`).join("") : '<p class="wv-muted">Nothing found. Try the artist and the title, or paste a YouTube link.</p>'}</div>` : ""}
        ${d.mine.length ? d.mine.map((t) => this.row(t, "mine")).join("") : '<p class="wv-empty">Nothing here yet. Find a song, or paste a YouTube link.</p>'}`;
      else main = `<header class="wv-head"><button type="button" class="wv-btn wv-back" data-act="sel" data-sel="">←</button>${av(p, "wv-av-lg")}<div><h2>${esc(p.name)}'s playlist</h2><p class="wv-muted">${p.taste ? esc(p.taste) : "What they'd really listen to, in their words."}</p></div>
          ${p.tracks.length ? `<button type="button" class="wv-btn" data-act="more" ${this.busy ? "disabled" : ""}>${this.busy === "more" ? "Thinking…" : "↻ New songs"}</button>` : ""}</header>
        ${p.tracks.length ? p.tracks.map((t) => this.row(t, p.slug)).join("") : `<div class="wv-blank"><div class="wv-blank-ico">🎧</div><p>What does ${esc(p.name)} listen to?</p><button type="button" class="wv-btn wv-primary" data-act="make" ${this.busy ? "disabled" : ""}>${this.busy === "make" ? `${esc(p.name)} is thinking…` : `Ask ${esc(p.name)}`}</button><p class="wv-muted">Real songs, picked from who they are, each with a word on why.</p></div>`}`;
      root.innerHTML = `${OS.head("wave", {sub: "Your playlist and theirs. Show someone a song, or listen to one together."})}<div class="wv-shell ${this.sel ? "has-sel" : ""}">${side}<section class="wv-main">${this.error ? `<div class="wv-alert">${esc(this.error)}</div>` : ""}${main}</section></div>${this.dlg ? this.dialog() : ""}`;
    },
    row(t, owner) {
      const mine = owner === "mine", p = mine ? null : this.person(owner);
      const playing = P.track === t || (P.track && P.track.id === t.id && P.owner === owner);
      return `<article class="wv-row ${playing ? "is-playing" : ""}">${art(t)}<div class="wv-row-text"><b>${esc(t.title)}</b><span>${esc(t.artist)}${t.by === "chat" ? " · sent in the chat" : ""}</span>${t.why ? `<q>${esc(t.why)}</q>` : ""}</div>
        <div class="wv-row-acts"><button type="button" class="wv-icon" data-act="play" data-owner="${esc(owner)}" data-id="${esc(t.id)}" aria-label="Play">▶</button>
          ${mine ? `<button type="button" class="wv-btn" data-act="show" data-owner="mine" data-id="${esc(t.id)}" title="Send it in a chat, with a few words">💬 Show</button><button type="button" class="wv-btn" data-act="together" data-owner="mine" data-id="${esc(t.id)}">🎧 Together</button>`
            : `<button type="button" class="wv-btn" data-act="together" data-owner="${esc(owner)}" data-id="${esc(t.id)}" title="${esc(p.name)} picks it, and you listen together">🎧 With ${esc(p.name)}</button><button type="button" class="wv-icon" data-act="keep" data-owner="${esc(owner)}" data-id="${esc(t.id)}" title="Add to your playlist" aria-label="Add to your playlist">+</button>`}
          <details class="wv-more"><summary class="wv-icon" aria-label="More">⋯</summary><div>
            <button type="button" data-act="fix" data-owner="${esc(owner)}" data-id="${esc(t.id)}">🔗 Use a YouTube link</button>
            <a href="${esc(t.link || ytSearch(t))}" target="_blank" rel="noopener noreferrer">↗ Open ${t.link ? "it" : "on YouTube"}</a>
            ${mine ? `<button type="button" data-act="note" data-id="${esc(t.id)}">✏️ Your note</button><button type="button" data-act="remove" data-id="${esc(t.id)}" class="is-danger">Remove</button>` : ""}</div></details></div></article>`;
    },
    dialog() {
      const g = this.dlg, t = g.track, people = this.data.people;
      const title = g.kind === "show" ? "Show them a song" : "Listen together";
      return `<div class="wv-dlg-back" data-act="dlg-close"></div><div class="wv-dlg" role="dialog" aria-label="${title}">
        <h3>${title}</h3><div class="wv-row is-static">${art(t)}<div class="wv-row-text"><b>${esc(t.title)}</b><span>${esc(t.artist)}</span></div></div>
        <label>With<select data-dlg="slug">${people.map((x) => `<option value="${esc(x.slug)}" ${g.slug === x.slug ? "selected" : ""}>${esc(x.name)} · ${esc(x.chat)}</option>`).join("")}</select></label>
        <label>${g.kind === "show" ? "A few words with it" : "Say something as it starts"} <span class="wv-muted">(optional)</span><textarea data-dlg="comment" rows="2" maxlength="300" placeholder="${g.kind === "show" ? "this is SO us / you'll hate this / the second verse…" : "remember this one?"}">${esc(g.comment || "")}</textarea></label>
        <p class="wv-muted">${g.kind === "show" ? "It goes to your chat as a song card; they answer the way they would." : "It plays here; they react as it goes, and you can talk. The chat remembers it."}</p>
        <div class="wv-acts"><button type="button" class="wv-btn wv-primary" data-act="dlg-go" ${this.busy ? "disabled" : ""}>${this.busy === "dlg" ? "…" : g.kind === "show" ? "Send to the chat" : "▶ Play together"}</button><button type="button" class="wv-btn" data-act="dlg-close">Cancel</button></div></div>`;
    },
    keyView() {
      return `<header class="wv-head"><button type="button" class="wv-btn wv-back" data-act="key">←</button><div><h2>YouTube search</h2><p class="wv-muted">${this.data.has_key ? "A key is saved." : "Optional."}</p></div></header>
        <div class="wv-card"><p>Without a key, songs are found on iTunes and play as 30-second previews. A pasted YouTube link always plays in full.</p>
        <p>With a <b>YouTube Data API key</b>, songs are found on YouTube and play in full. It's free (about 100 searches a day, and songs are remembered once found): in Google Cloud Console, create a project, enable “YouTube Data API v3”, then Credentials → Create API key.</p>
        <div class="wv-search"><input id="wvKey" type="password" placeholder="${this.data.has_key ? "Paste a new key to replace it" : "AIza…"}" autocomplete="off"><button type="button" class="wv-btn wv-primary" data-act="key-save">Save</button>${this.data.has_key ? '<button type="button" class="wv-btn" data-act="key-clear">Remove</button>' : ""}</div>
        <p class="wv-muted">Kept encrypted, used only for searching songs.</p></div>`;
    },
    find(owner, id) {return (owner === "mine" ? this.data.mine : this.person(owner)?.tracks || []).find((t) => t.id === id);},
    fixLink(t, owner, then) {
      const url = prompt(`Paste a YouTube link for “${t.title}”:`);
      if (!url) return;
      if (!owner) {t.yt = (url.match(/(?:v=|youtu\.be\/|shorts\/|embed\/)([A-Za-z0-9_-]{11})/) || [])[1] || ""; t.preview = ""; return then && then();}
      req({action: "link", owner, id: t.id, url}).then((out) => {Object.assign(t, out.track); this.render(); then && then();}).catch((err) => alert(err.message));
    },
    async act(a, el) {
      const owner = el.dataset.owner, id = el.dataset.id;
      try {
        if (a === "sel") {this.sel = el.dataset.sel; this.keyOpen = false; this.results = null; store.set("wave-sel", this.sel || "mine"); return this.render();}
        if (a === "key") {this.keyOpen = !this.keyOpen; if (!this.sel) this.sel = "mine"; return this.render();}
        if (a === "key-save" || a === "key-clear") {
          const key = document.getElementById("wvKey")?.value.trim();
          if (a === "key-save" && !key) return;
          const out = await req({action: "key", key, clear: a === "key-clear"}); this.data.has_key = out.has_key; this.keyOpen = false; return this.render();
        }
        if (a === "search") {
          if (!this.q.trim()) return;
          this.busy = "search"; this.render();
          if (/youtu\.?be/.test(this.q)) {this.data = await req({action: "add", url: this.q.trim()}); this.q = ""; this.results = null;}
          else this.results = (await req({action: "search", q: this.q})).results;
          return;
        }
        if (a === "clear") {this.results = null; return this.render();}
        if (a === "play-result") return P.play(this.results[+el.dataset.i]);
        if (a === "add") {this.data = await req({action: "add", track: this.results[+el.dataset.i]}); return this.render();}
        if (a === "play") return P.play(this.find(owner, id), owner);
        if (a === "keep") {const t = this.find(owner, id); this.data = await req({action: "add", track: {...t, why: "", id: undefined}}); this.flash(el, "✓"); return;}
        if (a === "fix") return this.fixLink(this.find(owner, id), owner);
        if (a === "note") {const t = this.find("mine", id); const why = prompt("Your note on this song:", t.why || ""); if (why === null) return; this.data = await req({action: "note", id, why}); return this.render();}
        if (a === "remove") {if (!confirm("Remove it from your playlist?")) return; this.data = await req({action: "remove", id}); return this.render();}
        if (a === "make" || a === "more") {this.busy = a; this.render(); this.data = await req({action: "playlist", slug: this.sel, again: a === "more"}); return;}
        if (a === "show" || a === "together") {
          if (owner !== "mine") return this.listen(this.find(owner, id), owner, "them", "");
          const people = this.data.people;
          if (!people.length) throw new Error("Start a chat first.");
          this.dlg = {kind: a, track: this.find(owner, id), owner, slug: store.get("wave-with") || people[0].slug, comment: ""};
          if (!this.person(this.dlg.slug)) this.dlg.slug = people[0].slug;
          return this.render();
        }
        if (a === "dlg-close") {this.dlg = null; return this.render();}
        if (a === "dlg-go") {
          const g = this.dlg; store.set("wave-with", g.slug);
          if (g.kind === "together") {this.dlg = null; this.render(); return this.listen(g.track, g.owner, "user", g.comment || "", g.slug);}
          const who = this.person(g.slug); this.dlg = null; this.render();
          return this.showInChat(who.thread_id, g.track, g.comment || "");
        }
      } catch (err) {
        this.error = err.message; this.render();
        setTimeout(() => {if (this.error === err.message) {this.error = ""; this.render();}}, 6000);
      } finally {if (this.busy) {this.busy = ""; this.render();}}
    },
    flash(el, text) {const was = el.textContent; el.textContent = text; setTimeout(() => {el.textContent = was;}, 1200);},
    async listen(track, owner, picked, comment, slug) {
      slug = slug || owner;
      const who = this.person(slug);
      P.play(track, owner === "mine" || this.person(owner) ? owner : "", null);
      P.session = {id: 0, slug, comments: [], after: ""}; P.said = [{who: "note", text: `${who?.name || "They"} is putting on headphones…`}]; P.render();
      try {
        const out = await req({action: "listen", slug, thread_id: who?.thread_id, track, picked_by: picked, comment});
        if (P.track !== track) return;  // (another song started meanwhile)
        P.session = out.session; P.said = comment ? [{who: "you", text: comment}] : []; P.shown = 0; P.render(); P.step();
      } catch (err) {P.session = null; P.said = []; P.render(); this.error = err.message; this.render();}
    },
    // 💬 a song shown in the chat, with your words: their reply comes as usual
    async showInChat(threadId, track, comment) {
      TG.switchApp("messenger");
      const ok = await TG.selectThread(threadId);
      if (ok === false) return;
      TG.sendUserMessage({text: comment, song: {title: track.title, artist: track.artist, yt: track.yt, preview: track.preview, art: track.art, link: track.link}});
    },
  };

  window.WAVE = W; window.WAVE_PLAYER = P;
  // from the chat: a song card's ▶ and 🎧
  W.playSong = (song) => P.play({...song});
  W.listenTo = async (song, slug, yours) => {
    if (!W.data) {try {W.data = await req();} catch (_) {return;}}
    W.listen({...song}, "", yours ? "user" : "them", "", slug);
  };
  window.addEventListener("screen-app-changed", (e) => {if (e.detail?.app === "wave") W.init();});
})();
