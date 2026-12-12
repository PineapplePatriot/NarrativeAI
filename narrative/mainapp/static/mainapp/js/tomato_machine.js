/* 🎰 The Sauce-o-Matic in the Tomato Pit: pull the lever, the machine shakes, capsules drop, and you open them.
   The draw itself happens on the server (mainapp/tomato_machine.py); this page only shows it.
   - One pull: a big capsule wobbles (harder for better tiers, sometimes starting a tier lower and turning), then
     cracks open with a flash and splash; a legendary gets rays and confetti.
   - Ten pulls: ten capsules drop into a grid and open one by one (Skip opens them all at once).
   - Reduced motion: no shaking, dropping or bursting, just the results fading in. */
(function () {
    const box = document.getElementById('machBox');
    if (!box) return;
    const URL = box.dataset.url;
    const T = window.NATomato;
    const $ = (id) => document.getElementById(id);
    const CSRF = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || '';
    const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
    const wait = (ms) => new Promise(r => setTimeout(r, calm() ? Math.min(ms, 60) : ms));
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const TIER = { common: 'Common', rare: 'Rare', legendary: 'Legendary' };
    const KINDS = { gardener: 'Gardeners', skin: 'Things to throw', hat: "Penafora's hats", trail: 'Cursor trails', companion: 'Companions', frame: 'Name frames', stickers: 'Sticker packs',
                    badge: 'Badges', decor: 'Garden decorations', seed: 'Seeds', oddity: 'Oddities' };
    const WEAR = { hat: 'Put it on Penafora', trail: 'Use it', badge: 'Wear it', companion: 'Hang it up', frame: 'Wear it' };
    let state = null, busy = false;
    // 🏮 Banners: the seasonal one (while it runs) and the standard one; the one you look at is the one you pull on
    let bannerId = (() => { try { return localStorage.getItem('na-mach-banner') || ''; } catch (e) { return ''; } })();
    const banner = () => (state.banners || []).find(b => b.id === bannerId) || (state.banners || [])[0] || { id: 'standard' };
    // A prize's face: its picture when it has one (the snow globe), else its emoji
    const pe = (p) => p.img ? `<img class="pe-img" src="${esc(p.img)}" alt="">` : p.emoji;
    const prize = (id) => (state && state.prizes.find(p => p.id === id)) || { id, emoji: '❔', name: id, tier: 'common' };

    async function call(body) {
        const resp = await fetch(URL, body ? { method: 'POST', credentials: 'same-origin', body: JSON.stringify(body),
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF() } } : { credentials: 'same-origin' });
        const out = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(out.error || 'The machine coughed. Try again in a moment.');
        return out;
    }
    const sound = (name) => { if (window.NAPitSound) NAPitSound.play(name); };
    const capsule = (tier, cls = '') => `<div class="cap ${tier} ${cls}"><div class="cap-t"></div><div class="cap-b"></div></div>`;

    // --- The side panel ---
    function paint() {
        const s = state;
        $('machCost').textContent = s.cost;
        $('machSpins').textContent = s.spins.toLocaleString();
        $('machSpinsWord').textContent = s.spins === 1 ? 'spin' : 'spins';
        $('machFill').style.width = `${Math.round(s.toward / s.cost * 100)}%`;
        $('machMeter').setAttribute('aria-valuemax', s.cost);
        $('machMeter').setAttribute('aria-valuenow', s.toward);
        $('machToward').textContent = `${s.toward} of ${s.cost} tomatoes towards the next spin`;
        $('machPull1').disabled = busy || s.spins < 1;
        $('machPull10').disabled = busy || s.spins < 10;
        const B = banner(), seasonal = B.id !== 'standard';
        const pr = seasonal ? B.pity_rare : s.pity.rare, pl = seasonal ? B.pity_legend : s.pity.legend;
        const rare = s.pity.rare_at - pr, legend = s.pity.legend_at - pl;
        $('machPity').textContent = `A rare or better within ${rare} pull${rare === 1 ? '' : 's'} · a legendary within ${legend}`
            + (seasonal ? ` (on ${B.name})` : '');
        box.dataset.banner = B.id;
        $('machPull1').textContent = `Pull ×1${seasonal ? ' · ' + B.emoji : ''}`;
        $('machPull10').textContent = `Pull ×10${seasonal ? ' · ' + B.emoji : ''}`;
        paintBanner();
        // Compost: how much there is, how much a spin takes, where it comes from
        const need = s.compost_spin, have = s.compost, enough = have >= need;
        $('machCompost').textContent = `${have} / ${need}`;
        $('machCompostFill').style.width = `${Math.min(100, Math.round(have / need * 100))}%`;
        $('machCompostNote').textContent = enough
            ? `Enough for ${Math.floor(have / need) === 1 ? 'a spin' : Math.floor(have / need) + ' spins'}: trade it in below.`
            : `${need - have} more for a free spin. Compost comes from repeats in the machine and from garden harvests.`;
        $('machCompostBtn').textContent = `♻ Trade ${need} compost for a spin`;
        $('machCompostBtn').disabled = busy || !enough;
        if ($('sumSpins')) $('sumSpins').textContent = s.spins.toLocaleString();
        if ($('sumCompost')) $('sumCompost').textContent = `${have} / ${need}`;
        // Penafora's Promise: on the standard banner any legendary; on a seasonal one, which featured legendary
        const sel = $('machPromise');
        if (sel.dataset.banner !== B.id) {
            sel.dataset.banner = B.id;
            sel.innerHTML = `<option value="">${seasonal ? 'Either featured one' : 'Nothing in particular'}</option>`;
            const list = seasonal ? (B.featured.legendary || []).map(prize) : s.prizes.filter(p => p.tier === 'legendary' && !p.banner && !p.earned);  // (badges are earned, not promised)
            list.forEach(p => {
                const o = document.createElement('option');
                o.value = p.id;
                o.textContent = `${p.emoji} ${p.name}${p.now ? '' : ' (out of season)'}`;
                o.disabled = !p.now;
                sel.appendChild(o);
            });
        }
        if (seasonal) {
            sel.value = B.promise || '';
            const want = B.promise && prize(B.promise);
            $('machPromiseNote').textContent = (B.sure ? 'Your next legendary here is guaranteed to be featured' : 'Your next legendary here is a 50/50 for a featured one; if it misses, the one after is')
                + (want ? `, and it will be ${want.emoji} ${want.name}.` : '.') + (B.sure_rare ? ' Your next rare is a featured one too.' : '');
        } else {
            sel.value = s.promise || '';
            const promised = s.promise && prize(s.promise);
            $('machPromiseNote').textContent = !promised ? 'Pick a legendary and Penafora promises you get it: a coin flip on your next legendary, and a sure thing on the one after if the flip goes wrong.'
                : s.promise_sure ? `Your next legendary is guaranteed to be ${promised.emoji} ${promised.name}.`
                : `Your next legendary is a 50/50 for ${promised.emoji} ${promised.name}. If it isn't, the one after is.`;
        }
        paintOdds();
        paintShelf();
        paintHistory();
    }
    // --- The banner over the machine: tabs to switch, the featured things, how long it runs ---
    function daysLeft(iso) {
        if (!iso) return '';
        const end = new Date(iso + 'T23:59:59'), d = Math.max(0, Math.ceil((end - Date.now()) / 86400000));
        return d === 0 ? 'last day' : d === 1 ? '1 day left' : `${d} days left`;
    }
    function paintBanner() {
        const s = state, B = banner();
        $('machBannerTabs').innerHTML = (s.banners || []).map(b => `<button type="button" role="tab" class="mb-tab mb-${b.id}${b.id === B.id ? ' on' : ''}"
            aria-selected="${b.id === B.id}" data-banner="${b.id}">${b.emoji} ${esc(b.name)}${b.ends ? ` <small>${daysLeft(b.ends)}</small>` : ''}</button>`).join('');
        let body;
        if (B.id === 'standard') {
            const legends = s.prizes.filter(p => p.tier === 'legendary' && !p.banner && p.now);
            body = `<div class="mb-art mb-art-standard"><div class="mb-title"><small>The Sauce-o-Matic</small><h3>🎰 Standard</h3>
                <p>${esc(B.tagline)} Penafora's Promise picks the legendary you're after.</p></div>
                <div class="mb-show">${legends.map(p => `<div class="mb-feat legendary small" title="${esc(p.note)}"><span class="e">${pe(p)}</span><b>${esc(p.name)}</b></div>`).join('')}</div></div>`;
        } else {
            const L = (B.featured.legendary || []).map(prize), R = (B.featured.rare || []).map(prize);
            const end = B.ends ? new Date(B.ends + 'T12:00:00').toLocaleDateString([], { day: 'numeric', month: 'long' }) : '';
            body = `<div class="mb-art mb-art-${B.id}">
                ${B.id === 'lantern' ? '<div class="mb-lanterns" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div><div class="mb-moon" aria-hidden="true"></div>' : ''}
                ${B.id === 'winter' ? '<div class="mb-flakes" aria-hidden="true">' + '<i>❄</i>'.repeat(14) + '</div>' : ''}
                ${B.art ? `<img class="mb-hero" src="${esc(B.art)}" alt="" aria-hidden="true">` : ''}
                <div class="mb-title"><small>Seasonal banner · until ${esc(end)} (${daysLeft(B.ends)})</small><h3>${B.emoji} ${esc(B.name)}</h3>
                    <p>${esc(B.tagline)}</p></div>
                <div class="mb-show">${L.map(p => `<div class="mb-feat legendary" title="${esc(p.note)}"><span class="mb-up">Rate up</span>
                    <span class="e">${pe(p)}</span><b>${esc(p.name)}</b><small>${esc(p.note)}</small>${s.items[p.id] ? '<span class="mb-got">✓ yours</span>' : ''}</div>`).join('')}</div>
                <div class="mb-rares-head">Featured rares</div>
                <div class="mb-rares">${R.map(p => `<div class="mb-feat rare" title="${esc(p.note)}"><span class="mb-tier">Rare</span><span class="e">${pe(p)}</span><b>${esc(p.name)}</b>${s.items[p.id] ? '<span class="mb-got">✓ yours</span>' : ''}</div>`).join('')}</div>
                <p class="mb-rule">A legendary here is featured half the time, and surely the next time after a miss; rares too. Only on this banner, only until it ends.</p>
              </div>`;
        }
        $('machBannerCard').innerHTML = body;
    }
    $('machBannerTabs').addEventListener('click', (e) => {
        const t = e.target.closest('[data-banner]');
        if (!t || busy) return;
        bannerId = t.dataset.banner;
        try { localStorage.setItem('na-mach-banner', bannerId); } catch (err) { /* this page only */ }
        sound('click');
        paint();
    });

    function paintOdds() {
        const s = state, season = s.prizes.find(p => p.season === s.season);
        $('machOdds').innerHTML = `<table>${Object.entries(s.odds).map(([t, n]) => `<tr><td><b>${TIER[t]}</b></td><td>${n}%</td>
            <td class="muted">${s.prizes.filter(p => p.tier === t && p.now).length} things</td></tr>`).join('')}</table>
            <ul><li>At least one rare (or better) every ${s.pity.rare_at} pulls, and a legendary by pull ${s.pity.legend_at} at the latest.</li>
            <li><b>Penafora's Promise</b>: choose a legendary. Each legendary is it half the time, and if it isn't, the next one is.</li>
            <li>Getting something you keep only one of again turns it into compost (♻ ${s.compost_spin} compost = 1 spin). Seeds and garden things stack.</li>
            <li>A golden splat (1 in 500) thrown at a chat or Penafora is a free spin.</li>
            <li>The garden helps too: filled orders pay tomatoes toward your next spin, and a rare mutation is a free spin.</li>
            <li><b>Banners</b>: a seasonal banner runs for a few months with its own featured things (a legendary there is featured half the
              time, surely after a miss; rares too) and its own pity count. Its things are only on it, only while it runs. Everything
              else is on the standard banner. Spins work on either.</li>
            <li>Seasonal: ${season ? `${season.emoji} ${esc(season.name)} is in the machine this ${s.season}` : 'nothing this season'}. The others wait for their season.</li></ul>`;
    }
    function paintShelf() {
        const s = state, things = s.prizes.filter(p => p.kind !== 'badge'), mine = things.filter(p => s.items[p.id] > 0);  // (garden-only seeds aren't prizes)
        $('machShelfCount').textContent = `${mine.length} of ${things.length} found`;
        paintBadges();
        const groups = Object.keys(KINDS).filter(kind => kind !== 'badge').map(kind => {
            const got = s.prizes.filter(p => p.kind === kind && s.items[p.id]);
            if (!got.length) return '';
            return `<h3>${KINDS[kind]}</h3><div class="mach-shelf">${got.map(p => {
                const n = s.items[p.id], on = s.equipped[p.kind] === p.id;
                let act = '';
                if (WEAR[p.kind]) act = `<button type="button" class="na-btn${on ? ' on' : ''}" data-equip="${p.kind}" data-id="${on ? '' : p.id}">${on ? '✓ Wearing · take off' : WEAR[p.kind]}</button>`;
                else if (p.kind === 'skin') act = `<button type="button" class="na-btn" data-throw="${p.id}">Throw it</button>`;
                else if (p.kind === 'seed' || p.kind === 'decor' || p.kind === 'gardener') act = `<a class="na-btn" href="${box.dataset.garden}">🌻 To the garden</a>`;
                return `<div class="mach-item ${p.tier}" title="${esc(p.note)}"><span class="e">${pe(p)}</span><b>${esc(p.name)}${n > 1 ? ` ×${n}` : ''}</b>
                    <small class="muted">${esc(p.note)}</small>${act}</div>`;
            }).join('')}</div>`;
        }).join('');
        $('machShelf').innerHTML = groups || '<p class="muted">Nothing yet. The machine is waiting.</p>';
    }
    function paintBadges() {  // 🏅 every badge in one small grid: yours lit (tap to wear), the rest dim with how to get them
        const s = state, all = s.prizes.filter(p => p.kind === 'badge'), got = all.filter(p => s.items[p.id]);
        $('machBadgeCount').textContent = `${got.length} of ${all.length}`;
        $('machBadges').innerHTML = all.map(p => {
            const have = !!s.items[p.id], on = s.equipped.badge === p.id;
            const how = p.earned || 'From the machine.', name = p.name.replace(/^Badge: /, '');
            const tip = `${name}: ${how}${have ? (on ? ' (wearing: tap to take off)' : ' (tap to wear)') : ''}`;
            return have
                ? `<button type="button" class="mach-badge ${p.tier}${on ? ' on' : ''}" data-equip="badge" data-id="${on ? '' : p.id}" title="${esc(tip)}" aria-pressed="${on}">
                     <span class="e">${pe(p)}</span><small>${esc(name)}</small></button>`
                : `<div class="mach-badge locked" title="${esc(tip)}"><span class="e">${pe(p)}</span><small>${esc(name)}</small></div>`;
        }).join('');
    }
    function paintHistory() {
        const h = state.history || [];
        $('machHistory').innerHTML = h.length ? h.map(r => {
            const p = prize(r.id);
            return `<li class="${r.tier}">${pe(p)} <b>${esc(p.name)}</b> <span class="muted">· ${TIER[r.tier]}${r.dup ? ` · ♻ +${r.compost}` : ''} ·
                ${new Date(r.at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}</span></li>`;
        }).join('') : '<li class="muted">No pulls yet.</li>';
    }
    function fillDome() {  // the capsules bobbing in the glass
        const balls = $('machBalls');
        const colors = ['var(--common)', 'var(--common)', 'var(--common)', 'var(--common)', 'var(--rare)', 'var(--common)', 'var(--rare)', 'var(--legendary)'];
        balls.innerHTML = Array.from({ length: 16 }, (_, i) => {
            const x = 6 + (i % 6) * 25 + (Math.floor(i / 6) % 2) * 12, y = 96 - Math.floor(i / 6) * 22;
            return `<span class="mach-ball" style="--c:${colors[i % colors.length]};left:${x}px;top:${y}px;animation-delay:${-(i * .37).toFixed(2)}s"></span>`;
        }).join('');
    }

    // --- Pulling ---
    async function pull(n) {
        if (busy) return;
        busy = true;
        paint();
        let out;
        try {
            out = await call({ action: 'spin', n, banner: banner().id });
        } catch (err) {
            busy = false; paint();
            if (window.NADialog) NADialog.alert(err.message, { title: 'The machine says no' }); return;
        }
        const stage = $('machStage');
        stage.classList.add('pulling');
        sound('lever');
        await wait(450);
        stage.classList.add('shaking', 'mixing');
        sound('rattle');
        await wait(650);
        stage.classList.remove('pulling', 'shaking');
        const tray = $('machTray');
        tray.innerHTML = '';
        for (const r of out.results.slice(0, 5)) { tray.insertAdjacentHTML('beforeend', capsule(r.tier)); sound('drop'); await wait(90); }
        await wait(650);
        stage.classList.remove('mixing');
        try {
            if (n === 1) await showOne(out.results[0]); else await showTen(out.results);
        } finally {
            tray.innerHTML = '';
            state = out;
            busy = false;
            paint();
            if (T && out.results.some(r => !r.dup && ['skin', 'hat', 'trail', 'badge', 'frame'].includes(prize(r.id).kind))) T.refresh();
        }
    }

    // --- The reveal overlay ---
    const ov = $('machReveal'), inner = $('machRevealInner');
    let advance = null;  // what "Open it" / "Skip" / a tap does now
    function openOverlay(tier) {
        ov.className = 'mach-reveal t-' + tier;
        ov.hidden = false;
        document.body.classList.add('mach-open');
        $('machConfetti').innerHTML = '';
    }
    function closeOverlay() {
        ov.hidden = true;
        document.body.classList.remove('mach-open');
        inner.innerHTML = '';
        $('machConfetti').innerHTML = '';
    }
    const press = () => new Promise(res => { advance = res; });
    $('machNext').addEventListener('click', () => advance && advance('next'));
    $('machSkip').addEventListener('click', () => advance && advance('skip'));
    document.addEventListener('keydown', (e) => {
        if (ov.hidden || !advance) return;
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); advance('next'); }
        if (e.key === 'Escape') advance('skip');
    });
    function bar(next, skip) {
        $('machNext').textContent = next;
        $('machSkip').hidden = !skip;
        $('machNext').focus({ preventScroll: true });
    }
    function burst(at, tier) {  // flash and splash from the middle of `at`
        if (calm()) return;
        const host = at || inner;
        host.insertAdjacentHTML('beforeend', '<div class="mach-flash"></div>');
        const n = tier === 'legendary' ? 44 : tier === 'rare' ? 28 : 16;
        for (let i = 0; i < n; i++) {
            const a = Math.random() * Math.PI * 2, d = 90 + Math.random() * (tier === 'legendary' ? 260 : 160);
            const b = document.createElement('span');
            b.className = 'mach-bit';
            b.style.setProperty('--x', `${Math.cos(a) * d}px`);
            b.style.setProperty('--y', `${Math.sin(a) * d}px`);
            b.style.width = b.style.height = `${4 + Math.random() * 10}px`;
            host.appendChild(b);
        }
        setTimeout(() => host.querySelectorAll('.mach-flash, .mach-bit').forEach(x => x.remove()), 1000);
    }
    function confetti() {
        if (calm()) return;
        const c = $('machConfetti'), colors = ['#ffc531', '#ff8a3d', '#e0352b', '#fff1b8', '#7cc0ff', '#5aa83a'];
        for (let i = 0; i < 90; i++) {
            const s = document.createElement('span');
            s.style.left = `${Math.random() * 100}%`;
            s.style.background = colors[i % colors.length];
            s.style.setProperty('--dx', `${(Math.random() - .5) * 200}px`);
            s.style.setProperty('--r', `${Math.random() * 1080}deg`);
            s.style.animationDuration = `${2 + Math.random() * 2}s`;
            s.style.animationDelay = `${Math.random() * .6}s`;
            c.appendChild(s);
        }
    }
    function extra(r) {
        const p = prize(r.id), lines = [];
        if (r.promise === 'promise') lines.push('🤝 Penafora kept the promise.');
        if (r.promise === 'lost') lines.push('Not the promised one. Your next legendary will be.');
        if (r.dup) lines.push(`Already had it: ♻ +${r.compost} compost`);
        else if (['seed', 'decor'].includes(p.kind)) lines.push('Into the garden basket.');
        return lines.map(l => `<span class="extra">${esc(l)}</span>`).join('');
    }
    function card(r) {
        const p = prize(r.id);
        return `<div class="mach-card"><div class="e">${pe(p)}</div><div class="tier">${TIER[r.tier]}</div>
            <h3>${esc(p.name)}</h3><p>${esc(p.note)}</p>${extra(r)}</div>`;
    }
    // Sometimes a capsule starts a tier lower and turns while it wobbles
    const fakeFrom = (tier) => (tier === 'legendary' && Math.random() < .4) ? 'rare' : (tier === 'rare' && Math.random() < .2) ? 'common' : '';

    async function showOne(r) {
        openOverlay(r.tier === 'legendary' ? 'rare' : 'common');
        const from = calm() ? '' : fakeFrom(r.tier);
        inner.innerHTML = capsule(from || r.tier, 'big glow wobble' + (r.tier !== 'common' ? ' hard' : ''));
        const cap = inner.querySelector('.cap');
        cap.addEventListener('click', () => advance && advance('next'));
        bar('Open it', false);
        if (from) {  // the turn
            await wait(1100);
            cap.classList.remove(from); cap.classList.add(r.tier, 'hard');
            sound('turn');
            burst(null, r.tier);
            ov.classList.add('t-' + r.tier);
        }
        if (r.tier !== 'common') { ov.classList.remove('t-common', 't-rare'); ov.classList.add('t-' + r.tier, 'rays'); }
        await press();
        advance = null;
        cap.classList.remove('wobble');
        cap.classList.add('open');
        sound('pop');
        setTimeout(() => sound(r.tier), 250);
        burst(null, r.tier);
        if (r.tier === 'legendary') confetti();
        await wait(380);
        inner.innerHTML = card(r);
        bar('Done', false);
        await press();
        advance = null;
        closeOverlay();
    }

    async function showTen(results) {
        const best = results.some(r => r.tier === 'legendary') ? 'legendary' : results.some(r => r.tier === 'rare') ? 'rare' : 'common';
        openOverlay(best);
        if (best !== 'common') ov.classList.add('rays');
        inner.innerHTML = `<div class="mach-ten">${results.map((r, i) =>
            `<div class="slot" data-i="${i}" style="animation-delay:${i * 70}ms">${capsule(r.tier, r.tier !== 'common' ? 'glow' : '')}</div>`).join('')}</div>
            <p class="muted" id="machTenSum"></p>`;
        inner.querySelectorAll('.slot .cap').forEach((c, i) => { c.style.animationDelay = `${i * 70}ms`; });
        bar('Open them', true);
        const how = await press();
        advance = null;
        const slots = [...inner.querySelectorAll('.slot')];
        let skip = how === 'skip';
        advance = () => { skip = true; };  // Faster or Skip: open the rest at once
        $('machSkip').hidden = false;
        $('machNext').textContent = 'Faster';
        for (let i = 0; i < results.length; i++) {
            const r = results[i], p = prize(r.id), slot = slots[i];
            if (!skip && r.tier === 'legendary') { slot.querySelector('.cap').classList.add('wobble'); await wait(700); }
            slot.className = `slot done ${r.tier}`;
            if (!skip) { sound('pop'); if (r.tier !== 'common') setTimeout(() => sound(r.tier), 120); }
            slot.innerHTML = `<span class="e">${pe(p)}</span><span class="n">${esc(p.name)}</span>${r.dup ? `<span class="dup">♻ +${r.compost}</span>` : ''}`;
            slot.title = `${p.name} (${TIER[r.tier]})${r.dup ? ': already had it' : ''}`;
            if (!skip) {
                if (r.tier !== 'common') burst(slot, r.tier);
                if (r.tier === 'legendary') confetti();
                await wait(r.tier === 'legendary' ? 700 : 260);
            }
        }
        if (skip) sound(results.some(r => r.tier === 'legendary') ? 'legendary' : results.some(r => r.tier === 'rare') ? 'rare' : 'common');
        const count = (t) => results.filter(r => r.tier === t).length;
        const compost = results.reduce((a, r) => a + (r.compost || 0), 0);
        const promise = results.find(r => r.promise);
        $('machTenSum').textContent = [count('legendary') && `${count('legendary')} legendary`, count('rare') && `${count('rare')} rare`,
            count('common') && `${count('common')} common`, compost && `♻ +${compost} compost`,
            promise && (promise.promise === 'promise' ? '🤝 Penafora kept the promise' : 'the promised one comes next time')].filter(Boolean).join(' · ');
        advance = null;
        bar('Done', false);
        await press();
        advance = null;
        closeOverlay();
    }

    // --- Buttons ---
    $('machPull1').addEventListener('click', () => pull(1));
    $('machPull10').addEventListener('click', () => pull(10));
    $('machLever').addEventListener('click', () => { if (state && state.spins >= 1) pull(1); });
    $('machOddsBtn').addEventListener('click', () => {
        const o = $('machOdds'); o.hidden = !o.hidden; $('machOddsBtn').setAttribute('aria-expanded', String(!o.hidden));
    });
    async function act(body) {
        try {
            state = await call(body); paint(); if (T) T.refresh();
            if (body.action === 'equip') document.dispatchEvent(new Event('na-board-refresh'));  // a badge shows at once
        }
        catch (err) { if (window.NADialog) NADialog.alert(err.message); paint(); }
    }
    $('machPromise').addEventListener('change', (e) => act({ action: 'promise', id: e.target.value || null, banner: banner().id }));
    $('machCompostBtn').addEventListener('click', async () => {
        const before = state ? state.spins : 0;
        await act({ action: 'compost' });
        if (T && state && state.spins > before) { sound('compost'); T.toast('♻ A spin, made from compost', 'Pull it whenever you like.'); }
    });
    $('machShelf').addEventListener('click', (e) => {
        const eq = e.target.closest('[data-equip]');
        if (eq) { act({ action: 'equip', slot: eq.dataset.equip, id: eq.dataset.id || null }); return; }
        const th = e.target.closest('[data-throw]');
        if (th && T) { T.pick(th.dataset.throw); T.toast('Loaded', `${prize(th.dataset.throw).name} is what you throw now.`); }
    });

    fillDome();
    call().then(s => {
        state = s;
        if (!(s.banners || []).some(b => b.id === bannerId)) bannerId = ((s.banners || []).find(b => b.id !== 'standard') || { id: 'standard' }).id;
        paint();
    }).catch(() => { $('machToward').textContent = 'The machine is resting. Reload the page.'; });
    // Spins earned in another tab (or a golden splat) show up when you come back
    document.addEventListener('visibilitychange', () => { if (!document.hidden && !busy) call().then(s => { state = s; paint(); }).catch(() => {}); });
})();
