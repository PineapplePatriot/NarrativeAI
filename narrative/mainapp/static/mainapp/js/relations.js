/* 💞 The relationship matrix on the chat page (mainapp/relations.py): a strip under the reply with what changed and
   why, and a window with one card per pair: a radar of the twelve feelings, the strongest ones in words, what one
   thinks the other is like (editable), and the rest (bars, the door, history) behind "Show all". The app makes all
   of it (never the chat model). Player view hides feelings someone keeps sealed; Director shows everything; Hidden
   shows nothing until opened. Plain names on the page; the Greek ones are the hover text. */
(function () {
    const openBtn = document.getElementById('relOpen');
    let data = null, busy = false, editing = null, adjusting = null, openMore = new Set();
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
    const WARM = ['E', 'L', 'Ph', 'Pr', 'Sg', 'Ag'], COLD = ['M', 'Er', 'Ec', 'St', 'Ad', 'Pt'];
    const meta = a => (data && data.axes[a]) || { name: a, plain: a, emoji: '', means: '' };
    const tip = a => `${meta(a).plain} (${meta(a).name}): ${meta(a).means}`;
    const strength = v => v >= 16 ? 'intense' : v >= 12 ? 'strong' : 'some';
    const arrow = s => esc(String(s).replace('→', ' → '));

    // --- the strip under the latest reply -------------------------------------------------------------------------
    function strip() {
        document.querySelectorAll('.rel-strip').forEach(el => el.remove());
        if (!data || data.settings.scope === 'off' || data.settings.view === 'hidden' || !data.last) return;
        const changes = (data.last.changes || []).filter(c => (c.events || []).length || Object.keys(c.moved || {}).length || c.impression);
        if (!changes.length) return;
        const msgs = [...document.querySelectorAll('.message.assistant:not(#typingMessage)')];
        const host = msgs[msgs.length - 1];
        if (!host) return;
        const short = changes.map(c => {
            const moved = Object.entries(c.moved || {}).map(([a, [o, n]]) => `${meta(a).emoji} ${esc(meta(a).plain)} ${n > o ? '↑' : '↓'}`).join(' ');
            const ev = (c.events || []).map(e => e.label).join(', ');
            return `${arrow(c.pair)}${ev ? ' · ' + esc(ev) : ''}${moved ? ' · ' + moved : ''}${c.impression ? ' · 💭' : ''}`;
        }).join('  |  ');
        const details = changes.map(c => `<div class="rel-strip-row"><b>${arrow(c.pair)}</b>
            ${(c.events || []).map(e => `<div>• ${esc(e.label)}${e.quote ? ` <i>“${esc(e.quote)}”</i>` : ''}</div>`).join('')}
            ${Object.keys(c.moved || {}).length ? `<div>${Object.entries(c.moved).map(([a, [o, n]]) =>
                `<span title="${esc(tip(a))}">${meta(a).emoji} ${esc(meta(a).plain)} ${o}→${n} ${n > o ? '↑' : '↓'}</span>`).join(' · ')}</div>` : ''}
            ${c.impression ? `<div>💭 now sees ${esc(c.pair.split('→')[1])} as: “${esc(c.impression[1])}”${c.impression[0] ? ` <span class="rel-was">(was: ${esc(c.impression[0])})</span>` : ''}</div>` : ''}
            ${c.gate ? `<div>🚪 ${esc(gateWord(c.gate[0]))} → ${esc(gateWord(c.gate[1]))}</div>` : ''}
            ${c.mode ? `<div>🏷 ${esc(MODE[c.mode[0]] || c.mode[0])} → ${esc(MODE[c.mode[1]] || c.mode[1])}</div>` : ''}</div>`).join('');
        const el = document.createElement('details');
        el.className = 'rel-strip';
        el.innerHTML = `<summary>💞 ${short}</summary><div class="rel-strip-body">${details}
            <button type="button" class="rel-strip-open" data-rel-open>Open the matrix</button></div>`;
        (host.querySelector('.message-content') || host).appendChild(el);
    }
    const gateWord = g => (data && data.words && data.words.gates[g]) || g;

    // --- one pair -------------------------------------------------------------------------------------------------
    // The radar: warm feelings on the right half, their opposites straight across on the left (desire faces hatred,
    // friendship faces hostility), so a pair with both pulls looks stretched across the middle.
    function radar(axes, size = 190) {
        const c = size / 2, R = c - 24, order = [...WARM, ...COLD];
        const at = (i, v) => {
            const ang = (-75 + i * 30) * Math.PI / 180, r = R * v / 20;
            return [c + r * Math.cos(ang), c + r * Math.sin(ang)];
        };
        const rings = [5, 10, 15, 20].map(v => `<circle cx="${c}" cy="${c}" r="${R * v / 20}" class="rel-ring"/>`).join('');
        const spokes = order.map((a, i) => { const [x, y] = at(i, 20); return `<line x1="${c}" y1="${c}" x2="${x}" y2="${y}" class="rel-spoke"/>`; }).join('');
        const pts = order.map((a, i) => at(i, axes[a]).map(n => n.toFixed(1)).join(',')).join(' ');
        const dots = order.map((a, i) => { const [x, y] = at(i, axes[a]);
            return `<circle cx="${x}" cy="${y}" r="2.6" class="${WARM.includes(a) ? 'rel-dot-warm' : 'rel-dot-cold'}"><title>${esc(tip(a))}: ${axes[a]}/20</title></circle>`; }).join('');
        const labels = order.map((a, i) => { const [x, y] = at(i, 24.5);
            return `<text x="${x}" y="${y}" text-anchor="middle" dominant-baseline="central" class="rel-lbl" data-rel-tip="${meta(a).emoji} ${esc(tip(a))}: ${axes[a]} of 20"><title>${esc(tip(a))}: ${axes[a]}/20</title>${meta(a).emoji}</text>`; }).join('');
        return `<svg class="rel-radar" viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" role="img"
            aria-label="Radar of twelve feelings: warm ones on the right, their opposites on the left">
            <path d="M${c},${c - R} A${R},${R} 0 0 1 ${c},${c + R} Z" class="rel-half-warm"/>
            <path d="M${c},${c - R} A${R},${R} 0 0 0 ${c},${c + R} Z" class="rel-half-cold"/>
            ${rings}${spokes}<polygon points="${pts}" class="rel-shape"/>${dots}${labels}</svg>`;
    }
    function feelings(axes) {
        const top = Object.entries(axes).filter(([, v]) => v >= 8).sort((x, y) => y[1] - x[1]).slice(0, 3);
        if (!top.length) return '<span class="rel-muted">No strong feelings yet.</span>';
        return top.map(([a, v]) => `<span class="rel-feel ${WARM.includes(a) ? 'warm' : 'cold'}" title="${esc(tip(a))}: ${v}/20">
            ${meta(a).emoji} ${esc(meta(a).plain)} <i>${strength(v)}</i></span>`).join('');
    }
    function impression(p) {
        const mine = p.from === data.user;
        const who = mine ? `You see ${esc(p.to)} as` : `Sees ${esc(p.to)} as`;
        const imp = p.impression || {};
        if (editing === p.pair) return `<div class="rel-imp editing"><label>💭 ${who}:
            <input type="text" maxlength="160" value="${esc(imp.text || '')}" data-rel-imp-input placeholder="in a few words: “a charming liar”"></label>
            <div class="rel-imp-btns"><button type="button" class="rel-btn" data-rel-imp-save="${esc(p.pair)}">Save</button>
            ${imp.hand ? `<button type="button" class="rel-btn ghost" data-rel-imp-clear="${esc(p.pair)}">Let the story decide</button>` : ''}
            <button type="button" class="rel-btn ghost" data-rel-imp-cancel>Cancel</button></div>
            <p class="rel-muted">Yours holds until you hand it back to the story. The story changes it slowly on its own.</p></div>`;
        return `<div class="rel-imp">💭 ${imp.text ? `${who}: <q>${esc(imp.text)}</q>${imp.hand ? ' <span class="rel-chip">set by you</span>' : ''}`
            : `<span class="rel-muted">No impression yet${mine ? '' : ': it comes from the story'}.</span>`}
            <button type="button" class="rel-edit" title="Change it" aria-label="Change the impression" data-rel-imp-edit="${esc(p.pair)}">✏️</button></div>`;
    }
    function holding(dam, axes) {
        const shows = dam.E === 'open' && dam.L === 'open' ? 'in words and actions' : dam.E === 'open' ? 'in what they do, not in words' : 'not yet';
        const words = (data.words && data.words.filters) || {};
        const warm = WARM.some(a => axes[a] >= 8);  // nothing to hold back without a warm feeling
        const held = !warm || shows === 'in words and actions' ? [] : Object.entries(dam.filters || {}).filter(([, v]) => v === 'closed' || v === 'cracked').map(([f]) => words[f] || f);
        return `<p class="rel-line">Shows it: <b>${shows}</b>${held.length ? ` · Holding back because: <b>${esc(held.join(', '))}</b>` : ''}</p>
            ${dam.intent ? `<p class="rel-line">Wants: <b>${esc(dam.intent)}</b></p>` : ''}
            ${dam.debt ? '<p class="rel-line">⚖️ There’s an unpaid debt between them.</p>' : ''}`;
    }
    function bar(a, v, hand, pair) {
        const value = pair ? `<input type="number" min="1" max="20" value="${v}" class="rel-num" aria-label="${esc(meta(a).plain)}"
                data-rel-hand="${esc(pair)}" data-axis="${a}">${hand ? `<button type="button" class="rel-edit" title="Let the story move it again"
                data-rel-unhand="${esc(pair)}" data-axis="${a}">↺</button>` : ''}` : `<b>${v}</b>`;
        return `<div class="rel-axis${pair ? ' adjusting' : ''}" title="${esc(tip(a))}"><span>${meta(a).emoji}</span>
            <span class="rel-axis-name">${esc(meta(a).plain)}${hand ? ' <span title="Set by you: it holds">✋</span>' : ''}</span>
            <span class="rel-bar ${WARM.includes(a) ? 'warm' : 'cold'}"><i style="width:${v / 20 * 100}%"></i></span>${value}</div>`;
    }
    function hist(p) {
        const rows = (p.history || []).slice().reverse().filter(h => (h.events || []).length || h.impression);
        if (!rows.length) return '<p class="rel-muted">Nothing has moved it yet.</p>';
        return `<div class="rel-hist">${rows.map(h => `<div><span class="rel-muted">reply ${h.turn}</span> ${(h.events || [])
            .map(e => `${esc(e.label)}${e.quote ? ` <i>“${esc(e.quote)}”</i>` : ''}`).join('; ')}${h.impression
            ? `${(h.events || []).length ? '; ' : ''}💭 “${esc(h.impression[1])}”` : ''}</div>`).join('')}</div>`;
    }
    function pairCard(p) {
        const head = `<div class="rel-pair-head"><b>${esc(p.from)} → ${esc(p.to)}</b><span class="rel-mode">${esc(MODE[p.mode] || p.mode)}</span></div>`;
        if (p.hidden) return `<section class="rel-pair">${head}<p class="rel-muted">? ${esc(p.from)} keeps it to themselves for now.
            You'll see more as they open up.</p></section>`;
        const dam = p.dam || {};
        const walls = (p.wall || []).map(w => w.split('-').map(a => `${meta(a).emoji} ${meta(a).plain.toLowerCase()}`).join(' and '));
        const door = gateWord(dam.gate);
        return `<section class="rel-pair">${head}
            <div class="rel-pair-body"><div class="rel-radar-box">${radar(p.axes)}<p class="rel-tap rel-muted">Tap an emoji for its name</p></div>
              <div class="rel-pair-words"><div class="rel-feels">${feelings(p.axes)}</div>
                ${impression(p)}
                ${walls.length ? `<p class="rel-line">🧱 Torn: ${esc(walls.join('; '))} at once</p>` : ''}
                ${holding(dam, p.axes)}</div></div>
            <details class="rel-more" data-pair="${esc(p.pair)}" ${openMore.has(p.pair) ? 'open' : ''}><summary>Show all</summary>
              <div class="rel-adjust-row"><button type="button" class="rel-btn ghost" data-rel-adjust="${esc(p.pair)}">
                ${adjusting === p.pair ? 'Done' : '✏️ Adjust the numbers'}</button>
                ${adjusting === p.pair ? '<span class="rel-muted">A number you set holds (✋) until you press ↺.</span>' : ''}</div>
              <div class="rel-axes"><div>${WARM.map(a => bar(a, p.axes[a], (p.hand || []).includes(a), adjusting === p.pair && p.pair)).join('')}</div>
                <div>${COLD.map(a => bar(a, p.axes[a], (p.hand || []).includes(a), adjusting === p.pair && p.pair)).join('')}</div></div>
              ${p.start ? `<p class="rel-line">🌱 Started as: <b>${esc(p.start)}</b></p>` : ''}
              <p class="rel-line">🚪 The feeling: <b>${esc(door)}</b></p>
              <h4>What moved it</h4>${hist(p)}</details></section>`;
    }

    // --- the window -------------------------------------------------------------------------------------------------
    function render(box) {
        const s = data.settings;
        const opt = (name, val, label) => `<label><input type="radio" name="${name}" value="${val}" ${s[name] === val ? 'checked' : ''}> ${label}</label>`;
        const scopeWord = { off: 'off', mine: 'only my relationships', all: 'everyone' }[s.scope];
        const viewWord = { player: 'what my character could notice', director: 'everything', hidden: 'only in this window' }[s.view];
        const pairs = (data.pairs || []).slice().sort((x, y) => (y.from === data.user || y.to === data.user) - (x.from === data.user || x.to === data.user));
        box.innerHTML = `<div class="rel-modal" role="dialog" aria-label="Relationship matrix">
            <div class="rel-modal-head"><h3>💞 Relationships</h3><button type="button" class="rel-x" aria-label="Close" data-rel-close>✕</button></div>
            <details class="rel-settings" ${s.scope === 'off' ? 'open' : ''}><summary>⚙ Tracking: <b>${scopeWord}</b> · Showing: <b>${viewWord}</b></summary>
              <div class="rel-opts"><b>Track</b> ${opt('scope', 'off', 'Off')} ${opt('scope', 'mine', 'Only my relationships')}
                ${opt('scope', 'all', 'Everyone, with each other too')}</div>
              <div class="rel-opts"><b>Show</b> ${opt('view', 'player', 'Player: only what my character could notice')}
                ${opt('view', 'director', 'Director: everything')} ${opt('view', 'hidden', 'Hidden: only here')}</div>
              ${s.scope !== 'off' ? `<div class="rel-opts"><button type="button" class="rel-btn ghost" data-rel-reseed>↺ Read where things stand from the story</button>
                <span class="rel-muted">Starts every pair over from the card and the story so far (lovers stay lovers). Numbers you set by hand go too.</span></div>` : ''}
              <p class="rel-muted">Where each pair starts comes from the card and the story; after that it's moved by what happens, never set by the AI: one small background read after each reply.
                The chat model only reads how the characters feel about the people present, in words. Hover an emoji for what it means.</p></details>
            ${s.scope === 'off' ? '<p class="rel-muted">Off. Pick an option above to start tracking from the next reply.</p>'
              : pairs.length ? pairs.map(pairCard).join('') : '<p class="rel-muted">Nothing yet: it starts with the next reply.</p>'}
        </div>`;
        const input = box.querySelector('[data-rel-imp-input]');
        if (input) { input.focus(); input.select(); }
    }
    function openMatrix() {
        let box = document.getElementById('relBox');
        if (!box) {
            box = document.createElement('div');
            box.id = 'relBox';
            box.className = 'rel-wrap';
            document.body.append(box);
            box.addEventListener('click', async e => {
                if (e.target === box || e.target.closest('[data-rel-close]')) { editing = null; box.remove(); return; }
                const lbl = e.target.closest('[data-rel-tip]');
                if (lbl) { const tap = lbl.closest('.rel-radar-box').querySelector('.rel-tap'); tap.textContent = lbl.dataset.relTip; return; }
                const rs = e.target.closest('[data-rel-reseed]');
                if (rs) {
                    const ok = window.NADialog ? await NADialog.confirm('Start every pair over from where things stand in the card and the story so far? What the matrix tracked until now, and numbers you set by hand, are replaced.', { title: '↺ Read where things stand', ok: 'Start over' })
                        : confirm('Start every pair over from the card and the story so far?');
                    if (!ok) return;
                    rs.disabled = true; rs.textContent = 'Reading the story…';
                    const next = await post({ action: 'relations_reseed' });
                    if (next.success) { data = next; render(box); strip(); }
                    else { rs.disabled = false; rs.textContent = '↺ Read where things stand from the story'; alert(next.error || 'Could not read it.'); }
                    return;
                }
                const adj = e.target.closest('[data-rel-adjust]');
                if (adj) { adjusting = adjusting === adj.dataset.relAdjust ? null : adj.dataset.relAdjust; render(box); return; }
                const un = e.target.closest('[data-rel-unhand]');
                if (un) {
                    const next = await post({ action: 'relations_hand', pair: un.dataset.relUnhand, axis: un.dataset.axis, value: null });
                    if (next.success) { data = next; render(box); }
                    return;
                }
                const t = e.target.closest('[data-rel-imp-edit],[data-rel-imp-save],[data-rel-imp-clear],[data-rel-imp-cancel]');
                if (!t) return;
                if (t.dataset.relImpEdit) { editing = t.dataset.relImpEdit; render(box); return; }
                if (t.hasAttribute('data-rel-imp-cancel')) { editing = null; render(box); return; }
                const pair = t.dataset.relImpSave || t.dataset.relImpClear;
                const text = t.dataset.relImpSave ? (box.querySelector('[data-rel-imp-input]') || {}).value || '' : '';
                const next = await post({ action: 'relations_impression', pair, text });
                if (next.success) { data = next; editing = null; render(box); }
            });
            box.addEventListener('keydown', e => {
                if (e.key === 'Enter' && e.target.matches('[data-rel-imp-input]')) { e.preventDefault(); box.querySelector('[data-rel-imp-save]').click(); }
                if (e.key === 'Escape') { editing = null; box.remove(); }
            });
            box.addEventListener('toggle', e => {
                const d = e.target.closest && e.target.closest('details.rel-more');
                if (d) { if (d.open) openMore.add(d.dataset.pair); else openMore.delete(d.dataset.pair); }
            }, true);
            box.addEventListener('change', async e => {
                const n = e.target.closest('[data-rel-hand]');
                if (n) {
                    const value = Math.max(1, Math.min(20, parseInt(n.value, 10) || 1));
                    const next = await post({ action: 'relations_hand', pair: n.dataset.relHand, axis: n.dataset.axis, value });
                    if (next.success) { data = next; render(box); }
                    return;
                }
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
            if (d.success) { data = d; strip(); const box = document.getElementById('relBox'); if (box && !editing) render(box); }
        } finally { busy = false; }
    }

    document.addEventListener('click', e => { if (e.target.closest('[data-rel-open]')) { e.preventDefault(); openMatrix(); } });
    if (openBtn) openBtn.addEventListener('click', openMatrix);
    window.Relations = { afterReply(resp) { if (resp && resp.relations_due) update(); }, open: openMatrix, load };

    const style = document.createElement('style');
    style.textContent = `
        .rel-strip { margin-top: 8px; font-size: 12px; opacity: .9; border-top: 1px dashed currentColor; padding-top: 6px; }
        .rel-strip summary { cursor: pointer; list-style: none; }
        .rel-strip summary::-webkit-details-marker { display: none; }
        .rel-strip-body { margin-top: 6px; display: flex; flex-direction: column; gap: 6px; }
        .rel-strip .rel-was { opacity: .7; }
        .rel-strip-open { align-self: flex-start; background: none; border: 1px solid currentColor; color: inherit; font: inherit;
            font-weight: 600; border-radius: 99px; padding: 2px 10px; cursor: pointer; }
        .rel-wrap { position: fixed; inset: 0; background: rgba(0,0,0,.55); z-index: 80; display: grid; place-items: center; padding: 16px; }
        .rel-modal { background: #1b1f2e; color: #eef; border: 1px solid rgba(255,255,255,.12); border-radius: 16px; padding: 16px;
            width: min(760px, 100%); max-height: 90vh; overflow: auto; font-size: 14px; line-height: 1.45; }
        .rel-modal-head { display: flex; justify-content: space-between; align-items: center; }
        .rel-modal-head h3 { margin: 0; }
        .rel-x { background: none; border: none; color: inherit; font-size: 18px; cursor: pointer; padding: 4px 8px; }
        .rel-settings { font-size: 13px; margin: 8px 0 4px; background: rgba(255,255,255,.04); border-radius: 10px; padding: 8px 12px; }
        .rel-settings summary { cursor: pointer; }
        .rel-opts { margin-top: 6px; } .rel-opts label { margin-right: 10px; white-space: nowrap; display: inline-block; }
        .rel-muted { opacity: .7; font-size: 12px; margin: 4px 0; }
        .rel-pair { border: 1px solid rgba(255,255,255,.1); border-radius: 14px; padding: 12px 14px; margin: 12px 0; }
        .rel-pair-head { display: flex; gap: 10px; align-items: center; font-size: 15px; }
        .rel-mode { font-size: 12px; padding: 1px 10px; border-radius: 99px; background: rgba(139,92,246,.28); }
        .rel-pair-body { display: flex; gap: 14px; align-items: center; margin-top: 6px; }
        @media (max-width: 560px) { .rel-pair-body { flex-direction: column; align-items: stretch; } .rel-radar-box { align-self: center; } }
        .rel-pair-words { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
        .rel-radar-box { flex: none; display: flex; flex-direction: column; align-items: center; }
        .rel-radar { overflow: visible; }
        .rel-tap { text-align: center; max-width: 220px; min-height: 1.4em; }
        .rel-half-warm { fill: rgba(244,114,182,.07); } .rel-half-cold { fill: rgba(96,165,250,.07); }
        .rel-ring, .rel-spoke { fill: none; stroke: rgba(255,255,255,.12); stroke-width: 1; }
        .rel-shape { fill: rgba(167,139,250,.35); stroke: #a78bfa; stroke-width: 1.6; stroke-linejoin: round; }
        .rel-dot-warm { fill: #f472b6; } .rel-dot-cold { fill: #60a5fa; }
        .rel-lbl { font-size: 13px; cursor: help; }
        .rel-feels { display: flex; flex-wrap: wrap; gap: 6px; }
        .rel-feel { padding: 3px 10px; border-radius: 99px; font-size: 13px; }
        .rel-feel.warm { background: rgba(244,114,182,.16); } .rel-feel.cold { background: rgba(96,165,250,.16); }
        .rel-feel i { opacity: .75; font-style: normal; font-size: 12px; }
        .rel-imp { display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
        .rel-imp q { font-style: italic; }
        .rel-imp.editing { flex-direction: column; align-items: stretch; }
        .rel-imp input { width: 100%; margin-top: 4px; padding: 6px 8px; border-radius: 8px; border: 1px solid rgba(255,255,255,.2);
            background: rgba(0,0,0,.25); color: inherit; font: inherit; box-sizing: border-box; }
        .rel-imp-btns { display: flex; gap: 6px; flex-wrap: wrap; }
        .rel-btn { background: #8b5cf6; color: #fff; border: none; border-radius: 8px; padding: 4px 12px; cursor: pointer; font: inherit; font-size: 13px; }
        .rel-btn.ghost { background: rgba(255,255,255,.08); color: inherit; }
        .rel-edit { background: none; border: none; cursor: pointer; opacity: .6; padding: 0 2px; font-size: 13px; }
        .rel-edit:hover { opacity: 1; }
        .rel-chip { font-size: 11px; padding: 0 8px; border-radius: 99px; background: rgba(255,255,255,.1); }
        .rel-line { margin: 0; font-size: 13px; } .rel-line b { font-weight: 600; }
        .rel-more { margin-top: 10px; font-size: 13px; } .rel-more summary { cursor: pointer; opacity: .8; }
        .rel-more h4 { margin: 10px 0 4px; font-size: 13px; }
        .rel-axes { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 16px; margin: 8px 0; }
        @media (max-width: 560px) { .rel-axes { grid-template-columns: 1fr; } }
        .rel-axis { display: grid; grid-template-columns: 22px 96px 1fr 24px; align-items: center; gap: 6px; font-size: 12px; cursor: help; }
        .rel-axis-name { opacity: .85; }
        .rel-axis.adjusting { grid-template-columns: 22px 96px 1fr 44px 18px; }
        .rel-num { width: 44px; padding: 1px 4px; border-radius: 6px; border: 1px solid rgba(255,255,255,.25); background: rgba(0,0,0,.25);
            color: inherit; font: inherit; box-sizing: border-box; }
        .rel-adjust-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 8px; }
        .rel-bar { height: 6px; background: rgba(255,255,255,.08); border-radius: 99px; overflow: hidden; }
        .rel-bar i { display: block; height: 100%; } .rel-bar.warm i { background: #f472b6; } .rel-bar.cold i { background: #60a5fa; }
        .rel-hist { display: flex; flex-direction: column; gap: 3px; font-size: 12px; }`;
    document.head.append(style);
    load();
})();
