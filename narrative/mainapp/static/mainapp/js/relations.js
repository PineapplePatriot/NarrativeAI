/* 💞 The relationship matrix on the chat page (mainapp/relations.py): a strip under the reply with what changed and
   why, and a window with every pair's twelve axes, its label, the dam and its history. The app makes all of it
   (never the chat model). Player view hides feelings someone keeps sealed; Director shows everything; Hidden
   shows nothing until opened. */
(function () {
    const openBtn = document.getElementById('relOpen');
    let data = null, busy = false;
    const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[m]));
    const cookie = n => { const m = document.cookie.match('(^|;)\\s*' + n + '\\s*=\\s*([^;]+)'); return m ? decodeURIComponent(m.pop()) : ''; };
    async function post(body) {
        const resp = await fetch(window.location.href, { method: 'POST', body: JSON.stringify(body),
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') } });
        return resp.json().catch(() => ({}));
    }
    const MODE = { stranger: 'strangers', acquainted: 'acquaintances', warm: 'warm', 'slow-burn': 'slow burn',
        physical: 'physical', lovers: 'lovers', committed: 'committed', strained: 'strained', hostile: 'hostile',
        severed: 'estranged', unrequited: 'one-sided' };
    const emoji = a => (data && data.axes[a] ? data.axes[a].emoji : a);

    // --- the strip under the latest reply -------------------------------------------------------------------------
    function strip() {
        document.querySelectorAll('.rel-strip').forEach(el => el.remove());
        if (!data || data.settings.scope === 'off' || data.settings.view === 'hidden' || !data.last) return;
        const changes = (data.last.changes || []).filter(c => (c.events || []).length || Object.keys(c.moved || {}).length);
        if (!changes.length) return;
        const msgs = [...document.querySelectorAll('.message.assistant:not(#typingMessage)')];
        const host = msgs[msgs.length - 1];
        if (!host) return;
        const short = changes.map(c => {
            const moved = Object.entries(c.moved || {}).map(([a, [o, n]]) => `${emoji(a)}${o}→${n}`).join(' ');
            const ev = (c.events || []).map(e => e.label).join(', ');
            return `${esc(c.pair.replace('→', ' → '))}${ev ? ' · ' + esc(ev) : ''}${moved ? ' · ' + moved : ''}`;
        }).join('  |  ');
        const details = changes.map(c => `<div class="rel-strip-row"><b>${esc(c.pair.replace('→', ' → '))}</b>
            ${(c.events || []).map(e => `<div>• ${esc(e.label)}${e.quote ? ` <i>“${esc(e.quote)}”</i>` : ''}</div>`).join('')}
            ${Object.keys(c.moved || {}).length ? `<div>${Object.entries(c.moved).map(([a, [o, n]]) =>
                `${emoji(a)} ${esc(data.axes[a].name)} ${o}→${n} ${n > o ? '↑' : '↓'}`).join(' · ')}</div>` : ''}
            ${c.gate ? `<div>🚪 door: ${esc(c.gate[0])} → ${esc(c.gate[1])}</div>` : ''}
            ${c.mode ? `<div>🏷 ${esc(MODE[c.mode[0]] || c.mode[0])} → ${esc(MODE[c.mode[1]] || c.mode[1])}</div>` : ''}</div>`).join('');
        const el = document.createElement('details');
        el.className = 'rel-strip';
        el.innerHTML = `<summary>💞 ${short}</summary><div class="rel-strip-body">${details}
            <button type="button" class="link-btn" data-rel-open>Open the matrix</button></div>`;
        (host.querySelector('.message-content') || host).appendChild(el);
    }

    // --- the matrix window -----------------------------------------------------------------------------------------
    function bar(a, v) {
        const meta = data.axes[a];
        return `<div class="rel-axis" title="${esc(meta.name)}: ${esc(meta.means)}"><span>${meta.emoji}</span>
            <span class="rel-axis-name">${esc(meta.name)}</span><span class="rel-bar"><i style="width:${v / 20 * 100}%"></i></span><b>${v}</b></div>`;
    }
    function pairCard(p) {
        const head = `<div class="rel-pair-head"><b>${esc(p.from)} → ${esc(p.to)}</b> <span class="rel-mode">${esc(MODE[p.mode] || p.mode)}</span></div>`;
        if (p.hidden) return `<div class="rel-pair">${head}<p class="rel-muted">? ${esc(p.from)} keeps it to themselves for now.
            You'll see more as they open up.</p>${hist(p)}</div>`;
        const pos = ['E', 'L', 'Ph', 'Pr', 'Sg', 'Ag'], neg = ['M', 'Er', 'Ec', 'St', 'Ad', 'Pt'];
        const dam = p.dam || {};
        return `<div class="rel-pair">${head}
            <div class="rel-axes"><div>${pos.map(a => bar(a, p.axes[a])).join('')}</div><div>${neg.map(a => bar(a, p.axes[a])).join('')}</div></div>
            ${p.wall.length ? `<p>🧱 Wall: ${p.wall.map(w => w.split('-').map(emoji).join(' vs ')).join(', ')}</p>` : ''}
            <p class="rel-muted">🚪 Door: ${esc(dam.gate)} · shows it: ${dam.E === 'open' ? 'in what they do' : 'no'}${dam.L === 'open' ? ', in words' : ''}
            · filters: ${Object.entries(dam.filters || {}).map(([f, v]) => `${esc(f)} ${esc(v)}`).join(', ')}${dam.debt ? ' · ⚖️ unpaid debt' : ''}
            ${dam.intent ? `<br>Wants: ${esc(dam.intent)}` : ''}</p>${hist(p)}</div>`;
    }
    function hist(p) {
        const rows = (p.history || []).slice().reverse().filter(h => (h.events || []).length);
        if (!rows.length) return '';
        return `<details class="rel-hist"><summary>What moved it</summary>${rows.map(h => `<div>#${h.turn}: ${(h.events || [])
            .map(e => `${esc(e.label)}${e.quote ? ` <i>“${esc(e.quote)}”</i>` : ''}`).join('; ')}</div>`).join('')}</details>`;
    }
    function render(box) {
        const s = data.settings;
        const opt = (name, val, label) => `<label><input type="radio" name="${name}" value="${val}" ${s[name] === val ? 'checked' : ''}> ${label}</label>`;
        box.innerHTML = `<div class="rel-modal" role="dialog" aria-label="Relationship matrix">
            <div class="rel-modal-head"><h3>💞 Relationship matrix</h3><button type="button" class="link-btn" data-rel-close>✕</button></div>
            <div class="rel-settings"><div><b>Track</b> ${opt('scope', 'off', 'Off')} ${opt('scope', 'mine', 'Only my relationships')}
                ${opt('scope', 'all', 'Everyone, with each other too')}</div>
              <div><b>Show</b> ${opt('view', 'player', 'Player: only what my character could notice')}
                ${opt('view', 'director', 'Director: everything')} ${opt('view', 'hidden', 'Hidden: only here')}</div>
              <p class="rel-muted">Moved by what happens in the story, never set by the AI: one small background read after each reply
                (the trackers model). The chat model only reads how the characters feel about the people present, in words.</p></div>
            ${s.scope === 'off' ? '<p class="rel-muted">Off. Pick one of the options above to start tracking from the next reply.</p>'
              : data.pairs.length ? data.pairs.map(pairCard).join('') : '<p class="rel-muted">Nothing yet: it starts with the next reply.</p>'}
        </div>`;
    }
    function openMatrix() {
        let box = document.getElementById('relBox');
        if (!box) {
            box = document.createElement('div');
            box.id = 'relBox';
            box.className = 'rel-wrap';
            document.body.append(box);
            box.addEventListener('click', e => { if (e.target === box || e.target.closest('[data-rel-close]')) box.remove(); });
            box.addEventListener('change', async e => {
                const r = e.target.closest('input[type=radio]');
                if (!r) return;
                const next = await post({ action: 'relations_settings', [r.name]: r.value });
                if (next.success) { data = next; render(box); strip(); }
            });
        }
        const show = () => render(box);
        if (data) show(); else load().then(show);
    }

    async function load() {
        const d = await post({ action: 'relations' });
        if (d.success) { data = d; strip(); }
        return d;
    }
    async function update() {
        if (busy) return;
        busy = true;
        try {
            const d = await post({ action: 'update_relations' });
            if (d.success) { data = d; strip(); const box = document.getElementById('relBox'); if (box) render(box); }
        } finally { busy = false; }
    }

    document.addEventListener('click', e => { if (e.target.closest('[data-rel-open]')) { e.preventDefault(); openMatrix(); } });
    if (openBtn) openBtn.addEventListener('click', openMatrix);
    window.Relations = { afterReply(resp) { if (resp && resp.relations_due) update(); }, open: openMatrix, load };

    const style = document.createElement('style');
    style.textContent = `
        .rel-strip { margin-top: 8px; font-size: 12px; opacity: .85; border-top: 1px dashed rgba(255,255,255,.15); padding-top: 6px; }
        .rel-strip summary { cursor: pointer; list-style: none; }
        .rel-strip summary::-webkit-details-marker { display: none; }
        .rel-strip-body { margin-top: 6px; display: flex; flex-direction: column; gap: 6px; }
        .rel-wrap { position: fixed; inset: 0; background: rgba(0,0,0,.55); z-index: 80; display: grid; place-items: center; padding: 16px; }
        .rel-modal { background: #1b1f2e; color: #eef; border: 1px solid rgba(255,255,255,.12); border-radius: 16px; padding: 16px;
            width: min(760px, 100%); max-height: 90vh; overflow: auto; }
        .rel-modal-head { display: flex; justify-content: space-between; align-items: center; }
        .rel-modal-head h3 { margin: 0; }
        .rel-settings { display: flex; flex-direction: column; gap: 6px; font-size: 13px; margin: 8px 0 12px; }
        .rel-settings label { margin-right: 10px; white-space: nowrap; }
        .rel-muted { opacity: .7; font-size: 12px; }
        .rel-pair { border: 1px solid rgba(255,255,255,.1); border-radius: 12px; padding: 10px 12px; margin: 10px 0; }
        .rel-pair-head { display: flex; gap: 10px; align-items: baseline; }
        .rel-mode { font-size: 12px; padding: 1px 8px; border-radius: 99px; background: rgba(139,92,246,.25); }
        .rel-axes { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 16px; margin: 8px 0; }
        @media (max-width: 560px) { .rel-axes { grid-template-columns: 1fr; } }
        .rel-axis { display: grid; grid-template-columns: 22px 78px 1fr 24px; align-items: center; gap: 6px; font-size: 12px; }
        .rel-axis-name { opacity: .8; }
        .rel-bar { height: 6px; background: rgba(255,255,255,.08); border-radius: 99px; overflow: hidden; }
        .rel-bar i { display: block; height: 100%; background: #8b5cf6; }
        .rel-hist { font-size: 12px; } .rel-hist summary { cursor: pointer; opacity: .8; }`;
    document.head.append(style);
    load();
})();
