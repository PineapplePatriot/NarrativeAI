/* 👗 Outfits on the character's page: other sets of its pictures, each chat picks one (mainapp/outfits.py). */
(function () {
    const box = document.getElementById('outfits');
    if (!box) return;
    const URL_ = box.dataset.url;
    const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    const cookie = name => { const m = document.cookie.match('(^|;)\\s*' + name + '\\s*=\\s*([^;]+)'); return m ? decodeURIComponent(m.pop()) : ''; };
    const MOOD_EMOJI = { neutral: '😐', happy: '😊', sad: '😢', angry: '😠', surprised: '😮', scared: '😨', confused: '😕', calm: '😌', scheming: '😏' };
    let state = { outfits: [], moods: [] };

    async function call(body, isForm) {
        const resp = await fetch(URL_, {
            method: body ? 'POST' : 'GET',
            headers: isForm ? { 'X-CSRFToken': cookie('csrftoken') } : { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') },
            body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) { alert(data.error || 'Something went wrong.'); return; }
        state = data;
        render();
    }

    function slot(o, key, label) {
        const url = key === 'avatar' ? o.avatar : o.pictures[key];
        const id = esc(o.id), k = esc(key);
        return `<div class="outfit-cell"><label class="outfit-slot${url ? ' has' : ''}" title="Upload a picture: ${esc(label)}">
            ${url ? `<img src="${esc(url)}" alt="">` : `<span class="outfit-empty">${esc(label.split(' ')[0])}</span>`}
            <small>${esc(label)}</small>
            <input type="file" accept="image/*" hidden data-outfit="${id}" data-slot="${k}">
            ${url ? `<button type="button" class="outfit-x" data-remove="${k}" data-outfit="${id}" title="Take this picture out">✕</button>` : ''}
        </label>
        <div class="outfit-make">${url
            ? `<button type="button" data-make="${k}" data-outfit="${id}" title="Make it again">↻</button><button type="button" data-make="${k}" data-outfit="${id}" data-note="1" title="Make it again, with a note on what to change">↻✎</button>`
            : `<button type="button" data-make="${k}" data-outfit="${id}" title="Make it with the image model (a few cents)">✨ Make</button>`}</div></div>`;
    }

    // ✨ A picture from the image model: the neutral one is the character's usual one in this outfit, the rest come
    // from the outfit's neutral picture (mainapp/outfits.py make)
    let busy = false;
    async function make(oid, slotKey, note) {
        const resp = await fetch(URL_, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') },
                                         body: JSON.stringify({ action: 'make', id: oid, slot: slotKey, note: note || '' }) });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(data.error || 'The picture could not be made.');
        state = data;
        render();
    }
    function status(oid, text) { const el = box.querySelector(`.outfit[data-id="${oid}"] .outfit-status`); if (el) el.textContent = text; }
    async function makeMissing(oid) {
        const o = state.outfits.find(x => x.id === oid);
        if (!o) return;
        const todo = [];
        people().forEach(([prefix]) => {
            if (!o.pictures[prefix + '_neutral']) todo.push(prefix + '_neutral');
            state.moods.filter(m => m !== 'neutral' && !o.pictures[prefix + '_' + m]).forEach(m => todo.push(prefix + '_' + m));
        });
        if (!o.avatar) todo.push('avatar');
        if (!todo.length) { status(oid, 'Nothing missing.'); return; }
        if (!confirm(`Make ${todo.length} picture${todo.length === 1 ? '' : 's'} for this outfit? A few cents each, on your key.`)) return;
        busy = true;
        try {
            for (let i = 0; i < todo.length; i++) {
                status(oid, `Making ${i + 1} of ${todo.length}…`);
                await make(oid, todo[i]);
            }
            status(oid, 'Done.');
        } catch (err) { status(oid, err.message); }
        finally { busy = false; }
    }

    function people() {
        const list = [['photo', state.name || 'Character']];
        if (state.second) list.push(['photo_second', state.second_name]);
        return list;
    }

    function render() {
        if (!state.outfits.length) { box.innerHTML = '<p class="section-help">No outfits yet.</p>'; return; }
        box.innerHTML = state.outfits.map(o => `<div class="outfit" data-id="${esc(o.id)}">
            <div class="outfit-head"><b>${esc(o.name)}</b>
                <button type="button" class="link-btn" data-rename="${esc(o.id)}">Rename</button>
                <button type="button" class="link-btn" data-delete="${esc(o.id)}">Remove</button>
                <button type="button" class="btn-secondary" data-missing="${esc(o.id)}">✨ Make the missing pictures</button>
                <small class="outfit-status muted"></small></div>
            <div class="outfit-row">${slot(o, 'avatar', '🖼 Profile picture')}</div>
            ${people().map(([prefix, who]) => `<div class="outfit-who">${esc(who)}</div><div class="outfit-row">
                ${state.moods.map(m => slot(o, `${prefix}_${m}`, `${MOOD_EMOJI[m] || ''} ${m}`)).join('')}</div>`).join('')}
        </div>`).join('');
    }

    box.addEventListener('change', e => {
        const input = e.target.closest('input[type=file]');
        if (!input || !input.files[0]) return;
        const form = new FormData();
        form.append('outfit', input.dataset.outfit);
        form.append('slot', input.dataset.slot);
        form.append('file', input.files[0]);
        call(form, true);
    });
    box.addEventListener('click', async e => {
        const mk = e.target.closest('[data-make]');
        if (mk) {
            e.preventDefault();
            if (busy) return;
            let note = '';
            if (mk.dataset.note) { note = prompt('What should change in this picture?'); if (!note || !note.trim()) return; }
            busy = true;
            status(mk.dataset.outfit, 'Making the picture…');
            mk.disabled = true; mk.textContent = '…';
            try { await make(mk.dataset.outfit, mk.dataset.make, note); status(mk.dataset.outfit, 'Done.'); }
            catch (err) { status(mk.dataset.outfit, err.message); alert(err.message); }
            finally { busy = false; }
            return;
        }
        const ms = e.target.closest('[data-missing]');
        if (ms) { e.preventDefault(); if (!busy) makeMissing(ms.dataset.missing); return; }
        const rm = e.target.closest('[data-remove]');
        if (rm) {
            e.preventDefault();
            const form = new FormData();
            form.append('outfit', rm.dataset.outfit);
            form.append('slot', rm.dataset.remove);
            form.append('remove', '1');
            call(form, true);
            return;
        }
        const ren = e.target.closest('[data-rename]');
        if (ren) {
            const o = state.outfits.find(x => x.id === ren.dataset.rename);
            const name = prompt('New name for this outfit:', o ? o.name : '');
            if (name && name.trim()) call({ action: 'rename', id: ren.dataset.rename, name });
            return;
        }
        const del = e.target.closest('[data-delete]');
        if (del && confirm('Remove this outfit and its pictures? Chats that wear it go back to the usual pictures.'))
            call({ action: 'delete', id: del.dataset.delete });
    });
    document.getElementById('outfitAdd').addEventListener('click', () => {
        const input = document.getElementById('outfitName');
        if (!input.value.trim()) { input.focus(); return; }
        call({ action: 'create', name: input.value }).then(() => { input.value = ''; });
    });

    const style = document.createElement('style');
    style.textContent = `
        .outfit { border: 1px solid rgba(255,255,255,0.1); border-radius: 12px; padding: 10px 12px; margin: 10px 0; }
        .outfit-head { display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; margin-bottom: 6px; }
        .outfit-who { font-size: 12px; opacity: .7; margin: 6px 0 2px; }
        .outfit-row { display: flex; gap: 8px; flex-wrap: wrap; }
        .outfit-slot { position: relative; width: 74px; display: flex; flex-direction: column; align-items: center; gap: 3px; cursor: pointer; }
        .outfit-slot img, .outfit-empty { width: 64px; height: 64px; border-radius: 10px; object-fit: cover; display: grid; place-items: center;
            background: rgba(255,255,255,0.04); border: 1px dashed rgba(255,255,255,0.2); font-size: 22px; }
        .outfit-slot.has img { border-style: solid; }
        .outfit-slot small { font-size: 11px; opacity: .75; text-align: center; }
        .outfit-x { position: absolute; top: -4px; right: 0; border: 0; border-radius: 99px; width: 20px; height: 20px; cursor: pointer;
            background: rgba(0,0,0,0.6); color: #fff; font-size: 11px; line-height: 20px; padding: 0; }
        .outfit-cell { display: flex; flex-direction: column; align-items: center; gap: 2px; }
        .outfit-make { display: flex; gap: 3px; }
        .outfit-make button { background: rgba(255,255,255,0.06); color: inherit; border: 1px solid rgba(255,255,255,0.15);
            border-radius: 7px; font-size: 11px; padding: 1px 6px; cursor: pointer; }
        .outfit-make button:hover { border-color: #8b5cf6; }
        .outfit-new { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
        .outfit-new input { flex: 1; min-width: 180px; }`;
    document.head.append(style);
    call(null);
})();
