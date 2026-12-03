/* Subtext: the cast's social feed.
 *
 * A feed (everything, what your character can see, locked posts, AITA), the status updates at the top, a composer,
 * "new posts" from the characters, a post's thread with replies, and People: each locked account's followers.
 * Locked posts show who has seen them; "Who knows" ticks a character as knowing a post because of the story.
 */
(function () {
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const api = () => (window.TG_CFG && TG_CFG.subtext_api) || "/main/screen/subtext/api/";
  const rich = (v) => esc(v).replace(/@[\w.]+/g, (m) => `<span class="sx-at">${m}</span>`);  // @handles stand out
  const ACCOUNT_LABEL = {main: "Main", burner: "Locked", aita: "AITA"};

  async function call(body) {
    const opts = body ? {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)} : {};
    const resp = await fetch(api(), opts);
    let data;
    try {data = await resp.json();} catch (_) {throw new Error(`The server returned an unreadable response (HTTP ${resp.status}).`);}
    if (!resp.ok || data.error) throw new Error(data.error || `HTTP ${resp.status}`);
    return data;
  }

  const SX = {
    data: null, view: "feed", filter: "all", world: (() => {try {return +localStorage.getItem("sx-world") || 0;} catch (_) {return 0;}})(), open: null, busy: "", error: "", note: "",
    wave: {who: [], mode: "any", topic: ""}, compose: {account: "main", text: "", title: "", replies: true},

    root() {return document.getElementById("subtextRoot");},
    // 📣 1234 -> "1.2k"
    big(n) {n = +n || 0; return n >= 10000 ? Math.round(n / 1000) + "k" : n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, "") + "k" : String(n);},
    kindTag(p) {
      const icon = {"hot take": "🌶", vent: "😤", musing: "💭", observation: "👀", question: "❓", brag: "✨", recommendation: "📌",
        shitpost: "🤪", memory: "🕰", "about the chats": "💬"}[p.kind];
      return icon ? `<span class="sx-kind">${icon} ${esc(p.kind)}</span>` : "";
    },
    stranger(c) {return {name: (c.handle || "@someone").replace(/^@/, ""), handle: c.handle || "@someone", avatar: ""};},
    person(key) {return (this.data?.people || {})[key] || {name: "Someone", handle: "@someone", burner: "@someone_priv", avatar: ""};},
    characters() {return Object.values(this.data?.people || {}).filter((p) => p.key !== "user");},
    post(id) {return (this.data?.posts || []).find((p) => p.id === id);},

    async init() {
      if (!this.data && TG.state?.subtext?.people) this.data = TG.state.subtext;
      this.render();
      try {this.data = (await call()).subtext; this.error = "";} catch (e) {this.error = e.message;}
      this.render();
    },

    async act(body, busy = "working", after = null) {
      this.keep();
      this.busy = busy; this.error = ""; this.render();
      try {
        const data = await call(body);
        this.data = data.subtext;
        if (after) after(data);
      } catch (e) {this.error = e.message;}
      this.busy = ""; this.render();
    },

    keep() {  // what's typed survives a redraw
      const root = this.root();
      if (!root) return;
      const v = (sel) => root.querySelector(sel);
      if (v("#sxText")) this.compose.text = v("#sxText").value;
      if (v("#sxTitle")) this.compose.title = v("#sxTitle").value;
      if (v("#sxTopic")) this.wave.topic = v("#sxTopic").value;
      if (v("#sxReply")) this.replyDraft = v("#sxReply").value;
    },

    /* ---------- rendering ---------- */

    render() {
      const root = this.root();
      if (!root) return;
      if (!this.data) {root.innerHTML = `<div class="sx-shell"><p class="sx-muted">Loading Subtext…</p></div>`; return;}
      const main = this.view === "people" ? this.peopleView() : this.view === "profile" ? this.profileView(this.who)
        : this.view === "notes" ? this.notesView() : this.open ? this.threadView(this.post(this.open)) : this.feedView();
      root.innerHTML = `<div class="sx-shell">
          <header class="sx-head">
            <div><h2>Subtext</h2><p class="sx-muted">What they post, and who has seen it.</p></div>
            <nav class="sx-nav" aria-label="Subtext">
              <button type="button" class="${this.view === "feed" ? "is-on" : ""}" onclick="SUBTEXT.go('feed')">Feed</button>
              <button type="button" class="${this.view === "people" || this.view === "profile" ? "is-on" : ""}" onclick="SUBTEXT.go('people')">People</button>
              <button type="button" class="${this.view === "notes" ? "is-on" : ""}" onclick="SUBTEXT.go('notes')" aria-label="Notifications">🔔${this.data.unread ? ` <b class="sx-count">${this.data.unread}</b>` : ""}</button>
            </nav>
          </header>
          ${this.error ? `<div class="sx-alert" role="alert">${esc(this.error)}</div>` : ""}
          ${this.busy ? `<div class="sx-busy" role="status"><span class="sx-dot"></span>${esc(this.busyText())}</div>` : ""}
          <div class="sx-cols"><main class="sx-main">${main}</main>
            ${this.view === "feed" && !this.open ? `<aside class="sx-side">${this.wavePanel()}</aside>` : ""}</div>
        </div>`;
    },

    busyText() {
      return {wave: "They're writing new posts…", post: "Posting…", replies: "Getting replies…", photo: "Drawing the photo…",
              forward: "Sending it to the DM…"}[this.busy] || "Saving…";
    },

    go(view) {
      this.keep(); this.view = view; this.open = null; this.render(); this.root()?.scrollTo?.(0, 0);
      if (view === "notes" && this.data.unread) this.markSeen();
    },
    async markSeen() {
      try {this.data = (await call({action: "notes_seen"})).subtext;} catch (_) { /* stays unread */ }
      const badge = document.getElementById("subtextDockBadge");
      if (badge) badge.style.display = "none";
    },
    profile(key) {this.keep(); this.view = "profile"; this.who = key; this.open = null; this.render(); this.root()?.scrollTo?.(0, 0);},

    // 🌍 several chats with the same character are separate worlds: show one chat's (plus what fits every chat), or all
    inWorld(item) {return !this.world || !item.chat || item.chat === this.world;},
    setWorld(id) {
      this.keep(); this.world = +id || 0;
      try {localStorage.setItem("sx-world", String(this.world));} catch (_) { /* only for this visit */ }
      this.render();
    },
    worldPicker() {
      const chats = this.data.chats || [];
      if (chats.length < 2) return "";
      if (this.world && !chats.some((c) => c.id === this.world)) this.world = 0;
      return `<label class="sx-world">🌍 World
        <select class="sx-select" onchange="SUBTEXT.setWorld(this.value)" aria-label="Which chat's world to show">
          <option value="0">All chats (may contradict)</option>
          ${chats.map((c) => `<option value="${c.id}" ${this.world === c.id ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select>
        <span class="sx-muted">Each chat is its own story; posts that grew out of a chat belong to it.</span></label>`;
    },
    chatTag(p) {
      return p.chat ? `<span class="sx-kind" title="This post grew out of this chat, and belongs to its world">💬 ${esc(p.chat_title || "a chat")}</span>` : "";
    },

    statusStrip() {
      const list = (this.data.statuses || []).filter((s) => this.inWorld(s));
      if (!list.length) return "";
      return `<section class="sx-status" aria-label="Status updates">${list.map((s) => {
        const who = this.person(s.key);
        return `<div class="sx-status-item" title="${esc(who.name)}: ${esc(s.text)}">
          ${this.avatar(who, "sx-av-ring")}<span class="sx-status-name">${esc(who.name.split(" ")[0])}</span>
          <span class="sx-status-text">${esc(s.emoji)} ${esc(s.text)}</span></div>`;
      }).join("")}</section>`;
    },

    feedView() {
      const posts = (this.data.posts || []).filter((p) => this.inWorld(p)).filter((p) => this.filter === "all" ? true : this.filter === "mine" ? p.you_see
        : this.filter === "burner" ? p.account === "burner" : this.filter === "aita" ? p.account === "aita" : true);
      const tab = (id, label) => `<button type="button" class="${this.filter === id ? "is-on" : ""}" onclick="SUBTEXT.setFilter('${id}')">${label}</button>`;
      return `${this.worldPicker()}${this.statusStrip()}
        ${this.composer()}
        <div class="sx-tabs" role="tablist">${tab("all", "Everything")}${tab("mine", "What you can see")}${tab("burner", "Locked")}${tab("aita", "AITA")}</div>
        ${posts.length ? posts.map((p) => this.card(p)).join("") : `<p class="sx-empty">Nothing here yet. Ask for new posts, or post something yourself.</p>`}`;
    },

    setFilter(f) {this.keep(); this.filter = f; this.render();},

    composer() {
      const c = this.compose, me = this.person("user");
      return `<section class="sx-compose">
        ${this.avatar(me)}
        <div class="sx-compose-body">
          <select class="sx-select" onchange="SUBTEXT.keep(); SUBTEXT.compose.account = this.value; SUBTEXT.render()" aria-label="Post as">
            <option value="main" ${c.account === "main" ? "selected" : ""}>${esc(me.handle)} (main)</option>
            <option value="burner" ${c.account === "burner" ? "selected" : ""}>🔒 ${esc(me.burner)} (locked)</option>
            <option value="aita" ${c.account === "aita" ? "selected" : ""}>Anonymous AITA thread</option></select>
          ${c.account === "aita" ? `<input class="sx-input" id="sxTitle" value="${esc(c.title)}" placeholder="AITA for…">` : ""}
          <textarea class="sx-input" id="sxText" rows="2" placeholder="${c.account === "burner" ? "Only your followers will see this." : "What's happening? @handle to pull someone in"}">${esc(c.text)}</textarea>
          ${c.quote ? `<div class="sx-quote-wrap">${this.quoted(c.quote)}<button type="button" class="sx-link" onclick="SUBTEXT.keep(); SUBTEXT.compose.quote = null; SUBTEXT.render()">Don't quote</button></div>` : ""}
          <div class="sx-row">
            <label class="sx-check"><input type="checkbox" ${c.replies ? "checked" : ""} onchange="SUBTEXT.compose.replies = this.checked"> Let them reply</label>
            <button type="button" class="sx-btn sx-primary" onclick="SUBTEXT.postIt()" ${this.busy ? "disabled" : ""}>Post</button>
          </div>
        </div></section>`;
    },

    wavePanel() {
      const w = this.wave;
      const wide = window.matchMedia("(min-width: 901px)").matches;
      return `<details class="sx-panel sx-fold" ${wide || this.waveOpen ? "open" : ""} ontoggle="SUBTEXT.waveOpen = this.open">
        <summary><h3>New posts</h3></summary>
        <p class="sx-muted">The characters post from what's going on in your chats. Leave everyone off to let the first few post.</p>
        <div class="sx-chips">${this.characters().map((p) => `<button type="button" class="sx-chip ${w.who.includes(p.key) ? "is-on" : ""}"
          aria-pressed="${w.who.includes(p.key)}" onclick="SUBTEXT.toggleWho('${esc(p.key)}')">${esc(p.name)}</button>`).join("")}</div>
        <label class="sx-field">What kind
          <select class="sx-select" onchange="SUBTEXT.wave.mode = this.value">
            ${[["any", "Whatever they'd post"], ["main", "Main posts"], ["burner", "Locked posts"], ["aita", "An AITA thread"]]
              .map(([v, l]) => `<option value="${v}" ${w.mode === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="sx-field">About <span class="sx-muted">(optional)</span>
          <input class="sx-input" id="sxTopic" value="${esc(w.topic)}" placeholder="last night's argument, the new job…"></label>
        <button type="button" class="sx-btn sx-primary sx-wide" onclick="SUBTEXT.getWave()" ${this.busy ? "disabled" : ""}>Get new posts</button>
      </details>
      <section class="sx-panel"><h3>On their own</h3>
        <p class="sx-muted">Chats you said yes to (when they started, or in Time & Look) can turn into posts, and characters may text you about posts they saw.
        So far today: ${this.data.daily?.today || 0}.</p>
        <label class="sx-row sx-cap">At most <input class="sx-input" type="number" min="0" max="30" value="${Number(this.data.daily?.cap ?? 6)}"
          onchange="SUBTEXT.setCap(this.value)" aria-label="At most this many a day"> a day</label></section>
      <section class="sx-panel sx-howto"><h3>Who sees what</h3>
        <p class="sx-muted">Main posts and AITA threads: everyone (but nobody knows who wrote an AITA thread). Locked posts: only that account's followers.
        Tick <b>knows</b> on a post when the story let someone see it anyway. What they've seen reaches the phone chats.</p></section>`;
    },

    toggleWho(key) {
      this.keep();
      const w = this.wave.who;
      this.wave.who = w.includes(key) ? w.filter((k) => k !== key) : [...w, key];
      this.render();
    },

    avatar(p, extra = "") {
      return p.avatar ? `<img class="sx-av ${extra}" src="${esc(p.avatar)}" alt="">`
        : `<span class="sx-av sx-av-letter ${extra}" aria-hidden="true">${esc((p.name || "?").trim()[0] || "?")}</span>`;
    },

    byline(p) {
      const who = this.person(p.author);
      if (p.account === "aita") return `<span class="sx-name">Anonymous</span> <span class="sx-tag sx-tag-aita">AITA</span>
        ${p.author === "user" ? `<span class="sx-muted">(you)</span>` : `<span class="sx-muted" title="Only you, and those who know, can tell">(${esc(who.name)})</span>`}`;
      return `<button type="button" class="sx-name sx-name-link" onclick="SUBTEXT.profile('${esc(p.author)}')">${esc(who.name)}</button>
        <span class="sx-handle">${p.account === "burner" ? "🔒 " + esc(who.burner) : esc(who.handle)}</span>`;
    },

    seenLine(p) {
      const names = (keys) => keys.map((k) => esc(this.person(k).name) + ((p.knows_auto || {})[k] ? `<span title="Bulba noticed: ${esc((p.knows || {})[k])} (${esc(p.knows_auto[k])})">🥔</span>` : "")).join(", ");
      const knows = Object.keys(p.knows || {});
      if (p.account === "main" && !knows.length && !(this.data.follows || {})[p.author]) return "";
      const parts = [];
      if (p.account === "main" && (this.data.follows || {})[p.author]) parts.push(`Main followers: ${names(p.followers) || "nobody"}`);
      if (p.account === "burner") parts.push(p.followers.length ? `Followers: ${names(p.followers)}` : "No followers yet");
      if (knows.length) parts.push(`${p.account === "aita" ? "Know it's them" : "Know"}: ${names(knows)}`);
      if (p.account === "burner" && !p.you_see && p.author !== "user") parts.push("not you");
      return `<div class="sx-seen">${p.account === "burner" ? "🔒" : p.account === "aita" ? "🕶" : "👁"} ${parts.join(" · ")}
        <button type="button" class="sx-link" onclick="SUBTEXT.whoKnows('${esc(p.id)}')">Who knows?</button></div>`;
    },

    quoted(id) {
      const q = this.post(id);
      if (!q) return `<div class="sx-quote sx-muted">The quoted post is gone.</div>`;
      const who = this.person(q.author);
      return `<button type="button" class="sx-quote" onclick="SUBTEXT.openPost('${esc(q.id)}')">
        <span class="sx-by"><b>${q.account === "aita" ? "Anonymous" : esc(who.name)}</b> <span class="sx-handle">${q.account === "burner" ? "🔒 " + esc(who.burner) : q.account === "aita" ? "AITA" : esc(who.handle)}</span></span>
        ${q.title ? `<b>${esc(q.title)}</b>` : ""}<span>${esc(q.text)}</span></button>`;
    },

    card(p) {
      const who = this.person(p.author);
      const reacts = Object.entries(p.reactions || {});
      if (p.deleted && !this.showDeleted?.has(p.id)) return `<article class="sx-post sx-gone">
        <span class="sx-av sx-av-letter" aria-hidden="true">🗑</span><div class="sx-post-body">
        <div class="sx-muted">${esc(p.account === "aita" ? "An AITA thread" : who.name + "'s post")} was deleted${p.deleted.why ? `: ${esc(p.deleted.why)}` : ""}. Whoever saw it still remembers.</div>
        <div class="sx-actions"><button type="button" class="sx-act" onclick="SUBTEXT.reveal('${esc(p.id)}')">Show it</button></div></div></article>`;
      return `<article class="sx-post sx-${esc(p.account)} ${p.deleted ? "sx-was-deleted" : ""}">
        ${p.account === "aita" ? `<span class="sx-av sx-av-letter" aria-hidden="true">?</span>` : this.avatar(who)}
        <div class="sx-post-body">
          <div class="sx-by">${this.byline(p)} <span class="sx-muted">· ${esc(p.when)}</span> ${this.kindTag(p)}${this.chatTag(p)}</div>
          ${p.title ? `<div class="sx-title">${esc(p.title)}</div>` : ""}
          ${p.deleted ? `<div class="sx-deleted-tag">🗑 Deleted in the story</div>` : ""}
          <button type="button" class="sx-text" onclick="SUBTEXT.openPost('${esc(p.id)}')">${rich(p.text)}</button>
          ${p.quote ? this.quoted(p.quote) : ""}
          ${this.photo(p)}
          ${p.account === "aita" ? this.votes(p) : ""}
          ${this.seenLine(p)}
          <div class="sx-actions">
            <button type="button" class="sx-act" onclick="SUBTEXT.openPost('${esc(p.id)}')" aria-label="Replies">💬 ${this.big((p.comments || []).length + (p.crowd_more || 0))}</button>
            ${p.likes ? `<span class="sx-act sx-likes" title="Likes from people who follow them">♥ ${this.big(p.likes)}</span>` : ""}
            ${reacts.map(([e, keys]) => `<button type="button" class="sx-act ${keys.includes("user") ? "is-on" : ""}" onclick="SUBTEXT.react('${esc(p.id)}', '${e}')"
              title="${esc(keys.map((k) => this.person(k).name).join(", "))}">${e} ${keys.length}</button>`).join("")}
            <button type="button" class="sx-act" onclick="SUBTEXT.reactMenu('${esc(p.id)}', this)" aria-label="React">＋</button>
            ${p.you_see && !p.deleted ? `<button type="button" class="sx-act" onclick="SUBTEXT.quote('${esc(p.id)}')" title="Quote it in a post of yours">❝ Quote</button>` : ""}
            <button type="button" class="sx-act" onclick="SUBTEXT.forward('${esc(p.id)}')" title="Send it to someone in a DM">✈ Send</button>
            <button type="button" class="sx-act sx-act-end" onclick="SUBTEXT.remove('${esc(p.id)}')" aria-label="Delete post" title="Delete">🗑</button>
          </div>
        </div></article>`;
    },

    photo(p) {
      if (!p.photo) return "";
      if (p.photo.url) return `<img class="sx-photo" src="${esc(p.photo.url)}" alt="${esc(p.photo.prompt)}" loading="lazy" onclick="TG.viewImage?.(this.src)">`;
      return `<div class="sx-photo-wait"><span>📷 ${esc(p.photo.prompt)}</span>
        <button type="button" class="sx-btn" onclick="SUBTEXT.drawPhoto('${esc(p.id)}')" ${this.busy ? "disabled" : ""}>Draw it (1 picture)</button></div>`;
    },

    votes(p) {
      const v = p.votes || {};
      return `<div class="sx-votes">${["NTA", "YTA", "ESH"].map((k) => `<button type="button" class="sx-vote ${p.user_vote === k ? "is-on" : ""}"
        onclick="SUBTEXT.vote('${esc(p.id)}', '${k}')">${k} <b>${v[k.toLowerCase()] || 0}</b></button>`).join("")}</div>`;
    },

    threadView(p) {
      if (!p) {this.open = null; return this.feedView();}
      const replies = (p.comments || []).map((c) => {
        const crowd = c.author === "crowd", who = crowd ? this.stranger(c) : this.person(c.author);
        return `<div class="sx-reply ${crowd ? "sx-reply-crowd" : ""}">${this.avatar(who)}<div><div class="sx-by"><span class="sx-name">${esc(who.name)}</span>
          <span class="sx-handle">${crowd ? "" : c.account === "burner" ? "🔒 " + esc(who.burner) : esc(who.handle)}</span>
          ${c.verdict ? `<span class="sx-tag">${esc(c.verdict)}</span>` : ""}</div><p>${rich(c.text)}</p></div></div>`;
      }).join("");
      const canReply = p.you_see;
      return `<button type="button" class="sx-btn sx-back" onclick="SUBTEXT.openPost(null)">← Feed</button>
        ${this.card(p)}
        <section class="sx-thread">${replies || `<p class="sx-muted">No replies yet.</p>`}
          ${p.crowd_more ? `<p class="sx-muted sx-more">…and ${this.big(p.crowd_more)} more ${p.crowd_more === 1 ? "reply" : "replies"} from people who follow them</p>` : ""}</section>
        ${canReply ? `<section class="sx-compose sx-compose-reply">${this.avatar(this.person("user"))}<div class="sx-compose-body">
          <textarea class="sx-input" id="sxReply" rows="2" placeholder="Reply…">${esc(this.replyDraft || "")}</textarea>
          <div class="sx-row">
            ${p.account === "aita" ? `<select class="sx-select" id="sxVerdict" aria-label="Your verdict"><option value="">No verdict</option><option>NTA</option><option>YTA</option><option>ESH</option></select>` : "<span></span>"}
            <span class="sx-row-end"><button type="button" class="sx-btn" onclick="SUBTEXT.moreReplies('${esc(p.id)}')" ${this.busy ? "disabled" : ""}>Get replies</button>
            <button type="button" class="sx-btn sx-primary" onclick="SUBTEXT.reply('${esc(p.id)}')" ${this.busy ? "disabled" : ""}>Reply</button></span></div></div></section>`
          : `<p class="sx-note">You don't follow this locked account, so your character can't see it to reply. You can still read it, and get the followers' replies.
              <button type="button" class="sx-btn" onclick="SUBTEXT.moreReplies('${esc(p.id)}')" ${this.busy ? "disabled" : ""}>Get replies</button></p>`}`;
    },

    homePicker(key) {
      const theirs = (this.data.chats || []).filter((c) => c.members.includes(key));
      if (key === "user" || theirs.length < 2) return "";
      const home = this.data.homes?.[key];
      return `<label class="sx-field">Their posts follow the chat <span class="sx-muted">(the others are other worlds: what happens there stays there)</span>
        <select class="sx-select" onchange="SUBTEXT.setProfile('${esc(key)}', {home: this.value})">
          ${theirs.map((c) => `<option value="${c.id}" ${home === c.id ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select></label>`;
    },

    peopleView() {
      const everyone = [this.person("user"), ...this.characters()];
      return `<section class="sx-panel sx-people-intro"><h3>People</h3>
          <p class="sx-muted">Open someone to see their posts, how they use Subtext, and who follows them. Characters only know the posts they could see.</p></section>
        ${everyone.map((p) => {
          const pr = this.data.profiles?.[p.key] || {};
          const posts = (this.data.posts || []).filter((x) => x.author === p.key && x.account !== "aita").length;
          return `<button type="button" class="sx-person sx-person-row" onclick="SUBTEXT.profile('${esc(p.key)}')">
            <span class="sx-person-head">${this.avatar(p)}<span><b>${esc(p.name)}${p.key === "user" ? " (you)" : ""}</b>
              <span class="sx-muted">${esc(p.handle)}${pr.burner === false ? "" : " · 🔒 " + esc(p.burner)}</span></span></span>
            <span class="sx-muted">${posts} ${posts === 1 ? "post" : "posts"}${p.key === "user" ? "" : " · posts " + esc(pr.pace || "sometimes")}</span></button>`;
        }).join("")}`;
    },

    profileView(key) {
      const p = this.person(key), pr = this.data.profiles?.[key] || {};
      const everyone = [this.person("user"), ...this.characters()].filter((o) => o.key !== key);
      const mains = this.data.follows?.[key];
      const locked = this.data.burners?.[key]?.followers || [];
      const chips = (list, fn, on) => `<div class="sx-chips">${list.map((o) => `<button type="button" class="sx-chip ${on(o.key) ? "is-on" : ""}"
        aria-pressed="${on(o.key)}" onclick="${fn}('${esc(key)}', '${esc(o.key)}')">${esc(o.key === "user" ? "You" : o.name)}</button>`).join("")}</div>`;
      const posts = (this.data.posts || []).filter((x) => x.author === key && x.account !== "aita" && this.inWorld(x));
      const bio = key === "user" ? "" : this.data.bios?.[key] || "";
      return `<button type="button" class="sx-btn sx-back" onclick="SUBTEXT.go('people')">← People</button>
        <section class="sx-profile">
          <div class="sx-person-head">${this.avatar(p, "sx-av-big")}<div><h3>${esc(p.name)}${key === "user" ? " (you)" : ""}</h3>
            <div class="sx-muted">${esc(p.handle)}${pr.burner === false ? "" : " · 🔒 " + esc(p.burner)}</div>
            ${bio ? `<p class="sx-bio">${esc(bio)}</p>` : ""}</div></div>
          ${key === "user" ? "" : `<div class="sx-grid2">
            <label class="sx-field">How often they post
              <select class="sx-select" onchange="SUBTEXT.setProfile('${esc(key)}', {pace: this.value})">
                ${[["often", "Often"], ["sometimes", "Sometimes"], ["rarely", "Rarely: only when something gets to them"], ["never", "Never (they only read)"]]
                  .map(([v, l]) => `<option value="${v}" ${(pr.pace || "sometimes") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            <label class="sx-check sx-check-top"><input type="checkbox" ${pr.burner === false ? "" : "checked"} onchange="SUBTEXT.setProfile('${esc(key)}', {burner: this.checked})"> Has a locked account</label></div>`}
          ${this.homePicker(key)}
          <label class="sx-field">How well-known ${key === "user" ? "you are" : "they are"} <span class="sx-muted">(strangers who like and reply)</span>
            <select class="sx-select" onchange="SUBTEXT.setProfile('${esc(key)}', {reach: this.value})">
              ${[["tiny", "Tiny: friends and a few randoms"], ["small", "Small: a little following"], ["known", "Known: lots of followers"], ["famous", "Famous: replies by the hundreds"]]
                .map(([v, l]) => `<option value="${v}" ${(pr.reach || "small") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
          ${key === "user" ? "" : `
          <label class="sx-field">How they use Subtext <span class="sx-muted">(optional: what they post about, how they sound there)</span>
            <textarea class="sx-input" rows="2" onchange="SUBTEXT.setProfile('${esc(key)}', {how: this.value})" placeholder="Only photos of what she's reading; never replies to strangers">${esc(pr.how || "")}</textarea></label>`}
          <div class="sx-field">Who follows ${key === "user" ? "your" : esc(p.name) + "'s"} main account
            <label class="sx-check"><input type="checkbox" ${mains == null ? "checked" : ""} onchange="SUBTEXT.setMains('${esc(key)}', this.checked)"> Everyone</label>
            ${mains == null ? "" : chips(everyone, "SUBTEXT.toggleMain", (k) => mains.includes(k))}</div>
          ${pr.burner === false && key !== "user" ? "" : `<div class="sx-field">Who follows ${key === "user" ? "your" : esc(p.name) + "'s"} locked account
            ${chips(everyone, "SUBTEXT.toggleFollower", (k) => locked.includes(k))}</div>`}
        </section>
        <h3 class="sx-sub">Posts</h3>
        ${posts.length ? posts.map((x) => this.card(x)).join("") : `<p class="sx-empty">No posts yet.</p>`}`;
    },

    notesView() {
      const notes = this.data.notes || [];
      const what = {reply: "replied", mention: "mentioned you", reaction: "reacted", post: "posted"};
      return `<section class="sx-panel"><h3>Notifications</h3>
        ${notes.length ? notes.map((n) => {
          const who = this.person(n.by);
          return `<button type="button" class="sx-note-row ${n.seen ? "" : "is-new"}" onclick="SUBTEXT.go('feed'); SUBTEXT.openPost('${esc(n.post)}')">
            ${this.avatar(who)}<span><b>${esc(who.name)}</b> ${what[n.kind] || ""}: ${esc(n.text)}</span></button>`;
        }).join("") : `<p class="sx-muted">Nothing yet. Replies to you, mentions, reactions and posts that happen on their own show up here.</p>`}</section>`;
    },

    /* ---------- actions ---------- */

    openPost(id) {this.keep(); this.open = id; this.replyDraft = ""; this.render(); this.root()?.querySelector(".sx-main")?.scrollTo?.(0, 0);},

    postIt() {
      this.keep();
      const c = this.compose;
      if (!c.text.trim()) {this.error = "Write something first."; this.render(); return;}
      return this.act({action: "create_post", text: c.text, account: c.account, title: c.title, ask_replies: c.replies, quote: c.quote || ""}, "post",
        () => {this.compose = {...this.compose, text: "", title: "", quote: null};});
    },

    getWave() {this.keep(); return this.act({action: "generate_wave", character_slugs: this.wave.who, mode: this.wave.mode, topic: this.wave.topic}, "wave");},
    react(id, emoji) {return this.act({action: "react_post", post_id: id, emoji}, "");},
    vote(id, verdict) {return this.act({action: "vote_aita", post_id: id, verdict}, "");},
    drawPhoto(id) {return this.act({action: "generate_photo", post_id: id}, "photo");},
    moreReplies(id) {return this.act({action: "generate_replies", post_id: id}, "replies");},

    reply(id) {
      this.keep();
      const text = (this.replyDraft || "").trim();
      if (!text) return;
      const verdict = this.root().querySelector("#sxVerdict")?.value || "";
      return this.act({action: "add_comment", post_id: id, text, verdict}, "replies", () => {this.replyDraft = "";});
    },

    setProfile(key, change) {return this.act({action: "set_profile", owner: key, ...change}, "");},
    setCap(n) {return this.act({action: "set_cap", cap: Number(n)}, "");},
    setMains(owner, everyone) {return this.act({action: "set_main_followers", owner, everyone, followers: this.data.follows?.[owner] || []}, "");},
    toggleMain(owner, key) {
      const now = this.data.follows?.[owner] || [];
      return this.act({action: "set_main_followers", owner, everyone: false, followers: now.includes(key) ? now.filter((k) => k !== key) : [...now, key]}, "");
    },
    quote(id) {
      this.keep(); this.compose.quote = id; this.view = "feed"; this.open = null; this.render();
      this.root()?.querySelector("#sxText")?.focus();
    },
    reveal(id) {(this.showDeleted ||= new Set()).add(id); this.render();},

    toggleFollower(owner, key) {
      const now = this.data.burners?.[owner]?.followers || [];
      const next = now.includes(key) ? now.filter((k) => k !== key) : [...now, key];
      return this.act({action: "set_followers", owner, followers: next}, "");
    },

    reactMenu(id, btn) {
      const pal = this.data.reactions || [];
      EpDialog.open({title: "React", html: `<div class="sx-react-pick">${pal.map((e) => `<button type="button" class="sx-act" data-e="${e}">${e}</button>`).join("")}</div>`,
        onMount: (box, close) => box.querySelectorAll("[data-e]").forEach((b) => b.addEventListener("click", () => {close?.(); this.react(id, b.dataset.e);}))});
    },

    remove(id) {
      const p = this.post(id);
      if (!p) return;
      EpDialog.open({title: "Delete this post", html: `
          ${p.deleted ? "" : `<button type="button" class="ep-btn ep-btn-primary sx-wide" data-story>Delete it in the story</button>
          <p class="ep-dialog-p sx-muted">${p.author === "user" ? "You" : esc(this.person(p.author).name)} took it down. Whoever saw it still remembers it, and can bring it up.</p>`}
          <button type="button" class="ep-btn ep-btn-danger sx-wide" data-gone>Remove it from Subtext</button>
          <p class="ep-dialog-p sx-muted">As if it never happened: nobody remembers it.</p>`,
        onMount: (box, close) => {
          box.querySelector("[data-story]")?.addEventListener("click", () => {close?.(); this.act({action: "delete_in_story", post_id: id}, "");});
          box.querySelector("[data-gone]").addEventListener("click", () => {
            close?.(); if (this.open === id) this.open = null;
            this.act({action: "delete_post", post_id: id}, "");
          });
        }});
    },

    /* Who knows: followers see it anyway; anyone else can be ticked as knowing because of the story. */
    whoKnows(id) {
      const p = this.post(id);
      if (!p) return;
      const rows = this.characters().filter((c) => c.key !== p.author).map((c) => {
        const follows = p.account === "burner" && p.followers.includes(c.key);
        const how = (p.knows || {})[c.key];
        return `<label class="sx-know"><input type="checkbox" data-k="${esc(c.key)}" ${follows || how !== undefined ? "checked" : ""} ${follows ? "disabled" : ""}>
          <span><b>${esc(c.name)}</b> ${follows ? `<span class="sx-muted">follows the account</span>` : ""}
            ${(p.knows_auto || {})[c.key] ? `<span class="sx-muted">🥔 Bulba noticed, from ${esc(p.knows_auto[c.key])}</span>` : ""}</span>
          ${follows ? "" : `<input class="sx-input" data-how="${esc(c.key)}" value="${esc(how || "")}" placeholder="How they found out (optional)">`}</label>`;
      }).join("");
      EpDialog.open({title: p.account === "aita" ? "Who knows it's them" : "Who knows about this post", wide: true,
        html: `<p class="ep-dialog-p">${p.account === "aita" ? "Everyone can read an AITA thread. Tick who knows who wrote it." : "Ticked characters count as having seen it, because of the story. They can bring it up in the phone chats and reply to it."}</p>
          <div class="sx-knows">${rows || "<p>No one else to tick.</p>"}</div>
          <div class="ep-dialog-actions"><button type="button" class="ep-btn ep-btn-primary" data-save>Save</button></div>`,
        onMount: (box, close) => box.querySelector("[data-save]").addEventListener("click", async () => {
          const wanted = [];
          box.querySelectorAll("[data-k]:not(:disabled)").forEach((cb) => {
            const before = (p.knows || {})[cb.dataset.k] !== undefined;
            const how = box.querySelector(`[data-how="${CSS.escape(cb.dataset.k)}"]`)?.value || "";
            if (cb.checked !== before || (cb.checked && how !== ((p.knows || {})[cb.dataset.k] || ""))) wanted.push({key: cb.dataset.k, knows: cb.checked, how});
          });
          close?.();
          for (const w of wanted) await this.act({action: "set_knows", post_id: id, ...w}, "");
        })});
    },

    forward(id) {
      const p = this.post(id);
      if (!p) return;
      EpDialog.open({title: "Send it in a DM", html: `<label class="ep-dialog-text">To
          <select class="sx-select" data-to>${this.characters().map((c) => `<option value="${esc(c.key)}" ${c.key === p.author ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label>
          <label class="ep-dialog-text">With a message <span class="sx-muted">(optional)</span><textarea class="sx-input" data-msg rows="2" placeholder="Care to explain?"></textarea></label>
          <p class="ep-dialog-p sx-muted">They'll see it in your chat with them, and count as knowing it from then on.</p>
          <div class="ep-dialog-actions"><button type="button" class="ep-btn ep-btn-primary" data-send>Send</button></div>`,
        onMount: (box, close) => box.querySelector("[data-send]").addEventListener("click", () => {
          const to = box.querySelector("[data-to]").value, msg = box.querySelector("[data-msg]").value;
          close?.();
          this.act({action: "forward_to_telechat", post_id: id, char_slug: to, comment: msg}, "forward", (data) => {
            if (data.threads) TG.state.threads = data.threads;
            if (data.thread) {TG.switchApp("messenger"); TG.selectThread?.(data.thread.id);}
          });
        })});
    },
  };

  window.SUBTEXT = SX;
  window.addEventListener("screen-app-changed", (e) => {if (e.detail?.app === "subtext") SX.init();});
})();
