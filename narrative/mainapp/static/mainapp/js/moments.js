/* 📸 Moments: the photo app. Stories (the statuses) on top, the feed, everyone's profile, comments and likes.
   A character's picture is drawn the first time it's developed (until then, a placeholder). */
(() => {
  "use strict";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const store = {get(k) {try {return localStorage.getItem(k);} catch (_) {return null;}}, set(k, v) {try {localStorage.setItem(k, v);} catch (_) { /* this visit only */ }}};
  const I = {
    heart: "M12 20s-7-4.4-9.2-9C1.4 7.9 3.3 4.5 6.6 4.5c2 0 3.4 1.2 5.4 3.3 2-2.1 3.4-3.3 5.4-3.3 3.3 0 5.2 3.4 3.8 6.5C19 15.6 12 20 12 20z",
    comment: "M4 5h16v11H9l-5 4z",
    plus: "M12 5v14 M5 12h14",
    spark: "M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z",
    bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4z M10 20a2 2 0 0 0 4 0",
    gear: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M19 12l2-1-1-3-2 .3-1.4-1.4L17 5l-3-1-1 2h-2L10 4 7 5l.4 2L6 8.3 4 8l-1 3 2 1v0l-2 1 1 3 2-.3 1.4 1.4L7 19l3 1 1-2h2l1 2 3-1-.4-2 1.4-1.4 2 .3 1-3z",
    back: "M15 5l-7 7 7 7",
    camera: "M4 8h3l2-3h6l2 3h3v11H4z M12 10.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z",
    pin: "M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11z M12 8a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    close: "M6 6l12 12 M18 6L6 18",
    grid: "M4 4h7v7H4z M13 4h7v7h-7z M4 13h7v7H4z M13 13h7v7h-7z",
    trash: "M5 7h14 M9 7V4h6v3 M7 7l1 13h8l1-13",
  };
  const icon = (n, s = 20, fill = false) => `<svg aria-hidden="true" width="${s}" height="${s}" viewBox="0 0 24 24" fill="${fill ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${I[n]}"/></svg>`;

  async function call(body) {
    const r = await fetch(TG_CFG.moments_api, body ? {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)} : {});
    let data; try {data = await r.json();} catch (_) {throw new Error("Moments didn't answer. Try again.");}
    if (!r.ok) throw new Error(data.error || "Something went wrong.");
    return data;
  }
  async function phone(body) {  // the chats' own endpoint (statuses' pictures, the chat photos)
    const r = await fetch(TG_CFG.api, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": TG_CFG.csrf}, body: JSON.stringify(body)});
    const data = await r.json().catch(() => ({}));
    if (!r.ok || data.error) throw new Error(data.error || "Something went wrong.");
    return data;
  }

  const M = {
    data: null, view: "feed", who: null, postId: null, busy: "", error: "", panel: "", compose: null, viewer: null, gallery: null,
    seenStories: new Set((store.get("moments-seen") || "").split(",").filter(Boolean)),

    root() {return document.getElementById("momentsRoot");},
    /* the post, the composer, the panels and the stories viewer: on the page itself, above every app */
    layer() {
      let el = document.getElementById("momentsLayer");
      if (!el) {el = document.createElement("div"); el.id = "momentsLayer"; el.className = "mm-layer"; document.body.append(el); this.bind(el);}
      return el;
    },
    async init() {
      const root = this.root(); if (!root) return;
      this.bind(root);
      if (!this.data) root.innerHTML = this.head() + '<p class="mm-empty">Loading…</p>';
      await this.load();
    },
    bind(root) {
      if (root.dataset.bound) return;
      root.dataset.bound = "1";
      {
        root.addEventListener("click", (e) => {
          const b = e.target.closest("[data-act]"); if (!b || b.disabled) return;
          if (b.tagName !== "INPUT" && b.tagName !== "LABEL") e.preventDefault();
          this.act(b.dataset.act, b, e);
        });
        root.addEventListener("dblclick", (e) => {const ph = e.target.closest("[data-like-photo]"); if (ph) this.like(ph.dataset.likePhoto, true, ph);});
        root.addEventListener("change", (e) => {
          if (e.target.id === "mmFile") this.upload(e.target);
          if (e.target.dataset.setting) this.saveSetting(e.target.dataset.setting, e.target.value);
        });
        root.addEventListener("input", (e) => {if (e.target.dataset.compose) this.compose[e.target.dataset.compose] = e.target.value;});
        root.addEventListener("keydown", (e) => {
          if (e.target.id === "mmComment" && e.key === "Enter" && !e.shiftKey) {e.preventDefault(); this.act("comment", e.target);}
        });
        if (root.id === "momentsRoot") document.addEventListener("keydown", (e) => {
          if (e.key === "Escape" && (this.postId || this.compose || this.panel) && !this.viewer) {this.postId = null; this.compose = null; this.panel = ""; return this.render();}
          if (!this.viewer) return;
          if (e.key === "Escape") this.closeViewer();
          if (e.key === "ArrowRight") this.step(1);
          if (e.key === "ArrowLeft") this.step(-1);
        });
      }
    },
    async load() {
      try {this.data = await call(); this.error = "";} catch (err) {this.error = err.message;}
      this.render();
    },
    reload() {if (this.data) this.load();},
    person(key) {return this.data?.people?.[key] || {name: key === "crowd" ? "someone" : key, handle: "", avatar: ""};},
    post(id) {return this.data?.posts?.find((p) => p.id === id);},

    /* ---------- drawing ---------- */
    head() {
      const unread = this.data?.unread || 0;
      return OS.head("moments", {sub: "Photos from your characters and you. Their stories are on top; the chats remember what they saw.", actions:
        `<button type="button" class="mm-btn mm-primary" data-act="new-post" aria-label="New post">${icon("plus", 16)}<span class="mm-lbl">New post</span></button>
         <button type="button" class="mm-btn" data-act="generate" ${this.busy ? "disabled" : ""} title="Someone from a chat posts now" aria-label="See what's new">${icon("spark", 16)}<span class="mm-lbl">${this.busy === "generate" ? "Posting…" : "See what's new"}</span></button>
         <button type="button" class="mm-icon" data-act="panel" data-panel="activity" aria-label="Activity" title="Activity">${icon("bell", 18)}${unread ? `<i class="mm-dot">${unread}</i>` : ""}</button>
         <button type="button" class="mm-icon" data-act="panel" data-panel="settings" aria-label="Settings" title="Settings">${icon("gear", 18)}</button>`});
    },
    avatar(p, size = 34, ring = false) {
      const inner = p.avatar ? `<img src="${esc(p.avatar)}" alt="">` : `<span>${esc((p.name || p.handle || "?").replace(/^@/, "").slice(0, 1).toUpperCase())}</span>`;
      return `<span class="mm-av ${ring ? "has-ring" : ""} ${ring === "seen" ? "is-seen" : ""}" style="--s:${size}px">${inner}</span>`;
    },
    render() {
      const root = this.root(); if (!root) return;
      if (!this.data) {root.innerHTML = this.head() + `<p class="mm-empty">${esc(this.error || "Loading…")}</p>`; return;}
      let main;
      if (this.view === "profile") main = this.profileView(this.who);
      else main = this.storiesRow() + this.feed();
      root.innerHTML = `${this.head()}
        ${this.error ? `<p class="mm-error" role="alert">${esc(this.error)} <button type="button" class="mm-link" data-act="dismiss">OK</button></p>` : ""}
        <div class="mm-layout"><main class="mm-main">${main}</main>${this.side()}</div>`;
      const over = (this.postId ? this.postModal(this.post(this.postId)) : "") + (this.compose ? this.composer() : "")
        + (this.panel ? this.panelView() : "") + (this.viewer ? this.viewerView() : "");
      const layer = this.layer(), typed = layer.querySelector("#mmComment")?.value || "";
      layer.innerHTML = over;
      document.body.classList.toggle("mm-locked", !!over);
      if (typed && layer.querySelector("#mmComment") && this.busy !== "comment") layer.querySelector("#mmComment").value = typed;
      if (this.viewer) this.armViewer();
      if (this.postId) layer.querySelector(".mm-comments")?.scrollTo(0, 1e6);
    },
    storiesRow() {
      const st = this.data.stories || {}, me = this.person("user");
      const order = Object.keys(st).filter((k) => k !== "user" && st[k].live.length)
        .sort((a, b) => this.unseen(a) - this.unseen(b) || st[b].live.at(-1).ts - st[a].live.at(-1).ts).reverse();
      const mine = st.user?.live?.length;
      return `<div class="mm-stories" role="list" aria-label="Stories">
        <button type="button" class="mm-story" data-act="${mine ? "story" : "add-story"}" data-key="user" role="listitem">
          ${this.avatar(me, 62, mine ? (this.unseen("user") ? true : "seen") : false)}${mine ? "" : `<i class="mm-story-plus">+</i>`}<small>Your story</small></button>
        ${order.map((k) => `<button type="button" class="mm-story" data-act="story" data-key="${esc(k)}" role="listitem">
          ${this.avatar(this.person(k), 62, this.unseen(k) ? true : "seen")}<small>${esc(this.person(k).name)}</small></button>`).join("")}
        ${!order.length ? `<p class="mm-stories-note">Their statuses from the chats show up here as stories for two days.</p>` : ""}
      </div>`;
    },
    unseen(key) {return (this.data.stories?.[key]?.live || []).some((s) => !this.seenStories.has(s.id));},
    feed() {
      const posts = this.data.posts || [];
      if (!posts.length) return `<div class="mm-blank">${icon("camera", 38)}<h3>Nothing posted yet</h3>
        <p>Post a photo of your own, or press <b>See what's new</b> and someone from a chat will post. They also post on their own after a lot has happened in a chat (see the settings).</p></div>`;
      return posts.map((p) => this.card(p)).join("");
    },
    photo(p, big = false) {
      const ph = p.photo || {};
      if (ph.url) return `<div class="mm-photo" data-like-photo="${esc(p.id)}"><img src="${esc(ph.url)}" alt="${esc(ph.prompt || p.caption || "")}" loading="lazy"
        onerror="this.closest('.mm-photo').classList.add('is-broken')"><span class="mm-burst">${icon("heart", 80, true)}</span></div>`;
      const drawing = this.busy === "draw:" + p.id;
      return `<div class="mm-photo is-blank ${big ? "is-big" : ""}">
        <div class="mm-develop">${icon("camera", 30)}<p>${esc(ph.prompt || "A photo")}</p>
          ${p.author !== "user" ? `<button type="button" class="mm-btn mm-primary" data-act="draw" data-id="${esc(p.id)}" ${this.busy ? "disabled" : ""}>${drawing ? "Developing…" : "Develop the photo · 1 picture"}</button>` : ""}</div></div>`;
    },
    likers(p) {
      const named = (p.liked_by || []).map((k) => this.person(k).name);
      if (p.user_liked) named.unshift("you");
      const total = +p.likes || 0;
      if (!total) return "";
      if (!named.length) return `<b>${esc(p.likes_label)} ${total === 1 ? "like" : "likes"}</b>`;
      const rest = total - named.length;
      return `Liked by <b>${esc(named.slice(0, 2).join(", "))}</b>${rest > 0 ? ` and <b>${rest.toLocaleString()} others</b>` : named.length > 2 ? ` and <b>${named.length - 2} others</b>` : ""}`;
    },
    handleOf(c) {return c.author === "crowd" ? (c.handle || "someone").replace(/^@/, "") : this.person(c.author).handle?.replace(/^@/, "") || this.person(c.author).name;},
    card(p) {
      const a = this.person(p.author), comments = p.comments || [];
      return `<article class="mm-card">
        <header class="mm-card-head">
          <button type="button" class="mm-person" data-act="profile" data-key="${esc(p.author)}">${this.avatar(a, 34, this.data.stories?.[p.author]?.live?.length ? (this.unseen(p.author) ? true : "seen") : false)}
            <span><b>${esc(a.handle?.replace(/^@/, "") || a.name)}</b>${p.location ? `<small>${esc(p.location)}</small>` : p.tags_user ? `<small>with ${esc(this.person("user").name)}</small>` : ""}</span></button>
          <span class="mm-chat" title="Who sees it: ${esc((p.chat_titles || []).join(", ") || "nobody")}">${esc(p.author === "user" ? (p.chats?.length ? (p.chat_titles || []).join(", ") : "All your chats") : (p.chat_titles || [])[0] || "")}</span>
        </header>
        ${this.photo(p)}
        <div class="mm-actions">
          <button type="button" class="mm-icon ${p.user_liked ? "is-liked" : ""}" data-act="like" data-id="${esc(p.id)}" aria-label="${p.user_liked ? "Unlike" : "Like"}" aria-pressed="${p.user_liked ? "true" : "false"}">${icon("heart", 24, p.user_liked)}</button>
          <button type="button" class="mm-icon" data-act="open" data-id="${esc(p.id)}" aria-label="Comments">${icon("comment", 24)}</button>
        </div>
        <div class="mm-body">
          <p class="mm-likes">${this.likers(p)}</p>
          ${p.caption ? `<p><b>${esc(a.handle?.replace(/^@/, "") || a.name)}</b> ${esc(p.caption)}</p>` : ""}
          ${comments.length > 2 ? `<button type="button" class="mm-link" data-act="open" data-id="${esc(p.id)}">View all ${comments.length} comments</button>` : ""}
          ${comments.slice(-2).map((c) => `<p class="mm-c"><b>${esc(this.handleOf(c))}</b> ${esc(c.text)}</p>`).join("")}
          <button type="button" class="mm-time" data-act="open" data-id="${esc(p.id)}">${esc(p.when)}</button>
        </div>
      </article>`;
    },
    postModal(p) {
      if (!p) return "";
      const a = this.person(p.author);
      return `<div class="mm-shade" data-act="close-post"></div>
        <div class="mm-modal mm-post" role="dialog" aria-label="Post by ${esc(a.name)}">
          <div class="mm-post-pic">${this.photo(p, true)}</div>
          <div class="mm-post-side">
            <header class="mm-card-head">
              <button type="button" class="mm-person" data-act="profile" data-key="${esc(p.author)}">${this.avatar(a, 34)}<span><b>${esc(a.handle?.replace(/^@/, "") || a.name)}</b>${p.location ? `<small>${esc(p.location)}</small>` : ""}</span></button>
              <span class="mm-head-acts">
                ${`<button type="button" class="mm-icon" data-act="delete" data-id="${esc(p.id)}" aria-label="Delete the post" title="Delete the post">${icon("trash", 18)}</button>`}
                <button type="button" class="mm-icon" data-act="close-post" aria-label="Close">${icon("close", 18)}</button></span>
            </header>
            <div class="mm-comments">
              ${p.caption ? `<div class="mm-cm">${this.avatar(a, 28)}<p><b>${esc(a.handle?.replace(/^@/, "") || a.name)}</b> ${esc(p.caption)}<small>${esc(p.when)}</small></p></div>` : ""}
              ${(p.comments || []).map((c) => {
                const who = c.author === "crowd" ? {name: c.handle, avatar: ""} : this.person(c.author);
                return `<div class="mm-cm ${c.author === "crowd" ? "is-crowd" : ""}">${this.avatar(who, 28)}<p><b>${esc(this.handleOf(c))}</b> ${esc(c.text)}
                  ${c.author === "user" ? `<button type="button" class="mm-link mm-small" data-act="delete-comment" data-id="${esc(p.id)}" data-comment="${esc(c.id)}">Delete</button>` : ""}</p></div>`;
              }).join("") || '<p class="mm-empty">No comments yet.</p>'}
              ${this.busy === "comment" ? '<p class="mm-empty">They\'re typing…</p>' : ""}
            </div>
            <div class="mm-actions">
              <button type="button" class="mm-icon ${p.user_liked ? "is-liked" : ""}" data-act="like" data-id="${esc(p.id)}" aria-label="${p.user_liked ? "Unlike" : "Like"}">${icon("heart", 24, p.user_liked)}</button>
              <button type="button" class="mm-btn mm-small-btn" data-act="more-comments" data-id="${esc(p.id)}" ${this.busy ? "disabled" : ""} title="The people who see it comment">${icon("spark", 14)} More comments</button>
            </div>
            <p class="mm-likes mm-pad">${this.likers(p)}</p>
            <p class="mm-seen mm-pad">Seen in: ${esc((p.chat_titles || []).join(", ") || "no chat")}</p>
            <div class="mm-add"><input type="text" id="mmComment" class="mm-input" placeholder="Add a comment…" maxlength="600" ${this.busy ? "disabled" : ""}>
              <button type="button" class="mm-link" data-act="comment" data-id="${esc(p.id)}" ${this.busy ? "disabled" : ""}>Post</button></div>
          </div>
        </div>`;
    },
    profileView(key) {
      const a = this.person(key), st = this.data.stories?.[key] || {live: [], highlights: []};
      const posts = (this.data.posts || []).filter((p) => p.author === key);
      const tagged = key === "user" ? (this.data.posts || []).filter((p) => p.tags_user) : [];
      const tab = this.profileTab === "tagged" && key === "user" ? "tagged" : "posts";
      const shown = tab === "tagged" ? tagged : posts;
      return `<section class="mm-profile">
        <button type="button" class="mm-link mm-back" data-act="feed">${icon("back", 16)} Feed</button>
        <div class="mm-prof-top">
          <button type="button" class="mm-prof-av" data-act="${st.live.length ? "story" : key === "user" ? "add-story" : "noop"}" data-key="${esc(key)}">${this.avatar(a, 96, st.live.length ? (this.unseen(key) ? true : "seen") : false)}</button>
          <div class="mm-prof-info">
            <h2>${esc(a.handle?.replace(/^@/, "") || a.name)}</h2>
            <ul class="mm-stats"><li><b>${posts.length}</b> posts</li><li><b>${esc(a.followers || "0")}</b> followers</li><li><b>${esc(a.following || "0")}</b> following</li></ul>
            <p class="mm-prof-name"><b>${esc(a.name)}</b></p>
            ${a.bio ? `<p class="mm-bio">${esc(a.bio)}</p>` : ""}
            ${key === "user" ? `<button type="button" class="mm-btn" data-act="new-post">${icon("plus", 15)} New post</button>` : ""}
          </div>
        </div>
        ${st.highlights.length || key === "user" ? `<div class="mm-highlights" aria-label="Highlights">
          ${key === "user" ? `<button type="button" class="mm-hl" data-act="add-story"><span class="mm-hl-ring is-new">+</span><small>New</small></button>` : ""}
          ${st.highlights.slice(0, 20).map((s, i) => `<button type="button" class="mm-hl" data-act="highlight" data-key="${esc(key)}" data-i="${i}">
            <span class="mm-hl-ring">${s.image ? `<img src="${esc(s.image)}" alt="">` : `<span>${esc(s.emoji || "✨")}</span>`}</span><small>${esc((s.text || s.when || "").slice(0, 14))}</small></button>`).join("")}
        </div>` : ""}
        <nav class="mm-tabs">
          <button type="button" class="${tab === "posts" ? "is-on" : ""}" data-act="ptab" data-tab="posts">${icon("grid", 15)} Posts</button>
          ${key === "user" ? `<button type="button" class="${tab === "tagged" ? "is-on" : ""}" data-act="ptab" data-tab="tagged">Tagged</button>` : ""}
        </nav>
        ${shown.length ? `<div class="mm-grid">${shown.map((p) => `<button type="button" class="mm-tile" data-act="open" data-id="${esc(p.id)}" aria-label="${esc(p.caption || "A post")}">
            ${p.photo?.url ? `<img src="${esc(p.photo.url)}" alt="" loading="lazy">` : `<span class="mm-tile-blank">${icon("camera", 22)}<small>${esc((p.photo?.prompt || "").slice(0, 60))}</small></span>`}
            <span class="mm-tile-over">${icon("heart", 15, true)} ${esc(p.likes_label)} &nbsp; ${icon("comment", 15, true)} ${(p.comments || []).length}</span></button>`).join("")}</div>`
          : `<p class="mm-empty">${tab === "tagged" ? "Nobody has tagged you yet." : key === "user" ? "You haven't posted yet." : "No posts yet."}</p>`}
      </section>`;
    },
    side() {
      const me = this.person("user"), people = Object.keys(this.data.people || {}).filter((k) => k !== "user");
      return `<aside class="mm-side">
        <button type="button" class="mm-person mm-me" data-act="profile" data-key="user">${this.avatar(me, 48)}<span><b>${esc(me.handle?.replace(/^@/, "") || me.name)}</b><small>${esc(me.name)}</small></span></button>
        <h4>Profiles</h4>
        ${people.map((k) => {const p = this.person(k); return `<button type="button" class="mm-person" data-act="profile" data-key="${esc(k)}">${this.avatar(p, 34)}<span><b>${esc(p.handle?.replace(/^@/, "") || p.name)}</b><small>${esc(p.followers)} followers</small></span></button>`;}).join("") || '<p class="mm-empty">Your characters show up here.</p>'}
      </aside>`;
    },
    composer() {
      const c = this.compose, chats = this.data.chats || [];
      return `<div class="mm-shade" data-act="close-compose"></div>
        <div class="mm-modal mm-compose" role="dialog" aria-label="New post">
          <header class="mm-card-head"><b>New post</b><button type="button" class="mm-icon" data-act="close-compose" aria-label="Close">${icon("close", 18)}</button></header>
          <div class="mm-compose-body">
            <div class="mm-compose-pic">
              ${c.url ? `<img src="${esc(c.url)}" alt=""><button type="button" class="mm-link" data-act="unpick">Choose another</button>` : `
                <label class="mm-btn mm-primary">${icon("camera", 16)} Upload a photo<input type="file" id="mmFile" accept="image/*" hidden></label>
                <button type="button" class="mm-btn" data-act="pick-chat-photo">From your chats</button>
                ${this.busy === "upload" ? '<p class="mm-empty">Uploading…</p>' : ""}
                ${this.gallery ? `<div class="mm-pick">${this.gallery.length ? this.gallery.slice(0, 60).map((g) => `<button type="button" data-act="pick" data-url="${esc(g.url)}" title="${esc(g.from)} · ${esc(g.chat)}"><img src="${esc(g.url)}" alt="" loading="lazy"></button>`).join("") : '<p class="mm-empty">No photos in your chats yet.</p>'}</div>` : ""}`}
            </div>
            <div class="mm-compose-fields">
              <textarea class="mm-input" data-compose="caption" rows="3" maxlength="1000" placeholder="Write a caption…">${esc(c.caption || "")}</textarea>
              <input class="mm-input" data-compose="location" maxlength="80" placeholder="Add a location" value="${esc(c.location || "")}">
              <fieldset class="mm-chats"><legend>Who sees it</legend>
                <label><input type="checkbox" data-act="chat-all" ${!c.chats.length ? "checked" : ""}> All your chats</label>
                ${chats.map((t) => `<label><input type="checkbox" data-act="chat-pick" data-id="${t.id}" ${c.chats.includes(t.id) ? "checked" : ""}> ${esc(t.title)}</label>`).join("")}
              </fieldset>
              <p class="mm-hint">The people in those chats see it, may comment, and can bring it up in the chat.</p>
              <button type="button" class="mm-btn mm-primary" data-act="share" ${!c.url || this.busy ? "disabled" : ""}>${this.busy === "post" ? "Posting…" : "Share"}</button>
            </div>
          </div>
        </div>`;
    },
    panelView() {
      if (this.panel === "settings") {
        const s = this.data.settings || {};
        return `<div class="mm-shade" data-act="close-panel"></div><div class="mm-modal mm-panel" role="dialog" aria-label="Moments settings">
          <header class="mm-card-head"><b>Posting on their own</b><button type="button" class="mm-icon" data-act="close-panel" aria-label="Close">${icon("close", 18)}</button></header>
          <div class="mm-pad">
            <p class="mm-hint">After enough has happened in a chat and it goes quiet, someone in it may post. Only the words are written then; a picture is drawn when you develop it.</p>
            <label class="mm-field">How often<select data-setting="pace" class="mm-input">${[["often", "Often"], ["sometimes", "Sometimes"], ["rarely", "Rarely"], ["never", "Never"]].map(([v, n]) => `<option value="${v}" ${s.pace === v ? "selected" : ""}>${n}</option>`).join("")}</select></label>
            <label class="mm-field">Posts a day, at most<input type="number" min="0" max="10" data-setting="cap" class="mm-input" value="${esc(s.cap)}"></label>
            <p class="mm-hint">Today: ${esc(s.today || 0)} of ${esc(s.cap)}.</p>
          </div></div>`;
      }
      const notes = this.data.notes || [];
      const what = {comment: "commented:", like: "liked your post.", tag: "tagged you in a post."};
      return `<div class="mm-shade" data-act="close-panel"></div><div class="mm-modal mm-panel" role="dialog" aria-label="Activity">
        <header class="mm-card-head"><b>Activity</b><button type="button" class="mm-icon" data-act="close-panel" aria-label="Close">${icon("close", 18)}</button></header>
        <ul class="mm-notes">${notes.map((n) => {const p = this.post(n.post), who = this.person(n.by);
          return `<li><button type="button" class="mm-note ${n.seen ? "" : "is-new"}" data-act="open" data-id="${esc(n.post)}" ${p ? "" : "disabled"}>${this.avatar(who, 36)}
            <span><b>${esc(who.handle?.replace(/^@/, "") || who.name)}</b> ${esc(what[n.kind] || "")} ${n.text ? esc(n.text) : ""}</span>
            ${p?.photo?.url ? `<img src="${esc(p.photo.url)}" alt="">` : ""}</button></li>`;}).join("") || '<li class="mm-empty">Comments, likes and tags on your posts show up here.</li>'}</ul></div>`;
    },

    /* ---------- stories ---------- */
    viewerView() {
      const v = this.viewer, s = v.items[v.i], a = this.person(v.key);
      return `<div class="mm-viewer" role="dialog" aria-label="${esc(a.name)}'s story">
        <div class="mm-v-card">
          <div class="mm-bars">${v.items.map((_, i) => `<span class="${i < v.i ? "is-done" : i === v.i ? "is-now" : ""}"><i></i></span>`).join("")}</div>
          <header class="mm-v-head">${this.avatar(a, 32)}<b>${esc(a.handle?.replace(/^@/, "") || a.name)}</b><small>${esc(s.when)}${v.highlight ? " · highlight" : ""}</small>
            <button type="button" class="mm-icon" data-act="close-viewer" aria-label="Close">${icon("close", 20)}</button></header>
          <div class="mm-v-body">
            ${s.image ? `<img src="${esc(s.image)}" alt="">` : `<div class="mm-v-text"><span class="mm-v-emoji">${esc(s.emoji || "✨")}</span></div>`}
            ${s.text ? `<p class="mm-v-caption">${esc(s.text)}</p>` : ""}
            ${!s.image && s.prompt && v.key !== "user" ? `<button type="button" class="mm-btn mm-primary mm-v-draw" data-act="story-pic" ${this.busy ? "disabled" : ""}>${this.busy === "story-pic" ? "Making the picture…" : "Show the picture · 1 picture"}</button>` : ""}
          </div>
          <button type="button" class="mm-v-prev" data-act="vprev" aria-label="Previous"></button>
          <button type="button" class="mm-v-next" data-act="vnext" aria-label="Next"></button>
        </div></div>`;
    },
    openStory(key, highlight = -1) {
      const st = this.data.stories?.[key]; if (!st) return;
      const items = highlight >= 0 ? st.highlights : st.live;
      if (!items.length) return;
      const firstNew = items.findIndex((s) => !this.seenStories.has(s.id));
      this.viewer = {key, items, i: highlight >= 0 ? highlight : Math.max(0, firstNew), highlight: highlight >= 0};
      this.render();
    },
    armViewer() {
      clearTimeout(this._vt);
      const v = this.viewer, s = v.items[v.i];
      if (s?.id) {this.seenStories.add(s.id); store.set("moments-seen", [...this.seenStories].slice(-300).join(","));}
      if (this.busy !== "story-pic") this._vt = setTimeout(() => this.step(1), 6000);
    },
    step(d) {
      const v = this.viewer; if (!v) return;
      const i = v.i + d;
      if (i < 0) return;
      if (i >= v.items.length) {  // on to the next person's stories, as the row has them
        if (v.highlight) return this.closeViewer();
        const st = this.data.stories || {};
        const keys = ["user", ...Object.keys(st).filter((k) => k !== "user")].filter((k) => st[k]?.live?.length);
        const next = keys[keys.indexOf(v.key) + 1];
        return next ? this.openStory(next) : this.closeViewer();
      }
      v.i = i; this.render();
    },
    closeViewer() {clearTimeout(this._vt); this.viewer = null; this.render();},

    /* ---------- actions ---------- */
    async run(label, body, after) {
      this.busy = label; this.error = ""; this.render();
      try {
        const out = await call(body);
        this.data = out;
        if (out.warning) this.error = out.warning;
        after?.(out);
      } catch (err) {this.error = err.message;}
      this.busy = ""; this.render();
    },
    like(id, on, photoEl) {
      const p = this.post(id); if (!p) return;
      if (photoEl) {photoEl.classList.remove("is-burst"); void photoEl.offsetWidth; photoEl.classList.add("is-burst");}
      if (on === true && p.user_liked) return;
      const want = on ?? !p.user_liked;
      p.user_liked = want; p.likes = Math.max(0, (+p.likes || 0) + (want ? 1 : -1)); p.likes_label = (+p.likes).toLocaleString();
      this.render();
      call({action: "like", id, on: want}).then((d) => {this.data = d; this.render();}).catch((err) => {this.error = err.message; this.render();});
    },
    openPost(id) {
      if (document.body.dataset.screenApp !== "moments") TG.switchApp("moments");
      const go = () => {if (this.post(id)) {this.postId = id; this.render();}};
      if (this.data) go(); else this.init().then(go);
      call({action: "seen"}).then((d) => {this.data = d; if (window.ALERTS) ALERTS.load?.();}).catch(() => {});
    },
    async upload(input) {
      const f = input.files?.[0]; input.value = "";
      if (!f || !f.type.startsWith("image/")) return;
      this.busy = "upload"; this.render();
      try {
        const fd = new FormData(); fd.append("kind", "image"); fd.append("file", f);
        const r = await fetch(TG_CFG.api, {method: "POST", headers: {"X-CSRFToken": TG_CFG.csrf}, body: fd});
        const res = await r.json();
        if (!r.ok || !res.url) throw new Error(res.error || "The picture didn't upload.");
        this.compose.url = res.url;
      } catch (err) {this.error = err.message;}
      this.busy = ""; this.render();
    },
    async saveSetting(name, value) {
      await this.run("", {action: "settings", [name]: name === "cap" ? +value : value});
    },
    async act(a, el, ev) {
      const id = el.dataset.id;
      if (a === "noop") return;
      if (a === "dismiss") {this.error = ""; return this.render();}
      if (a === "feed") {this.view = "feed"; return this.render();}
      if (a === "profile") {this.view = "profile"; this.who = el.dataset.key; this.profileTab = "posts"; this.postId = null; this.panel = ""; this.render(); return this.root()?.scrollIntoView?.({block: "start"});}
      if (a === "ptab") {this.profileTab = el.dataset.tab; return this.render();}
      if (a === "open") {this.postId = id; this.panel = ""; return this.render();}
      if (a === "close-post") {this.postId = null; return this.render();}
      if (a === "like") return this.like(id);
      if (a === "draw") return this.run("draw:" + id, {action: "draw", id});
      if (a === "comment") {
        const input = document.getElementById("mmComment"), text = input?.value.trim();
        if (!text) return;
        const pid = id || this.postId;
        return this.run("comment", {action: "comment", id: pid, text});
      }
      if (a === "more-comments") return this.run("comment", {action: "more_comments", id});
      if (a === "delete-comment") return this.run("", {action: "delete_comment", id, comment: el.dataset.comment});
      if (a === "delete") {
        const p = this.post(id);
        if (!confirm(p?.author === "user" ? "Delete your post?" : `Delete ${this.person(p?.author).name}'s post? It's gone from Moments; the chat may still remember it.`)) return;
        this.postId = null;
        return this.run("", {action: "delete", id, confirm_theirs: true});
      }
      if (a === "generate") return this.run("generate", {action: "generate", thread_id: TG?.state?.active_thread?.id || 0}, (out) => {this.view = "feed"; if (out.made?.[0]) this.postId = null;});
      if (a === "panel") {
        this.panel = el.dataset.panel; this.render();
        if (this.panel === "activity" && this.data.unread) call({action: "seen"}).then((d) => {this.data = d; this.render(); window.ALERTS?.load?.();}).catch(() => {});
        return;
      }
      if (a === "close-panel") {this.panel = ""; return this.render();}
      if (a === "new-post") {this.compose = {url: "", caption: "", location: "", chats: []}; this.gallery = null; this.postId = null; return this.render();}
      if (a === "close-compose") {this.compose = null; return this.render();}
      if (a === "unpick") {this.compose.url = ""; return this.render();}
      if (a === "pick") {this.compose.url = el.dataset.url; return this.render();}
      if (a === "pick-chat-photo") {
        try {this.gallery = (await phone({action: "gallery"})).photos || [];} catch (err) {this.error = err.message;}
        return this.render();
      }
      if (a === "chat-all") {this.compose.chats = []; return this.render();}
      if (a === "chat-pick") {
        const n = +id, c = this.compose.chats;
        this.compose.chats = c.includes(n) ? c.filter((x) => x !== n) : [...c, n];
        return this.render();
      }
      if (a === "share") {
        const c = this.compose;
        return this.run("post", {action: "post", photo_url: c.url, caption: c.caption, location: c.location, chats: c.chats},
          (out) => {this.compose = null; this.view = "feed"; if (out.made?.[0]) this.postId = out.made[0];});
      }
      if (a === "add-story") return TG.openStoryModal("user");
      if (a === "story") return this.openStory(el.dataset.key);
      if (a === "highlight") return this.openStory(el.dataset.key, +el.dataset.i);
      if (a === "close-viewer") return this.closeViewer();
      if (a === "vnext") return this.step(1);
      if (a === "vprev") return this.step(-1);
      if (a === "story-pic") {
        const v = this.viewer, s = v.items[v.i];
        this.busy = "story-pic"; clearTimeout(this._vt); this.render();
        try {
          const out = await phone({action: "story_picture", owner: v.key, story_id: s.id});
          s.image = out.story?.image_url || "";
        } catch (err) {this.error = err.message;}
        this.busy = ""; return this.render();
      }
    },
  };
  window.MOMENTS = M;
  window.addEventListener("screen-app-changed", (e) => {
    if (e.detail?.app === "moments") return M.init();
    if (M.postId || M.compose || M.panel || M.viewer) {clearTimeout(M._vt); M.postId = null; M.compose = null; M.panel = ""; M.viewer = null; M.render();}
  });
})();
