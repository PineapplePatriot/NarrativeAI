/* 🧭 Story direction in ⚙ This chat (mainapp/story_direction.py): the chat's own, or the card's.
   Changing the selects sets this chat's own; "Make it the card's" saves it on the card; "Use the card's" goes back. */
(function () {
    const main = document.getElementById('dirMain'), second = document.getElementById('dirSecond');
    const note = document.getElementById('dirNote');
    if (!main || !second) return;
    const cookie = n => { const m = document.cookie.match('(^|;)\\s*' + n + '\\s*=\\s*([^;]+)'); return m ? decodeURIComponent(m.pop()) : ''; };
    async function post(body) {
        const resp = await fetch(window.location.href, { method: 'POST', body: JSON.stringify({ action: 'direction', ...body }),
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') } });
        return resp.json().catch(() => ({}));
    }
    const label = (choices, k) => { const c = choices.find(x => x.key === k); return c ? `${c.emoji} ${c.label}` : 'Flexible'; };
    function show(d) {
        if (!d || !d.success) return;
        const opts = (sel, none) => d.choices.map(c => `<option value="${c.key === 'flexible' ? '' : c.key}" title="${c.about}">${
            c.key === 'flexible' ? none : c.emoji + ' ' + c.label}</option>`).join('');
        main.innerHTML = opts(main, '🧭 Flexible');
        second.innerHTML = opts(second, '+ no side thread');
        main.value = d.direction.main || '';
        second.value = d.direction.second || '';
        second.disabled = !main.value;
        const card = d.card.main ? [d.card.main, d.card.second].filter(Boolean).map(k => label(d.choices, k)).join(' + ') : 'Flexible';
        note.textContent = d.direction.from_chat ? `This chat's own. The card's: ${card}.` : `The card's direction (${card}).`;
        document.getElementById('dirReset').style.display = d.direction.from_chat ? '' : 'none';
        document.getElementById('dirCard').style.display = d.direction.from_chat ? '' : 'none';
    }
    const picked = () => ({ main: main.value, second: main.value ? second.value : '' });
    main.addEventListener('change', async () => show(await post({ set: picked() })));
    second.addEventListener('change', async () => show(await post({ set: picked() })));
    document.getElementById('dirReset').addEventListener('click', async () => show(await post({ set: null })));
    document.getElementById('dirCard').addEventListener('click', async () => show(await post({ card: picked(), set: null })));
    post({}).then(show);
})();
