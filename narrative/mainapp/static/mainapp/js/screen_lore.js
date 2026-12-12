/* Chat-local lore. Local drafts survive chat switches, failed requests and background renders. */
(() => {
  const contexts = new Map();
  const thread = () => window.TG?.state?.active_thread;
  const el = (tag, value, cls) => {const n = document.createElement(tag); if (value != null) n.textContent = value; if (cls) n.className = cls; return n;};
  const clone = value => structuredClone(value);
  const empty = () => ({title: 'Chat lore', entries: []});
  const key = tid => 'lore:' + tid;
  function context(tid) {
    if (!contexts.has(tid)) contexts.set(tid, {tid, data: null, busy: false, signature: '', error: '',
      book: null, dirty: false, kind: 'saved', directions: '', version: null, open: false,
      ...window.ScreenDrafts?.get(key(tid))});
    return contexts.get(tid);
  }
  function persist(c) {
    window.ScreenDrafts?.put(key(c.tid), {book: c.dirty ? c.book : null, dirty: c.dirty, kind: c.kind,
      directions: c.directions, version: c.version, recovery: c.recovery, open: c.open});
  }
  function changed(c) {c.dirty = true; persist(c);}
  function replace(c, book, kind) {
    if (c.dirty && c.book) c.recovery = clone(c.book);
    c.book = clone(book || empty()); c.kind = kind; c.dirty = kind !== 'saved';
    c.version = c.data?.version; persist(c);
  }
  const signature = t => JSON.stringify([t.id, t.lore?.version, (t.members || []).map(m => [m.mode, m.modern_persona, m.scenario])]);
  async function request(c, action, extra = {}) {
    if (c.busy) return;
    c.busy = true; c.error = ''; render();
    try {
      const response = await fetch(TG_CFG.screen_lore_api + (action ? '' : '?thread_id=' + c.tid), action ? {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': TG_CFG.csrf},
        body: JSON.stringify({action, thread_id: c.tid, version: c.version, ...extra}),
      } : {});
      let result;
      try {result = await response.json();} catch (_) {throw Error(`Could not read the server response (HTTP ${response.status}). Your draft is preserved.`);}
      if (!response.ok) {
        if (result.current) c.data = result.current;
        throw Error(result.error || 'Could not save lore. Your draft is preserved.');
      }
      c.data = result;
      if (action === 'save' || action === 'mode') c.pick = null;  // the server's mode is the truth again
      if (action === 'draft') replace(c, result.draft, 'Penafora draft');
      else if (result.preview_book) replace(c, result.preview_book, 'copied book');
      else if (action === 'save') {c.book = clone(result.book || empty()); c.kind = 'saved'; c.dirty = false; c.version = result.version;}
      else if (!c.dirty) {c.book = clone(result.book || empty()); c.version = result.version;}
      else if (action === 'mode') c.version = result.version;
      if (!action && c.dirty && c.version && c.version !== result.version) c.error = 'Saved lore changed while this draft was open. Your edits are preserved.';
      if (!c.version) c.version = result.version;
      c.message = action === 'draft' ? 'Draft ready. Review it before saving.' : result.preview_book ? 'Copy loaded. Save it to apply.' : action ? 'Saved for this chat.' : '';
      persist(c);
    } catch (error) {c.error = error.message;}
    finally {
      c.busy = false;
      if (thread()?.id === c.tid) {
        if (c.data?.summary) thread().lore = c.data.summary;
        c.signature = signature(thread()); render();
      }
    }
  }
  function button(label, fn, cls = 'tg-fmt-btn') {const b = el('button', label, cls); b.type = 'button'; b.addEventListener('click', fn); return b;}
  function field(c, label, value, change, multiline = false) {
    const wrap = el('label', null, 'lore-field'); wrap.append(el('span', label));
    const input = el(multiline ? 'textarea' : 'input', null, multiline ? 'tg-textarea' : 'tg-input');
    if (multiline) input.rows = 3;
    input.value = value || ''; input.addEventListener('input', () => {change(input.value); changed(c);}); wrap.append(input); return wrap;
  }
  function editor(c, target) {
    if (!c.book) return;
    const head = el('div', null, 'lore-edit-head');
    head.append(el('p', c.kind === 'saved' ? 'The book this chat uses.' : 'Reviewing ' + c.kind + ': nothing changes until you save.', 'lore-muted'));
    target.append(head, field(c, 'Title', c.book.title, value => c.book.title = value));
    const list = el('div', null, 'lore-entries');
    (c.book.entries || []).forEach((entry, index) => {
      const card = el('div', null, 'lore-entry');
      const row = el('div', null, 'lore-entry-row');
      row.append(field(c, 'Name', entry.comment, value => entry.comment = value),
                 field(c, 'Comes in when someone mentions (comma-separated)', (entry.keys || []).join(', '), value => entry.keys = value.split(',').map(s => s.trim()).filter(Boolean)));
      card.append(row, field(c, 'What stays true', entry.content, value => entry.content = value, true));
      const flags = el('div', null, 'lore-flags');
      for (const [name, label, checked] of [['constant', 'Always in, keywords or not', !!entry.constant], ['enabled', 'On', entry.enabled !== false]]) {
        const wrap = el('label'); const input = el('input'); input.type = 'checkbox'; input.checked = checked;
        input.addEventListener('change', () => {entry[name] = input.checked; changed(c);}); wrap.append(input, document.createTextNode(' ' + label)); flags.append(wrap);
      }
      flags.append(button('Remove', () => {c.book.entries.splice(index, 1); changed(c); render();}, 'lore-link lore-danger'));
      card.append(flags); list.append(card);
    });
    if (!(c.book.entries || []).length) list.append(el('p', 'No entries yet.', 'lore-muted'));
    target.append(list, button('+ Add an entry', () => {c.book.entries ||= []; c.book.entries.push({comment: '', keys: [], content: '', enabled: true}); changed(c); render();}, 'tg-fmt-btn lore-add'));
  }
  const MODES = [['inherit', 'Their character books', 'What their own cards bring along'],
                 ['own', 'A book for this chat', 'Facts just for this chat (a new setting, a different story)'],
                 ['off', 'No lore', 'Nothing extra: only the cards and the chat']];
  function modeOf(t, c) {
    if (c.pick) return c.pick;
    const m = t.lore?.mode;
    return m === 'off' ? 'off' : (m === 'inherit' || !m) ? 'inherit' : 'own';
  }
  function summary(t, c) {
    if (t.lore?.pending) return 'Their setting changed: set up lore for this chat';
    const m = modeOf(t, {});  // what's saved, not what's being looked at
    return m === 'off' ? 'No lore in this chat' : m === 'inherit' ? 'Using their character books' : 'This chat’s book: ' + (t.lore?.title || c.book?.title || 'untitled');
  }
  function panel(c, t, box) {
    const head = el('div', null, 'lore-top');
    head.append(el('h3', '📚 Lore for this chat'), button('✕', () => close(), 'tg-card-x'));
    box.append(head, el('p', 'Facts the characters keep true here. An entry comes into a reply when its words come up in the chat.', 'lore-muted'));
    if (t.lore?.pending) box.append(el('p', 'This character’s setting changed. Make a book for this chat, or copy one of yours and adapt it here; your own books stay as they are.', 'lore-note'));
    if (!c.data) {box.append(el('p', 'Loading…', 'lore-muted'), button('Retry', () => request(c))); return;}
    const mode = modeOf(t, c);
    const choices = el('div', null, 'lore-choices'); choices.setAttribute('role', 'radiogroup');
    MODES.forEach(([value, label, hint]) => {
      const b = button('', () => {
        c.pick = value === 'own' ? 'own' : null;
        if (value === 'own') {if (!c.book || c.kind === 'saved' && !(c.book.entries || []).length) replace(c, c.data.book || empty(), 'saved'); render();}
        else request(c, 'mode', {mode: value});
      }, 'lore-choice' + (mode === value ? ' on' : ''));
      b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', mode === value);
      b.append(el('b', label), el('small', hint)); choices.append(b);
    });
    box.append(choices);
    if (mode === 'own') {
      const start = el('div', null, 'lore-start');
      const sources = el('select', null, 'tg-select'); sources.append(new Option('Copy one of my books…', ''));
      (c.data.sources || []).forEach(source => sources.append(new Option(source.title, source.id)));
      sources.addEventListener('change', () => {if (sources.value) request(c, 'copy', {source_id: Number(sources.value), preview: true});});
      start.append(button('Start an empty book', () => {replace(c, empty(), 'new book'); render();}), sources);
      const bulba = el('div', null, 'lore-bulba');
      const directions = el('textarea', null, 'tg-textarea'); directions.rows = 2; directions.value = c.directions;
      directions.placeholder = 'What should it cover? (optional) e.g. the modern city they live in, their work, who knows whom';
      directions.addEventListener('input', () => {c.directions = directions.value; persist(c);});
      bulba.append(el('b', '🪶 Or let Penafora draft it'), directions, button('Draft it (uses tokens)', () => request(c, 'draft', {directions: c.directions})));
      if (c.data.draft && c.kind !== 'Penafora draft') bulba.append(button('Open Penafora’s last draft', () => {replace(c, c.data.draft, 'Penafora draft'); render();}));
      box.append(start, bulba);
      const edit = el('div', null, 'lore-editor'); editor(c, edit); box.append(edit);
      if (c.recovery) box.append(button('Recover my previous draft', () => {replace(c, c.recovery, 'recovered draft'); render();}, 'lore-link'));
      if (c.dirty && c.version !== c.data.version) {
        const saved = el('details', null, 'lore-conflict'); saved.append(el('summary', 'The saved book changed meanwhile: see it'));
        saved.append(el('strong', c.data.book?.title || 'No book'));
        (c.data.book?.entries || []).forEach(e => saved.append(el('p', e.content)));
        box.append(saved);
      }
    }
    const matches = el('details', null, 'lore-matches'); matches.append(el('summary', 'Which entries came up in this chat'));
    matches.addEventListener('toggle', async () => {
      if (!matches.open) return;
      try {
        const response = await fetch(TG_CFG.screen_lore_api + '?thread_id=' + c.tid); const result = await response.json();
        if (!response.ok) throw Error(result.error || 'Could not check lore.');
        matches.querySelector('ul')?.remove(); const list = el('ul'); const report = result.activation?.report || [];
        if (!report.length) list.append(el('li', 'None so far.'));
        report.forEach(item => list.append(el('li', [item.book, item.label, item.status, item.reason].filter(Boolean).join(' · ')))); matches.append(list);
      } catch (error) {c.error = error.message; render();}
    });
    box.append(matches);
    const foot = el('div', null, 'lore-foot');
    foot.append(el('span', c.error || (c.busy ? 'Working…' : c.message || ''), c.error ? 'lore-error' : 'lore-muted'));
    if (mode === 'own' && c.book) {
      if (c.dirty) foot.append(button('Discard changes', () => {replace(c, c.data.book, 'saved'); render();}, 'lore-link'));
      foot.append(button(c.dirty && c.version !== c.data.version ? 'Save mine instead' : 'Save to this chat', () => {
        if (c.version !== c.data.version) c.version = c.data.version;
        request(c, 'save', {book: clone(c.book)});
      }, 'tg-setup-go'));
    }
    box.append(foot);
  }
  let shade = null;
  function close() {if (shade) {shade.remove(); shade = null;}}
  function open() {
    const t = thread(); if (!t) return;
    if (!shade) {
      shade = el('div', null, 'tg-card-shade open'); shade.id = 'screenLoreShade';
      shade.addEventListener('click', e => {if (e.target === shade) close();});
      document.addEventListener('keydown', e => {if (e.key === 'Escape') close();}, {once: true});
      document.body.append(shade);
    }
    render();
  }
  function render() {
    const root = document.getElementById('screenLorePanel'), t = thread(); if (!root) return;
    if (!t) {root.replaceChildren(); close(); return;}
    const c = context(t.id);
    const bar = button('', open, 'screen-lore-bar' + (t.lore?.pending ? ' is-pending' : ''));
    bar.append(el('span', '📚 Lore'), el('small', summary(t, c)), el('em', t.lore?.pending ? 'Set it up' : 'Change'));
    root.replaceChildren(bar);
    if (!shade) return;
    const keep = shade.querySelector('.screen-lore-card')?.scrollTop || 0;
    const card = el('div', null, 'tg-card screen-lore-card'); card.setAttribute('role', 'dialog'); card.setAttribute('aria-label', 'Lore for this chat');
    panel(c, t, card);
    shade.replaceChildren(card); card.scrollTop = keep;
    card.querySelectorAll('input, textarea, select, button:not(.tg-card-x)').forEach(input => input.disabled = c.busy);
  }
  function sync() {
    const t = thread(); if (!t) {render(); return;}
    const c = context(t.id), sig = signature(t);
    if (c.signature !== sig) {c.signature = sig; request(c);}
    else if (!document.getElementById('screenLorePanel')?.querySelector('.screen-lore-bar') || String(t.id) !== document.getElementById('screenLorePanel').dataset.threadId) {close(); render();}
    const root = document.getElementById('screenLorePanel'); if (root) root.dataset.threadId = t.id;
  }
  window.addEventListener('telechat-rendered', sync);
  document.addEventListener('DOMContentLoaded', sync);
})();
