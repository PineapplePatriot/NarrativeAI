/* 🧠 Story memory, in the Summary panel (mainapp/story_memory.py): a tab beside the manual summary.
   - Which one this chat uses: story memory or the manual summary (one switch; only one is sent to the AI).
   - Milestones (a scene each, written so a reader who never saw the chat follows it), arcs, who is who,
     who knows what, and where each relationship stands: all readable and editable.
   - Update now; for an older chat, "Build memory for this chat" works through it a chunk at a time.
   - After a reply the page runs the update when it's due (NAMemory.afterReply). */
window.NAMemory = (() => {
    const panel = document.getElementById('summaryPanel');
    if (!panel) return null;
    const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    let data = JSON.parse(document.getElementById('memory-data')?.textContent || 'null') || { mode: 'manual', memory: {} };
    let busy = false, tab = data.mode === 'memory' ? 'memory' : 'manual';

    // --- The tabs: built around the summary panel's own parts ---
    const head = panel.querySelector('.tp-head');
    const tabs = document.createElement('div');
    tabs.className = 'mem-tabs';
    head.after(tabs);
    const box = document.createElement('div');
    box.className = 'tp-body mem-body';
    box.id = 'memoryBody';
    const foot = document.createElement('div');
    foot.className = 'tp-foot mem-foot';
    panel.append(box, foot);
    const manualParts = [document.getElementById('summaryStatus'), document.getElementById('summaryBody'), panel.querySelector('.sum-foot')];

    async function post(body, label) {
        if (busy) return null;
        busy = true; paint(label);
        try {
            const resp = await fetch(window.location.href, { method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') }, body: JSON.stringify(body) });
            const d = await resp.json().catch(() => ({}));
            if (!d.success) throw new Error(d.error || 'Something went wrong.');
            data = d;
            if (window.NAQuickCard) NAQuickCard.forget();
            if (d.spending && typeof updateSpending === 'function') updateSpending(d.spending);
            return d;
        } finally { busy = false; paint(); }
    }

    function paintTabs() {
        const using = data.mode === 'memory';
        tabs.innerHTML = `
            <button type="button" class="mem-tab${tab === 'manual' ? ' on' : ''}" data-tab="manual">📜 Summary${!using ? ' <small>in use</small>' : ''}</button>
            <button type="button" class="mem-tab${tab === 'memory' ? ' on' : ''}" data-tab="memory">🧠 Story memory${using ? ' <small>in use</small>' : ''}</button>`;
        manualParts.forEach(el => { if (el) el.hidden = tab !== 'manual'; });
        box.hidden = foot.hidden = tab !== 'memory';
        if (tab === 'manual' && using) {
            let note = document.getElementById('memManualNote');
            if (!note) {
                note = document.createElement('div');
                note.id = 'memManualNote'; note.className = 'sum-status mem-note';
                manualParts[0]?.before(note);
            }
            note.hidden = false;
            note.innerHTML = '<span>This chat uses story memory, so the summary below isn’t sent to the AI.</span>' +
                '<button type="button" class="icon-btn" data-mem="use-manual">Use the summary instead</button>';
        } else document.getElementById('memManualNote')?.remove();
    }

    const routeName = k => (data.routes?.[k]?.title) || k;
    const range = (m) => m.to - m.from <= 1 ? `message ${m.from + 1}` : `messages ${m.from + 1}–${m.to}`;

    // --- 🔐 Who knows what (mainapp/knowledge.py) ---
    const STATES = { knows: 'knows', suspects: 'suspects', believes: 'believes instead', hiding: 'is hiding it' };
    const HOW = { saw: 'saw it', overheard: 'overheard', told: 'was told', evidence: 'from evidence', message: 'from a message',
        rumour: 'rumour', worked_out: 'worked it out', common: 'common knowledge' };
    let fix = null;  // a correction waiting for Apply
    function holderRow(h) {
        return `<div class="mem-holder" data-holder>
            <input class="mem-name" data-h="who" value="${esc(h.who)}" placeholder="Who">
            <select data-h="state">${Object.entries(STATES).map(([k, v]) => `<option value="${k}" ${k === h.state ? 'selected' : ''}>${v}</option>`).join('')}</select>
            <button type="button" class="icon-btn small" data-mem="drop-holder" title="They don't know it">✕</button>
            <label class="mem-sub" ${h.state === 'believes' ? '' : 'hidden'}><small>thinks:</small><input class="mem-line" data-h="belief" value="${esc(h.belief)}" placeholder="What they believe instead"></label>
            <label class="mem-sub" ${h.state === 'hiding' ? '' : 'hidden'}><small>from:</small><input class="mem-line" data-h="hiding_from" value="${esc((h.hiding_from || []).join(', '))}" placeholder="names"></label>
            <input type="hidden" data-h="how" value="${esc(h.how)}"><input type="hidden" data-h="sure" value="${esc(h.sure)}">
            ${h.how ? `<small class="mem-how">${esc(HOW[h.how] || h.how)}</small>` : ''}</div>`;
    }
    function sceneOf(f, mem) {
        const m = (mem.milestones || []).find(x => x.id === f.source);
        return m ? m : null;
    }
    // Everyone it could be: the people list, the scenes, whoever holds a fact (not the user's own character)
    function everyone(mem) {
        const me = (data.user_name || '').toLowerCase(), seen = new Map();
        [...(mem.people || []).filter(p => (p.kind || 'person') === 'person').map(p => p.name), ...(data.here || []),
         ...(mem.milestones || []).slice(-3).flatMap(m => m.who || []), ...(mem.facts || []).flatMap(f => (f.holders || []).map(h => h.who))]
            .forEach(n => { if (n && n.toLowerCase() !== me && !seen.has(n.toLowerCase())) seen.set(n.toLowerCase(), n); });
        return [...seen.values()];
    }
    const same = (a, b) => String(a || '').toLowerCase() === String(b || '').toLowerCase();
    // 🔐 How many secrets someone holds (facts that aren't common knowledge)
    const secretsOf = (mem, name) => (mem.facts || []).filter(f => !f.common && !f.archived && (f.holders || []).some(h => same(h.who, name)));
    function hereHtml(mem) {
        const here = data.here || [], people = everyone(mem);
        return `<div class="mem-here"><span class="mem-here-label" title="${esc(data.here_by === 'hand' ? 'Set by you, until the next scene' : 'From the current scene')}">👥 Here now${data.here_by === 'hand' ? ' <small>(set by you)</small>' : ''}</span>
            <span class="mem-chips">${people.map(n => `<button type="button" class="mem-chip${here.some(h => same(h, n)) ? ' on' : ''}" data-mem="here" data-name="${esc(n)}">${esc(n)}</button>`).join('') || '<small>Nobody named yet.</small>'}
            ${data.here_by === 'hand' ? '<button type="button" class="icon-btn small" data-mem="here-auto" title="Follow the story again">↺ automatic</button>' : ''}</span></div>`;
    }
    function fixHtml() {
        return `<p class="sum-meta">Tell it what's wrong in your own words; you'll see the changes before they're made.</p>
            <textarea class="sum-text" rows="2" id="memFixText" placeholder="She doesn't know who sent the letter. She only suspects him.">${esc(fix?.said || '')}</textarea>
            ${fix ? `<ul class="mem-fix-list">${fix.lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>
                <span class="sum-actions"><button type="button" class="icon-btn" data-mem="fix-apply">Apply</button>
                <button type="button" class="icon-btn" data-mem="fix-cancel">Cancel</button></span>`
              : '<span class="sum-actions"><button type="button" class="icon-btn" data-mem="fix-check">Check</button></span>'}`;
    }
    function factsHtml(mem) {
        const here = data.here || [], me = (data.user_name || '').toLowerCase();
        const isHere = n => here.some(h => same(h, n));
        const reach = f => {  // does it reach the AI right now? (the same rule as mainapp/knowledge.py for_prompt)
            if (f.common) return ['on', '👁 sent: everyone knows'];
            const hs = f.holders || [];
            const others = hs.filter(h => h.who.toLowerCase() !== me);
            if (!others.length) return ['off', hs.length ? '🔒 not sent: only you know' : '🔒 not sent: nobody holds it yet'];
            const inScene = here.length ? others.filter(h => isHere(h.who)) : others;
            return inScene.length ? ['on', `👁 sent as ${inScene.map(h => h.who).join(', ')}’s`]
                : ['off', '🔒 not sent now: nobody here holds it'];
        };
        const filedAway = (mem.facts || []).filter(f => f.archived).slice().reverse();
        const shown = (mem.facts || []).filter(f => !f.archived).filter(f => !who || (f.holders || []).some(h => same(h.who, who))).slice().reverse();
        const filter = who ? `<div class="mem-filter">Showing ${esc(who)}’s <button type="button" class="icon-btn small" data-mem="who" data-name="">✕ show all</button></div>` : '';
        const list = shown.map(f => {
            const sc = sceneOf(f, mem);
            const [rc, rt] = reach(f);
            return `<div class="t-card mem-fact" data-fact="${f.id}"><div class="mem-reach ${rc}">${esc(rt)}</div>
              <textarea class="sum-text" rows="2" data-kind="fact" data-id="${f.id}" data-f="text">${esc(f.text)}</textarea>
              <div class="mem-holders">${(f.holders || []).map(holderRow).join('')}
                <button type="button" class="icon-btn small" data-mem="add-holder">+ someone who knows</button></div>
              <details class="mem-more"><summary title="More">⋯ more</summary>
                <div class="mem-row"><small>Kept from:</small><input class="mem-line" data-kind="fact" data-id="${f.id}" data-f="hidden_from" value="${esc((f.hidden_from || []).join(', '))}" placeholder="names"></div>
                <div class="mem-row"><small>Comes out when:</small><input class="mem-line" data-kind="fact" data-id="${f.id}" data-f="reveal" value="${esc(f.reveal)}" placeholder="(optional) e.g. when Mara opens the drawer">
                  ${f.reveal ? `<label class="mem-check"><input type="checkbox" data-kind="fact" data-id="${f.id}" data-f="revealed" ${f.revealed ? 'checked' : ''}> it's out</label>` : ''}</div>
                <div class="mem-row mem-fact-foot"><label class="mem-check"><input type="checkbox" data-kind="fact" data-id="${f.id}" data-f="common" ${f.common ? 'checked' : ''}> everyone knows</label>
                  ${sc ? `<button type="button" class="icon-btn small" data-mem="scene" data-from="${sc.from}" title="${esc(sc.title)}">📍 ${esc(range(sc))}</button>` : f.source === 'hand' ? '<small>added by you</small>' : ''}
                  <button type="button" class="icon-btn small" data-mem="file" data-id="${f.id}" title="Out of the list and out of the AI's view; the drawer below brings it back">📦 file away</button>
                  <button type="button" class="icon-btn small" data-mem="del" data-kind="fact" data-id="${f.id}" title="Remove">🗑 remove</button></div>
                ${(f.history || []).slice(-2).map(h => `<div class="sum-meta">↳ ${esc(h.change)}</div>`).join('')}</details></div>`;
        }).join('');
        const drawer = filedAway.length ? `<details class="mem-more mem-drawer"><summary>📦 Settled and old (${filedAway.length}) <small>filed away by themselves: not sent to the AI</small></summary>
            ${filedAway.map(f => `<div class="mem-filed"><span>${esc(f.text)}</span><button type="button" class="icon-btn small" data-mem="unfile" data-id="${f.id}" title="Back to the live list, and it stays there">↩ bring back</button></div>`).join('')}</details>` : '';
        return filter + (list || `<p class="t-empty">${who ? `${esc(who)} holds no secrets yet.` : 'No secrets or facts yet: they come in as the story goes.'}</p>`) + drawer
            + '<p class="sum-meta">Only what the people here now know reaches the AI, as their own knowledge. Secrets only your character holds, or only someone away holds, stay out.</p>';
    }
    function holdersOf(card) {
        return [...card.querySelectorAll('[data-holder]')].map(r => {
            const v = k => r.querySelector(`[data-h="${k}"]`).value.trim();
            return { who: v('who'), state: v('state'), belief: v('belief'), how: v('how'), sure: v('sure'),
                hiding_from: v('hiding_from').split(',').map(x => x.trim()).filter(Boolean) };
        }).filter(h => h.who);
    }
    async function saveHolders(card) {
        await post({ action: 'memory_edit', kind: 'fact', id: card.dataset.fact, holders: holdersOf(card) });
    }

    // 🗂️ Sections open and close; which ones are open is remembered on this device
    let openSec = { story: true };
    try { openSec = JSON.parse(localStorage.getItem('na-mem-open') || 'null') || openSec; } catch (e) { /* this visit */ }
    let who = '';  // the secrets list, filtered to one person (from their card's 🔐 badge)
    function section(id, title, count, body) {
        return `<details class="mem-sec" data-sec="${id}" ${openSec[id] ? 'open' : ''}><summary><span>${title}</span>${count ? `<small class="mem-count">${count}</small>` : ''}</summary>
            <div class="mem-sec-body">${body}</div></details>`;
    }
    function paint(label) {
        paintTabs();
        if (tab !== 'memory') return;
        const mem = data.memory || {};
        const using = data.mode === 'memory';
        const left = data.left ?? Math.max(0, (data.total || 0) - (mem.upto || 0));
        const milestones = (mem.milestones || []).filter(m => !m.arc);
        const nothing = !milestones.length && !(mem.arcs || []).length;
        const every = `<label class="mem-every">Updates every <input type="number" min="1" max="100" value="${data.every || 4}" data-mem-every> messages</label>`;
        const status = `<div class="sum-status mem-status">${using
                ? `<span>${data.automatic ? every : 'Updates when you press Update now.'}${left ? ` <small>· ${left} new message${left === 1 ? '' : 's'} not in memory yet</small>` : ''}</span>
                   ${left > 0 && !nothing ? `<button type="button" class="icon-btn" data-mem="${left > 16 ? 'build' : 'run'}">Update now</button>` : ''}`
                : '<span>Not in use for this chat: the manual summary is.</span><button type="button" class="icon-btn" data-mem="use-memory">Use story memory</button>'}</div>`;
        const arcs = (mem.arcs || []).map(a => `<div class="t-card mem-arc"><header><span>📖 Earlier (${esc(range(a))})</span>
              <span class="sum-actions"><button type="button" class="icon-btn small" data-mem="del" data-kind="arc" data-id="${a.id}" title="Undo this arc: its milestones come back">↩</button></span></header>
              <textarea class="sum-text" data-kind="arc" data-id="${a.id}" data-f="text">${esc(a.text)}</textarea></div>`).join('');
        const ms = milestones.map(m => `<div class="t-card mem-ms${m.open ? ' open' : ''}${m.stale ? ' stale' : ''}">
              <header><input class="mem-title" data-kind="milestone" data-id="${m.id}" data-f="title" value="${esc(m.title)}">
                <details class="mem-more mem-more-inline"><summary title="More">⋯</summary><span class="mem-menu">
                  <button type="button" class="icon-btn small" data-mem="redo" data-id="${m.id}">↻ Write it again</button>
                  <button type="button" class="icon-btn small" data-mem="del" data-kind="milestone" data-id="${m.id}">🗑 Delete</button></span></details></header>
              <div class="sum-meta">${esc([m.where, m.when].filter(Boolean).join(' · '))}${m.who?.length ? ` · ${esc(m.who.join(', '))}` : ''} · ${esc(range(m))}${m.open ? ' · <b>still going</b>' : ''}${m.stale ? ' · <b>a message changed: ⋯ → Write it again</b>' : ''}</div>
              <textarea class="sum-text" data-kind="milestone" data-id="${m.id}" data-f="summary">${esc(m.summary)}</textarea></div>`).join('');
        const people = (mem.people || []).map((p, i) => {
            const n = secretsOf(mem, p.name).length;
            return `<div class="t-card mem-person"><div class="mem-row">
              <input class="mem-name" data-kind="person" data-id="${i}" data-f="name" value="${esc(p.name)}">
              ${n ? `<button type="button" class="mem-badge" data-mem="who" data-name="${esc(p.name)}" title="See what ${esc(p.name)} knows">🔐 ${n} secret${n === 1 ? '' : 's'}</button>` : ''}
              <button type="button" class="icon-btn small" data-mem="del" data-kind="person" data-id="${i}" title="Remove">✕</button></div>
              <input class="mem-line mem-identity" data-kind="person" data-id="${i}" data-f="identity" value="${esc(p.identity)}" placeholder="Who they are"></div>`;
        }).join('');
        const rels = (mem.relationships || []).map((r, i) => {
            const stages = data.routes?.[r.route]?.stages || [r.stage];
            return `<div class="t-card mem-rel"><header><span>${esc(r.from)} → ${esc(r.to)}</span>
                <span class="sum-actions"><button type="button" class="icon-btn small" data-mem="del" data-kind="relationship" data-id="${i}" title="Remove">🗑</button></span></header>
              <div class="mem-ladder">${stages.map(s => `<span class="${s === r.stage ? 'on' : ''}">${esc(s)}</span>`).join('')}</div>
              ${(r.history || []).slice(-1).map(h => `<div class="sum-meta">${h.moved ? `⇢ ${esc(h.moved)}: ` : ''}${esc(h.why)}</div>`).join('')}
              <details class="mem-more"><summary>⋯ adjust</summary>
                <div class="mem-rel-row">
                  <select data-kind="relationship" data-id="${i}" data-f="route">${Object.keys(data.routes || {}).map(k => `<option value="${k}" ${k === r.route ? 'selected' : ''}>${esc(routeName(k))}</option>`).join('')}</select>
                  <select data-kind="relationship" data-id="${i}" data-f="stage">${stages.map(s => `<option ${s === r.stage ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select></div>
                <div class="mem-dims">${['trust', 'warmth', 'tension'].map(d => `<label>${d} <input type="range" min="0" max="10" value="${r[d] ?? 5}" data-kind="relationship" data-id="${i}" data-f="${d}"><b>${r[d] ?? 5}</b></label>`).join('')}</div>
                ${(r.history || []).slice(-3, -1).map(h => `<div class="sum-meta">${h.moved ? `⇢ ${esc(h.moved)}: ` : ''}${esc(h.why)}</div>`).join('')}</details></div>`;
        }).join('');
        const facts = mem.facts || [];
        const secretCount = facts.filter(f => !f.common && !f.archived).length;
        box.innerHTML = status + (label ? `<p class="sum-busy">${esc(label)}</p>` : '') +
            (nothing ? `<p class="t-empty">${data.total > 1 ? 'Nothing in memory yet.' : 'Memory starts once the story does.'}</p>
                ${left > 0 ? `<button type="button" class="add-btn" data-mem="build">🧠 Build memory for this chat (${left} message${left === 1 ? '' : 's'}, ~${Math.max(1, Math.ceil(left / 16))} small call${left > 16 ? 's' : ''})</button>` : ''}`
              : hereHtml(mem)
                + section('story', '📖 Story so far', milestones.length ? `${milestones.length} scene${milestones.length === 1 ? '' : 's'}` : '', arcs + ms)
                + section('people', '👥 People', (mem.people || []).length || '',
                          (people || '<p class="t-empty">Nobody yet.</p>') + (rels ? `<h4 class="mem-h">How they stand</h4>${rels}` : ''))
                + section('secrets', '🔐 Secrets & facts', secretCount ? `${secretCount} secret${secretCount === 1 ? '' : 's'}` : '', factsHtml(mem))
                + section('fix', '✏️ Fix something', '', fixHtml()));
        fit();
        box.querySelectorAll('button, select, input, textarea').forEach(b => { b.disabled = busy; });
        foot.innerHTML = `<span>~${data.tokens || 0} tokens in the prompt</span>`;
    }
    box.addEventListener('toggle', (e) => {  // remember which sections are open
        const d = e.target.closest && e.target.closest('[data-sec]');
        if (!d || e.target !== d) return;
        openSec[d.dataset.sec] = d.open;
        try { localStorage.setItem('na-mem-open', JSON.stringify(openSec)); } catch (err) { /* this visit */ }
        if (d.open) fit();
    }, true);

    // Text boxes fit their text (only measurable while the panel shows: also when it opens)
    function fit() {
        box.querySelectorAll('.sum-text').forEach(el => {
            el.rows = Math.min(12, Math.max(2, Math.ceil(el.value.length / 46)));
            if (el.offsetParent) { el.style.height = 'auto'; el.style.height = Math.min(el.scrollHeight + 2, 320) + 'px'; }
        });
    }
    new MutationObserver(() => { if (!panel.hidden) fit(); }).observe(panel, { attributes: true, attributeFilter: ['hidden'] });

    async function build() {  // an older chat: chunk after chunk, until it has caught up
        try {
            let d = await post({ action: 'memory_run', catch_up: true }, 'Reading the chat…');
            while (d && d.left > 0) d = await post({ action: 'memory_run', catch_up: true }, `Reading the chat… ${d.left} messages to go`);
        } catch (e) { NADialog.alert(e.message); }
    }

    panel.addEventListener('click', async (e) => {
        const t = e.target.closest('[data-tab]');
        if (t) { tab = t.dataset.tab; paint(); return; }
        const b = e.target.closest('[data-mem]');
        if (!b || busy) return;
        const act = b.dataset.mem;
        try {
            if (act === 'use-memory' || act === 'use-manual') {
                const mode = act === 'use-memory' ? 'memory' : 'manual';
                await post({ action: 'memory_mode', mode });
                tab = mode;
                paint();
                if (mode === 'memory' && (data.left || 0) > 0 && !(data.memory?.milestones || []).length
                    && await NADialog.confirm(`Build story memory from the ${data.left} messages so far? About ${Math.max(1, Math.ceil(data.left / 16))} small call(s) on the background model.`, { ok: 'Build it' })) build();
            } else if (act === 'build') build();
            else if (act === 'who') {
                who = b.dataset.name || '';
                openSec.secrets = true;
                paint();
                if (who) box.querySelector('[data-sec="secrets"]')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
            else if (act === 'file' || act === 'unfile') await post({ action: 'memory_edit', kind: 'fact', id: b.dataset.id, archived: act === 'file' });
            else if (act === 'run') await post({ action: 'memory_run' }, 'Updating…');
            else if (act === 'redo') await post({ action: 'memory_redo', id: b.dataset.id }, 'Writing it again…');
            else if (act === 'here' || act === 'here-auto') {
                let here = (data.here || []).slice();
                if (act === 'here-auto') here = null;
                else if (here.some(h => h.toLowerCase() === b.dataset.name.toLowerCase())) here = here.filter(h => h.toLowerCase() !== b.dataset.name.toLowerCase());
                else here.push(b.dataset.name);
                await post({ action: 'memory_edit', kind: 'presence', here });
            } else if (act === 'fix-check') {
                const said = document.getElementById('memFixText').value.trim();
                if (!said) return;
                busy = true; paint('Reading your correction…');
                try {
                    const resp = await fetch(window.location.href, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
                        body: JSON.stringify({ action: 'memory_fix', text: said }) });
                    const d = await resp.json().catch(() => ({}));
                    if (!d.success) throw new Error(d.error || 'Something went wrong.');
                    fix = { ...d.fix, said };
                } finally { busy = false; paint(); }
            } else if (act === 'fix-apply') {
                const f = fix; fix = null;
                await post({ action: 'memory_fix_apply', fix: f });
            } else if (act === 'fix-cancel') { fix = null; paint(); }
            else if (act === 'scene') {
                const el = document.querySelector(`.message[data-index="${b.dataset.from}"]`);
                if (!el) { NADialog.alert('That scene is further back than the messages on the page: scroll up to load it.'); return; }
                el.scrollIntoView({ behavior: 'smooth', block: 'start' });
                el.classList.add('mem-flash'); setTimeout(() => el.classList.remove('mem-flash'), 2200);
            } else if (act === 'add-holder') {
                b.insertAdjacentHTML('beforebegin', holderRow({ who: '', state: 'knows' }));
                b.previousElementSibling.querySelector('input').focus();
            } else if (act === 'drop-holder') {
                const card = b.closest('[data-fact]');
                b.closest('[data-holder]').remove();
                await saveHolders(card);
            } else if (act === 'del') {
                if (b.dataset.kind !== 'arc' && !await NADialog.confirm('Remove it from memory?', { ok: 'Remove' })) return;
                await post({ action: 'memory_edit', kind: b.dataset.kind, id: b.dataset.id, delete: true });
            }
        } catch (err) { NADialog.alert(err.message); }
    });
    // Edits save when they leave the field
    panel.addEventListener('change', async (e) => {
        const el = e.target;
        if (el.matches('[data-mem-every]')) {
            try { await post({ action: 'memory_settings', every: Number(el.value) || 4 }); } catch (err) { NADialog.alert(err.message); }
            return;
        }
        if (el.dataset.h && !busy) {  // a holder row changed
            const row = el.closest('[data-holder]');
            if (el.dataset.h === 'state') {
                row.querySelector('[data-h="belief"]').closest('.mem-sub').hidden = el.value !== 'believes';
                row.querySelector('[data-h="hiding_from"]').closest('.mem-sub').hidden = el.value !== 'hiding';
                if (el.value === 'believes' && !row.querySelector('[data-h="belief"]').value) { row.querySelector('[data-h="belief"]').focus(); return; }
            }
            try { await saveHolders(el.closest('[data-fact]')); } catch (err) { NADialog.alert(err.message); }
            return;
        }
        if (!el.dataset.kind || !el.dataset.f || busy) return;
        const body = { action: 'memory_edit', kind: el.dataset.kind, id: el.dataset.id,
            [el.dataset.f]: el.type === 'range' ? Number(el.value) : el.type === 'checkbox' ? el.checked : el.value };
        if (el.dataset.kind === 'milestone') {  // title and text go together
            const card = el.closest('.mem-ms');
            body.title = card.querySelector('.mem-title').value;
            body.summary = card.querySelector('textarea').value;
        }
        try { await post(body); } catch (err) { NADialog.alert(err.message); }
    });
    panel.addEventListener('input', (e) => {
        if (e.target.type === 'range' && e.target.nextElementSibling) e.target.nextElementSibling.textContent = e.target.value;
    });

    paint();
    return {
        afterReply(d) {  // a reply came in: the update, quietly, when it's due
            if (d && d.memory_due) post({ action: 'memory_run', quiet: true }).catch(() => {});
        },
        refresh() { return post({ action: 'memory' }).catch(() => {}); },
        get mode() { return data.mode; },
    };
})();
