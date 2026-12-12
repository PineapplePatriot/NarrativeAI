/* 🌻 The garden, live: a pixel-art plot (192×128 pixels, drawn 4× bigger) with plants that grow and sway,
   decorations, gardeners who wander about and work, Penafora in the corner (wearing the hat they won), butterflies by
   day and fireflies by night. Day and night follow this device's clock.
   The server keeps the truth (mainapp/tomato_garden.py); between visits this page grows the plants itself from
   the rate it was told, and asks again every minute. Reduced motion: everything stands still, redrawn once a second. */
(function () {
    const root = document.getElementById('garden');
    const cv = document.getElementById('gCanvas');
    if (!root || !cv) return;
    const URL = root.dataset.state;
    const $ = (id) => document.getElementById(id);
    const CSRF = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || '';
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
    const W = 256, H = 144, S = 4, T = 16, GX = 32, GY = 40;  // the plot on the left, the cottage on the right
    const g = cv.getContext('2d');
    g.imageSmoothingEnabled = false;

    // --- Pixel art: rows of letters, one letter per pixel (palette below), '.' is see-through ---
    const PAL = { k: '#1d1b26', g: '#3f9b3a', G: '#2b6b27', l: '#86cf5e', b: '#7a5232', B: '#4f341f', r: '#e0352b', R: '#9e1f17',
        o: '#f07b1d', O: '#b4550f', y: '#f5cf3a', Y: '#c9971a', w: '#ffffff', c: '#efe9dc', s: '#f1c27d', S: '#c98e5a', u: '#4aa8e8',
        q: '#8fe3dc', Q: '#3f9fa6', U: '#2a6aa3', n: '#a3acb8', N: '#646d7a', p: '#8e3fb8', P: '#5a2577', t: '#c49155', T: '#8f6331', h: '#e8d28a', H: '#b89a4a', m: '#ff7aa8',
        e: '#a3194f', E: '#6a0f33', v: '#3b4fa8', V: '#232f6b', d: '#1f5a24', z: '#d8cbb0', a: '#ffd6e4' };
    const cache = new Map();
    function sprite(name, rows, swap = {}) {
        const key = name + JSON.stringify(swap);
        if (cache.has(key)) return cache.get(key);
        const w = Math.max(...rows.map(r => r.length)), h = rows.length;
        const c = document.createElement('canvas');
        c.width = w; c.height = h;
        const x = c.getContext('2d');
        rows.forEach((row, j) => [...row].forEach((ch, i) => {
            const col = PAL[swap[ch] || ch];
            if (col) { x.fillStyle = col; x.fillRect(i, j, 1, 1); }
        }));
        cache.set(key, c);
        return c;
    }
    // ✦ A mutation's difference drawn into its ripe sprite itself (a face, a hat, legs, a twin, a bold outline for a
    // giant…), so it reads in a still picture, an icon or a packet, not only in the animated effect on the tile.
    // manage.py seed_packets draws the same marks (mainapp/management/commands/seed_packets.py MARKS).
    const NOT_FRUIT = new Set('.lgGbBd');
    function marked(rows, v) {
        if (!v || !(v.fx || v.scale)) return rows;
        const W = Math.max(...rows.map(r => r.length));
        rows = ['.'.repeat(W), '.'.repeat(W), '.'.repeat(W), ...rows];  // headroom for a hat, a crown, notes (sprites sit on their bottom edge)
        const H = rows.length;
        const grid = rows.map(r => [...r.padEnd(W, '.')]);
        let fruit = [];
        grid.forEach((row, y) => row.forEach((ch, x) => { if (!NOT_FRUIT.has(ch)) fruit.push([x, y]); }));
        if (fruit.length < 6) {  // all green (a watermelon, basil): the whole plant is "the fruit"
            fruit = [];
            grid.forEach((row, y) => row.forEach((ch, x) => { if (ch !== '.' && ch !== 'b' && ch !== 'B') fruit.push([x, y]); }));
        }
        if (!fruit.length) return rows;
        const xs = fruit.map(f => f[0]), ys = fruit.map(f => f[1]);
        const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
        const cx = Math.round((x0 + x1) / 2), cy = Math.round((y0 + y1) / 2);
        const isFruit = (x, y) => y >= 0 && y < H && x >= 0 && x < W && !NOT_FRUIT.has(grid[y][x]);
        const put = (x, y, c, onlyEmpty) => { if (y >= 0 && y < H && x >= 0 && x < W && (!onlyEmpty || grid[y][x] === '.')) grid[y][x] = c; };
        const fx = v.fx || (v.scale > 1 ? 'giant' : v.scale < 1 ? 'tiny' : '');
        if (fx === 'face' || fx === 'wink' || fx === 'scream') {
            put(cx - 1, cy - 1, 'k'); put(cx + 1, cy - 1, fx === 'wink' ? (isFruit(cx + 1, cy - 1) ? grid[cy - 1][cx + 1] : '.') : 'k');
            if (fx === 'wink') { put(cx + 1, cy - 1, 'k'); put(cx + 2, cy - 1, 'k'); }
            if (fx === 'scream') { put(cx, cy + 1, 'k'); put(cx, cy + 2, 'k'); }
            else { put(cx - 1, cy + 1, 'k'); put(cx, cy + 2 > y1 ? cy + 1 : cy + 2, 'k'); put(cx + 1, cy + 1, 'k'); }
        } else if (fx === 'zz') {
            put(cx - 2, cy, 'k'); put(cx - 1, cy, 'k'); put(cx + 1, cy, 'k'); put(cx + 2, cy, 'k');
            [[0, 0], [1, 0], [2, 0], [1, 1], [0, 2], [1, 2], [2, 2]].forEach(([dx, dy]) => put(x1 + 1 + dx, y0 - 3 + dy, 'w'));  // a little z
        } else if (fx === 'hat') {
            for (let x = cx - 2; x <= cx + 2; x++) put(x, y0 - 1, 'k');
            for (let y = y0 - 3; y <= y0 - 2; y++) for (let x = cx - 1; x <= cx + 1; x++) put(x, y, 'k');
        } else if (fx === 'crown') {
            for (let x = cx - 2; x <= cx + 2; x++) put(x, y0 - 1, 'y');
            put(cx - 2, y0 - 2, 'y'); put(cx, y0 - 2, 'Y'); put(cx + 2, y0 - 2, 'y');
        } else if (fx === 'legs') {  // arms out, legs planted
            put(x0 - 1, cy, 's'); put(x0 - 2, cy - 1, 's'); put(x1 + 1, cy, 's'); put(x1 + 2, cy - 1, 's');
            put(cx - 2, y1, 's'); put(cx + 2, y1, 's');
        } else if (fx === 'twin') {
            fruit.forEach(([x, y]) => put(x + 3, y + 1, rows[y][x], true));
        } else if (fx === 'notes') {
            const nx = x1 + 3 < W ? x1 + 2 : x0 - 3;
            put(nx, y0 - 2, 'k'); put(nx, y0 - 1, 'k'); put(nx - 1, y0, 'k'); put(nx + 1, y0 - 2, 'k');
        } else if (fx === 'hearts') {
            put(x1, y0 - 2, 'm', true); put(x1 + 2, y0 - 2, 'm', true); put(x1 + 1, y0 - 1, 'm', true); put(x1, y0 - 1, 'm', true); put(x1 + 2, y0 - 1, 'm', true);
        } else if (fx === 'glow' || fx === 'sparkle') {
            [[x0 - 1, y0 - 1], [x1 + 1, y0], [x0 - 1, y1]].forEach(([x, y]) => { put(x, y, 'w', true); put(x - 1, y, 'h', true); put(x + 1, y, 'h', true); put(x, y - 1, 'h', true); put(x, y + 1, 'h', true); });
        } else if (fx === 'smoke') {
            put(cx - 1, y0 - 1, 'n', true); put(cx, y0 - 2, 'N', true); put(cx + 1, y0 - 3, 'n', true);
        } else if (fx === 'stripes') {
            fruit.forEach(([x, y]) => { if (y % 2 === 0) grid[y][x] = grid[y][x] === 'y' ? 'k' : 'y'; });
        } else if (fx === 'giant' || fx === 'tiny') {  // a giant: a bold outline round the fruit; a tiny one: a pale one
            fruit.forEach(([x, y]) => [[1, 0], [-1, 0], [0, 1], [0, -1]].forEach(([dx, dy]) => put(x + dx, y + dy, fx === 'giant' ? 'k' : 'c', true)));
        }
        return grid.map(row => row.join(''));
    }
    // A crop's own little picture (its ripe sprite), for buttons and lists instead of an emoji
    const iconCache = {};
    function cropImg(seed, size = 20) {  // (a mutation's seed shows the mutation's colours)
        const c = (st && st.crops && st.crops[seed]) || {}, base = c.base || seed, v = VARIANT[c.variant];
        const art = ART['ripe_' + base];
        if (!art) return prizeOf(seed).emoji;
        if (!iconCache[seed]) iconCache[seed] = sprite('ripe_' + base + (v ? '_' + c.variant : ''), marked(art, v), v ? v.ripe : {}).toDataURL();
        return `<img class="g-ci" src="${iconCache[seed]}" width="${size}" height="${size}" alt="">`;
    }
    function gardenerImg(id, size = 26) {  // 🧑‍🌾 a gardener as they look in the garden (their own sprite, feet and all)
        if (!ART[id]) return prizeOf(id).emoji;
        const key = id === 'gardener_mine' ? mineKey : id;
        // (its own cache name: the body alone is cached under the plain key, and must stay legless for the walkers)
        if (!iconCache[key]) iconCache[key] = sprite(key + ':icon', [...ART[id], ...((LEGS[id] || [])[0] || [])]).toDataURL();
        return `<img class="g-ci g-gi" src="${iconCache[key]}" height="${size}" alt="">`;
    }
    const ART = {
        seed: ['.......l........', '......lgl.......', '.....BBBBBB.....', '....BBkBBkBB....'],
        sprout: ['......l...l.....', '.....lgl.lgl....', '......lgggl.....', '........g.......', '.......bgb......'],
        leafy: ['......l.l.......', '.....lglgl......', '..l...lgl...l...', '.lgl...g...lgl..', '..lgl..g..lgl...', '...lgggggggl....',
                '.......g........', '.....lgggl......', '......lgl.......', '.......g........', '......bgb.......'],
        bloom: ['......F.F.......', '.....lgFgl......', '..F...lgl...F...', '.lgl...g...lgl..', '..lgl..g..lgF...', '...lgggggggl....',
                '.......g........', '.....lgggl......', '......lgl.......', '.......g........', '......bgb.......'],
        // 🌷 flowers (and the honey the bees make)
        ripe_seed_rose: ['......rr........', '.....rRRr.......', '....rRrrRr......', '....rrRRrr......', '.....rrrr..l....', '......lg..lgl...',
                '..lgl..g...l....', '.lgl...g........', '.......g........', '.......g........', '......bgb.......'],
        ripe_seed_tulip: ['...m.....y......', '..mmm...yyy.....', '..mam...yhy.....', '..mmm...yyy.....', '...g.....g......',
                '..lgl...lgl.....', '...g..l..g......', '...g.lgl.g......', '....gg.gg.......', '......g.........', '.....bgb........'],
        ripe_seed_lavender: ['...p...p...p....', '..pPp.pPp.pPp...', '...p...p...p....', '..pPp.pPp.pPp...', '...g...g...g....',
                '...g...g...g....', '...g...g...g....', '....g..g..g.....', '.....g.g.g......', '......ggg.......', '......bgb.......'],
        ripe_seed_poppy: ['....rr..rr......', '...rrrrrrrr.....', '...rrrkkrrr.....', '...rrrkkrrr.....', '....rrrrrr......',
                '......g.........', '......g...l.....', '......g..lgl....', '.....lg...g.....', '......g...g.....', '.....bgbbgb.....'],
        ripe_seed_marigold: ['..ooo....ooo....', '.oOyOo..oOyOo...', '.oyyyo..oyyyo...', '.oOyOo..oOyOo...', '..ooo....ooo....',
                '...g..l...g.....', '...g.lgl..g.....', '...gg.g..gg.....', '.....gggg.......', '.......g........', '......bgb.......'],
        ripe_seed_forgetmenot: ['..u.u...u.u.....', '.uuyuu.uuyuu....', '..u.u...u.u.....', '....u.u.....u.u.', '...uuyuu...uuyuu',
                '..g.u.u.g...u.u.', '..g..g..g....g..', '..lg.g.gl...g...', '....ggg.....g...', '.....g...gggg...', '....bgbbbgb.....'],
        ripe_seed_snowdrop: ['....g.....g.....', '...gw....gw.....', '...www...www....', '...wlw...wlw....', '....w.....w.....',
                '....g.....g.....', '...lg.....gl....', '..lgg.....ggl...', '....gg...gg.....', '......ggg.......', '......bgb.......'],
        ripe_flour: ['................', '......cccc......', '.....cTTTTc.....', '.....cccccc.....', '....cccccccc....', '....ccHHHccc....',
                '....ccHhHccc....', '....ccHHHccc....', '....cccccccc....', '.....cccccc.....', '................'],
        ripe_honey: ['................', '......TTTT......', '.....TttttT.....', '.....yYYYYy.....', '....yyyyyyyy....', '....yyhhyyyy....',
                '....yyhyyyyy....', '....yyyyyyyy....', '....YyyyyyyY....', '.....YYYYYY.....', '................'],
        ripe_seed_tomato: ['......l.l.......', '.....lglgl......', '..l..rrlgl..l...', '.lgl.rRg...lgl..', '..lgl..g.rr.l...',
                '...lgggggrRl....', '.rr....g........', '.rR..lgggl......', '......lgl.......', '.......g........', '......bgb.......'],
        ripe_seed_carrot: ['....l..l..l.....', '...lgl.gl.gl....', '....lglglgl.....', '.....lgggl......', '......ggg.......',
                '.....ooooo......', '.....oOooo......', '......ooo.......', '......bob.......'],
        ripe_seed_sunflower: ['.....yyyyy......', '....yyYYYyy.....', '...yyYBBBYyy....', '...yyYBBBYyy....', '....yyYYYyy.....',
                '.....yyyyy......', '.......g........', '....lg.g........', '.....lgg..gl....', '.......ggl......', '.......g........',
                '.......g........', '......bgb.......'],
        ripe_seed_pumpkin: ['........G.......', '.......Gg..l....', '...ooooGooo.gl..', '..oOooOoooOo....', '.ooOooOoooOoo...',
                '.ooOooOoooOoo...', '..oOooOoooOo....', '...ooooooooo....'],
        // 🌿 Growing shapes, so a carrot and an eggplant don't look alike before they ripen (SHAPE picks one per crop)
        sprout_feather: ['......l.l.......', '.....l.l.l......', '......lgl.......', '.......g........', '......bgb.......'],
        leafy_feather: ['.l.l..l.l..l.l..', '..l....l....l...', '.l.l.l.l.l.l.l..', '..l...l.l...l...', '...l..l.l..l....',
                '....l.lgl.l.....', '.....lgggl......', '......ggg.......', '......bbb.......'],
        bloom_feather: ['.F.F..F.F..F.F..', '..l....l....l...', '.l.l.l.l.l.l.l..', '..l...l.l...l...', '...l..l.l..l....',
                '....l.lgl.l.....', '.....lgggl......', '......ggg.......', '......bbb.......'],
        sprout_stalk: ['.......l........', '......lgl.......', '.......g........', '.......g........', '......bgb.......'],
        leafy_stalk: ['.......l........', '......lgl.......', '.......g........', '....llgg........', '...lggGg........', '.......g........',
                '.......ggll.....', '.......gGggl....', '.......g........', '.......g........', '......bgb.......'],
        bloom_stalk: ['......FFF.......', '.....FgggF......', '......FFF.......', '.......g........', '....llgg........', '...lggGg........',
                '.......g........', '.......ggll.....', '.......gGggl....', '.......g........', '.......g........', '......bgb.......'],
        sprout_vine: ['.....l...l......', '....lgl.lgl.....', '......ggg.......', '.......b........'],
        leafy_vine: ['..ll......ll....', '.lggl....lggl...', '.lgGl.ll.lgGl...', '..ll.lggl.ll....', '.g.g.lgGl.g.g...', '..g.g.ll.g.g....',
                '...gggggggg.....'],
        bloom_vine: ['..ll..F...ll....', '.lggl.....lggl..', '.lgGl.ll.lgGlF..', '..ll.lggl.ll....', 'Fg.g.lgGl.g.g...', '..g.g.ll.g.gF...',
                '...gggggggg.....'],
        sprout_spiky: ['......l.l.......', '.....lg.gl......', '......ggg.......', '.......g........', '......bgb.......'],
        leafy_spiky: ['.l...l...l......', '.gl.lgl.lg......', '..g.lgl.g.......', '..gg.g.gg.......', '.l.gggggg.l.....', 'lg..ggg..gl.....',
                '.g...g...g......', '..ggggggg.......', '.....g..........', '....bgb.........'],
        bloom_spiky: ['.F...F...F......', '.gl.lFl.lg......', '..g.lgl.g.......', '..gg.g.gg.......', '.F.gggggg.F.....', 'lg..ggg..gl.....',
                '.g...g...g......', '..ggggggg.......', '.....g..........', '....bgb.........'],
        sprout_stake: ['.....b..........', '.....b.l........', '.....blgl.......', '.....b.g........', '.....bbgb.......'],
        leafy_stake: ['.....b..........', '.....bl.........', '....lbgl........', '.....bg.l.......', '....lgb.gl......', '...lglb.g.......',
                '.....gbgl.......', '....lgb.........', '.....gb.........', '....bgbb........'],
        bloom_stake: ['.....bF.........', '.....bl.........', '....lbgF........', '.....bg.l.......', '....Fgb.gl......', '...lglb.gF......',
                '.....gbgl.......', '....lgbF........', '.....gb.........', '....bgbb........'],
        sprout_rosette: ['......l.l.......', '.....lglgl......', '......ggg.......', '.......b........'],
        leafy_rosette: ['..l....l....l...', '.lgl..lgl..lgl..', '..lGl.lGl.lGl...', '...lgllGlgl.....', '....lgggggl.....', '.....ggggg......',
                '......bbb.......'],
        bloom_rosette: ['..F....F....F...', '.lgl..lgl..lgl..', '..lGl.lGl.lGl...', '...lgllGlgl.....', '....lgggggl.....', '.....ggggg......',
                '......bbb.......'],
        sprout_shrub: ['......lgl.......', '.....lgggl......', '.......g........', '......bgb.......'],
        leafy_shrub: ['.....llll.......', '...llgggggl.....', '..lgggGgggGl....', '..lgGgggGggl....', '..lggggGgggl....', '...lgGgggggl....',
                '....llgggl......', '.......B........', '......bBb.......'],
        bloom_shrub: ['.....lFll.......', '...llgggFgl.....', '..lFggGgggGl....', '..lgGgggGgFl....', '..lggFgGgggl....', '...lgGgggFgl....',
                '....llgggl......', '.......B........', '......bBb.......'],
        sprout_tuft: ['......l.l.......', '......l.l.......', '......glg.......', '.......g........', '......bgb.......'],
        leafy_tuft: ['....l....l......', '....l..l.l......', '.....l.l.l......', '.....l.lgl......', '.....lgl.l......', '......lgl.......',
                '......ggg.......', '......bbb.......'],
        bloom_tuft: ['.......FF.......', '......FFFF......', '.......FF.......', '.......l........', '....l..l..l.....', '.....l.l.l......',
                '.....lgl.l......', '......lgl.......', '......ggg.......', '......bbb.......'],
        // 🌳 Trees (the orchard) and wheat (the mill)
        sprout_tree: ['.......l........', '......lgl.......', '.......b........', '.......b........', '......bbb.......'],
        leafy_tree: ['.....llll.......', '...llggggll.....', '..lgggGgggGl....', '..lgGgggggGl....', '..lggGggGggl....', '...lgggGggl.....',
                '.....llbll......', '.......b........', '.......b........', '.......B........', '......bBb.......'],
        bloom_tree: ['.....lFll.......', '...llgFggFl.....', '..lFggGgFgGl....', '..lgGgFgggGF....', '..lFgGggGFgl....', '...lgFgGggl.....',
                '.....llbll......', '.......b........', '.......b........', '.......B........', '......bBb.......'],
        ripe_tree: ['.....llll.......', '...llgXggXl.....', '..lXggGgXgGl....', '..lgGXggggXl....', '..lXgGgXGggl....', '...lgggGXgl.....',
                '.....llbll......', '.......b........', '.......b........', '.......B........', '......bBb.......'],
        ripe_seed_wheat: ['..y...y...y.....', '.yYy.yYy.yYy....', '.yYy.yYy.yYy....', '..Y...Y...Y.....', '..h...h...h.....', '...h..h..h......',
                '...h..h..h......', '....h.h.h.......', '.....hhh........', '......h.........', '.....bhb........'],
        // 🌱 The newer crops, ripe
        ripe_seed_peas: ['.b..........b...', '.bbbbbbbbbbbb...', '.b..lgl..lg.b...', '.b.lG.g.GlG.b...', '.b.lG.gglGl.b...',
                '.b.lG..g.Gl.b...', '.b..l.lgl.l.b...', '.b....lgl...b...', '.b.....g....b...', '.b....bgb...b...'],
        ripe_seed_beet: ['...l.....l......', '..lgl...lgl.....', '..lel.l.lel.....', '...lelglel......', '....leeel.......',
                '....eeeee.......', '...eeeEeee......', '...eeEeeee......', '....eeeee.......', '......e.........'],
        ripe_seed_basil: ['.....l..........', '....lgl.........', '..l.lgl.l.......', '.lgl.g.lgl......', '.lggl.lggl......',
                '..lglgglg.......', '.l..lgl..l......', 'lgl.lgl.lgl.....', 'lggl.g.lggl.....', '.lgggggggl......', '.....g..........', '....bgb.........'],
        ripe_seed_garlic: ['.....l.l........', '.....g.g........', '....l.gg.l......', '.....lgg........', '......g.........',
                '.....czc........', '....czczc.......', '...czzczzc......', '...cczczcc......', '....ccccc.......', '.....n.n........'],
        ripe_seed_strawberry: ['....l...l.......', '...lgl.lgl......', '..lgggggggl.....', '...lgwglgl......', '.g..g..g..g.....',
                'GrG.g..g.GrG....', 'rhr.g.lgl.rhr...', 'rrr..g...rrr....', '.r...g....r.....', '....bgb.........'],
        ripe_seed_eggplant: ['....l..l........', '...lglgl........', '....lgl.........', '.....g..........', '....GgG.........',
                '...pPppp........', '..pppppPp.......', '..ppwppPp.......', '..pppppPp.......', '...pppPp........', '....PPP.........'],
        ripe_seed_pepper: ['......g.........', '.....Gg.........', '...rrrgrr.......', '..rRrrrrRr......', '..rrrrrrRr......',
                '..rrwrrrRr......', '..rrrrrrRr......', '..rRrrrrRr......', '...rrRRrr.......', '....rR.r........'],
        ripe_seed_chili: ['....l...l.......', '...lgl.lgl......', '..lglgggglg.....', '...gr..g.rg.....', '...r..g..r......',
                '..rr..g..rr.....', '..r..lgl..r.....', '..R...g...R.....', '......g.........', '.....bgb........'],
        ripe_seed_blueberry: ['....lglgl.......', '..lglgglgl......', '.lgvgglgvgl.....', '.gvVglgvVgl.....', '.lglgvgglgl.....',
                '..gvVglgvg......', '..lglgvVgl......', '....lgggl.......', '.....bgb........', '.....bbb........'],
        ripe_seed_watermelon: ['.......l..l.....', '......lgl.g.....', '.....g...g......', '...dgdgdgdgd....', '..dgdgdgdgdgd...',
                '.dgdgdgdgdgdgd..', '.dgdgdgdgdgdgd..', '..dgdgdgdgdgd...', '...dgdgdgdgd....'],
        ripe_seed_mandrake: ['...l.l.l........', '..lglglgl.......', '...lgggl........', '....ggg.........', '...tttttt.......',
                '..ttkttktt......', '..tttttttt......', '..ttTkkTtt......', '...tttttt.......', '..bbbbbbbb......'],
        gnome: ['....r.....', '...rr.....', '...rrr....', '..rrrrr...', '..sssss...', '..skssk...', '.wwwwwww..', '..wwwww...',
                '..uuuuu...', '.suuuuus..', '..uuuuu...', '..k...k...'],
        bench: ['.SSSSSSSSSSSSSS.', '.bbbbbbbbbbbbbb.', '.SSSSSSSSSSSSSS.', '.bbbbbbbbbbbbbb.', '................', '.SSSSSSSSSSSSSS.',
                '.bbbbbbbbbbbbbb.', '..B..........B..', '..B..........B..'],
        scarecrow: ['......hh......', '.....hHHh.....', '....hhhhhh....', '.....ssss.....', '.....kssk.....', '.....ssss.....',
                '.b.uuuuuuuu.b.', 'bbbbuuuuuubbbb', '.h..uuuuuu..h.', '....uuuuuu....', '......bb......', '......bb......', '......bb......'],
        pond: ['...uuuuuuuuu....', '.uuuUuuuuuuuuu..', 'uuuuuuwwuuuuuUuu', 'uuUuuuuuuuuwuuuu', '.uuuuuuuUuuuuuu.', '...uuuuuuuuuu...'],
        pond2: ['...uuuuuuuuu....', '.uuuuuuuUuuuuu..', 'uuuUuuuuuwwuuuuu', 'uuuuuwuuuuuuuUuu', '.uuuuUuuuuuuuuu.', '...uuuuuuuuuu...'],
        // the decorations drawn as pictures in the machine (static/img/tomato/deco_*.svg), in pixels here
        birdbath: ['..............', '.nnnnnnnnnnnn.', 'nuuuuwuuuuuuun', '.nnnnnnnnnnnn.', '.....nccn.....', '.....nccn.....', '.....nccn.....',
                '....nnccnn....', '...nnnnnnnn...'],
        wheelbarrow: ['...gbgbgr.......', '..rrrrrrrrr.....', '..rRRRRRRRr.....', '...rRRRRRrrbbbb.', '....rrrrr.......', '...kk..n........',
                '..kNNk.n........', '...kk...........'],
        watering_can: ['....UUUU......', '...U....U.....', '..uuuuuuuu....', '..uwuuuuuu..UU', '..uwuumuuuuuU.', '..uwuuuuuuu...',
                '..uuuuuuuu....', '..UUUUUUUU....'],
        sundial: ['.......Y......', '......YY......', '.....YYY......', '..ccccccccc...', '.cTccTccTcTc..', '..ccccccccc...', '.....czc......',
                '.....czc......', '....cczcc.....', '...ccccccc....'],
        beehive: ['.....hhhh.....', '....hHHHHh....', '...hhhhhhhh...', '..hHHHHHHHHh..', '..hhhhkhhhhh..', '.hHHHkkkHHHHh.', '.hhhhkkkhhhhh.',
                '..bbbbbbbbbb..', '..b........b..'],
        fairy_arch: ['....lglgll....', '..lgy.w..mgl..', '.lw........yl.', '.gy........wg.', '.l..........l.', '.gm........yg.', '.l..........l.',
                '.gw........mg.', '.l..........l.', '.g..........g.', '.b..........b.'],
        robin: ['.oo.', 'oook', '.bb.'],
        lantern: ['..k...', '.RRRR.', 'RrrrrR', 'RryyrR', 'RrrrrR', '.RRRR.', '..k...'],
        gardener_farmer: ['..hhhhhh..', '.hhhhhhhh.', 'hhHHHHHHhh', '..ssssss..', '..skssks..', '..ssssss..', '..wwwwww..', '...wwww...',
                '.uuUuuUuu.', 'suuuuuuuus', '.uuuuuuuu.'],
        gardener_frog: ['..gg..gg..', '.gwkggwkg.', '.gggggggg.', 'gggggggggg', 'glrrrrrrlg', '.gggggggg.', '.uUuuuuUu.', 'guuuuuuuug', '.uuuuuuuu.'],
        gardener_robot: ['....k.....', '....r.....', '..nnnnnn..', '..nuunun..', '..nnnnnn..', '..nNNNNn..', '...nnnn...', '.nnnnnnnn.',
                'Nn.nyyn.nN', '...nnnn...'],
        gardener_witch: ['....P.....', '...PP.....', '...PPP....', '..PPPPP...', 'PPPPPPPPPP', '..ssssss..', '..skssks..', '..ssssss..',
                '.ppppppp..', 'sppppppps.', '.ppppppp..'],
        // Mr. Death (Lantern Night): a black hood, a polite skull, a little lantern; the scythe leans on his shoulder
        gardener_death: ['.n.kkkkk..', 'nnkkkkkkk.', '.nkkcccck.', '.nkckcckk.', '.nkccccck.', '.nkkcwcck.', 'n.kkkkkkk.',
                'n.kkkkkkkk', 'nkkkkkkkky', 'n.kkkkkkk.', 'n.kkkkkkk.'],
        // First Snow: a snowman (coal smile, carrot nose, a red scarf) and Babbo Natale (red cap with a white bobble,
        // a big white beard, a red coat and a black belt)
        jack_lantern: ['.....gl.....', '......g.....', '...oooooo...', '..oOooooOo..', '.oOyyooyyOo.', '.oOyyooyyOo.',
                '.oOoooyoooOo', '.oOyoyyoyOo.', '.oOyyyyyyOo.', '..oOyoyoOo..', '...oooooo...'],
        snowman: ['....kkkk....', '....kkkk....', '...kkkkkk...', '....wwww....', '...wkwwkw...', '...wwwoow...', '...wkkkkw...',
                '..rrrrrrrr..', '....wwwwRr..', '.b.wwwwwwwb.', '..bwwkwwwb..', '..wwwwwwww..', '..wwwkwwww..', '...wwwwww...'],
        gardener_babbo: ['.......w..', '....rrrr..', '...rrrrr..', '..rrrrrr..', '.wwwwwwww.', '..ssssss..', '..skssks..', '.wwssssww.',
                '.wwwwwwww.', '..wwwwww..', '.rrwwwwrr.', 'srrrrrrrrs', '.kkkyykkk.', '.rrrrrrrr.'],
        // 🍄 The gloomy forest's mushrooms (ripe), and its dragon: asleep under the biggest tree, and once befriended,
        // small enough to walk the garden (Smoulder: ember-red, a pale belly, little horns)
        ripe_seed_chanterelle: ['................', '................', '.....yyyyyy.....', '...yyoooooyyy...', '..yooooooooooy..', '...OOooooooOO...',
                '.....OOooOO.....', '.......oo.......', '.......oo.......', '......oooo......', '.....bbbbbb.....'],
        ripe_seed_porcini: ['................', '.....tttttt.....', '...ttTTTTTTtt...', '..tTTTTTTTTTTt..', '..tTTTTTTTTTTt..', '...cccccccccc...',
                '.....zzzzzz.....', '.....zzzzzz.....', '....zzzzzzzz....', '....zzzzzzzz....', '.....bbbbbb.....'],
        ripe_seed_inkcap: ['.......cc.......', '......cccc......', '......cnnc......', '.....ccnncc.....', '.....cnnnnc.....', '.....nkknkn.....',
                '.....k.k..k.....', '.......zz.......', '.......zz.......', '.......zz.......', '......bbbb......'],
        ripe_seed_morel: ['.......HH.......', '......HhhH......', '.....HhTThH.....', '.....hTHHTh.....', '.....HhTThH.....', '.....hTHHTh.....',
                '.....HhTThH.....', '......HhhH......', '.......zz.......', '.......zz.......', '......bbbb......'],
        ripe_seed_glowcap: ['................', '.....qqqqqq.....', '...qqwqqqqwqq...', '..qqqqqqwqqqqq..', '..QqqqqqqqqqqQ..', '...QQQQQQQQQQ...',
                '.......cc.......', '.......cc.......', '.......cc.......', '......cccc......', '.....bbbbbb.....'],
        dragon_sleep: ['..........R...R...R.........', '.........RRRRRRRRRRR........', '..c.c...RRrrrrrrrrrRR.......', '.cRRRc.RRrrrrrrrrrrrRR......',
                'RRRRRRRRrrrrrrrrrrrrrRR.....', 'RkkRRRRRrrrrrrrrrrrrrrRR....', 'RRRRRRhhhhhrrrrrrrrrrrRR....', '.RRRRhhhhhhhrrrrrrrrRRR.RR..',
                '..oRRhhhhhhhhrrrrrrRRR.RRRR.', '...RRRhhhhhhhhRRRRRRRRRRRR..', '...RR.RRRRRRRRRRRRRRRRRR....', '..RRR.RRR............RRR....'],
        gardener_dragon: ['..c..c....', '..RRRR....', '.RRkRRR...', '.RRRRRRo..', '..RRRR..R.', '.RRhhRR.R.', 'RRRhhRRRR.', '.RRhhRR...', '..RRRR....'],
        // 🎰 The newer standard-banner gardeners: Pip (a yellow cap, a striped shirt), Mr. Prickles (a hedgehog),
        // Ottilie (a beekeeper's veil), Bertram (a beaver with a flat tail), Professor Hoot (an owl), Chef Marguerite (a toque)
        gardener_kid: ['...yyyy...', '..yyyyyyY.', '..ssssss..', '..skssks..', '..smsssm..', '...ssss...', '..rwrwrw..', '.srwrwrws.', '..rwrwrw..'],
        gardener_hedgehog: ['...T.T.T..', '..TtTtTtT.', '.TtTtTtTtT', '.TtTtTtzzz', 'TtTtTtzkzz', 'TtTtTtzzzk', '.tTtTtzzz.', '..zzzzzz..'],
        gardener_bees: ['...hhhh...', '.hhhhhhhh.', '..nnnnnn..', '..nksskn..', '..nssssn..', '..nnnnnn..', '..cccccc..', '.cccyyccc.', 'sccyyyyccs', '.cccccccc.'],
        gardener_beaver: ['..t....t..', '.tttttttt.', '.tkttttkt.', '..ttkktt..', '..ttwwtt..', '.tttttttt.', 'tttzzzzttT', '.ttzzzzTTT', '.tttttt.TT'],
        gardener_owl: ['.B......B.', '.BbbbbbbB.', 'bwwwbbwwwb', 'bwkwbbwkwb', 'bwwwoowwwb', '.bbbbobbb.', '.bhhhhhhb.', 'bbhzhzhhbb', '.bhhhhhhb.', '..bbbbbb..'],
        gardener_chef: ['...wwww...', '..wwwwww..', '..wwwwww..', '..cccccc..', '.nssssssn.', '.nskssksn.', '..ssssss..', '..rrrrrr..', '.wwwkwwww.', 'swwwkwwwws', '.wwwwwwww.'],
        // 🏡 The cottage's visitors: Il Dattore (pale teal hair, a dark mask across the eyes, a long white coat with dark
        // feathers at the collar) and Pantaleone (black hair with a violet streak, little glasses, a fur collar, a
        // black coat lined in violet, a gold coin pin)
        visitor_dattore: ['...qqqq...', '..qqqqqq..', '.qqQqqqQq.', '.qkkrrkkq.', '.qssssssq.', '..ssssss..', '.kkUUUUkk.',
                'kwwwUUwwwk', '.wwwyywww.', 'swwwUUwwws', '.wwwwwwww.', '.wwkwwkww.'],
        visitor_pantaleone: ['...kkkk...', '..kkkkkk..', '.kkpkkkkk.', '.kssssssk.', '.knnssnnk.', '..ssssss..', '.NNNNNNNN.',
                'kPpkkkkpPk', 'kPpkyykpPk', 'sPpkkkkpPs', '.Ppkkkkpp.', '.PP.kk.PP.'],
        // 🏘️ The neighbours (mainapp/tomato_village.py): Signora Rosa (black hair piled up with a red rose, red lips, a pink
        // silk dressing gown), Old Man Pepper (grey flat cap, white beard, brown waistcoat with a bee pin), Mirela the
        // baker (white kerchief, rosy cheeks, apron over blue), Sir Corvin (a crow in a navy top hat) and Nonna Lyuba
        // (a red polka-dot headscarf, grey hair, a purple shawl)
        visitor_rosa: ['...kkkr...', '..kkkkrr..', '.kkkkkkkk.', '.kssssssk.', '.kskssksk.', '..ssRRss..', '..mmssmm..',
                '.mmmeemmm.', 'smmmeemmms', '.mmmeemmm.', '.mmmmmmmm.'],
        visitor_pepper: ['..NNNNNN..', '.NNNNNNNNN', '..ssssss..', '..skssks..', '..nwwwwn..', '...wwww...', '..cbbbbc..',
                '.cbbbybbc.', 'sbbbbbbbbs', '.bbbbbbbb.'],
        visitor_mirela: ['..wwwwww..', '.wwwwwwww.', '.tsssssst.', '.tsksskst.', '..smssms..', '...ssss...', '..uuuuuu..',
                '.uccccccu.', 'succzzccus', '.uccccccu.'],
        visitor_corvin: ['...vvvv...', '...vrrv...', '..vvvvvv..', '...kkkk...', '..kkwkkk..', '..kkkkkoo.', '..kkkkkk..',
                '.kkNNNNkk.', 'kkkNNNNkkk', '.kkNNNNkk.', '..kkkkkk..'],
        visitor_lyuba: ['...rrrr...', '..rrwrrr..', '.rrrrrwrr.', '.rnssssnr.', '.rskssksr.', '..ssssss..', '...rrrr...',
                '.pppppppp.', 'pppVVVVppp', 'spVVVVVVps', '.VVVVVVVV.'],
        ripe_seed_monster: ['..p.....p.......', '.pPp...pPp......', 'pPmPp.pPmPp.....', '.pPPPpPPPp......', '..pPwkwkPp......',
                '..pPkkkkPp......', '..pPwkwkPp......', '...pPPPPp.......', '....g..g........', '..lgg..gg.l.....', '.lgl..g..lgl....',
                '..l...g...l.....', '......g.........', '.....bgb........'],
        bulba: ['...tttttt...', '..tttttttt..', '.ttTtttttTt.', 'tttktttkttt.', 'tttttttttttt', 'ttTttkkkttTt', 'tttttttttttt',
                '.ttttTttttt.', '..tttttttt..', '...tttttt...'],
        bulba_blink: ['...tttttt...', '..tttttttt..', '.ttTtttttTt.', 'tttTtttTttt.', 'tttttttttttt', 'ttTttkkkttTt', 'tttttttttttt',
                '.ttttTttttt.', '..tttttttt..', '...tttttt...'],
        hat_crown: ['y.y.y.y', 'yyyyyyy', 'yryuyry'],
        hat_straw: ['..hhhh..', '..HHHH..', 'hhhhhhhh'],
        hat_top: ['.kkkk.', '.kkkk.', '.rrrr.', 'kkkkkk'],
    };
    // 🧑‍🌾 Their own gardener, from the maker's parts (the server keeps the choice: tomato_garden.ME_OPTIONS). Letters are
    // PAL colours: A hair, X hat, C shirt, s skin (swapped for the one they picked)
    const MINE_HAT = {
        none: [], straw: ['..hhhhhh..', 'hhHHHHHHhh'], cap: ['..XXXXX...', '..XXXXXXXX'], beanie: ['....X.....', '..XXXXXX..', '..XXXXXX..'],
        flower: ['...mym....', '....m.....'], bow: ['..XX..XX..', '...XXXX...'],
    };
    const MINE_HAIR = {
        short: { top: ['..AAAAAA..'], side: '.' }, long: { top: ['..AAAAAA..'], side: 'A' }, bun: { top: ['....AA....', '..AAAAAA..'], side: '.' },
        spiky: { top: ['..A.A.A...', '..AAAAAA..'], side: '.' }, bald: { top: [], side: '.' },
    };
    function mineArt(look) {
        const hair = MINE_HAIR[look.hair] || MINE_HAIR.short, side = hair.side;
        const rows = [...(MINE_HAT[look.hat] || []), ...(look.hat === 'straw' || look.hat === 'cap' ? [] : hair.top),
            `.${side}ssssss${side}.`, `.${side}skssks${side}.`, `.${side}ssssss${side}.`,
            '..CCCCCC..', '.CCCCCCCC.', 'sCCCCCCCCs', '.CCCCCCCC.'];
        const swap = { A: look.hair_color, X: look.hat_color, C: look.shirt, s: look.skin };
        return rows.map(r => r.replace(/[AXCs]/g, ch => swap[ch] || ch));
    }
    const mineLegs = look => [['..DD..DD..', '..kk..kk..'], ['...DD.DD..', '...kk.kk..']].map(f => f.map(r => r.replace(/D/g, look.pants)));
    let mineKey = '';
    function dressMine(look) {
        mineKey = 'gardener_mine:' + JSON.stringify(look);
        ART.gardener_mine = mineArt(look);
        LEGS.gardener_mine = mineLegs(look);
    }

    // each tree's ripe sprite: the generic tree, its fruit (X) in the tree's colour
    [['tree_apple', 'r'], ['tree_pear', 'h'], ['tree_cherry', 'R'], ['tree_plum', 'p']].forEach(([id, c]) => { ART['ripe_' + id] = ART.ripe_tree.map(r => r.replace(/X/g, c)); });
    const LEGS = {  // two walking frames under each gardener
        gardener_farmer: [['..uu..uu..', '..BB..BB..'], ['...uu.uu..', '...BB.BB..']],
        gardener_frog: [['..uu..uu..', '.gg....gg.'], ['...uu.uu..', '..gg..gg..']],
        gardener_robot: [['...n..n...', '..NN..NN..'], ['...n.n....', '..NN.NN...']],
        gardener_witch: [['..pp..pp..', '..kk..kk..'], ['...pp.pp..', '...kk.kk..']],
        gardener_death: [['.n.k..k...', '.n.k..k...'], ['.n..k.k...', '.n..k.k...']],
        gardener_babbo: [['..rr..rr..', '..kk..kk..'], ['...rr.rr..', '...kk.kk..']],
        gardener_dragon: [['..RR..RR..', '.RR...RR..'], ['...RR.RR..', '..RR.RR...']],
        gardener_kid: [['..uu..uu..', '..kk..kk..'], ['...uu.uu..', '...kk.kk..']],
        gardener_hedgehog: [['..b....b..', '..b....b..'], ['...b..b...', '...b..b...']],
        gardener_bees: [['..cc..cc..', '..kk..kk..'], ['...cc.cc..', '...kk.kk..']],
        gardener_beaver: [['..T....T..', '.TT...TT..'], ['...T..T...', '..TT.TT...']],
        gardener_owl: [['...o..o...', '..oo..oo..'], ['...o..o...', '..oo..oo..']],
        gardener_chef: [['..kk..kk..', '..kk..kk..'], ['...kk.kk..', '...kk.kk..']],
        visitor_dattore: [['..kk..kk..', '..kk..kk..'], ['...kk.kk..', '...kk.kk..']],
        visitor_pantaleone: [['..kk..kk..', '..PP..PP..'], ['...kk.kk..', '...PP.PP..']],
        visitor_rosa: [['..mm..mm..', '..RR..RR..'], ['...mm.mm..', '...RR.RR..']],
        visitor_pepper: [['..BB..BB..', '..kk..kk..'], ['...BB.BB..', '...kk.kk..']],
        visitor_mirela: [['..uu..uu..', '..kk..kk..'], ['...uu.uu..', '...kk.kk..']],
        visitor_corvin: [['...o..o...', '..oo..oo..'], ['...o..o...', '..oo..oo..']],
        visitor_lyuba: [['..VV..VV..', '..kk..kk..'], ['...VV.VV..', '...kk.kk..']],
    };
    // Each crop's growing shape (ART <stage>_<shape>; none: the tomato's bush) and leaf colours
    const SHAPE = { seed_carrot: 'feather', seed_sunflower: 'stalk', seed_pumpkin: 'vine', seed_watermelon: 'vine', seed_monster: 'spiky',
        seed_peas: 'stake', seed_beet: 'rosette', seed_strawberry: 'rosette', seed_mandrake: 'rosette', seed_basil: 'shrub', seed_eggplant: 'shrub',
        seed_blueberry: 'shrub', seed_garlic: 'tuft', seed_wheat: 'tuft',
        seed_rose: 'stalk', seed_tulip: 'tuft', seed_lavender: 'tuft', seed_poppy: 'stalk', seed_marigold: 'rosette',
        seed_forgetmenot: 'rosette', seed_snowdrop: 'tuft',
        tree_apple: 'tree', tree_pear: 'tree', tree_cherry: 'tree', tree_plum: 'tree',
        seed_chanterelle: 'tuft', seed_inkcap: 'tuft', seed_porcini: 'tuft', seed_morel: 'tuft', seed_glowcap: 'tuft' };
    const SPORE_LEAF = { l: 'z', g: 'c', G: 't' };  // 🍄 growing mushrooms: pale little stalks, not leaves
    const CROP_LEAF = { seed_chanterelle: SPORE_LEAF, seed_inkcap: SPORE_LEAF, seed_porcini: SPORE_LEAF, seed_morel: SPORE_LEAF, seed_glowcap: SPORE_LEAF, seed_beet: { G: 'e' }, seed_eggplant: { G: 'P' }, seed_blueberry: { l: 'g', g: 'G', G: 'v' }, seed_garlic: { l: 'q', g: 'Q' },
        seed_mandrake: { l: 'g', g: 'G', G: 'T' }, seed_watermelon: { G: 'd' }, seed_chili: { g: 'G' }, seed_pepper: { l: 'g' },
        seed_strawberry: { G: 'g' }, seed_basil: { G: 'l' }, seed_monster: { l: 'p', G: 'P' },
        seed_wheat: { l: 'h', g: 'H' }, tree_pear: { G: 'd' }, tree_cherry: { G: 'e' }, tree_plum: { G: 'P' } };
    const FLOWER = { seed_tomato: 'y', seed_carrot: 'w', seed_sunflower: 'y', seed_pumpkin: 'y', seed_monster: 'm', seed_peas: 'w', seed_beet: 'y',
        seed_basil: 'w', seed_garlic: 'm', seed_strawberry: 'w', seed_eggplant: 'p', seed_pepper: 'w', seed_chili: 'w', seed_blueberry: 'a',
        seed_watermelon: 'y', seed_mandrake: 'p', seed_wheat: 'h', tree_apple: 'm', tree_pear: 'w', tree_cherry: 'a', tree_plum: 'w',
        seed_rose: 'r', seed_tulip: 'm', seed_lavender: 'p', seed_poppy: 'r', seed_marigold: 'o', seed_forgetmenot: 'u', seed_snowdrop: 'w',
        seed_chanterelle: 'o', seed_inkcap: 'c', seed_porcini: 't', seed_morel: 'h', seed_glowcap: 'q' };
    // 🧬 A mutation looks like one from the sprout on: its leaves tinted (leaf), its ripe crop recoloured (ripe), its
    // flower (flower), a little effect (fx: glow, sparkle, stripes, legs, wink, face, zz, hat, twin,
    // notes, smoke, crown, scream) and a size (scale)
    const VARIANT = {
        // 🌷 flowers
        black_rose: { leaf: { l: 'd' }, flower: 'k', ripe: { r: 'N', R: 'k' } },
        striped_rose: { leaf: { l: 'h' }, flower: 'a', ripe: { R: 'w' }, fx: 'stripes' },
        bowing_rose: { leaf: { l: 'l' }, flower: 'r', ripe: {}, fx: 'hat' },
        parrot_tulip: { leaf: { l: 'h' }, flower: 'y', ripe: { m: 'o', a: 'y', y: 'r', h: 'y' }, fx: 'stripes' },
        twin_tulip: { leaf: { l: 'l' }, flower: 'm', ripe: {}, fx: 'twin' },
        shy_tulip: { leaf: { l: 'd' }, flower: 'a', ripe: { m: 'a', y: 'a' }, fx: 'zz' },
        white_lavender: { leaf: { l: 'c' }, flower: 'w', ripe: { p: 'w', P: 'c' } },
        giant_lavender: { leaf: { l: 'p' }, flower: 'p', ripe: {}, scale: 1.4 },
        humming_lavender: { leaf: { l: 'q' }, flower: 'v', ripe: { p: 'v', P: 'V' }, fx: 'notes' },
        white_poppy: { leaf: { l: 'c' }, flower: 'w', ripe: { r: 'w' } },
        giant_poppy: { leaf: { l: 'r' }, flower: 'r', ripe: {}, scale: 1.4 },
        dreaming_poppy: { leaf: { l: 'v' }, flower: 'v', ripe: { r: 'v', k: 'y' }, fx: 'sparkle', glow: '120,120,255', night: true },
        red_marigold: { leaf: { l: 'r' }, flower: 'r', ripe: { o: 'r', O: 'R' } },
        twin_marigold: { leaf: { l: 'y' }, flower: 'o', ripe: {}, fx: 'twin' },
        crowned_marigold: { leaf: { l: 'y', g: 'Y' }, flower: 'y', ripe: { o: 'y', O: 'Y' }, fx: 'crown' },
        pink_forgetmenot: { leaf: { l: 'a' }, flower: 'a', ripe: { u: 'a' } },
        giant_forgetmenot: { leaf: { l: 'u' }, flower: 'u', ripe: {}, scale: 1.4 },
        remembering_forgetmenot: { leaf: { l: 'q' }, flower: 'U', ripe: { u: 'U' }, fx: 'notes' },
        golden_snowdrop: { leaf: { l: 'y' }, flower: 'y', ripe: { w: 'y' }, fx: 'glow', glow: '255,214,90' },
        twin_snowdrop: { leaf: { l: 'c' }, flower: 'w', ripe: {}, fx: 'twin' },
        glass_snowdrop: { leaf: { l: 'q', g: 'Q' }, flower: 'q', ripe: { w: 'q' }, fx: 'sparkle', alpha: .75 },
        heart_tomato: { leaf: { l: 'm' }, flower: 'm', ripe: { r: 'm', R: 'r' }, fx: 'hearts' },
        stripy_tomato: { leaf: { l: 'h' }, flower: 'y', ripe: { R: 'y' }, fx: 'stripes' },
        golden_tomato: { leaf: { l: 'y', g: 'Y' }, flower: 'y', ripe: { r: 'y', R: 'Y' }, fx: 'glow', glow: '255,214,90' },
        twin_carrot: { leaf: { l: 'h' }, flower: 'w', ripe: {}, fx: 'twin' },
        purple_carrot: { leaf: { l: 'm' }, flower: 'p', ripe: { o: 'p', O: 'P' } },
        legs_carrot: { leaf: { l: 'o' }, flower: 'w', ripe: {}, fx: 'legs' },
        giant_sunflower: { leaf: { l: 'y' }, flower: 'y', ripe: {}, scale: 1.35 },
        night_sunflower: { leaf: { l: 'q', g: 'Q' }, flower: 'q', ripe: { y: 'q', Y: 'Q', B: 'U' }, fx: 'glow', glow: '143,227,220', night: true },
        winking_sunflower: { leaf: { l: 'h', g: 'Y' }, flower: 'y', ripe: {}, fx: 'wink' },
        giant_pumpkin: { leaf: { l: 'o' }, flower: 'y', ripe: {}, scale: 1.4 },
        smiling_pumpkin: { leaf: { l: 'y', g: 'O' }, flower: 'o', ripe: {}, fx: 'face' },
        glass_pumpkin: { leaf: { l: 'q', g: 'Q' }, flower: 'q', ripe: { o: 'q', O: 'Q' }, fx: 'sparkle', alpha: .75 },
        glowing_monster: { leaf: { l: 'q' }, flower: 'm', ripe: {}, fx: 'glow', glow: '255,122,168' },
        sleepy_monster: { leaf: { l: 'n', g: 'N' }, flower: 'p', ripe: { m: 'n' }, fx: 'zz' },
        polite_monster: { leaf: { l: 'n', g: 'k' }, flower: 'm', ripe: {}, fx: 'hat' },
        giant_peas: { leaf: { l: 'h' }, flower: 'w', ripe: {}, scale: 1.4 },
        rainbow_peas: { leaf: { l: 'm' }, flower: 'm', ripe: { l: 'm', G: 'p' }, fx: 'sparkle' },
        chatty_peas: { leaf: { l: 'y' }, flower: 'y', ripe: {}, fx: 'notes' },
        heart_beet: { leaf: { l: 'm' }, flower: 'm', ripe: { e: 'm', E: 'r' }, fx: 'hearts' },
        golden_beet: { leaf: { l: 'y' }, flower: 'y', ripe: { e: 'y', E: 'Y' }, fx: 'glow', glow: '255,214,90' },
        vampire_beet: { leaf: { l: 'n', g: 'N' }, flower: 'r', ripe: { e: 'R', E: 'k' }, fx: 'face', glow: '224,53,43', night: true },
        purple_basil: { leaf: { l: 'p', g: 'P' }, flower: 'm', ripe: { l: 'p', g: 'P' } },
        giant_basil: { leaf: { l: 'd' }, flower: 'w', ripe: {}, scale: 1.45 },
        singing_basil: { leaf: { l: 'q' }, flower: 'q', ripe: { l: 'q' }, fx: 'notes' },
        twin_garlic: { leaf: { l: 'c' }, flower: 'm', ripe: {}, fx: 'twin' },
        black_garlic: { leaf: { l: 'n', g: 'N' }, flower: 'k', ripe: { c: 'N', z: 'k' } },
        ward_garlic: { leaf: { l: 'h' }, flower: 'w', ripe: { z: 'h' }, fx: 'sparkle', glow: '255,246,176' },
        giant_strawberry: { leaf: { l: 'r' }, flower: 'w', ripe: {}, scale: 1.4 },
        white_strawberry: { leaf: { l: 'c' }, flower: 'w', ripe: { r: 'c', h: 'r' } },
        heart_strawberry: { leaf: { l: 'm', g: 'e' }, flower: 'm', ripe: { r: 'm' }, fx: 'hearts' },
        stripy_eggplant: { leaf: { l: 'h' }, flower: 'w', ripe: {}, fx: 'stripes', stripe: 'c' },
        white_eggplant: { leaf: { l: 'c' }, flower: 'w', ripe: { p: 'c', P: 'n', w: 'z' } },
        smug_eggplant: { leaf: { l: 'p', g: 'P' }, flower: 'p', ripe: {}, fx: 'face' },
        rainbow_pepper: { leaf: { l: 'y' }, flower: 'o', ripe: { R: 'y', w: 'o' }, fx: 'stripes', stripe: 'g' },
        tiny_pepper: { leaf: { l: 'r' }, flower: 'w', ripe: {}, scale: .7 },
        lantern_pepper: { leaf: { l: 'o' }, flower: 'o', ripe: { r: 'o', R: 'O' }, fx: 'glow', glow: '240,123,29', night: true },
        ghost_chili: { leaf: { l: 'c', g: 'n' }, flower: 'w', ripe: { r: 'w', R: 'n' }, alpha: .7 },
        blue_chili: { leaf: { l: 'q' }, flower: 'u', ripe: { r: 'u', R: 'U' } },
        dragon_chili: { leaf: { l: 'o', g: 'R' }, flower: 'r', ripe: { r: 'o', R: 'r' }, fx: 'smoke', glow: '255,120,40' },
        giant_blueberry: { leaf: { l: 'v' }, flower: 'a', ripe: {}, scale: 1.35 },
        pink_blueberry: { leaf: { l: 'm' }, flower: 'm', ripe: { v: 'm', V: 'e' } },
        starry_blueberry: { leaf: { l: 'U' }, flower: 'u', ripe: { v: 'U', V: 'k' }, fx: 'sparkle', glow: '143,170,255', night: true },
        yellow_watermelon: { leaf: { l: 'y' }, flower: 'y', ripe: { d: 'Y', g: 'y' } },
        giant_watermelon: { leaf: { l: 'd' }, flower: 'y', ripe: {}, scale: 1.45 },
        smiling_watermelon: { leaf: { l: 'd', g: 'd' }, flower: 'y', ripe: {}, fx: 'face' },
        sleepy_mandrake: { leaf: { l: 'n', g: 'N' }, flower: 'p', ripe: { k: 'T' }, fx: 'zz' },
        crowned_mandrake: { leaf: { l: 'y' }, flower: 'y', ripe: {}, fx: 'crown' },
        screaming_mandrake: { leaf: { l: 'r', g: 'R' }, flower: 'r', ripe: {}, fx: 'scream' },
        golden_wheat: { leaf: { l: 'y', g: 'Y' }, flower: 'y', ripe: { y: 'Y', h: 'y' }, fx: 'glow', glow: '255,214,90' },
        blue_wheat: { leaf: { l: 'u', g: 'U' }, flower: 'u', ripe: { y: 'u', Y: 'U' } },
        singing_wheat: { leaf: { l: 'q' }, flower: 'q', ripe: {}, fx: 'notes' },
        golden_apple: { leaf: { l: 'y' }, flower: 'y', ripe: { r: 'y' }, fx: 'glow', glow: '255,214,90' },
        giant_apple: { leaf: { l: 'o' }, flower: 'm', ripe: {}, scale: 1.3 },
        wise_apple: { leaf: { l: 'n', g: 'N' }, flower: 'w', ripe: {}, fx: 'face' },
        glass_pear: { leaf: { l: 'q', g: 'Q' }, flower: 'q', ripe: { h: 'q' }, fx: 'sparkle', alpha: .8 },
        twin_pear: { leaf: { l: 'h' }, flower: 'w', ripe: {}, fx: 'twin' },
        singing_pear: { leaf: { l: 'm' }, flower: 'm', ripe: {}, fx: 'notes' },
        white_cherry: { leaf: { l: 'c' }, flower: 'w', ripe: { R: 'c' } },
        heart_cherry: { leaf: { l: 'm' }, flower: 'm', ripe: { R: 'm' }, fx: 'hearts' },
        star_cherry: { leaf: { l: 'y' }, flower: 'y', ripe: { R: 'y' }, fx: 'glow', glow: '255,236,150' },
        blue_plum: { leaf: { l: 'u' }, flower: 'u', ripe: { p: 'U' } },
        giant_plum: { leaf: { l: 'p' }, flower: 'p', ripe: {}, scale: 1.3 },
        sleepy_plum: { leaf: { l: 'n', g: 'N' }, flower: 'p', ripe: {}, fx: 'zz' },
    };
    const HATS = { '👑': 'hat_crown', '👒': 'hat_straw', '🎩': 'hat_top' };
    const LINES = {
        gardener_farmer: ['Back in my day, tomatoes were thrown uphill.', 'Needs more water. Everything needs more water.', 'Good soil, this.'],
        gardener_frog: ['Ribbit. (Professionally.)', 'Basket is ready.', 'This is my job and I love it.'],
        gardener_mine: ['Tomatoes first. Always tomatoes.', 'I talk to the tomatoes. They listen.', 'That one is nearly red!',
                        'Do you like my outfit? You picked it.', 'I water the tomatoes twice. Just in case.'],
        gardener_robot: ['BEEP. WEED DETECTED. (It was a flower.)', 'HARVEST SCHEDULE: OPTIMAL.', 'BOOP.'],
        gardener_witch: ['♪ hmm hmm hmmm ♪', 'Sunflowers gossip, you know.', 'Grow, little one.'],
        gardener_death: ['Everything ripens in its time. I simply wait.', 'Lovely evening for it.', 'No, the flower bites. That is normal.',
                         'I collect only what is due. Compost, mostly.'],
        gardener_babbo: ['Ho ho... no. Buon Natale!', 'Not that one. The other one. The better-dressed one.',
                         'A present for the shed. Do not shake it.', 'Mamma mia, this soil is frozen.', 'Panettone after the harvest, sì?'],
        gardener_dragon: ['*warms the soil with a careful breath*', 'Mushrooms. Hrm. Miss them.', '*sniffs the pot from across the garden*',
                          '*a small smoke ring*', 'Grow faster. *glares at a turnip*'],
        gardener_kid: ['I watered it. And that one. And me.', 'Is it ready? Is it ready now?', 'I found a worm! His name is Kevin.',
                       'When I grow up I want to be a pumpkin.', 'This one is my favourite. No, THIS one.'],
        gardener_hedgehog: ['*snuffle snuffle*', '*rustles in the hedge*', '*sneezes at a dandelion*', '*finds a beetle, looks very pleased*'],
        gardener_bees: ['Calm hands, calm bees.', 'Mind the lavender. The girls are working.', 'Bees don’t sting the polite ones. Mostly.',
                        'Every flower is somebody’s lunch.', 'Bzz. Sorry. Habit.'],
        gardener_beaver: ['Wood for the stove. Wood for the fence. Wood for me.', 'That plank was asking for it.', 'Dam fine weather.',
                          'I could build you a shed. Or a dam. Mostly a dam.', '*chews thoughtfully*'],
        gardener_owl: ['Hoo. Hoo-hoo. (Footnote.)', 'Statistically, strange things grow at night.', 'I have read every book on turnips. Twice.',
                       'Do lower your voice. The moon is thinking.', 'A mutation is merely a plant with ambition.'],
        gardener_chef: ['Taste. Always taste.', 'A tomato this ripe deserves respect.', 'In my kitchen we said “oui, chef”. Here, “oui, Penafora”.',
                        'Salt, love, and a hot pan.', 'Basil goes in last. Last!'],
        visitor_dattore: ['Hm. This wall would be improved by a small reactor.', 'Do not touch the lightning rod. It bites.',
                          'Measure twice, cut once, electrify thrice.', 'Pantaleone calls it “a cottage”. I call it “phase one”.',
                          'Hand me the screwdriver. No, the other screwdriver. The one that hums.'],
        visitor_rosa: ['La la… la. Your beans are flat, cara.', 'Such a garden! Such an audience!', 'Brava, little tomatoes. Brava.'],
        visitor_pepper: ['Hmph. Could use more bees.', 'Seen worse. Seen better. Mostly worse.', 'Mind the hive.'],
        visitor_mirela: ['Is that wheat? Tell me that\'s wheat.', 'Flour on everything. Sorry!', 'Mm, smells like bread weather.'],
        visitor_corvin: ['Caw. Pardon me. Caw.', 'Anything shiny in the beds? Asking for a friend.', 'Splendid soil. Splendid worms.'],
        visitor_lyuba: ['Too thin, these carrots. Like you.', 'In my day we had beetroot this big.', 'You\'ll come for soup.'],
        visitor_pantaleone: ['Every brick has a receipt. Every receipt has a brick.', 'Is that… a second lightning rod?',
                             'Lovely. Expensive, but lovely.', 'I am not here. I am auditing.', 'Penafora, stop eating the invoices.'],
        bulba: ["I'm not a gardener. I'm a vegetable with opinions.", 'Plant something. I’m bored.', 'Those are my cousins. Be nice.',
                'The pumpkin is judging you. So am I.', 'Throw tomatoes at slow replies. It waters this place.'],
    };

    // 🗣️ What each one says when patted, picked up, put down, or waving at an idle screen. Your own gardener keeps the
    // plain defaults (PET and friends); everyone else speaks like themselves.
    const SAY = {
        gardener_farmer: {
            pet: ['Ha! Steady hands, you.', 'Don\'t pat me, pat the tomatoes.', 'Mm. Good. Now fetch the watering can.',
                  'My knees thank you.', 'Forty years of farming and nobody pats me.', 'That\'s the spot. Right in the back.'],
            drag: ['Oi! Put me down!', 'My back!', 'I\'m not a sack of potatoes!'],
            drop: ['Hm. Soil\'s different here.', 'Fine. I\'ll water this bit.', 'Could\'ve walked, you know.'],
            wave: ['Weather\'s turning. Come look.', 'The beans won\'t pick themselves!', 'Oi! Over here!'],
        },
        gardener_frog: {
            pet: ['Ribbit!', '*proud croak*', 'Ribbit. (Thank you.)', 'The basket and I appreciate it.', '*blinks slowly*', 'Croak. (Happy.)'],
            drag: ['Ribbit?!', '*alarmed croak*', 'The basket! Mind the basket!'],
            drop: ['*plop*', 'Ribbit. (Acceptable.)', 'Good hopping ground.'],
            wave: ['Ribbit?', '*hops on the spot*', 'Croak. (Come back.)'],
        },
        gardener_robot: {
            pet: ['AFFECTION RECEIVED. LOGGING.', 'BEEP BOOP. (FONDLY.)', 'PAT COUNT: INCREMENTED.', 'SENSORS REPORT: NICE.',
                  'THIS UNIT IS NOT TICKLISH. HEHE.', 'MORALE: 112%.'],
            drag: ['WARNING: UNSCHEDULED FLIGHT.', 'GYROSCOPE PANIC.', 'PUT. ME. DOWN. PLEASE.'],
            drop: ['RECALIBRATING.', 'NEW COORDINATES ACCEPTED.', 'LANDING: SUBOPTIMAL BUT FINE.'],
            wave: ['PING.', 'USER IDLE. WAVING.', 'HELLO, HUMAN. THE TOMATOES MISS YOU.'],
        },
        gardener_witch: {
            pet: ['Oh, you\'re sweet. The nettles are not.', '♪ la la ♪', 'You\'ve warm hands. Good for seedlings.',
                  'The sunflowers saw that. They\'ll talk.', 'Bless your roots.', 'A pat for a pat. Here, a clover.'],
            drag: ['Whoa! Is this a broom?', 'Mind the hat!', 'Ooh, flying again.'],
            drop: ['The earth hums nicely here.', 'I\'ll sing to this patch, then.', 'Right where the moss wanted me.'],
            wave: ['The moon\'s on your side today.', '♪ come back, come back ♪', 'The herbs are asking for you.'],
        },
        gardener_death: {
            pet: ['How… unexpected. Thank you.', 'Nobody does that. It is pleasant.', 'Careful. I am mostly elbows.',
                  'I will remember this. Not in the ominous way.', 'You are very much alive. I approve.', '*a polite rattle*'],
            drag: ['I am not usually the one being collected.', 'Ah. So this is how it feels.', 'Gently. My scythe is sharp.'],
            drop: ['A fine plot. Quiet.', 'I shall wait here.', 'Everything ends up somewhere.'],
            wave: ['I am patient. The tomatoes are not.', 'Still here. Always still here.', 'A small wave. From the end of things.'],
        },
        gardener_babbo: {
            pet: ['Ho ho! Grazie!', 'You are on the good list. For now.', 'Ah, like a nonna\'s hug.',
                  'Careful, the beard has crumbs.', 'For you: one (1) imaginary panettone.', 'Che bello!'],
            drag: ['Mamma mia! Not the sleigh way!', 'Too much panettone, eh? Heavy!', 'Ho ho — HO!'],
            drop: ['Bene, bene.', 'A good chimney spot. If there were a chimney.', 'I leave a present here later, sì?'],
            wave: ['Ciao! Come in, it\'s cold!', 'Presents in the shed!', 'Buon giorno! Or sera. Whatever!'],
        },
        gardener_kid: {
            pet: ['Hehehe!', 'Again! Again!', 'Do it to Mr. Prickles too!', 'I was good today. Mostly.', 'Can I have a sweet now?', '*giggles*'],
            drag: ['Wheee! Higher!', 'I can fly!', 'Weeee!'],
            drop: ['Again!', 'That was the BEST.', 'I’m going to water this bit now.'],
            wave: ['Hiii!', 'Look what I found!', 'Come and play!'],
        },
        gardener_hedgehog: {
            pet: ['*happy snuffle*', '*curls up a little, uncurls*', '*tiny squeak*', '*leans into the pat (carefully)*', '*sniffs your finger*', '♥'],
            drag: ['*curls into a ball*', '*indignant squeak*', '*becomes a spiky ball*'],
            drop: ['*uncurls slowly*', '*sniffs the new spot*', '*trundles off*'],
            wave: ['*pokes nose out of the hedge*', '*squeak?*', '*waves a very small paw*'],
        },
        gardener_bees: {
            pet: ['Gently, gently. The bees are watching.', 'Oh! Thank you, dear.', 'You’ve a calm hand. Bees like that.',
                  'Mind the veil, love.', 'That’s sweeter than honey.', 'Bzz. (That’s bee for “thanks”.)'],
            drag: ['Oh my! The hive!', 'Steady, steady!', 'The bees won’t like this.'],
            drop: ['Lovely clover here.', 'The girls will find me.', 'A nice sunny spot.'],
            wave: ['The honey’s nearly ready!', 'Yoo-hoo!', 'The bees are asking after you.'],
        },
        gardener_beaver: {
            pet: ['*proud tail slap*', 'Heh. Thanks, mate.', 'Mind the teeth.', 'Good grip you’ve got. Ever chopped wood?',
                  '*happy chattering*', 'I’d build you a dam for that.'],
            drag: ['Oi! My tail!', 'Put me down, I’ve got logs to do!', 'Whoa, whoa!'],
            drop: ['Good wood round here.', 'I’ll build something here.', 'Right. Where’s a tree?'],
            wave: ['Firewood’s stacked!', 'Oi! Come see the woodpile!', '*slaps tail for attention*'],
        },
        gardener_owl: {
            pet: ['Hoo! Most irregular. Do continue.', 'A pat. How… scholarly.', 'Mind the feathers. They are alphabetised.',
                  'I shall note this in my journal.', '*ruffles, pleased*', 'Hoo-hoo. Quite.'],
            drag: ['Hoo! I can fly, you know!', 'Unhand me, I am a professor!', 'This is not how flight works!'],
            drop: ['A fine vantage point.', 'Adequate. Very adequate.', 'Hoo. I shall observe from here.'],
            wave: ['Hoo? Hoo-hoo?', 'Still awake? Good.', 'The night is young. Come.'],
        },
        gardener_chef: {
            pet: ['Merci, chéri.', 'Ah! Like a soufflé, you are gentle.', 'Hands like that should be cooking.',
                  'Mind the toque. It is older than you.', 'Bon. Now wash your hands.', 'Oui, oui. Enough, back to work.'],
            drag: ['Non non non! My toque!', 'Careful! The sauce!', 'Mon dieu!'],
            drop: ['Bon. A new station.', 'I can work anywhere. I have worked in Paris.', 'Hm. Closer to the basil. Good.'],
            wave: ['Dinner is ready! Nearly!', 'Taste this! Come!', 'Allez, allez!'],
        },
        gardener_dragon: {
            pet: ['*rumbling purr*', '*a warm puff of smoke*', '*leans in. Very warm.*', 'Mm. Good.', '*tail thump*', '*sneezes a tiny flame. Sorry.*'],
            drag: ['*indignant smoke*', 'HRMPH.', '*flaps tiny wings, uselessly*'],
            drop: ['*circles three times, sits*', 'Mm. Warm spot.', '*scorches the grass a little*'],
            wave: ['*a smoke ring*', 'Hrm. Food?', '*one eye opens, watches you*'],
        },
        visitor_dattore: {
            pet: ['Do not touch the specimen.', 'Curious. Your hand is warmer than average. Noted.', 'Hm. A friendly gesture. Unnecessary.',
                  'If you want to help, hold this wire. No, the other end.', 'I am not a pet. I am a consultant.',
                  'Patting the scientist does not speed up the science.'],
            drag: ['Unhand me! I am mid-calculation!', 'Put me down, or I put you in a jar.', 'Fascinating. And unacceptable.'],
            drop: ['Fine. This spot has interesting soil.', 'I will be logging this incident.', 'Rude. Efficient, but rude.'],
        },
        visitor_rosa: {
            pet: ['Grazie, cara!', 'An encore? For you, always.', 'Mind the hair. It took an hour.', 'Ah, my public adores me.'],
            drag: ['I am not a prop!', 'Careful! The voice!', 'Ooh, a dramatic exit.'],
            drop: ['A new stage. Acceptable.', 'Better acoustics here.', 'And… scene.'],
        },
        visitor_pepper: {
            pet: ['Hmph.', 'Don’t make a habit of it.', 'Fine. One more. Then leave me be.', 'Last time someone did that was 1997.'],
            drag: ['Put me down. The bees are watching.', 'Oi!', 'I’m too old to fly, you menace.'],
            drop: ['Hmph. Fine spot.', 'Close enough to the clover.', 'Don’t do that again.'],
        },
        visitor_mirela: {
            pet: ['Aw! Now you’ve got flour on you.', 'Hee, that tickles!', '*hums happily*', 'You’re sweeter than my buns.'],
            drag: ['Whoa! Mind the flour!', 'Wheee! Like kneading, but I’m the dough!', 'My apron!'],
            drop: ['Oh, nice and warm here.', 'Right, back to it!', 'Smells like bread over here.'],
        },
        visitor_corvin: {
            pet: ['Caw. Most kind.', 'Mind the plumage, there’s a good chap.', 'Splendid. Simply splendid.', 'A compliment by hand. How novel.'],
            drag: ['Unhand me! Caw!', 'I can fly, you know.', 'Most irregular. Caw.'],
            drop: ['A fine vantage point.', 'Anything shiny around here?', 'Thank you. I think.'],
        },
        visitor_lyuba: {
            pet: ['Ah, a good child.', 'You’re too thin. Eat something.', 'Enough fuss. Go and eat.', 'Such warm hands. Soup weather.'],
            drag: ['Put me down, I’m not a sack of potatoes!', 'My back! My back!', 'In my day we asked first.'],
            drop: ['Fine. I sit here now.', 'Bring me a chair next time.', 'Hm. Good soil. For beetroot.'],
        },
        visitor_pantaleone: {
            pet: ['That is not in the contract.', 'A pat is free. A second costs a tomato.', 'How… familiar of you.',
                  'Please do not crease the jacket.', 'I will add this to your goodwill account.', 'Mm. Noted, and appreciated. Slightly.'],
            drag: ['I am a guest, not cargo.', 'Mind the ledger!', 'This is highly irregular.'],
            drop: ['Hm. The accounts look the same from here.', 'Next time, ask.', 'Unexpected, but not unprofitable.'],
        },
    };
    // 🏡 The two visitors talk about the part of the cottage being built right now (and the village when it's all done).
    const STAGE_SAY = {
        visitor_dattore: {
            foundation: ['A foundation is just an experiment that holds still.', 'Dig deeper. The good minerals are lower.',
                         'I have reinforced it. Against what? You will see.'],
            walls: ['Walls keep things in. Or out. Depends on the experiment.', 'Brick, brick, brick, copper coil, brick.'],
            roof: ['A roof is a lid. Every good jar needs a lid.', 'The rain barrel collects data. And water.'],
            kitchen: ['A kitchen is a lab where the results are edible.', 'The chimney draws beautifully. Something is in it now.'],
            porch: ['A porch is for watching. I am excellent at watching.', 'Sit, observe, take notes. That is a porch.'],
            field: ['The far field: more space for controlled trials.', 'Forty more patches. Forty more variables.'],
            greenhouse: ['Glass, heat, humidity. My natural habitat.', 'Under glass, everything grows faster. Including my curiosity.'],
            mill: ['Gears! At last, a structure with ambition.', 'The millstone turns. I may have overgeared it.'],
            orchard: ['Trees: very slow experiments. I admire their patience.', 'I grafted one branch. Do not ask what onto.'],
            bakery: ['An oven at the correct temperature is a beautiful thing.', 'Bread is chemistry you can butter.'],
            balcony: ['The balcony will carry a soprano. I have done the maths.', 'Acoustics are just physics with feelings.'],
            stall: ['A stall: public results. How nerve-racking.', 'Customers are test subjects who pay.'],
            spices: ['Spices: tiny compounds, vast effects.', 'I labelled every jar. Some labels are warnings.'],
            feast: ['A feast: the final trial. Everyone eats the results.', 'One long table. Measured to the millimetre.'],
            done: ['Phase one complete. Pantaleone does not know about phase two.', 'The village works. Suspiciously well.',
                   'I stayed for the tomatoes. Purely research.'],
        },
        visitor_pantaleone: {
            foundation: ['A sound foundation. The only kind I invest in.', 'Every venture starts with a hole in the ground and a receipt.'],
            walls: ['Walls. Finally, something with resale value.', 'Bricks are cheaper by the hundred. I bought ninety-nine.'],
            roof: ['A roof protects the asset. I approve.', 'Rain is free. I like free.'],
            kitchen: ['A kitchen doubles the value of an order. My favourite word: double.', 'Smells like profit. And soup.'],
            porch: ['A porch is where one counts sunsets. And coins.', 'Lovely. Seasonal decorations are an extra, naturally.'],
            field: ['More land. Land does not go out of fashion.', 'The far field: a sensible expansion.'],
            greenhouse: ['Glass is expensive. Faster growth is more expensive to skip.', 'Growth under glass. Like a good portfolio.'],
            mill: ['A mill: daily returns. Exactly my kind of building.', 'Wheat every day. Compound interest, but crunchy.'],
            orchard: ['Fruit trees: plant once, collect for years. Beautiful.', 'An orchard is a dividend with leaves.'],
            bakery: ['The bakery reopens, and so does credit in this village.', 'Fresh bread sells itself. I still invoice it.'],
            balcony: ['A concert. I have already sold the front-row seats.', 'Rosa sings for free. I find that suspicious.'],
            stall: ['A stall! At last, a proper business.', 'Price it high. They can always haggle down.'],
            spices: ['Spices once built empires. Let us start with a rack.', 'Saffron is worth more than gold. Do not tell Dattore.'],
            feast: ['A village feast. Everyone fed, everyone owes us a favour.', 'The table is long. The guest list is longer.'],
            done: ['The books balance. I am almost moved.', 'A village in good health is a village in good credit.',
                   'I came for an audit. I stayed for the pie.'],
        },
    };
    // whose words: the neighbours and the cottage's visitors say their name in their bubble (gardeners are yours already)
    const CALLED = { visitor_dattore: 'Il Dattore', visitor_pantaleone: 'Pantaleone', visitor_rosa: 'Signora Rosa', visitor_pepper: 'Old Man Pepper',
        visitor_mirela: 'Mirela', visitor_corvin: 'Sir Corvin', visitor_lyuba: 'Nonna Lyuba' };
    const pick = a => a[Math.floor(Math.random() * a.length)];
    function sayLine(w, kind) {  // a line of this kind for this one, or the plain default
        const own = (SAY[w.id] || {})[kind];
        if (own && own.length) return pick(own);
        return pick({ pet: PET, drag: ['Wheee!'], drop: ['New spot. Nice.'], wave: WAVE_HI }[kind] || PET);
    }
    function workLine(w) {  // while working; the visitors talk about the cottage half the time
        const hs = (st && st.house) || {}, at = (hs.stages || [])[hs.stage], key = at ? at.id : (hs.stages && hs.stage >= hs.stages.length ? 'done' : null);
        const stage = key && (STAGE_SAY[w.id] || {})[key];
        return stage && Math.random() < .5 ? pick(stage) : pick(LINES[w.id] || PET);
    }

    // --- State from the server, grown on the page between visits ---
    let st = null, gotAt = 0, sel = null, hover = null;
    async function call(body) {
        const resp = await fetch(URL, body ? { method: 'POST', credentials: 'same-origin', body: JSON.stringify(body),
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF() } } : { credentials: 'same-origin' });
        const out = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(out.error || 'The garden did not answer. Try again in a moment.');
        return out;
    }
    // 🗺️ Places (the cottage garden, and what the cottage quest's second chapter opens): one shown at a time
    let view = 'home', TT = T;  // TT: a patch's size here (the orchard's are four times the room, for trees)
    try { view = localStorage.getItem('na-garden-view') || 'home'; } catch (e) { /* this page only */ }
    const curArea = () => (st.areas || []).find(x => x.id === view) || {};
    function applyView() {
        const areas = st.areas || [{ id: 'home', cols: st.cols, rows: st.rows }];
        if (!areas.some(a => a.id === view)) view = 'home';
        const a = areas.find(x => x.id === view);
        st.tiles = st.all.filter(t => (t.area || 'home') === view);
        st.cols = a.cols; st.rows = a.rows; TT = a.trees ? T * 2 : T;
        const tabs = $('gAreas');
        if (tabs) {
            tabs.hidden = areas.length < 2;
            tabs.innerHTML = areas.map(x => `<button type="button" class="g-area${x.id === view ? ' on' : ''}" data-area="${x.id}" aria-pressed="${x.id === view}"${x.about ? ` title="${esc(x.about)}"` : ''}>${x.owner ? face(x.owner, x.emoji, 18) : x.emoji} ${esc(x.name)}${x.grow ? ` <small>+${Math.round(x.grow * 100)}% growth</small>` : ''}${x.trees ? ' <small>trees only</small>' : ''}</button>`).join('');
        }
    }
    $('gAreas')?.addEventListener('click', (e) => {
        const b = e.target.closest('[data-area]');
        if (!b || b.dataset.area === view) return;
        view = b.dataset.area;
        try { localStorage.setItem('na-garden-view', view); } catch (err) { /* this page only */ }
        sel = null; hover = null; bg = null;
        applyView(); syncGardeners(); paintSide();
    });
    // 🧪 Il Dattore's hybrids (mainapp/tomato_lab.py): drawn from their parents, the first one's shape in the second
    // one's colours (the fruit colours, most used first, swapped for the other's; keep alike with seed_packets.hybrid_rows)
    const NOT_FRUIT_H = '.lgGbBk';
    function fruitColours(rows) {
        const n = {};
        rows.join('').split('').forEach(c => { if (!NOT_FRUIT_H.includes(c)) n[c] = (n[c] || 0) + 1; });
        return Object.keys(n).sort((a, b) => n[b] - n[a] || (a < b ? -1 : 1));
    }
    function hybridArt(a, b) {
        const A = ART['ripe_' + a], B = ART['ripe_' + b];
        if (!A || !B) return null;
        const fa = fruitColours(A), fb = fruitColours(B), map = {};
        fa.forEach((c, i) => { if (fb.length) map[c] = fb[Math.min(i, fb.length - 1)]; });
        return A.map(r => [...r].map(c => map[c] || c).join(''));
    }
    function learnHybrids(crops) {
        Object.entries(crops || {}).forEach(([id, c]) => {
            if (!c.hybrid || ART['ripe_' + id]) return;
            const [a, b] = c.parents, art = hybridArt(a, b);
            if (!art) return;
            ART['ripe_' + id] = art;
            if (SHAPE[a]) SHAPE[id] = SHAPE[a];
            if (CROP_LEAF[a]) CROP_LEAF[id] = CROP_LEAF[a];
            FLOWER[id] = FLOWER[b] || FLOWER[a] || 'y';
        });
    }
    function take(s) {
        const fresh = !st;
        st = s; gotAt = Date.now();
        st.all = s.tiles;
        learnHybrids(st.crops);
        if (st.me) dressMine(st.me);
        applyView();
        syncGardeners();
        paintSide();
        if (fresh) loop();
    }
    const load = () => call().then(take).catch(err => { $('gTile').innerHTML = `<p class="muted">${esc(err.message)}</p>`; });
    function tileAt(x, y) { return st && st.tiles.find(t => t.x === x && t.y === y); }
    function grown(t) {  // progress now, from the server's figure and the time since
        if (t.kind !== 'plant') return 0;
        return Math.min(1, t.progress + t.rate * (Date.now() - gotAt) / 1000);
    }
    const STAGES = [[0.15, 'seed'], [0.4, 'sprout'], [0.7, 'leafy'], [1, 'bloom']];
    const stageOf = (p) => (STAGES.find(([lim]) => p < lim) || [0, 'ripe'])[1];
    const STAGE_WORD = { seed: 'Just planted', sprout: 'Sprouting', leafy: 'Growing', bloom: 'Blooming', ripe: 'Ripe!' };
    const dur = (s) => { const all = Math.max(1, Math.ceil(Math.max(0, s) / 60)), h = Math.floor(all / 60), m = all % 60;
        return h ? (m ? `${h} h ${m} min` : `${h} h`) : `${m} min`; };

    // --- Gardeners and critters ---
    const here = () => (st.crews && st.crews[view]) || (view === 'home' ? st.gardeners : []);  // the crew of the place shown
    const walkers = new Map();
    function syncGardeners() {
        // the cottage's visitors: Il Dattore while he's building it (and on the porch after); Pantaleone for a day after a scene
        const hs = st.house || {}, recent = hs.scene && hs.scene.at && (Date.now() / 1000 - hs.scene.at) < 86400;
        const people = [...here(), ...(view === 'home' && hs.stage !== undefined ? [{ id: 'visitor_dattore', visitor: true }] : []),
                        ...(view === 'home' && recent ? [{ id: 'visitor_pantaleone', visitor: true }] : []),
                        ...(curArea().owner && ART['visitor_' + curArea().owner] ? [{ id: 'visitor_' + curArea().owner, visitor: true }] : []),
                        ...(view === 'home' && st.village && st.village.visitor && ART['visitor_' + st.village.visitor.who]
                            ? [{ id: 'visitor_' + st.village.visitor.who, visitor: true }] : [])];
        const ids = new Set(people.map(x => x.id));
        people.forEach((x, i) => { if (!walkers.has(x.id)) walkers.set(x.id, { id: x.id, visitor: !!x.visitor, x: x.visitor ? 200 + i * 6 : 40 + i * 30, y: x.visitor ? 118 : 100, tx: 0, ty: 0, wait: 1 + i, frame: 0, flip: false, say: '', sayFor: 0, act: 0 }); });
        [...walkers.keys()].forEach(k => { if (!ids.has(k)) walkers.delete(k); });
    }
    function pickTarget(w) {
        if (w.visitor) { w.tx = 176 + Math.random() * 72; w.ty = 112 + Math.random() * 24; w.goal = Math.random() < .4 ? 'tend' : 'stroll'; return; }
        const plants = st.tiles.filter(t => t.kind === 'plant');
        if (plants.length && Math.random() < .55) {
            const t = plants[Math.floor(Math.random() * plants.length)];
            w.tx = GX + t.x * TT + TT / 2 + (Math.random() < .5 ? -9 : 9); w.ty = GY + t.y * TT + TT - 1; w.goal = 'tend';
        } else { w.tx = 10 + Math.random() * (W - 20); w.ty = 36 + Math.random() * (H - 42); w.goal = 'stroll'; }
    }
    const bits = [];  // droplets, notes, sparks
    function act(w) {
        const n = { gardener_farmer: 5, gardener_witch: 2, gardener_robot: 3, gardener_frog: 0, gardener_death: 2, gardener_babbo: 4, visitor_dattore: 3, gardener_mine: 3, gardener_kid: 3, gardener_bees: 3, gardener_beaver: 2, gardener_owl: 1, gardener_chef: 2, gardener_dragon: 3 }[w.id] || 0;
        for (let i = 0; i < n; i++) bits.push({ x: w.x + (w.flip ? -6 : 6), y: w.y - 10, vx: (Math.random() - .5) * 8 + (w.flip ? -8 : 8),
            vy: -10 - Math.random() * 8, life: 1, kind: w.id === 'gardener_farmer' || w.id === 'gardener_mine' || w.id === 'gardener_kid' ? 'drop' : w.id === 'gardener_witch' ? 'note' : w.id === 'gardener_death' ? 'wisp' : w.id === 'gardener_babbo' ? 'snow' : 'spark' });
        if (w.id === 'gardener_frog' || w.id === 'gardener_hedgehog' || w.id === 'gardener_kid') w.hop = 1;
        if (Math.random() < .3) { w.say = workLine(w); w.sayFor = 3.2; }
    }
    // 👋 Left alone for a while (no pointer, no keys), the gardeners wave at the screen now and then
    let lastActive = Date.now();
    ['pointermove', 'pointerdown', 'keydown', 'scroll'].forEach(ev => addEventListener(ev, () => { lastActive = Date.now(); }, { passive: true }));
    const WAVE_HI = ['Hello?', 'Still there?', '👋', 'Come and see the tomatoes!', 'Psst.'];
    function step(w, dt) {
        if (w.sayFor > 0) w.sayFor -= dt;
        if (w.wave > 0) w.wave -= dt;
        if (w.held) return;  // in their hand: no walking
        if (w.hop > 0) w.hop = Math.max(0, w.hop - dt * 2.5);
        if (!w.visitor && Date.now() - lastActive > 20000 && !(w.wave > 0) && Math.random() < dt / 9) {
            w.wave = 2.4; w.wait = Math.max(w.wait, 2.6); w.flip = false;
            if (Math.random() < .5) { w.say = sayLine(w, 'wave'); w.sayFor = 2.4; }
            return;
        }
        if (w.wave > 0) return;
        if (w.wait > 0) { w.wait -= dt; if (w.wait <= 0) pickTarget(w); return; }
        const dx = w.tx - w.x, dy = w.ty - w.y, d = Math.hypot(dx, dy);
        if (d < 1) { if (w.goal === 'tend') act(w); w.wait = 1.5 + Math.random() * 3; return; }
        const sp = 14 * dt;
        w.x += dx / d * Math.min(sp, d); w.y += dy / d * Math.min(sp, d);
        w.flip = dx < 0;
        w.frame += dt * 6;
    }
    const butterflies = Array.from({ length: 3 }, (_, i) => ({ x: 30 + i * 60, y: 50 + i * 15, ph: i * 2 }));
    const flies = Array.from({ length: 10 }, (_, i) => ({ x: Math.random() * W, y: 40 + Math.random() * 80, ph: i }));
    const STARS = Array.from({ length: 24 }, (_, i) => ({ x: (i * 53) % W, y: 2 + (i * 29) % 22, ph: i }));
    const bulba = { x: 6, y: H - 24, blink: 0, say: '', sayFor: 0 };

    // --- Time of day ---
    function sky(h) {
        if (h < 5 || h >= 21) return ['#0b1030', '#1c2350', .45];
        if (h < 7) return ['#f6a77a', '#8fb8e8', .12];
        if (h < 18) return ['#6fb6f2', '#cfeaff', 0];
        return ['#f08a5d', '#4b3b78', .2];
    }
    let bg = null, bgHour = -1;
    function background(h) {  // sky, fence, lawn and soil, redrawn when the hour changes
        const key = h + '|' + (st ? st.rows : 5) + '|' + view + '|' + (st && st.season ? st.season.name : '');  // (the plot grows a row with the cottage's walls; each place looks different)
        if (bg && bgHour === key) return bg;
        bgHour = key;
        bg = document.createElement('canvas'); bg.width = W; bg.height = H;
        const b = bg.getContext('2d'), [top, low] = sky(h);
        const grad = b.createLinearGradient(0, 0, 0, 30); grad.addColorStop(0, top); grad.addColorStop(1, low);
        b.fillStyle = grad; b.fillRect(0, 0, W, 30);
        b.fillStyle = '#5aa83a'; b.fillRect(0, 30, W, H - 30);
        let seed = 3; const rnd = () => ((seed = (seed * 9301 + 49297) % 233280) / 233280);
        for (let i = 0; i < 420; i++) { b.fillStyle = rnd() < .5 ? '#4c9431' : '#6cbb47'; b.fillRect(Math.floor(rnd() * W), 30 + Math.floor(rnd() * (H - 30)), 1, 1 + Math.floor(rnd() * 2)); }
        b.fillStyle = '#9a6b3f';  // fence
        for (let x = 2; x < W; x += 10) b.fillRect(x, 20, 3, 13);
        b.fillRect(0, 23, W, 2); b.fillRect(0, 29, W, 2);
        b.fillStyle = '#6e4a2a'; for (let x = 2; x < W; x += 10) b.fillRect(x + 2, 20, 1, 13);
        for (let y = 0; y < (st ? st.rows : 5); y++) for (let x = 0; x < (st ? st.cols : 8); x++) {  // soil patches
            const px = GX + x * TT, py = GY + y * TT;
            if (TT > T) {  // the orchard: a ring of dug soil in the grass for each tree
                b.fillStyle = '#4c9431'; b.fillRect(px + 2, py + 2, TT - 4, TT - 4);
                b.fillStyle = '#6b4a2b'; b.fillRect(px + 9, py + TT - 9, TT - 18, 6); b.fillStyle = '#5a3d22'; b.fillRect(px + 9, py + TT - 9, TT - 18, 1);
                continue;
            }
            b.fillStyle = '#6b4a2b'; b.fillRect(px + 1, py + 1, 14, 14);
            b.fillStyle = '#5a3d22'; b.fillRect(px + 1, py + 1, 14, 2);
            b.fillStyle = '#7d5834'; for (let r = 5; r < 15; r += 4) b.fillRect(px + 3, py + r, 10, 1);
        }
        const pw = (st ? st.cols : 8) * TT, ph = (st ? st.rows : 5) * TT;
        const season = st && st.season ? st.season.name : '';
        if (view !== 'forest' && view !== 'greenhouse') {  // 🍂 the season on the grass and the fence (between the beds)
            const free = (x, y) => !(x >= GX - 2 && x < GX + pw + 2 && y >= GY - 2 && y < GY + ph + 2);
            if (season === 'winter') {
                b.fillStyle = '#f4f8ff'; b.fillRect(0, 22, W, 1); for (let x = 2; x < W; x += 10) b.fillRect(x, 19, 3, 1);  // snow on the fence
                for (let i = 0; i < 260; i++) { const x = Math.floor(rnd() * W), y = 31 + Math.floor(rnd() * (H - 31)); if (free(x, y)) { b.fillStyle = i % 3 ? '#eef4fb' : '#d5e2ef'; b.fillRect(x, y, 2 + (i % 3), 1); } }
            } else if (season === 'spring') {
                for (let i = 0; i < 90; i++) { const x = Math.floor(rnd() * W), y = 33 + Math.floor(rnd() * (H - 33)); if (free(x, y)) { b.fillStyle = ['#ffd6e4', '#ffffff', '#ff7aa8'][i % 3]; b.fillRect(x, y, 1, 1); } }
            } else if (season === 'summer') {
                for (let i = 0; i < 60; i++) { const x = Math.floor(rnd() * W), y = 33 + Math.floor(rnd() * (H - 33)); if (free(x, y)) { b.fillStyle = i % 4 ? '#f5cf3a' : '#ffffff'; b.fillRect(x, y, 1, 1); } }
            } else if (season === 'autumn') {
                for (let i = 0; i < 120; i++) { const x = Math.floor(rnd() * W), y = 31 + Math.floor(rnd() * (H - 31)); if (free(x, y)) { b.fillStyle = ['#f07b1d', '#b4550f', '#e0352b', '#c9971a'][i % 4]; b.fillRect(x, y, 2, 1); } }
            }
        }
        if (view === 'greenhouse') {  // glass walls and a pitched glass roof around the beds
            b.fillStyle = 'rgba(190, 235, 255, .22)'; b.fillRect(GX - 6, GY - 22, pw + 12, ph + 26);
            b.fillStyle = '#e8eef2';
            for (let x = GX - 6; x <= GX + pw + 6; x += 12) b.fillRect(x, GY - 22, 1, ph + 26);
            b.fillRect(GX - 6, GY - 22, pw + 13, 1); b.fillRect(GX - 6, GY + ph + 3, pw + 13, 1); b.fillRect(GX - 6, GY - 8, pw + 13, 1);
            for (let i = 0; i < 6; i++) { b.fillStyle = 'rgba(255,255,255,.35)'; b.fillRect(GX + 4 + i * 16, GY - 19 + (i % 2), 6, 1); }
            b.fillStyle = '#6b4a2b'; b.fillRect(GX + pw + 30, GY + 10, 18, 10); b.fillStyle = '#8f6331'; b.fillRect(GX + pw + 30, GY + 10, 18, 2);  // a potting bench
            b.fillStyle = '#c96a3a'; [0, 6, 12].forEach(dx => b.fillRect(GX + pw + 32 + dx, GY + 6, 4, 4));
        } else if (view === 'field') {  // stubble, hay bales, the gate back to the cottage
            for (let i = 0; i < 160; i++) { b.fillStyle = i % 2 ? '#b9c25a' : '#8fae44'; b.fillRect(140 + Math.floor(rnd() * (W - 140)), 34 + Math.floor(rnd() * (H - 34)), 1, 2); }
            [[200, 70], [222, 96], [190, 112]].forEach(([x, y]) => { b.fillStyle = '#e1c35a'; b.fillRect(x, y, 16, 10); b.fillStyle = '#b8972e'; b.fillRect(x, y + 3, 16, 1); b.fillRect(x, y + 7, 16, 1); b.fillStyle = '#f2dc85'; b.fillRect(x, y, 16, 1); });
            b.fillStyle = '#c49155'; b.fillRect(236, 18, 14, 2); b.fillRect(236, 24, 14, 2); b.fillRect(236, 30, 14, 2); b.fillRect(236, 18, 2, 15); b.fillRect(248, 18, 2, 15);
        } else if (view === 'forest') {  // 🍄 the gloomy forest: dark moss, old trunks, roots, a low mist
            b.fillStyle = 'rgba(6, 18, 11, .72)'; b.fillRect(0, 0, W, H);
            b.fillStyle = '#0c1d10'; b.fillRect(0, 0, W, 34);  // no sky, no fence: a wall of dark leaves
            for (let i = 0; i < 160; i++) { b.fillStyle = ['#132a17', '#0f2414', '#1a3a1e'][i % 3]; b.fillRect(Math.floor(rnd() * W), Math.floor(rnd() * 34), 4 + Math.floor(rnd() * 5), 3); }
            for (let i = 0; i < 260; i++) { b.fillStyle = i % 3 ? '#1f3a22' : '#2d5130'; b.fillRect(Math.floor(rnd() * W), 30 + Math.floor(rnd() * (H - 30)), 1, 2); }
            [[4, 16], [22, 10], [150, 14], [172, 20], [204, 12], [236, 18], [250, 10]].forEach(([x, w]) => {
                b.fillStyle = '#2a1d14'; b.fillRect(x, 0, w, 40); b.fillStyle = '#3b2a1c'; b.fillRect(x + 2, 0, 2, 40);
                b.fillStyle = '#2a1d14'; b.fillRect(x - 3, 36, w + 6, 4);  // roots
            });
            b.fillStyle = '#0f2414'; b.fillRect(0, 0, W, 8);  // the canopy
            for (let i = 0; i < 40; i++) { b.fillStyle = i % 2 ? '#163019' : '#0c1d10'; b.fillRect(Math.floor(rnd() * W), 4 + Math.floor(rnd() * 10), 6, 3); }
            for (let y = 0; y < (st ? st.rows : 3); y++) for (let x = 0; x < (st ? st.cols : 6); x++) {  // darker, mossier beds
                const px = GX + x * TT, py = GY + y * TT;
                b.fillStyle = 'rgba(20, 40, 18, .45)'; b.fillRect(px + 1, py + 1, 14, 14);
            }
            for (let i = 0; i < 9; i++) {  // mist: soft wisps that thin out at the ends, not stripes across the beds
                const len = 30 + Math.floor(rnd() * 50), x0 = Math.floor(rnd() * (W - len)), y0 = 44 + Math.floor(rnd() * (H - 56));
                for (let k = 0; k < 4; k++) { b.fillStyle = 'rgba(200, 220, 210, .035)'; b.fillRect(x0 + k * len / 8, y0 + (k % 2), len - k * len / 4, 2 + (k < 2 ? 1 : 0)); }
            }
        } else if (view === 'lab') {  // 🧪 Il Dattore's experiment field: labelled stakes, a chalkboard of sums, a workbench with flasks
            for (let y = 0; y < (st ? st.rows : 2); y++) for (let x = 0; x < (st ? st.cols : 4); x++) {
                const px = GX + x * TT, py = GY + y * TT;
                b.fillStyle = '#e8e2cf'; b.fillRect(px + 12, py - 3, 3, 4); b.fillStyle = '#8f6331'; b.fillRect(px + 13, py + 1, 1, 3);  // a label on a stake
                b.fillStyle = '#1d1b26'; b.fillRect(px + 12, py - 2, 2, 1);
            }
            const cx = GX + pw + 14;
            b.fillStyle = '#2f3b33'; b.fillRect(cx, 36, 34, 22); b.fillStyle = '#8f6331'; b.fillRect(cx - 1, 35, 36, 1); b.fillRect(cx - 1, 58, 36, 1);  // the chalkboard
            b.fillRect(cx + 4, 59, 1, 10); b.fillRect(cx + 29, 59, 1, 10);
            b.fillStyle = '#e8eef2'; [[3, 4, 8], [3, 8, 12], [3, 12, 6], [18, 4, 10], [18, 9, 5], [18, 13, 12]].forEach(([dx, dy, w]) => b.fillRect(cx + dx, 36 + dy, w, 1));
            b.fillStyle = '#e8eef2'; b.fillRect(cx + 13, 40, 1, 5); b.fillRect(cx + 11, 42, 5, 1);  // a cross: ×
            b.fillStyle = '#6b4a2b'; b.fillRect(cx - 2, 86, 38, 4); b.fillRect(cx, 90, 2, 12); b.fillRect(cx + 32, 90, 2, 12);  // the workbench
            [['#8fe3dc', 2], ['#ff7aa8', 12], ['#f5cf3a', 22]].forEach(([c, dx]) => {
                b.fillStyle = '#e8eef2'; b.fillRect(cx + dx + 1, 77, 2, 3); b.fillRect(cx + dx, 80, 4, 6);
                b.fillStyle = c; b.fillRect(cx + dx, 82, 4, 4);
            });
            b.fillStyle = 'rgba(255,122,168,.35)'; b.fillRect(cx + 13, 72, 2, 2); b.fillRect(cx + 14, 69, 1, 1);  // a bubble
        } else if (view === 'rosa') {  // 🌹 Signora Rosa's flower beds: a balcony with geraniums, rose bushes along the fence
            const bx = GX + pw + 30;
            b.fillStyle = '#efe9dc'; b.fillRect(bx, 34, 40, 30); b.fillStyle = '#c9b8a0'; b.fillRect(bx, 34, 40, 2);  // her wall
            b.fillStyle = '#4f341f'; b.fillRect(bx + 12, 40, 14, 16); b.fillStyle = '#8fe3dc'; b.fillRect(bx + 14, 42, 10, 12);  // the window
            b.fillStyle = '#1d1b26'; for (let x = bx - 2; x < bx + 42; x += 4) b.fillRect(x, 56, 1, 8); b.fillRect(bx - 2, 56, 44, 1); b.fillRect(bx - 2, 63, 44, 1);  // railings
            for (let x = bx; x < bx + 40; x += 6) { b.fillStyle = '#3f9b3a'; b.fillRect(x, 53, 4, 3); b.fillStyle = '#e0352b'; b.fillRect(x + 1, 52, 2, 2); }  // geraniums
            for (let x = 6; x < W - 4; x += 22) { b.fillStyle = '#2b6b27'; b.fillRect(x, 31, 9, 5); b.fillStyle = ['#e0352b', '#ff7aa8', '#ffd6e4'][x % 3]; b.fillRect(x + 1, 31, 2, 2); b.fillRect(x + 5, 33, 2, 2); }
        } else if (view === 'pepper') {  // 🐝 Old Man Pepper's bee meadow: three hives, clover
            for (let i = 0; i < 140; i++) { b.fillStyle = i % 3 ? '#ffffff' : '#ff7aa8'; b.fillRect(Math.floor(rnd() * W), 34 + Math.floor(rnd() * (H - 34)), 1, 1); }
            [[GX + pw + 24, 60], [GX + pw + 46, 72], [GX + pw + 28, 94]].forEach(([x, y]) => {
                b.fillStyle = '#4f341f'; b.fillRect(x + 1, y + 14, 2, 4); b.fillRect(x + 11, y + 14, 2, 4);
                b.fillStyle = '#f2dc85'; b.fillRect(x, y + 3, 14, 11); b.fillStyle = '#c9971a'; b.fillRect(x, y + 7, 14, 1); b.fillRect(x, y + 10, 14, 1);
                b.fillStyle = '#efe9dc'; b.fillRect(x - 1, y, 16, 3); b.fillStyle = '#1d1b26'; b.fillRect(x + 6, y + 11, 2, 1);
            });
        } else if (view === 'mirela') {  // 🌾 Mirela's wheat strip: tall grass gone gold, flour sacks, her bread cart
            for (let i = 0; i < 220; i++) { b.fillStyle = i % 2 ? '#e1c35a' : '#c9a63e'; b.fillRect(Math.floor(rnd() * W), 34 + Math.floor(rnd() * (H - 34)), 1, 3); }
            const cx = GX + pw + 26;
            [[0, 0], [10, 2], [5, -6]].forEach(([dx, dy]) => { b.fillStyle = '#efe9dc'; b.fillRect(cx + dx, 92 + dy, 9, 10); b.fillStyle = '#c9b8a0'; b.fillRect(cx + dx, 92 + dy, 9, 2); });
            b.fillStyle = '#8f6331'; b.fillRect(cx + 26, 70, 26, 12); b.fillStyle = '#4f341f'; b.fillRect(cx + 28, 82, 5, 5); b.fillRect(cx + 44, 82, 5, 5);  // the cart
            b.fillStyle = '#c49155'; [cx + 28, cx + 35, cx + 42].forEach(x => b.fillRect(x, 66, 6, 4));  // loaves
        } else if (view === 'corvin') {  // ✨ Sir Corvin's shiny patch: a nest in a dead tree, glints in the grass
            const tx = GX + pw + 40;
            b.fillStyle = '#4f341f'; b.fillRect(tx, 36, 5, 70); b.fillRect(tx - 10, 52, 12, 3); b.fillRect(tx + 4, 44, 12, 3);
            b.fillStyle = '#8f6331'; b.fillRect(tx + 6, 38, 12, 6); b.fillStyle = '#c49155'; b.fillRect(tx + 7, 38, 10, 2);  // the nest
            b.fillStyle = '#e8eef2'; b.fillRect(tx + 10, 36, 2, 2); b.fillStyle = '#f5cf3a'; b.fillRect(tx + 13, 36, 2, 2);  // a spoon, a coin
            for (let i = 0; i < 26; i++) { b.fillStyle = i % 2 ? '#f5cf3a' : '#e8eef2'; b.fillRect(Math.floor(rnd() * W), 40 + Math.floor(rnd() * (H - 40)), 1, 1); }
        } else if (view === 'lyuba') {  // 🥕 Nonna Lyuba's kitchen garden: a bench with jars, a pot on a little fire
            const bx = GX + pw + 24;
            b.fillStyle = '#8f6331'; b.fillRect(bx, 70, 34, 4); b.fillRect(bx + 2, 74, 2, 8); b.fillRect(bx + 30, 74, 2, 8);
            [['#e0352b', 2], ['#f07b1d', 9], ['#8e3fb8', 16], ['#86cf5e', 23]].forEach(([c, dx]) => { b.fillStyle = '#e8eef2'; b.fillRect(bx + dx, 62, 5, 8); b.fillStyle = c; b.fillRect(bx + dx, 65, 5, 5); b.fillStyle = '#e0352b'; b.fillRect(bx + dx, 61, 5, 1); });
            b.fillStyle = '#4f341f'; b.fillRect(bx + 8, 104, 12, 3); b.fillStyle = '#f07b1d'; b.fillRect(bx + 10, 101, 8, 3);  // the fire
            b.fillStyle = '#1d1b26'; b.fillRect(bx + 7, 92, 14, 9); b.fillStyle = '#646d7a'; b.fillRect(bx + 7, 92, 14, 1);  // the pot
        } else if (view === 'orchard') {  // long grass, a ladder, a basket of fruit
            for (let i = 0; i < 200; i++) { b.fillStyle = i % 3 ? '#4c9431' : '#7ccc55'; b.fillRect(Math.floor(rnd() * W), 34 + Math.floor(rnd() * (H - 34)), 1, 3); }
            b.fillStyle = '#9a6b3f'; for (let y = 60; y < 120; y += 7) b.fillRect(176, y, 12, 1); b.fillRect(176, 56, 1, 66); b.fillRect(187, 56, 1, 66);
            b.fillStyle = '#b07f45'; b.fillRect(204, 104, 22, 12); b.fillStyle = '#8f6331'; b.fillRect(204, 104, 22, 2);
            [['#e0352b', 207], ['#e8d28a', 212], ['#9e1f17', 217], ['#8e3fb8', 221]].forEach(([c, x]) => { b.fillStyle = c; b.fillRect(x, 101, 4, 4); });
        }
        return bg;
    }
    function sunMoon(h, m) {
        const day = h >= 6 && h < 20, t = day ? ((h - 6) + m / 60) / 14 : (((h + 4) % 24) + m / 60) / 10;
        const x = 8 + t * (W - 16), y = 18 - Math.sin(t * Math.PI) * 13;
        g.fillStyle = day ? '#ffe680' : '#eef2ff';
        g.beginPath(); g.arc(x, y, day ? 5 : 4, 0, Math.PI * 2); g.fill();
        if (!day) { g.fillStyle = sky(h)[0]; g.beginPath(); g.arc(x + 2, y - 1, 3.4, 0, Math.PI * 2); g.fill(); }
    }

    // --- Drawing ---
    const put = (img, x, y) => g.drawImage(img, Math.round(x), Math.round(y));
    function plantSprite(t, p) {
        const stg = stageOf(p);
        const kind = t.look || t.seed;  // a mutation's seed grows like its crop, but looks like the mutation (VARIANT)
        const v = VARIANT[t.variant] || null;
        if (stg === 'ripe') return sprite('ripe_' + kind + (v ? '_' + t.variant : ''), marked(ART['ripe_' + kind], v), v ? v.ripe : {});
        if (stg === 'seed') return sprite('seed', ART.seed);
        const shape = SHAPE[kind] ? '_' + SHAPE[kind] : '', swap = { ...(CROP_LEAF[kind] || {}), ...(v ? v.leaf : {}) };
        const name = stg + '_' + kind + (v ? '_' + t.variant : '');
        if (stg === 'bloom') return sprite(name, ART['bloom' + shape] || ART.bloom, { ...swap, F: (v && v.flower) || FLOWER[kind] || 'y' });
        return sprite(name, ART[stg + shape] || ART[stg], swap);
    }
    // 😊 A plant's mood, drawn small over it: a little heart floats up from a happy one now and then; a sulky one has
    // a small grey cloud over its head
    function moodMark(mood, px, top, sec, moving) {
        if (mood === 'happy') {
            const k = moving ? ((sec * .6 + px * .13) % 4) : 0;
            if (k > 2) return;
            const x = px + TT - 5, y = Math.round(top - 2 - k * 2);
            g.globalAlpha = 1 - k / 2.4;
            g.fillStyle = PAL.m; g.fillRect(x, y, 1, 1); g.fillRect(x + 2, y, 1, 1); g.fillRect(x, y + 1, 3, 1); g.fillRect(x + 1, y + 2, 1, 1);
            g.globalAlpha = 1;
        } else if (mood === 'sulky') {
            const x = px + TT - 7 + (moving && Math.floor(sec) % 2 ? 1 : 0), y = top - 4;
            g.fillStyle = '#9aa3b2'; g.fillRect(x + 1, y, 3, 1); g.fillRect(x, y + 1, 5, 2);
            g.fillStyle = '#6b7484'; g.fillRect(x, y + 2, 5, 1);
            if (moving && Math.floor(sec * 2 + px) % 3 === 0) { g.fillStyle = PAL.u; g.fillRect(x + 2, y + 4, 1, 1); }
        }
    }
    // 🧬 The mutation's little effect, drawn over (or around) its plant
    function variantFx(v, img, x, y, p, sec, moving, night) {
        if (!v) return;
        const stg = stageOf(p), w = img.width, h = img.height, cx = x + w / 2;
        if (v.glow && stg !== 'seed' && (!v.night || night > .3 || stg === 'ripe')) {
            const a = .18 + (moving ? .1 * Math.sin(sec * 2 + x) : 0);
            const grd = g.createRadialGradient(cx, y + h / 2, 1, cx, y + h / 2, Math.max(w, h) * .7);
            grd.addColorStop(0, `rgba(${v.glow},${a + .15})`); grd.addColorStop(1, `rgba(${v.glow},0)`);
            g.fillStyle = grd; g.fillRect(x - 6, y - 6, w + 12, h + 12);
        }
        if (stg !== 'ripe') {  // while growing: a pulsing mark in the mutation's own colour, so it's never mistaken for an ordinary plant
            if (stg === 'seed') return;
            const t = moving ? (Math.sin(sec * 3 + x) + 1) / 2 : 1;
            g.globalAlpha = .5 + .5 * t;
            g.fillStyle = PAL[v.flower] || '#fff6b0';
            g.fillRect(x + w - 4, y, 2, 2); g.fillRect(x + w - 6, y + 2, 1, 1); g.fillRect(x + w - 2, y + 2, 1, 1);
            g.fillStyle = '#fffbe0'; g.fillRect(x + w - 4 + (t > .5 ? 1 : 0), y - 1, 1, 1);
            g.globalAlpha = 1;
            return;
        }
        const P = (c, px, py, pw = 1, ph = 1) => { g.fillStyle = PAL[c] || c; g.fillRect(x + px, y + py, pw, ph); };
        if (v.fx === 'hearts' && moving) { const k = (sec * .8 + x) % 3; P('m', 3, -k * 2, 1, 1); P('m', 5, -k * 2, 1, 1); P('m', 4, -k * 2 + 1, 1, 1); }
        if (v.fx === 'stripes') for (let i = 1; i < w - 1; i += 3) P(v.stripe || 'y', i, Math.floor(h / 2), 1, 2);
        if (v.fx === 'sparkle' && moving && Math.sin(sec * 4 + x) > .6) P('w', (Math.floor(sec * 3) * 5) % w, 2 + (Math.floor(sec * 3) * 3) % (h - 4));
        if (v.fx === 'legs') { P('o', w / 2 - 2, h, 1, 3); P('o', w / 2 + 1, h, 1, 3); if (moving && Math.floor(sec * 2) % 2) P('o', w / 2 + 2, h + 2); }
        if (v.fx === 'wink') { P('k', 6, 2, 1, 1); P('k', 8, 2, 2, 1); P('k', 6, 4, 4, 1); }
        if (v.fx === 'face') { P('k', 5, 3, 1, 1); P('k', 9, 3, 1, 1); P('k', 5, 5, 6, 1); P('k', 6, 6, 4, 1); }
        if (v.fx === 'zz' && moving) { const k = (sec * .7) % 3; P('w', w - 3, -k * 2, 2, 1); P('w', w - 2, -k * 2 + 1); P('w', w - 3, -k * 2 + 2, 2, 1); }
        if (v.fx === 'hat') { P('k', 2, -3, 5, 3); P('k', 1, 0, 7, 1); P('r', 2, -1, 5, 1); }
        if (v.fx === 'twin') put(img, x + 4, y + 1);
        if (v.fx === 'notes' && moving) { const k = (sec * .9 + x) % 4; P('k', w - 4, -k * 2, 1, 3); P('k', w - 5, -k * 2 + 2, 2, 1); P('k', w - 4, -k * 2, 2, 1); }
        if (v.fx === 'smoke' && moving) { const k = (sec * 1.2 + x) % 4; P('n', 3 + (k > 2 ? 1 : 0), 2 - k * 2, 2, 1); P('c', 4, 1 - k * 3, 1, 1); }
        if (v.fx === 'crown') { P('y', 3, 1, 1, 1); P('y', 5, 0, 1, 1); P('y', 7, 1, 1, 1); P('y', 3, 2, 5, 2); P('r', 5, 2); }
        if (v.fx === 'scream') { P('k', 4, 6, 3, 2); P('r', 5, 7); if (moving && Math.floor(sec * 3) % 2) { P('w', -2, 2, 1, 3); P('w', w, 2, 1, 3); } }
    }
    // 🏡 The cottage, drawn in the stages built so far (mainapp/tomato_house.py); scaffolding while one is being built
    function cottage(sec, h, moving, night) {
        const hs = st.house;
        if (!hs) return;
        const n = hs.stage, X = 182, F = 104, R = (x, y, w, hh, c) => { g.fillStyle = c; g.fillRect(x, y, w, hh); };
        const month = new Date().getMonth();
        if (n < 1) {  // a sign on a stake: something is coming
            R(206, F - 22, 2, 22, '#7a5232'); R(197, F - 26, 20, 10, '#c49155'); R(197, F - 26, 20, 1, '#8f6331');
            R(201, F - 23, 12, 1, '#4f341f'); R(203, F - 20, 8, 1, '#4f341f');
        }
        if (n >= 1) {  // foundation, and the mailbox beside it
            R(X - 4, F - 6, 64, 6, '#8e939c'); for (let x = X - 2; x < X + 58; x += 8) R(x, F - 6, 1, 6, '#6d727b'); R(X - 4, F - 6, 64, 1, '#b5bac2');
            R(X - 12, F - 18, 2, 18, '#7a5232'); R(X - 16, F - 24, 10, 7, '#2a6aa3'); R(X - 16, F - 24, 10, 1, '#4aa8e8'); R(X - 7, F - 27, 1, 4, '#e0352b');
        }
        if (n >= 2) {  // walls with a door and two windows (warm light at night)
            R(X, F - 34, 56, 28, '#efe9dc'); R(X, F - 34, 56, 2, '#c49155'); R(X, F - 22, 56, 1, '#c49155'); R(X, F - 34, 2, 28, '#8f6331'); R(X + 54, F - 34, 2, 28, '#8f6331');
            R(X + 23, F - 22, 10, 16, '#7a5232'); R(X + 30, F - 15, 1, 2, '#f5cf3a');
            const lit = night > .1 ? '#ffd36b' : '#9fd3ff';
            [[X + 7, F - 30], [X + 40, F - 30]].forEach(([x, y]) => { R(x, y, 9, 8, '#7a5232'); R(x + 1, y + 1, 7, 6, lit); R(x + 4, y + 1, 1, 6, '#7a5232'); R(x + 1, y + 4, 7, 1, '#7a5232'); });
            if (n >= 5) {  // window boxes on the finished cottage
                [[X + 6, F - 22], [X + 39, F - 22]].forEach(([x, y]) => { R(x, y, 11, 2, '#8f6331'); R(x + 1, y - 1, 2, 1, '#ff7aa8'); R(x + 5, y - 1, 2, 1, '#f5cf3a'); R(x + 8, y - 1, 2, 1, '#ff7aa8'); });
            }
        }
        if (n >= 3) {  // a red roof, the lightning rod Pantaleone didn't approve, and the rain barrel
            for (let i = 0; i < 16; i++) R(X - 4 + i * 2, F - 35 - i, 64 - i * 4, 1, i % 4 === 0 ? '#9e1f17' : '#e0352b');
            R(X + 27, F - 58, 1, 8, '#646d7a'); if (moving && Math.sin(sec * 2.3) > .9) R(X + 26, F - 60, 3, 2, '#fff7a8'); else R(X + 27, F - 59, 1, 1, '#f5cf3a');
            R(X + 60, F - 14, 9, 14, '#6d5a44'); R(X + 60, F - 12, 9, 1, '#3d3a3a'); R(X + 60, F - 5, 9, 1, '#3d3a3a'); R(X + 61, F - 14, 7, 1, '#4aa8e8');
        }
        if (n >= 4) {  // the chimney, and smoke from the kitchen
            R(X + 42, F - 54, 7, 14, '#a8442c'); R(X + 41, F - 55, 9, 2, '#7a2f1f');
            if (moving) for (let i = 0; i < 4; i++) {
                const k = (sec * .5 + i / 4) % 1;
                g.fillStyle = `rgba(230, 230, 235, ${.6 * (1 - k)})`;
                g.beginPath(); g.arc(X + 45 + Math.sin(k * 6 + i) * 3 + k * 6, F - 58 - k * 22, 1.5 + k * 3, 0, Math.PI * 2); g.fill();
            }
        }
        if (n >= 5) {  // the porch, a rocking chair that rocks by itself, and the season on the door
            R(X - 4, F - 3, 64, 3, '#c49155'); R(X - 4, F - 3, 64, 1, '#e8d28a'); R(X + 2, F - 20, 2, 17, '#8f6331'); R(X + 52, F - 20, 2, 17, '#8f6331');
            const rock = moving ? Math.round(Math.sin(sec * 1.6) * 1) : 0;
            R(X + 8 + rock, F - 13, 2, 9, '#7a5232'); R(X + 8 + rock, F - 7, 8, 2, '#7a5232'); R(X + 7, F - 4, 10, 1, '#4f341f');
            if (month === 11 || month === 0) { R(X + 25, F - 20, 6, 6, '#2b6b27'); R(X + 26, F - 19, 4, 4, '#7a5232'); R(X + 27, F - 21, 2, 2, '#e0352b'); }  // a wreath
            else if (month >= 8) { R(X + 35, F - 8, 6, 5, '#f07b1d'); R(X + 37, F - 9, 2, 1, '#2b6b27'); }  // a pumpkin
            else if (month >= 5) { R(X + 36, F - 12, 1, 8, '#3f9b3a'); R(X + 34, F - 15, 5, 4, '#f5cf3a'); R(X + 36, F - 14, 1, 2, '#4f341f'); }  // a sunflower
            else { R(X + 35, F - 7, 2, 2, '#ff7aa8'); R(X + 38, F - 6, 2, 2, '#f7a8c8'); R(X + 36, F - 5, 3, 1, '#3f9b3a'); }  // spring flowers
        }
        if (hs.building) {  // scaffolding over what's going up
            const top = [F - 12, F - 38, F - 54, F - 60, F - 24][Math.min(n, 4)];
            g.fillStyle = '#b07a3e';
            for (let x = X - 6; x <= X + 60; x += 22) g.fillRect(x, top, 2, F - top);
            for (let y = top + 4; y < F; y += 10) g.fillRect(X - 6, y, 68, 1);
            if (moving && Math.sin(sec * 5) > .8) bits.push({ x: X + Math.random() * 56, y: top + Math.random() * 10, vx: (Math.random() - .5) * 10, vy: -8, life: .6, kind: 'spark' });
        }
    }
    function draw(time) {
        const now = new Date(), h = now.getHours(), mi = now.getMinutes(), sec = time / 1000;
        const moving = !calm();
        g.setTransform(S, 0, 0, S, 0, 0);
        g.imageSmoothingEnabled = false;
        g.drawImage(background(h), 0, 0);
        const night = sky(h)[2];
        if (view !== 'forest') {  // (no sky to see under the forest's leaves)
            if (night > .3) STARS.forEach(s => { g.fillStyle = `rgba(255,255,255,${.4 + .5 * Math.abs(Math.sin(sec + s.ph))})`; g.fillRect(s.x, s.y, 1, 1); });
            sunMoon(h, mi);
        }
        // things on the plot, back to front
        const things = [];
        st.tiles.forEach(t => {
            const px = GX + t.x * TT, py = GY + t.y * TT;
            if (t.kind === 'plant') {
                const p = grown(t), img = plantSprite(t, p), v = VARIANT[t.variant] || null;
                const sway = moving && stageOf(p) !== 'seed' && Math.sin(sec * 1.7 + t.x * .9 + t.y) > .55 ? 1 : 0;
                const big = (v && v.scale && stageOf(p) !== 'seed' ? 1 + (v.scale - 1) * Math.min(1, p) : 1) * (TT / T);
                things.push({ y: py + TT, f: () => {
                    const w = Math.round(img.width * big), hh = Math.round(img.height * big);
                    const ix = px + (TT - w) / 2 + sway, iy = py + TT - 3 * (TT / T - 1) - hh;
                    if (v && v.alpha && stageOf(p) === 'ripe') g.globalAlpha = v.alpha;
                    if (big !== 1) g.drawImage(img, Math.round(ix), Math.round(iy), w, hh); else put(img, ix, iy);
                    g.globalAlpha = 1;
                    variantFx(v, img, Math.round(ix), Math.round(iy), p, sec, moving, night);
                    if (stageOf(p) === 'ripe' && moving && Math.sin(sec * 3 + t.x * 2) > .92) { g.fillStyle = '#fff'; g.fillRect(px + 4 + (t.x * 5) % 8, py + 4, 1, 1); }
                    if (stageOf(p) !== 'seed') moodMark(t.mood, px, Math.round(iy), sec, moving);
                } });
            } else {
                // a decoration stands on grass, not on dug soil
                const mossy = view === 'forest';  // in the forest's shade it's moss, not bright lawn
                g.fillStyle = mossy ? '#1f3a22' : '#5aa83a'; g.fillRect(px + 1, py + 1, 14, 14);
                g.fillStyle = mossy ? '#2d5130' : '#6cbb47'; g.fillRect(px + 3, py + 4, 1, 2); g.fillRect(px + 11, py + 9, 1, 2); g.fillRect(px + 6, py + 12, 1, 1);
                const name = t.id === 'pond' && moving && Math.floor(sec) % 2 ? 'pond2' : t.id, img = sprite(name, ART[name] || ART.gnome);
                const ix = px + (16 - img.width) / 2, iy = py + 15 - img.height;
                things.push({ y: py + 16, f: () => {
                    put(img, ix, iy);
                    if (t.id === 'beehive' && moving && night < .5) for (let i = 0; i < 3; i++) {  // bees on their rounds
                        const a = sec * (1.4 + i * .3) + i * 2.1, bx = ix + 7 + Math.cos(a) * (7 + i * 2), by = iy + 3 + Math.sin(a * 1.3) * 4;
                        g.fillStyle = PAL.y; g.fillRect(Math.round(bx), Math.round(by), 2, 1); g.fillStyle = PAL.k; g.fillRect(Math.round(bx) + 1, Math.round(by), 1, 1);
                    }
                    if (t.id === 'birdbath' && night < .3 && Math.floor(sec / 7 + t.x) % 3 !== 0) {  // a robin drops in, now and then
                        put(sprite('robin', ART.robin), ix + 10, iy - 2 - (moving && Math.floor(sec * 2) % 4 === 0 ? 1 : 0));
                    }
                } });
            }
        });
        walkers.forEach(w => {
            if (!ART[w.id]) return;
            const name = w.id === 'gardener_mine' ? mineKey : w.id;  // re-dressed: a new picture, not the cached one
            const walking = moving && w.wait <= 0 && !w.held;
            const body = sprite(name, ART[w.id]), legs = LEGS[w.id][walking ? Math.floor(w.frame) % 2 : 0];
            const leg = sprite(name + '_l' + legs[0], legs), hop = Math.sin((w.hop || 0) * Math.PI) * 5;
            const lift = w.held ? 6 + Math.sin(sec * 9) * 1.5 : 0;  // picked up: off the ground, legs dangling
            things.push({ y: w.held ? 999 : w.y, f: () => {
                g.save();
                const x = Math.round(w.x - 5), y = Math.round(w.y - body.height - leg.height - hop - lift);
                if (w.held) { g.fillStyle = 'rgba(0,0,0,.25)'; g.fillRect(x + 2, Math.round(w.y) - 1, 6, 1); }  // its shadow below
                if (w.flip) { g.translate(x * 2 + 10, 0); g.scale(-1, 1); }
                put(body, x, y); put(leg, x, y + body.height);
                if (w.wave > 0) {  // 👋 a hand up, waving
                    g.fillStyle = PAL.s;
                    const up = Math.floor(sec * 6) % 2;
                    g.fillRect(x + 10, y + body.height - 6 - up, 1, 3);
                    g.fillRect(x + 10 + (up ? 1 : 0), y + body.height - 7 - up, 1, 1);
                }
                g.restore();
            } });
        });
        if (view === 'home') things.push({ y: 104, f: () => cottage(sec, h, moving, sky(h)[2]) });  // the cottage sorts with the walkers
        const fo = st.forest || {};
        if (view === 'forest' && fo.open && !fo.awake) {  // 🐉 asleep under the biggest tree: breathing, dreaming, smoking a little
            const dx = W - 92, dy = H - 30, breathe = moving ? Math.round(Math.sin(sec * 1.3)) : 0;
            things.push({ y: dy + 12, f: () => {
                const img = sprite('dragon_sleep', ART.dragon_sleep);  // (twice the size: it's a big dragon)
                g.drawImage(img, dx, dy - img.height * 2 + 12 - (breathe > 0 ? 1 : 0), img.width * 2, img.height * 2);
                g.font = '6px monospace'; g.fillStyle = 'rgba(220, 235, 255, .75)';
                for (let i = 0; i < 3; i++) {  // z z z
                    const t = ((sec * .4 + i / 3) % 1);
                    g.globalAlpha = 1 - t; g.fillText('z', dx + 4 + i * 3 + t * 6, dy - 20 - t * 14); g.globalAlpha = 1;
                }
                if (moving && Math.sin(sec * .7) > .6) { g.fillStyle = 'rgba(180, 180, 180, .35)'; g.fillRect(dx - 4 - (sec * 6) % 6, dy - 12, 4, 3); }  // a wisp of smoke
                const pips = fo.mood || 0;  // its mood, as little embers over its back
                for (let i = 0; i < (fo.max || 5); i++) { g.fillStyle = i < pips ? '#f07b1d' : 'rgba(255,255,255,.15)'; g.fillRect(dx + 18 + i * 5, dy - img.height * 2 + 6, 3, 3); }
            } });
        }
        things.sort((a, b) => a.y - b.y).forEach(t => t.f());
        // Penafora in the corner, in their hat
        const blink = moving && (sec % 4.2) < .15;
        const bimg = sprite(blink ? 'bulba_blink' : 'bulba', blink ? ART.bulba_blink : ART.bulba);
        put(bimg, bulba.x, bulba.y);
        const hat = HATS[st.hat];
        if (hat) { const himg = sprite(hat, ART[hat]); put(himg, bulba.x + (12 - himg.width) / 2 + 1, bulba.y - himg.height + 1); }
        // selection
        const deco = (sel && (tileAt(sel.x, sel.y) || {}).kind === 'decor' && sel) || (armed && !st.crops[armed] && (st.decor_effect || {})[armed] && hover);
        if (deco) {
            g.fillStyle = 'rgba(255, 236, 140, .18)'; g.strokeStyle = 'rgba(255, 236, 140, .55)';
            for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
                const nx = deco.x + dx, ny = deco.y + dy;
                if ((dx || dy) && nx >= 0 && ny >= 0 && nx < st.cols && ny < st.rows) { g.fillRect(GX + nx * TT, GY + ny * TT, TT, TT); g.strokeRect(GX + nx * TT + .5, GY + ny * TT + .5, TT - 1, TT - 1); }
            }
        }
        [[hover, 'rgba(255,255,255,.55)'], [sel, '#ffe066']].forEach(([s, c]) => {
            if (!s) return; g.strokeStyle = c; g.lineWidth = 1; g.strokeRect(GX + s.x * TT + .5, GY + s.y * TT + .5, TT - 1, TT - 1);
        });
        // little lives: butterflies by day, fireflies and lantern light by night
        if (moving && night < .3) butterflies.forEach(bf => {
            const x = bf.x + Math.sin(sec * .4 + bf.ph) * 40, y = bf.y + Math.sin(sec * 1.3 + bf.ph) * 8, up = Math.sin(sec * 12 + bf.ph) > 0;
            g.fillStyle = '#ff7aa8'; g.fillRect(x - 1, y - (up ? 1 : 0), 1, up ? 2 : 1); g.fillRect(x + 1, y - (up ? 1 : 0), 1, up ? 2 : 1);
            g.fillStyle = '#1d1b26'; g.fillRect(x, y, 1, 1);
        });
        if (night) { g.fillStyle = `rgba(10, 15, 45, ${night})`; g.fillRect(0, 0, W, H); }
        if (night > .1) {
            g.globalCompositeOperation = 'lighter';
            st.tiles.filter(t => t.id === 'fairy_arch').forEach(t => {  // the fairy lights, twinkling
                [[3, 2], [9, 1], [2, 5], [11, 3], [1, 8], [12, 7]].forEach(([lx, ly], i) => {
                    const a = .25 + .35 * Math.abs(Math.sin(sec * 1.7 + i * 1.3)), cx = GX + t.x * TT + 1 + lx, cy = GY + t.y * TT + 4 + ly;
                    const rg = g.createRadialGradient(cx, cy, 0, cx, cy, 5);
                    rg.addColorStop(0, `rgba(255,236,150,${a})`); rg.addColorStop(1, 'rgba(255,236,150,0)');
                    g.fillStyle = rg; g.fillRect(cx - 5, cy - 5, 10, 10);
                });
            });
            st.tiles.filter(t => t.id === 'lantern').forEach(t => {
                const cx = GX + t.x * TT + 8, cy = GY + t.y * TT + 8, rg = g.createRadialGradient(cx, cy, 1, cx, cy, 22);
                rg.addColorStop(0, 'rgba(255,190,90,.55)'); rg.addColorStop(1, 'rgba(255,190,90,0)');
                g.fillStyle = rg; g.fillRect(cx - 22, cy - 22, 44, 44);
            });
            if (moving) flies.forEach(f => {
                const x = (f.x + Math.sin(sec * .3 + f.ph) * 20 + W) % W, y = f.y + Math.cos(sec * .5 + f.ph) * 6, a = .3 + .7 * Math.abs(Math.sin(sec * 2 + f.ph));
                g.fillStyle = `rgba(220, 255, 120, ${a})`; g.fillRect(x, y, 1, 1);
            });
            g.globalCompositeOperation = 'source-over';
        }
        bits.forEach(b => {
            g.fillStyle = b.kind === 'drop' ? '#7cc0ff' : b.kind === 'note' ? '#d7b4ff' : b.kind === 'wisp' ? '#7ef0e6' : b.kind === 'snow' ? '#ffffff' : b.kind === 'heart' ? '#ff6b9a' : '#ffe066';
            if (b.kind === 'heart') { const x = Math.round(b.x), y = Math.round(b.y); g.fillRect(x - 1, y, 1, 1); g.fillRect(x + 1, y, 1, 1); g.fillRect(x - 1, y + 1, 3, 1); g.fillRect(x, y + 2, 1, 1); }
            else if (b.kind === 'note') { g.fillRect(b.x, b.y, 1, 3); g.fillRect(b.x - 1, b.y + 2, 1, 1); } else g.fillRect(b.x, b.y, 1, b.kind === 'drop' ? 2 : 1);
        });
        // speech bubbles, in normal-size text
        g.setTransform(1, 0, 0, 1, 0, 0);
        walkers.forEach(w => { if (w.sayFor > 0) bubble((CALLED[w.id] ? CALLED[w.id] + ': ' : '') + w.say, w.x * S, (w.y - 30) * S); });
        if (bulba.sayFor > 0) bubble(bulba.say, (bulba.x + 6) * S + 60, (bulba.y - 4) * S);
        $('gClock').textContent = `${night > .3 ? '🌙' : h < 7 ? '🌅' : h >= 18 ? '🌇' : '☀️'} ${now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}${st && st.season ? ` · ${st.season.emoji} ${st.season.name}` : ''}`;
    }
    function bubble(text, x, y) {
        g.font = '600 22px system-ui, -apple-system, "Segoe UI", sans-serif';
        const w = Math.min(g.measureText(text).width, 420) + 24, bx = Math.max(6, Math.min(cv.width - w - 6, x - w / 2)), by = Math.max(6, y - 44);
        g.fillStyle = 'rgba(255,255,255,.95)'; g.strokeStyle = '#1d1b26'; g.lineWidth = 3;
        g.beginPath(); g.roundRect(bx, by, w, 40, 10); g.fill(); g.stroke();
        g.fillStyle = '#1d1b26'; g.textBaseline = 'middle'; g.fillText(text, bx + 12, by + 21, 420);
    }

    let last = 0, raf = 0;
    function loop() {
        cancelAnimationFrame(raf);
        const tick = (time) => {
            if (document.hidden) { raf = requestAnimationFrame(tick); return; }
            const dt = Math.min(.1, (time - last) / 1000 || 0);
            if (calm() && time - last < 1000) { raf = requestAnimationFrame(tick); return; }
            last = time;
            if (!calm()) {
                walkers.forEach(w => step(w, dt));
                for (let i = bits.length - 1; i >= 0; i--) { const b = bits[i]; b.x += b.vx * dt; b.y += b.vy * dt; b.vy += 30 * dt; b.life -= dt; if (b.life <= 0) bits.splice(i, 1); }
                if (bulba.sayFor > 0) bulba.sayFor -= dt;
            }
            draw(time);
            if (sel) paintTileLive();
            raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
    }

    // --- Pointing ---
    function at(e) { const r = cv.getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width * W, y: (e.clientY - r.top) / r.height * H }; }
    function cell(p) { const x = Math.floor((p.x - GX) / TT), y = Math.floor((p.y - GY) / TT); return st && x >= 0 && y >= 0 && x < st.cols && y < st.rows ? { x, y } : null; }
    cv.addEventListener('pointermove', (e) => { hover = cell(at(e)); });
    cv.addEventListener('pointerleave', () => { hover = null; });
    // 🤚 Pick a gardener up and put it down somewhere else; on a plant, it works there first. A tap is a pat (hearts).
    const PET = ['Hehe.', '♥', 'Again!', 'That tickles.', '*happy gardening noises*'];
    const walkerAt = p => [...walkers.values()].find(w => Math.abs(w.x - p.x) < 7 && p.y < w.y + 2 && p.y > w.y - 26);
    let drag = null, dragged = false;
    cv.addEventListener('pointerdown', (e) => {
        if (!st) return;
        const p = at(e), w = walkerAt(p);
        if (!w) return;
        drag = { w, x0: p.x, y0: p.y, moved: false };
        cv.setPointerCapture(e.pointerId);
    });
    cv.addEventListener('pointermove', (e) => {
        if (!drag) return;
        const p = at(e);
        if (!drag.moved && Math.hypot(p.x - drag.x0, p.y - drag.y0) < 3) return;
        if (!drag.moved) { drag.moved = true; drag.w.held = true; drag.w.say = sayLine(drag.w, 'drag'); drag.w.sayFor = 1.5; }
        e.preventDefault();
        drag.w.x = Math.max(6, Math.min(W - 6, p.x));
        drag.w.y = Math.max(30, Math.min(H - 2, p.y + 8));  // the feet just under the finger
    });
    function pat(w) {  // hearts, a happy hop and a word
        for (let i = 0; i < 5; i++) bits.push({ x: w.x + (Math.random() - .5) * 8, y: w.y - 22, vx: (Math.random() - .5) * 10, vy: -16 - Math.random() * 10, life: 1.1, kind: 'heart' });
        w.hop = 1;
        w.say = sayLine(w, 'pet'); w.sayFor = 2.6;
    }
    const letGo = () => {
        if (!drag) return;
        const w = drag.w;
        if (!drag.moved) pat(w);  // a tap (mouse or finger): a pat
        if (drag.moved) {
            dragged = true;  // the click that follows is the drop, not a pat
            w.held = false; w.hop = 1;
            const c = cell({ x: w.x, y: w.y - 4 }), t = c && tileAt(c.x, c.y);
            if (t && t.kind === 'plant' && !w.visitor) {  // dropped on a plant: it tends that one first
                w.tx = GX + c.x * TT + TT / 2 + (w.x < GX + c.x * TT + TT / 2 ? -9 : 9); w.ty = GY + c.y * TT + TT - 1;
                w.goal = 'tend'; w.wait = 0;
                w.say = (st.crops[t.seed] || {}).name ? `On it: the ${st.crops[t.seed].name.toLowerCase()}!` : 'On it!'; w.sayFor = 2.4;
            } else { w.wait = 2 + Math.random() * 2; w.say = sayLine(w, 'drop'); w.sayFor = 2; }
        }
        drag = null;
    };
    cv.addEventListener('pointerup', letGo);
    cv.addEventListener('pointercancel', letGo);
    cv.addEventListener('click', (e) => {
        if (!st) return;
        if (dragged) { dragged = false; return; }
        const p = at(e);
        if (p.x < bulba.x + 14 && p.y > bulba.y - 4) { bulba.say = LINES.bulba[Math.floor(Math.random() * LINES.bulba.length)]; bulba.sayFor = 3.5; return; }
        if (walkerAt(p)) return;  // patted already, when the pointer came up
        sel = cell(p);
        if (armed && sel && !tileAt(sel.x, sel.y) && st.basket[armed]) { putDown(armed, sel); return; }
        paintTile();
    });

    // --- From the basket to the soil: drag an item onto a patch, or tap it (armed) and then a patch ---
    let armed = null;
    async function putDown(id, c) {
        if (!c || tileAt(c.x, c.y)) { if (window.NADialog && c) NADialog.alert('Something is already there. Pick a free patch.'); return; }
        try {
            take(await call({ action: st.crops[id] ? 'plant' : 'place', x: c.x, y: c.y, area: view, id }));
            sel = c; armed = null; burstAt(c); paintSide(); paintTile();
        } catch (err) { if (window.NADialog) NADialog.alert(err.message); }
    }
    $('gBasket').addEventListener('click', (e) => {
        const b = e.target.closest('[data-item]');
        if (!b) return;
        armed = armed === b.dataset.item ? null : b.dataset.item;
        paintSide();
    });
    $('gBasket').addEventListener('dragstart', (e) => {
        const b = e.target.closest('[data-item]');
        if (!b) return;
        e.dataTransfer.setData('text/plain', b.dataset.item);
        e.dataTransfer.effectAllowed = 'move';
    });
    cv.addEventListener('dragover', (e) => { e.preventDefault(); hover = cell(at(e)); });
    cv.addEventListener('drop', (e) => {
        e.preventDefault();
        const id = e.dataTransfer.getData('text/plain');
        if (id && st && st.basket[id]) putDown(id, cell(at(e)));
    });

    // 🧑‍🌾 The gardener maker: their own gardener's name and clothes, with a live picture
    const MAKER_PARTS = [['hat', '🎩 Hat'], ['hat_color', 'Hat colour'], ['hair', '💇 Hair'], ['hair_color', 'Hair colour'],
        ['skin', 'Skin'], ['shirt', '👕 Shirt'], ['pants', '👖 Trousers']];
    const WORD = { none: 'None', straw: 'Straw hat', cap: 'Cap', beanie: 'Beanie', flower: 'A flower', bow: 'A bow',
        short: 'Short', long: 'Long', bun: 'Bun', spiky: 'Spiky', bald: 'None' };
    function openMaker() {
        let look = { ...st.me };
        const box = document.createElement('div');
        box.className = 'g-maker-wrap';
        const paint = () => {
            box.innerHTML = `<div class="g-maker" role="dialog" aria-label="Dress up your gardener">
                <div class="g-maker-top"><canvas id="gMakerPic" width="10" height="20"></canvas>
                    <label>Name <input type="text" id="gMakerName" maxlength="24" placeholder="Your little gardener" value="${esc(look.name || '')}"></label></div>
                ${MAKER_PARTS.map(([k, label]) => `<div class="g-maker-row"><span>${label}</span><div>${st.me_options[k].map(v => PAL[v] && !WORD[v]
                    ? `<button type="button" class="g-swatch${look[k] === v ? ' on' : ''}" data-part="${k}" data-val="${v}" style="background:${PAL[v]}" aria-label="${k} ${v}"></button>`
                    : `<button type="button" class="g-chip${look[k] === v ? ' on' : ''}" data-part="${k}" data-val="${v}">${WORD[v] || v}</button>`).join('')}</div></div>`).join('')}
                <p class="muted g-small">Tomatoes grow 15% faster while it's at work. It's yours from the start.</p>
                <div class="g-maker-btns"><button type="button" class="na-btn" data-maker-close>Cancel</button>
                    <button type="button" class="na-btn na-primary" data-maker-save>Save</button></div></div>`;
            const pc = box.querySelector('#gMakerPic'), art = mineArt(look), legs = mineLegs(look)[0], rows = [...art, ...legs];
            pc.width = Math.max(...rows.map(r => r.length)); pc.height = rows.length;
            const cx = pc.getContext('2d');
            rows.forEach((r, y) => [...r].forEach((ch, x) => { if (PAL[ch]) { cx.fillStyle = PAL[ch]; cx.fillRect(x, y, 1, 1); } }));
        };
        box.addEventListener('click', async (e) => {
            const b = e.target.closest('[data-part]');
            if (b) { look = { ...look, name: box.querySelector('#gMakerName').value, [b.dataset.part]: b.dataset.val }; paint(); return; }
            if (e.target.closest('[data-maker-close]') || e.target === box) { box.remove(); return; }
            if (e.target.closest('[data-maker-save]')) {
                look.name = box.querySelector('#gMakerName').value;
                try { take(await call({ action: 'me_look', look })); box.remove(); paintSide(); }
                catch (err) { if (window.NADialog) NADialog.alert(err.message); }
            }
        });
        paint();
        document.body.append(box);
    }
    const makerStyle = document.createElement('style');
    makerStyle.textContent = `
        .g-maker-wrap { position: fixed; inset: 0; background: rgba(0,0,0,.55); display: grid; place-items: center; z-index: 60; padding: 16px; }
        .g-maker { background: #1b1f2e; border: 1px solid rgba(255,255,255,.12); border-radius: 16px; padding: 16px; width: min(420px, 100%);
            max-height: 90vh; overflow: auto; color: #eef; }
        .g-maker-top { display: flex; gap: 14px; align-items: center; margin-bottom: 8px; }
        .g-maker-top canvas { width: 60px; height: auto; image-rendering: pixelated; background: #2b3a2a; border-radius: 10px; padding: 6px; }
        .g-maker-top label { display: flex; flex-direction: column; gap: 4px; flex: 1; font-size: 13px; }
        .g-maker-top input { background: #0d1019; color: inherit; border: 1px solid rgba(255,255,255,.15); border-radius: 8px; padding: 6px 8px; }
        .g-maker-row { display: grid; grid-template-columns: 92px 1fr; gap: 8px; align-items: center; margin: 6px 0; font-size: 13px; }
        .g-maker-row > div { display: flex; flex-wrap: wrap; gap: 5px; }
        .g-swatch { width: 22px; height: 22px; border-radius: 99px; border: 2px solid rgba(255,255,255,.15); cursor: pointer; padding: 0; }
        .g-swatch.on { border-color: #fff; box-shadow: 0 0 0 2px #8b5cf6; }
        .g-chip { background: none; color: inherit; border: 1px solid rgba(255,255,255,.18); border-radius: 99px; padding: 3px 9px; cursor: pointer; font-size: 12px; }
        .g-chip.on { background: rgba(139,92,246,.3); border-color: #8b5cf6; }
        .g-maker-btns { display: flex; justify-content: flex-end; gap: 8px; margin-top: 10px; }`;
    document.head.append(makerStyle);

    // a finger on a gardener picks it up instead of scrolling the page
    cv.addEventListener('touchstart', (e) => { const t = e.touches[0]; if (t && st && walkerAt(at(t))) e.preventDefault(); }, { passive: false });

    // Gardeners: three at work, the others in the shed
    $('gGardeners').addEventListener('click', async (e) => {
        if (e.target.closest('[data-maker]')) { openMaker(); return; }
        const b = e.target.closest('[data-crew]');
        if (!b) return;
        b.disabled = true;
        try { take(await call({ action: 'crew', id: b.dataset.crew, on: !!b.dataset.on, area: view })); paintSide(); }
        catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });

    // --- The side panel ---
    const prizeOf = (id) => (st.prizes[id] || { name: id, emoji: '❔' });
    // ❤️ Friendship, drawn the same everywhere (the neighbours, the fair's judges): one heart for each, out of ten
    const heartsRow = (n, max = 10) => `<span class="g-hrow">${'<i class="on">♥</i>'.repeat(Math.max(0, Math.min(n, max)))}${'<i>♥</i>'.repeat(Math.max(0, max - n))}</span>`;
    const prizePic = (id, size = 22) => prizeOf(id).img ? `<img class="g-pi" src="${esc(prizeOf(id).img)}" width="${size}" height="${size}" alt="">` : prizeOf(id).emoji;
    // 🌱 Who a crop likes (and can't stand) beside it, for the tile panel
    function pals(seed) {
        const b = (st.crops[seed] || {}).base || seed, of = list => (list || []).filter(p => p.includes(b)).map(p => p[0] === b ? p[1] : p[0]);
        const good = of(st.companions), bad = of(st.rivals), nm = k => esc((st.crops[k] || {}).name || k).toLowerCase();
        return (good.length ? `<span class="g-small">Likes growing beside ${good.map(k => `${cropImg(k, 14)} ${nm(k)}`).join(', ')}.</span> ` : '')
            + (bad.length ? `<span class="g-small">Can't stand ${bad.map(k => `${cropImg(k, 14)} ${nm(k)}`).join(', ')}.</span> ` : '');
    }
    const inSeason = (k) => !!(st.season && (st.season.crops || []).includes((st.crops[k] || {}).base || k));
    let tileKey = '';
    function paintTile() {
        const box = $('gTile');
        tileKey = '';
        if (!sel) { box.innerHTML = '<p class="muted">Tap a patch of soil to plant something, or a plant to see how it\'s doing.</p>'; return; }
        const t = tileAt(sel.x, sel.y);
        if (!t) {
            const only = curArea().only || [], fits = (k) => !only.length || only.includes(k) || only.includes(st.crops[k].base);
            const shade = view === 'forest', seeds = Object.keys(st.basket).filter(k => st.crops[k] && !!st.crops[k].mushroom === shade && fits(k)), decor = Object.keys(st.basket).filter(k => !st.crops[k]);
            box.innerHTML = `<h3>An empty patch</h3>${curArea().about ? `<p class="muted g-small">${face(curArea().owner, '', 16)} ${esc(curArea().about)}</p>` : ''}${seeds.length ? `<div class="g-small muted">Plant</div><div class="g-row">${seeds.map(k =>
                `<button type="button" class="na-btn" data-do="plant" data-id="${k}"${inSeason(k) ? ` title="In season: grows ${Math.round(st.season.grow * 100)}% faster"` : ''}>${cropImg(k)} ${esc(st.crops[k].name)} ×${st.basket[k]}${inSeason(k) ? ` <span class="g-season">${st.season.emoji}</span>` : ''}</button>`).join('')}</div>
                ${seeds.some(inSeason) ? `<p class="muted g-small">${st.season.emoji} In season this ${esc(st.season.name)}: grows ${Math.round(st.season.grow * 100)}% faster, and orders for it pay more.</p>` : ''}` : ''}
                ${decor.length ? `<div class="g-small muted">Place</div><div class="g-row">${decor.map(k =>
                `<button type="button" class="na-btn" data-do="place" data-id="${k}" title="${esc((st.decor_effect || {})[k] || '')}">${prizePic(k)} ${esc(prizeOf(k).name)}</button>`).join('')}</div>
                <p class="muted g-small">A decoration helps the 8 patches around it.</p>` : ''}
                ${!seeds.length && !decor.length ? (shade ? '<p class="muted">No spores in the basket. Search the forest floor (🍄 The gloomy forest, below) once a day.</p>' : only.length ? '<p class="muted">Nothing in the basket grows here yet.</p>' : '<p class="muted">Your basket is empty. The Sauce-o-Matic gives out seeds and decorations.</p>') : ''}`;
            return;
        }
        if (t.kind === 'decor') {
            const eff = (st.decor_effect || {})[t.id];
            box.innerHTML = `<h3>${prizePic(t.id, 28)} ${esc(prizeOf(t.id).name)}</h3>${eff ? `<p class="g-small">${esc(eff)}</p><p class="muted g-small">It helps the 8 patches around it (lit up in the garden).</p>` : ''}<div class="g-row">
                <button type="button" class="na-btn" data-do="remove">Back to the basket</button></div>`;
            return;
        }
        box.innerHTML = `<h3>${cropImg(t.seed, 22)} ${esc(t.name)}${inSeason(t.seed) ? ` <span class="g-season" title="In season: grows faster">${st.season.emoji}</span>` : ''}</h3>${t.variant ? `<p class="muted g-small">A mutation's seed: it comes out as itself
            ${Math.round(st.keep[st.almanac.find(a => a.id === t.variant)?.rare ? 'rare' : 'common'] * 100)}% of the time (with its seed back), otherwise as an ordinary ${esc(prizeOf(st.crops[t.seed].base).name.replace(/ seeds$/, '').toLowerCase())}.</p>` : ''}
            ${(t.near || []).length ? `<div class="g-near"><span class="muted g-small">Helped by</span>${t.near.map(d => `<span class="g-chip" title="${esc((st.decor_effect || {})[d] || '')}">${prizePic(d, 18)} ${esc(prizeOf(d).name)}</span>`).join('')}</div>` : ''}
            ${t.mood ? `<p class="g-small g-mood ${t.mood}">${(st.moods || {})[t.mood] || ''} <b>${t.mood === 'happy' ? 'Happy' : t.mood === 'sulky' ? 'Sulky' : 'Content'}</b>${(t.mood_why || []).length ? ': ' + esc(t.mood_why.join('; ')) + '.' : '.'}
                <span class="muted">${t.mood === 'happy' ? `A happy plant gives +${st.mood_effect.compost} compost and sometimes a second crop.` : t.mood === 'sulky' ? `A sulky one gives ${st.mood_effect.compost} less compost.` : 'Good neighbours, fresh water and company make plants happy.'}</span></p>` : ''}
            ${pals(t.seed) ? `<p class="g-small g-pals">${pals(t.seed)}</p>` : ''}
            ${(t.flowers || []).length ? `<div class="g-near"><span class="muted g-small">Flowers beside it</span>${t.flowers.map(f => `<span class="g-chip" title="${f === 'seed_marigold' ? 'Pollinates (mutations a little likelier) and keeps the pests off (a chance of a second crop)' : 'Pollinates: mutations a little likelier'}">${cropImg(f, 18)} ${esc(st.crops[f].name)}</span>`).join('')}</div>` : ''}<div id="gLive"></div>`;
        paintTileLive();
    }
    function paintTileLive() {
        const t = sel && tileAt(sel.x, sel.y), live = $('gLive');
        if (!t || t.kind !== 'plant' || !live) return;
        const p = grown(t), stg = stageOf(p), key = `${stg}|${Math.floor(p * 1000)}`;
        if (key === tileKey) return;
        tileKey = key;
        const left = (1 - p) / t.rate, yieldN = st.crops[t.seed].compost + (here().some(x => x.id === 'gardener_frog') ? 1 : 0);
        live.innerHTML = `<div>${STAGE_WORD[stg]} · ${Math.floor(p * 100)}%</div><div class="g-bar"><i style="width:${(p * 100).toFixed(1)}%"></i></div>
            <div class="g-small muted">${stg === 'ripe' ? 'Ready to pick.' : `Ripe in about ${dur(left)}, sooner while you chat.`}</div>
            <div class="g-row">${stg === 'ripe' ? `<button type="button" class="na-btn na-primary" data-do="harvest">🧺 Harvest: ♻ +${yieldN} compost</button>` : ''}
            <button type="button" class="na-btn" data-do="dig">Dig it up</button></div>`;
    }
    $('gTile').addEventListener('click', async (e) => {
        const b = e.target.closest('[data-do]');
        if (!b || !sel) return;
        const action = b.dataset.do;
        if (action === 'dig' && window.NADialog && !await NADialog.confirm('Dig it up? The seed is lost.', { title: 'Dig it up', ok: 'Dig it up', danger: true })) return;
        b.disabled = true;
        try {
            take(await call({ action, x: sel.x, y: sel.y, area: view, id: b.dataset.id || undefined }));
            if (action === 'harvest') burstAt(sel);
            paintTile();
        } catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });
    function burstAt(c) {
        for (let i = 0; i < 14; i++) bits.push({ x: GX + c.x * TT + TT / 2, y: GY + c.y * TT + 6, vx: (Math.random() - .5) * 30, vy: -15 - Math.random() * 20, life: 1, kind: 'spark' });
    }
    let gardPick = '';
    $('gGardeners')?.addEventListener('click', (e) => {
        const c = e.target.closest('[data-gpick]');
        if (!c) return;
        gardPick = gardPick === c.dataset.gpick ? '' : c.dataset.gpick;
        paintSide();
    });
    function paintSide() {
        $('gCompost').textContent = `♻ ${st.compost} compost`;
        const items = Object.entries(st.basket);
        $('gBasket').innerHTML = items.length ? `<div class="g-basket">${items.map(([k, n]) => `<button type="button" class="g-bitem${armed === k ? ' armed' : ''}"
                draggable="true" data-item="${k}" title="Drag it onto a patch, or tap it and then a patch">
                <span class="e" title="${esc((st.decor_effect || {})[k] || '')}">${st.crops[k] ? `<img class="g-ci g-packet" src="/static/img/tomato/seeds/${esc(k)}.png" width="20" height="26" alt="">` : prizePic(k, 26)}</span><span>${esc(st.prizes[k] ? prizeOf(k).name : st.crops[k] ? st.crops[k].name + ' seeds' : k)}</span><b>×${n}</b></button>`).join('')}</div>`
            : '<p class="muted g-small">Empty. Seeds and decorations come from the Sauce-o-Matic.</p>';
        $('gBasket').insertAdjacentHTML('beforeend', `<p class="muted g-small">${items.length ? (armed ? `Now tap a free patch for the ${esc(prizeOf(armed).name.toLowerCase())}. ` : 'Drag a seed or a decoration onto a patch, or tap it and then a patch. ') : ''}Each tomato you throw at a chat or Penafora waters every plant: ${Math.round(st.water / 60)} minutes of growth.</p>`);
        // 🛖 The shed: who's at work in this place as a row of faces, who's resting inside the shed, who works elsewhere;
        // tap one for what they do (each gardener helps only the place they work in)
        const shed = st.shed || [], crewHere = here();
        const place = (st.areas || []).find(a => a.id === view) || { name: 'The cottage garden', emoji: '🏡' };
        const elsewhere = (st.areas || []).filter(a => a.id !== view && ((st.crews || {})[a.id] || []).length)
            .map(a => `${a.emoji} ${esc(a.name)}: ${st.crews[a.id].map(x => esc(prizeOf(x.id).name)).join(', ')}`);
        const everyone = [...crewHere.map(x => ({ ...x, on: true })), ...shed.map(x => ({ ...x, on: false }))];
        if (!everyone.some(x => x.id === gardPick)) gardPick = '';
        const chip = (x) => `<button type="button" class="g-gchip${x.on ? '' : ' resting'}${gardPick === x.id ? ' on' : ''}" data-gpick="${x.id}"
            title="${esc(prizeOf(x.id).name)}" aria-pressed="${gardPick === x.id}"><span class="e">${gardenerImg(x.id)}</span><small>${esc(prizeOf(x.id).name.replace(/^(your|the|a|mr\.|sir) /i, '').split(/[ ,]/)[0])}</small></button>`;
        const pick = everyone.find(x => x.id === gardPick), full = crewHere.length >= st.crew_max;
        $('gGardeners').innerHTML = everyone.length || elsewhere.length
            ? `<div class="g-crewrow"><small class="muted" title="Each gardener helps only the place they work in, one place at a time.">${place.emoji} ${esc(place.name)} · at work ${crewHere.length} of ${st.crew_max}</small><div>${crewHere.map(x => chip({ ...x, on: true })).join('') || '<span class="muted g-small">Nobody works here yet: bring someone from the shed.</span>'}</div></div>
               ${elsewhere.length ? `<p class="muted g-small">🗺️ Working elsewhere<br>${elsewhere.join('<br>')}</p>` : ''}
               <div class="g-shedhouse" aria-label="The shed"><div class="g-shedroof"></div><div class="g-shedwall">${shed.length ? shed.map(x => chip({ ...x, on: false })).join('') : '<span class="g-shedempty">empty</span>'}</div></div>
               ${pick ? `<div class="g-gpick"><b>${gardenerImg(pick.id, 20)} ${esc(prizeOf(pick.id).name)}</b><span class="muted">${esc(pick.about)}</span>
                 <div><button type="button" class="na-btn g-crew" data-crew="${pick.id}" data-on="${pick.on ? '' : '1'}" ${!pick.on && full ? 'disabled' : ''}>${pick.on ? '🛖 Send to the shed' : `🌱 Bring to work here`}</button>
                 ${pick.id === 'gardener_mine' ? '<button type="button" class="na-btn g-crew" data-maker="1">✏️ Dress up</button>' : ''}</div>
                 ${!pick.on && full ? '<small class="muted">The crew here is full: send one to the shed first.</small>' : ''}</div>`
                : '<p class="muted g-small">Tap someone to see what they do.</p>'}`
            : '<p class="muted g-small">None yet. Gardeners are the Sauce-o-Matic\'s legendaries: each one moves in and helps.</p>';
        $('gLog').innerHTML = st.log.length ? st.log.map(l => `<li>${esc(l.text)} <span class="muted">${new Date(l.at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span></li>`).join('')
            : '<li class="muted">Nothing yet.</li>';
        paintBoard();
        paintCottage();
        paintKitchen();
        paintVillage();
        paintForest();
        paintLab();
        paintTales();
        paintCrafts();
        paintFair();
        paintBadges();
        if (sel) paintTile();
    }
    // 🏡 The cottage: the stage being built, its builder's order, the last scene between Il Dattore and Pantaleone
    const WHO = { 'Il Dattore': '🔬', 'Pantaleone': '💰' };
    // 🏘️ The village's own portraits (static/img/tomato/people, drawn by `manage.py gardener_portraits` from the sprites
    // above): a face in place of the emoji wherever a neighbour or the cottage's visitors appear
    const FACES = new Set(['rosa', 'pepper', 'mirela', 'corvin', 'lyuba', 'dattore', 'pantaleone']);
    const FACE_OF = { 'Il Dattore': 'dattore', 'Pantaleone': 'pantaleone' };
    const face = (who, emoji, size = 32) => FACES.has(who)
        ? `<img class="g-face" src="/static/img/tomato/people/${who}.png" width="${size}" height="${size}" alt="">` : esc(emoji || '');
    function paintCottage() {
        const hs = st.house, box = $('gCottage');
        if (!hs || !box) return;
        // One line for the progress (the stage names are in the tooltips), then only the next thing to do
        const dots = hs.stages.map((s, i) => `<i class="${i < hs.stage ? 'done' : i === hs.stage ? 'now' : ''}" title="${esc(s.emoji + ' ' + s.name + ': ' + s.about)}"></i>`).join('');
        const c = hs.current;
        const head = `<div class="g-progress"><span class="g-dots">${dots}</span>
            <span>${c ? `Stage ${hs.stage + 1} of ${hs.stages.length} · <b>${c.emoji} ${esc(c.name)}</b>` : '<b>All built</b>'}</span></div>`;
        let body = '';
        if (!c) body = `<p>${esc(hs.builder)} has built everything: the cottage, the field, the greenhouse, the mill and the orchard. ${esc(hs.banker)} is still reading the receipts.</p>`;
        else if (hs.building) body = `<p class="g-next">🔨 ${esc(hs.builder)} is building. Ready in about <b>${dur(hs.building)}</b>.</p>`;
        else {
            const missing = c.needs.some(x => x.have < x.n) || (c.mutations && c.found < c.mutations);
            const chips = c.needs.map(x => `<span class="g-chip${x.have >= x.n ? ' full' : ''}">${cropImg(x.seed)} ${x.have}/${x.n}</span>`).join('')
                + (c.mutations ? `<span class="g-chip${c.found >= c.mutations ? ' full' : ''}" title="Different mutations found">🧬 ${Math.min(c.found, c.mutations)}/${c.mutations}</span>` : '')
                + (c.extra || []).map(x => `<span class="g-chip" title="From the kitchen, the vase, the neighbours or the fair">${esc(x)}</span>`).join('');
            const canGive = c.needs.some(x => x.have < x.n && (st.shelf || {})[x.seed]);
            body = missing
                ? `<div class="g-next"><span>1. Give him:</span> ${chips}
                    ${c.needs.length ? `<button type="button" class="na-btn${canGive ? ' na-primary' : ''}" data-give="house" ${canGive ? '' : 'disabled'}
                       title="${canGive ? 'From your shelf' : 'Harvest these first: they land on the shelf'}">🧺 Give</button>` : ''}</div>
                   <p class="muted g-small">2. Then build it for ♻ ${c.compost} compost (about ${c.hours} h).</p>`
                : `<div class="g-next"><span>${chips}</span>
                    <button type="button" class="na-btn${hs.ready ? ' na-primary' : ''}" data-build ${hs.ready ? '' : 'disabled'}>🔨 Build it: ♻ ${c.compost}</button>
                    ${hs.ready ? '' : `<span class="muted g-small">${esc(hs.why)}</span>`}</div>`;
            body += `<p class="muted g-small">Unlocks ${esc(c.about)}${c.budget_left ? ` · 💰 within ${dur(c.budget_left)}: ${esc(hs.banker)} tips 🍅 100` : ''}</p>`;
        }
        const sc = hs.scene || {}, lines = sc.lines || [];
        let seen = null;
        try { seen = localStorage.getItem('na-cottage-scene'); } catch (e) { /* private window */ }
        const fresh = lines.length && String(sc.at) !== seen;
        box.innerHTML = `${head}${body}
            ${lines.length ? `<details class="g-scene"${fresh ? ' open' : ''}><summary>💬 ${esc(hs.builder)} and ${esc(hs.banker)}${fresh ? ' <span class="g-new">new</span>' : ''}</summary>
                <div>${lines.map(l => `<p><span class="who">${FACE_OF[l.who] ? face(FACE_OF[l.who], '', 22) : WHO[l.who] || '🗨️'} ${esc(l.who)}</span> ${esc(l.text)}</p>`).join('')}</div></details>` : ''}`;
        const d = box.querySelector('.g-scene');
        if (d) d.addEventListener('toggle', () => { try { localStorage.setItem('na-cottage-scene', String(sc.at)); } catch (e) { /* this page only */ } });
    }
    // 🧺 handing crops over from the shelf (to the cottage or to an order)
    document.addEventListener('click', async (e) => {
        const b = e.target.closest('[data-give]');
        if (!b) return;
        b.disabled = true;
        try { take(await call({ action: 'give', to: b.dataset.give })); } catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });
    $('gCottage') && $('gCottage').addEventListener('click', async (e) => {
        const b = e.target.closest('[data-build]');
        if (!b) return;
        b.disabled = true;
        try { take(await call({ action: 'build' })); } catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });
    // 🍲 The kitchen (mainapp/tomato_kitchen.py): crops from the shelf into the pot, the pantry, the recipe book
    const potPick = {};
    function paintKitchen() {
        const box = $('gKitchen'), k = st.kitchen;
        if (!box || !k) return;
        const cropIcon = (seed) => cropImg(seed, 22);
        $('gBoosts').textContent = (k.boosts || []).map(b => ({ compost: `🍞 +${b.n} compost a harvest`, luck: `🍰 mutations ×${b.n}`,
            water: `🥫 watering ×${b.n}` })[b.kind] + ` · ${dur(b.left)}`).join(' · ');
        if (!k.open) {
            box.innerHTML = '<p class="muted g-small">Opens when the cottage gets its chimney and kitchen (stage 4). Then: two to four crops in the pot, and a dish comes out. Some recipes are secret.</p>';
            return;
        }
        let html = '';
        if (k.pot) {
            html += k.pot.left > 0
                ? `<div class="g-pot cooking"><span class="e">🍲</span><div><b>Cooking:</b> ${esc(k.pot.what)}<small class="muted">Ready in ${dur(k.pot.left)}.</small></div></div>`
                : `<div class="g-pot ready"><span class="e">🍲</span><div><b>Ready!</b> ${esc(k.pot.what)}</div><button type="button" class="na-btn na-primary" data-kitchen="collect">Take it out</button></div>`;
        } else {
            const shelf = Object.entries(st.shelf || {});
            Object.keys(potPick).forEach(s => { if (!(st.shelf || {})[s]) delete potPick[s]; });
            const total = Object.values(potPick).reduce((a, b) => a + b, 0);
            html += shelf.length ? `<p class="muted g-small">Put ${k.min} to ${k.max} crops from the shelf in the pot (${k.minutes} minutes each). Known recipes are in the book; others are for finding.</p>
                ${k.mill && (st.shelf || {}).seed_wheat >= k.grind ? `<p><button type="button" class="na-btn" data-kitchen="grind">⚙️ Grind ${k.grind} wheat into a bag of flour</button></p>` : ''}
                <div class="g-potpick">${shelf.map(([s, n]) => `<div class="g-potrow"><span class="e">${cropIcon(s)}</span><span>${esc(prizeOf(s).name.replace(/ seeds$/, ''))} <small class="muted">(${n}${(k.fine || {})[s] ? `, ✨ ${k.fine[s]} fine` : ''})</small></span>
                    <button type="button" class="na-btn" data-pot="${s}" data-d="-1" ${potPick[s] ? '' : 'disabled'}>−</button><b>${potPick[s] || 0}</b>
                    <button type="button" class="na-btn" data-pot="${s}" data-d="1" ${(potPick[s] || 0) < n && total < k.max ? '' : 'disabled'}>+</button></div>`).join('')}</div>
                <button type="button" class="na-btn na-primary" data-kitchen="cook" ${total >= k.min && total <= k.max ? '' : 'disabled'}>🍲 Cook (${total})</button>`
                : '<p class="muted g-small">The shelf is empty: harvest something first.</p>';
        }
        html += (k.pantry || []).length ? `<h3 class="g-sub">Pantry</h3><div class="g-pantry">${k.pantry.map(d => `<div class="g-dish"><span class="e">${d.emoji}</span>
                <div><b>${esc(d.name)}</b> ×${d.n}${d.fine ? ` <span class="g-fine" title="Made with mutated crops: eaten, it does half as much again; at the fair, it scores higher">✨ ${d.fine} fine</span>` : ''}<small class="muted">Eat: ${esc(d.boost)}. Or give it to a dish order.</small></div>
                <button type="button" class="na-btn" data-kitchen="eat" data-id="${d.id}">Eat</button></div>`).join('')}</div>` : '';
        const found = (k.book || []).filter(r => r.known).length;
        html += `<details class="g-book"><summary>📖 Recipe book (${found} of ${(k.book || []).length})</summary>
            ${(k.book || []).map(r => `<div class="g-recipe${r.known ? '' : ' unknown'}${r.hinted ? ' hinted' : ''}"><span class="e">${r.emoji}</span><div><b>${esc(r.name)}</b>${r.hinted ? ' <small class="g-fine">told by a neighbour</small>' : ''}
                <small class="muted">${esc(r.needs)}${r.boost ? ' · ' + esc(r.boost) : ''}${r.cooked ? ` · cooked ${r.cooked}×` : ''}</small></div></div>`).join('')}</details>`;
        box.innerHTML = html;
    }
    $('gKitchen')?.addEventListener('click', async (e) => {
        const p = e.target.closest('[data-pot]');
        if (p) { potPick[p.dataset.pot] = Math.max(0, (potPick[p.dataset.pot] || 0) + Number(p.dataset.d)); paintKitchen(); return; }
        const b = e.target.closest('[data-kitchen]');
        if (!b) return;
        b.disabled = true;
        const body = { action: b.dataset.kitchen };
        if (body.action === 'cook') body.needs = Object.fromEntries(Object.entries(potPick).filter(([, n]) => n > 0));
        if (body.action === 'eat') body.id = b.dataset.id;
        if (body.action === 'grind') body.n = 1;
        if (body.action === 'collect' && (st.kitchen || {}).pot) {  // 🥄 stir it out
            const hits = await timingGame({ title: 'Stir the pot', icon: '🥄', verb: 'Stir!', theme: 'cook',
                hint: 'Stir while the spoon is in the gold. All three in time, and the dish comes out fine.' });
            if (hits !== null) body.stir = hits;
        }
        try {
            take(await call(body));
            if (body.action === 'cook') Object.keys(potPick).forEach(s => delete potPick[s]);
        } catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });

    // 🎯 A little timing game (stirring the pot, tying a bouquet's ribbon): a marker sweeps a track, and a tap while it's
    // in the golden zone counts. Three rounds, each a little faster with a smaller zone. Resolves to the hits, or null
    // when skipped (then it's done the ordinary way).
    function timingGame({ title, hint, icon, verb, rounds = 3, theme = '' }) {
        return new Promise((resolve) => {
            const back = document.createElement('div');
            back.className = 'g-mini-back';
            back.innerHTML = `<div class="g-mini ${theme}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
                <b>${esc(title)}</b><small class="muted">${esc(hint)}</small>
                <div class="g-mini-dots">${Array.from({ length: rounds }, () => '<i></i>').join('')}</div>
                <div class="g-mini-track"><span class="g-mini-zone"></span><span class="g-mini-mark">${icon}</span></div>
                <div class="g-mini-say" aria-live="polite">&nbsp;</div>
                <div class="g-mini-btns"><button type="button" class="na-btn" data-mini-skip>Skip</button>
                    <button type="button" class="na-btn na-primary" data-mini-go>${esc(verb)}</button></div></div>`;
            document.body.append(back);
            const track = back.querySelector('.g-mini-track'), zone = back.querySelector('.g-mini-zone'), mark = back.querySelector('.g-mini-mark');
            const dots = [...back.querySelectorAll('.g-mini-dots i')], say = back.querySelector('.g-mini-say');
            let round = 0, hits = 0, pos = 0, dir = 1, z0 = 0, z1 = 0, speed = 0, last = performance.now(), raf = 0, waiting = false, over = false;
            const setRound = () => {
                const width = Math.max(.12, .26 - round * .06);
                z0 = .1 + Math.random() * (.8 - width); z1 = z0 + width;
                speed = .7 + round * .35;  // track widths a second
                zone.style.left = (z0 * 100) + '%'; zone.style.width = (width * 100) + '%';
            };
            const frame = (t) => {
                const dt = Math.min(.05, (t - last) / 1000); last = t;
                if (!waiting) {
                    pos += dir * speed * dt;
                    if (pos > 1) { pos = 2 - pos; dir = -1; }
                    if (pos < 0) { pos = -pos; dir = 1; }
                    mark.style.left = (pos * 100) + '%';
                }
                if (!over) raf = requestAnimationFrame(frame);
            };
            const finish = (val) => { over = true; cancelAnimationFrame(raf); removeEventListener('keydown', key); back.remove(); resolve(val); };
            const tap = () => {
                if (waiting || over) return;
                const hit = pos >= z0 && pos <= z1;
                hits += hit ? 1 : 0;
                dots[round].className = hit ? 'hit' : 'miss';
                say.textContent = hit ? ['Perfect!', 'Lovely!', 'Just right!'][round % 3] : ['A bit early…', 'Whoops!', 'Nearly!'][round % 3];
                track.classList.remove('hit', 'miss'); void track.offsetWidth; track.classList.add(hit ? 'hit' : 'miss');
                round++;
                waiting = true;
                setTimeout(() => {
                    if (round >= rounds) {
                        say.textContent = hits === rounds ? '✨ Flawless!' : hits ? `${hits} of ${rounds}` : 'Never mind: it still counts.';
                        setTimeout(() => finish(hits), 700);
                        return;
                    }
                    waiting = false; setRound();
                }, 550);
            };
            const key = (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); tap(); } else if (e.key === 'Escape') finish(null); };
            addEventListener('keydown', key);
            back.querySelector('[data-mini-go]').addEventListener('click', tap);
            track.addEventListener('pointerdown', tap);
            back.querySelector('[data-mini-skip]').addEventListener('click', () => finish(null));
            setRound(); raf = requestAnimationFrame(frame);
            back.querySelector('[data-mini-go]').focus();
        });
    }

    // 🏘️ The neighbours (mainapp/tomato_village.py): today's visitor, friendship, gifts, letters
    function giftOptions() {
        const out = [];
        Object.entries(st.shelf || {}).forEach(([k, n]) => out.push({ v: `crop:${k}`, t: `${k === 'seed_tomato' ? '🍅' : prizeOf(k).emoji} ${prizeOf(k).name.replace(/ (seeds|spores)$/, '')} (shelf, ${n})` }));
        ((st.kitchen || {}).pantry || []).forEach(d => out.push({ v: `dish:${d.id}`, t: `${d.emoji} ${d.name} (pantry, ${d.n})` }));
        if ((st.bouquets || []).length) out.push({ v: 'bouquet:bouquet', t: `💐 “${st.bouquets[0].name}” ${'★'.repeat(st.bouquets[0].charm || 1)} (vase, ${st.bouquets.length})` });
        (st.almanac || []).forEach(a => { const n = (st.basket || {})['seed_' + a.id]; if (n) out.push({ v: `mutation:${a.id}`, t: `${a.emoji} ${a.name} seed (${n})` }); });
        return out;
    }
    function canGive(vis) {
        if (!vis || vis.done) return false;
        if (vis.kind === 'crop') return ((st.shelf || {})[vis.id] || 0) >= vis.n;
        if (vis.kind === 'dish') return ((st.kitchen || {}).pantry || []).some(d => d.id === vis.id && d.n >= vis.n);
        if (vis.kind === 'bouquet') return (st.bouquets || []).length >= vis.n;
        return false;
    }
    function paintVillage() {
        const box = $('gVillage'), v = st.village;
        if (!box || !v) return;
        $('gLetterCount').textContent = v.unread ? `💌 ${v.unread} new letter${v.unread > 1 ? 's' : ''}` : '';
        const hearts = (p) => heartsRow(p.hearts, p.max);
        const vis = v.visitor, gifts = giftOptions();
        let html = vis ? `<div class="g-visitor${vis.done ? ' done' : ''}"><span class="e">${face(vis.who, vis.emoji, 44)}</span><div><b>${esc(vis.name)} is here.</b>
                <small>${esc(vis.hello)}</small><small class="muted">${vis.done ? 'You helped today. ❤️' : `Asks for: ${esc(vis.wants)}.`}</small></div>
                ${!vis.done ? `<button type="button" class="na-btn na-primary" data-village="help" ${canGive(vis) ? '' : 'disabled title="You don\'t have it yet"'}>Give it</button>` : ''}</div>`
            : '<p class="muted g-small">Nobody has dropped by yet today.</p>';
        // at full hearts there's nothing left to win: no gifts, no likes to learn. Those friends fold into one short list
        const close = v.people.filter(p => p.hearts >= p.max), still = v.people.filter(p => p.hearts < p.max);
        html += `<div class="g-people">${still.map(p => `<div class="g-person"><span class="e">${face(p.id, p.emoji, 40)}</span><div class="g-person-main">
                <b>${esc(p.name)}</b> <span class="g-hearts" title="${p.hearts} of ${p.max}">${hearts(p)}</span>
                <small class="muted">${esc(p.about)}</small>
                ${p.likes.length ? `<small>Likes: ${esc(p.likes.join(', '))}</small>` : ''}${p.dislikes.length ? `<small>Not keen on: ${esc(p.dislikes.join(', '))}</small>` : ''}
                ${p.gifted_today ? '<small class="muted">Gift given today.</small>'
                    : gifts.length ? `<div class="g-giftrow"><select data-gift-for="${p.id}">${gifts.map(o => `<option value="${o.v}">${esc(o.t)}</option>`).join('')}</select>
                        <button type="button" class="na-btn" data-village="gift" data-to="${p.id}">🎁 Give</button></div>`
                    : '<small class="muted">Nothing to give yet: harvest, cook or arrange something.</small>'}
                ${p.next_letter ? `<small class="muted">A letter at ${p.next_letter} hearts.</small>` : ''}
                ${p.perk ? `<small class="g-perk${p.helping ? ' on' : ''}">${p.helping ? '🤝 Helping:' : `🤝 At ${p.friend_at} hearts:`} ${esc(p.perk)}</small>` : ''}</div></div>`).join('')}</div>`;
        if (close.length) html += `<div class="g-friends"><b>❤️ Best friends</b>${close.map(p => `<div class="g-friend">${face(p.id, p.emoji, 28)}
                <span><b>${esc(p.name)}</b>${p.perk ? ` <small class="g-perk on">${esc(p.perk)}</small>` : ''}</span></div>`).join('')}</div>`;
        if ((v.letters || []).length) html += `<details class="g-letters"${v.unread ? ' open' : ''} data-letters><summary>💌 Letters (${v.letters.length})</summary>
            ${v.letters.map(l => `<div class="g-letter"><b>${face(l.who, l.emoji, 20)} ${esc(l.title)}</b> <small class="muted">from ${esc(l.name)}</small><p>${esc(l.text)}</p></div>`).join('')}</details>`;
        box.innerHTML = html;
        const letters = box.querySelector('[data-letters]');
        if (letters && v.unread) letters.addEventListener('toggle', () => { if (letters.open) call({ action: 'read_letters' }).then(take).catch(() => {}); }, { once: true });
        if (letters && v.unread && letters.open) call({ action: 'read_letters' }).then(s => { st.village = s.village; $('gLetterCount').textContent = ''; }).catch(() => {});
    }
    // 🍄 The gloomy forest (mainapp/tomato_forest.py): foraging, and the dragon's daily wish
    function paintForest() {
        const box = $('gForest'), f = st.forest || {};
        const sec = box && box.closest('section');
        if (!box || !sec) return;
        sec.hidden = !f.open;
        if (!f.open) return;
        const pips = Array.from({ length: f.max }, (_, i) => `<span class="g-ember${i < f.mood ? ' on' : ''}"></span>`).join('');
        const gifts = giftOptions().filter(o => !o.v.startsWith('mutation:'));
        const wants = f.ask, ready = wants && canGive({ ...wants, kind: wants.kind });
        let html = `<div class="g-forage"><button type="button" class="na-btn" data-forest="forage" ${f.can_forage ? '' : 'disabled'}>🍄 ${f.can_forage ? 'Search the forest floor' : 'Searched today'}</button>
            <small class="muted">Spores, once a day. Mushrooms grow only in the forest (the 🍄 tab above the garden).</small></div>`;
        if (f.awake) {
            html += `<div class="g-dragon awake"><span class="e">${gardenerImg('gardener_dragon', 30)}</span><div><b>Smoulder is your friend.</b>
                <small class="muted">It lives in the shed now. Put it to work, and once a day it breathes on the pot: whatever is cooking is ready at once.</small></div></div>`;
        } else {
            html += `<div class="g-dragon"><span class="e">🐉</span><div class="g-person-main"><b>The dragon</b>
                <span class="g-embers" title="${f.mood} of ${f.max}">${pips} <small class="muted">${esc(f.mood_name)}</small></span>
                ${f.said ? `<small><i>${esc(f.said)}</i></small>` : ''}
                ${wants ? (wants.done ? '<small class="muted">Its wish is met for today. It sleeps, full. Come back tomorrow.</small>'
                    : `<small>Today it wants <b>${esc(wants.what)}</b>.${ready ? '' : ' <span class="muted">(You don\'t have it yet.)</span>'}</small>
                       ${gifts.length ? `<div class="g-giftrow"><select data-dragon-gift>${gifts.map(o => `<option value="${o.v}"${o.v === `${wants.kind}:${wants.id}` || (wants.kind === 'bouquet' && o.v.startsWith('bouquet')) ? ' selected' : ''}>${esc(o.t)}</option>`).join('')}</select>
                       <button type="button" class="na-btn" data-forest="offer">🐉 Offer</button></div>` : '<small class="muted">Nothing to offer yet: harvest, cook or arrange something.</small>'}
                       <small class="muted">The right thing lifts its mood a step; anything else it eats anyway, crossly (a step down). At ${f.max}, it wakes up for good.</small>`)
                : '<small class="muted">Fast asleep.</small>'}</div></div>`;
        }
        box.innerHTML = html;
    }
    // 📜 Story orders (mainapp/tomato_tales.py): a neighbour's small story, three chapters, one order each
    function paintTales() {
        const box = $('gTales'), t = st.tales;
        if (!box || !t) return;
        $('gTalesNote').textContent = `${t.done.length} of ${t.total} told`;
        let html = '';
        if (t.now) {
            const n = t.now, all = n.needs.every(x => x.have);
            html += `<div class="g-tale"><div class="g-tale-head"><span class="e">${face(n.who, n.emoji, 40)}</span><div><b>${esc(n.title)}</b>
                <small class="muted">${esc(n.name)} · chapter ${n.chapter} of ${n.chapters}</small></div></div>
                <div class="g-tale-pips">${Array.from({ length: n.chapters }, (_, i) => `<i class="${i < n.chapter - 1 ? 'done' : i === n.chapter - 1 ? 'now' : ''}"></i>`).join('')}</div>`;
            if (n.waiting) html += '<p class="muted g-small">That chapter is done. The next one starts tomorrow: a story needs a little time to happen.</p>';
            else html += `<p class="g-tale-said"><i>${esc(n.said)}</i></p>
                <ul class="g-tale-needs">${n.needs.map(x => `<li class="${x.have ? 'ok' : ''}">${x.have ? '✓' : '○'} ${x.kind === 'crop' ? cropImg(x.id, 16) + ' ' : x.kind === 'bouquet' ? '💐 ' : '🍲 '}${esc(x.what)}</li>`).join('')}</ul>
                <button type="button" class="na-btn" data-tale="give" ${all ? '' : 'disabled'}>📜 Hand it over</button>
                ${all ? '' : '<small class="muted"> Crops from the shelf, dishes from the pantry, bouquets from the vase. No hurry: it waits.</small>'}`;
            html += '</div>';
        } else {
            html += `<p class="muted g-small">Once a neighbour likes you a little (${t.start_hearts} hearts), they'll ask a favour that turns into a story: three chapters, one order each.${t.done.length >= t.total ? ' You\'ve heard them all.' : ''}</p>`;
        }
        if (t.done.length) html += `<details class="g-tale-done"><summary>Told (${t.done.length})</summary>${t.done.map(d =>
            `<p class="g-small"><b>${face(d.who, d.emoji, 20)} ${esc(d.title)}</b> <span class="muted">${esc(d.ending)}</span></p>`).join('')}</details>`;
        box.innerHTML = html;
    }
    $('gTales')?.addEventListener('click', async (e) => {
        const b = e.target.closest('[data-tale]');
        if (!b) return;
        b.disabled = true;
        try { take(await call({ action: 'tale_give' })); }
        catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });
    // 🧪 Il Dattore's experiment field (mainapp/tomato_lab.py): his journal of crosses
    function paintLab() {
        const box = $('gLab'), l = st.lab || {};
        const sec = box && box.closest('section');
        if (!box || !sec) return;
        sec.hidden = !l.open;
        if (!l.open) return;
        const name = id => (st.crops[id] || {}).name || id;
        const found = (l.hybrids || []).filter(h => h.found);
        $('gLabNote').textContent = `${found.length} of ${(l.hybrids || []).length} hybrids found`;
        let html = `<p class="muted g-small">Plant two different crops side by side in the experiment field (the 🧪 tab above the garden):
            up, down, left or right. When one is harvested, Il Dattore crosses it with its neighbours. A pair that works gives a new
            seed about half the time. Some pairs never work, and now and then something goes bang.</p><ul class="g-lab-list">`;
        (l.hybrids || []).forEach(h => {
            html += h.found
                ? `<li><span class="e">${cropImg(h.id, 26)}</span><div><b>${esc(h.name)}</b>
                    <small class="muted">${cropImg(h.parents[0], 14)} ${esc(name(h.parents[0]))} × ${cropImg(h.parents[1], 14)} ${esc(name(h.parents[1]))} · made ${h.made}</small>
                    <small>${esc(h.about)}</small></div></li>`
                : `<li class="unknown"><span class="e">❔</span><div><b>???</b><small class="muted">Not found yet</small></div></li>`;
        });
        html += '</ul>';
        if ((l.dead_ends || []).length) html += `<details class="g-lab-dead"><summary>✗ Dead ends (${l.dead_ends.length})</summary><small class="muted">${
            l.dead_ends.map(([a, b]) => `${esc(name(a))} × ${esc(name(b))}`).join(' · ')}</small></details>`;
        box.innerHTML = html;
    }
    $('gForest')?.addEventListener('click', async (e) => {
        const b = e.target.closest('[data-forest]');
        if (!b) return;
        b.disabled = true;
        try {
            if (b.dataset.forest === 'forage') take(await call({ action: 'forage' }));
            else {
                const [kind, item] = (b.parentElement.querySelector('select').value || ':').split(':');
                take(await call({ action: 'dragon', kind, item }));
            }
        } catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });
    $('gVillage')?.addEventListener('click', async (e) => {
        const b = e.target.closest('[data-village]');
        if (!b) return;
        b.disabled = true;
        try {
            if (b.dataset.village === 'help') take(await call({ action: 'help_visitor' }));
            else {
                const [kind, item] = (b.parentElement.querySelector('select').value || ':').split(':');
                take(await call({ action: 'gift', to: b.dataset.to, kind, item }));
            }
        } catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });

    // 💐 Bouquets (mainapp/tomato_crafts.py) and 📮 the garden postcard (made here, on the page)
    const bunch = {};
    let wrapPick = 'kraft';
    const WRAP_LOOK = { kraft: ['#c79a66', '#a8794a'], newspaper: ['#ece7da', '#9a958a'], lace: ['#fbf8f2', '#d9cfc0'], ribbon: null };
    function bouquetSvg(stems, wrap, size = 96) {
        // stems drawn as a fan: greenery at the back, flowers in the middle, the odd accent in front
        const order = ['seed_carrot', 'seed_basil', 'seed_peas', 'seed_lavender', 'seed_forgetmenot', 'seed_tomato', 'seed_strawberry', 'seed_blueberry',
            'seed_chili', 'seed_marigold', 'seed_snowdrop', 'seed_tulip', 'seed_poppy', 'seed_rose', 'seed_sunflower', 'seed_monster'];
        const GREENS = ['seed_carrot', 'seed_basil', 'seed_peas'];
        const list = [];
        order.forEach(k => { for (let i = 0; i < (stems[k] || 0); i++) list.push(k); });
        const back = list.filter(k => GREENS.includes(k)), front = list.filter(k => !GREENS.includes(k));
        const fan = (arr, r, spread) => arr.map((k, i) => {
            const a = (arr.length === 1 ? 0 : (i / (arr.length - 1) - .5) * spread) * Math.PI / 180;
            return { k, x: 50 + Math.sin(a) * r, y: 92 - Math.cos(a) * r };
        });
        const pts = fan(back, 50, 110).concat(fan(front, 40 + (front.length > 3 ? 4 : 0), front.length > 1 ? 80 : 0));
        let s = '';
        pts.forEach(p => { s += `<path d="M50 96 Q${(50 + p.x) / 2} ${(96 + p.y) / 2 + 6} ${p.x.toFixed(1)} ${p.y.toFixed(1)}" stroke="#4f8a3a" stroke-width="2" fill="none"/>`; });
        pts.forEach((p, i) => {
            const x = p.x.toFixed(1), y = p.y.toFixed(1);
            if (p.k === 'seed_carrot') {
                for (let j = -2; j <= 2; j++) s += `<path d="M${x} ${y} l${j * 4} -9" stroke="#6fbf4a" stroke-width="2.4" stroke-linecap="round"/>`;
            } else if (p.k === 'seed_basil') {
                [[-4, -3], [3, -4], [0, -8], [-2, 2], [3, 1]].forEach(([dx, dy]) => { s += `<ellipse cx="${(p.x + dx).toFixed(1)}" cy="${(p.y + dy).toFixed(1)}" rx="3.4" ry="2.4" fill="#4fae3c" stroke="#2f7a28" stroke-width=".6"/>`; });
            } else if (p.k === 'seed_peas') {
                s += `<path d="M${x} ${y} q6 -4 3 -10 M${x} ${y} q-6 -2 -4 -9" stroke="#86cf5e" stroke-width="1.6" fill="none"/><ellipse cx="${p.x + 3}" cy="${p.y - 3}" rx="2" ry="5" fill="#6fbf4a" stroke="#3f8f2f" stroke-width=".6"/><circle cx="${p.x - 3}" cy="${p.y - 8}" r="1.8" fill="#fff"/>`;
            } else if (p.k === 'seed_strawberry') {
                s += `<path d="M${p.x - 5} ${p.y - 2} q5 -3 10 0 q-1 8 -5 10 q-4 -2 -5 -10Z" fill="#e0352b"/><path d="M${p.x - 4} ${p.y - 3} l4 2 l4 -2 l-4 -2Z" fill="#3f8f2f"/>`
                    + [[-2, 1], [2, 1], [0, 4]].map(([dx, dy]) => `<circle cx="${p.x + dx}" cy="${p.y + dy}" r=".7" fill="#f5cf3a"/>`).join('');
            } else if (p.k === 'seed_blueberry') {
                s += [[-3, 0], [3, 0], [0, -4], [0, 3]].map(([dx, dy]) => `<circle cx="${p.x + dx}" cy="${p.y + dy}" r="3" fill="#3b4fa8"/><circle cx="${p.x + dx - .8}" cy="${p.y + dy - .8}" r=".9" fill="#8fa2e8"/>`).join('');
            } else if (p.k === 'seed_chili') {
                s += `<path d="M${p.x - 1} ${p.y - 6} q-3 8 3 14 q1 -9 -1 -14Z" fill="#e0352b" stroke="#9e1f17" stroke-width=".6"/><path d="M${p.x - 2} ${p.y - 7} h3" stroke="#3f8f2f" stroke-width="1.6"/>`;
            } else if (p.k === 'seed_tomato') {
                s += `<circle cx="${x}" cy="${y}" r="6" fill="#e0402f"/><circle cx="${p.x - 2}" cy="${p.y - 2}" r="1.6" fill="#ff9a86"/><path d="M${p.x - 3} ${p.y - 6} l3 2 l3 -2" stroke="#3f8f2f" stroke-width="1.6" fill="none"/>`;
            } else if (p.k === 'seed_sunflower') {
                for (let j = 0; j < 10; j++) { const a = j * 36 * Math.PI / 180; s += `<ellipse cx="${(p.x + Math.cos(a) * 7).toFixed(1)}" cy="${(p.y + Math.sin(a) * 7).toFixed(1)}" rx="4" ry="2.2" fill="#f6c62e" transform="rotate(${j * 36} ${(p.x + Math.cos(a) * 7).toFixed(1)} ${(p.y + Math.sin(a) * 7).toFixed(1)})"/>`; }
                s += `<circle cx="${x}" cy="${y}" r="5" fill="#6b4022"/><circle cx="${x}" cy="${y}" r="2" fill="#8a5a33"/>`;
            } else if (p.k === 'seed_rose') {  // 🌹 swirled petals
                s += `<circle cx="${x}" cy="${y}" r="7" fill="#c8202a"/><path d="M${p.x - 4} ${p.y} q4 -6 8 0 q-4 5 -8 0Z M${p.x - 2} ${p.y - 1} q2 -3 4 0" stroke="#7a1218" stroke-width="1" fill="none"/>`
                    + `<path d="M${p.x - 7} ${p.y + 6} q3 -3 6 0" stroke="#3f8f2f" stroke-width="2" fill="none"/>`;
            } else if (p.k === 'seed_tulip') {  // 🌷 a cup
                s += `<path d="M${p.x - 6} ${p.y - 6} l3 4 l3 -5 l3 5 l3 -4 q0 10 -6 11 q-6 -1 -6 -11Z" fill="#ff7aa8" stroke="#c94f7e" stroke-width=".8"/>`;
            } else if (p.k === 'seed_lavender') {  // 🪻 a spike of tiny buds
                for (let j = 0; j < 6; j++) s += `<ellipse cx="${(p.x + (j % 2 ? 1.5 : -1.5)).toFixed(1)}" cy="${(p.y - j * 3).toFixed(1)}" rx="2" ry="1.6" fill="#8e5ac8"/>`;
            } else if (p.k === 'seed_poppy') {  // 🌺 four papery petals, a dark heart
                [[-4, -3], [4, -3], [-4, 3], [4, 3]].forEach(([dx, dy]) => { s += `<circle cx="${p.x + dx}" cy="${p.y + dy}" r="5" fill="#e0352b"/>`; });
                s += `<circle cx="${x}" cy="${y}" r="2.6" fill="#1d1b26"/>`;
            } else if (p.k === 'seed_marigold') {  // 🌼 ruffled orange pom-pom
                for (let j = 0; j < 12; j++) { const a = j * 30 * Math.PI / 180; s += `<circle cx="${(p.x + Math.cos(a) * 5).toFixed(1)}" cy="${(p.y + Math.sin(a) * 5).toFixed(1)}" r="3" fill="${j % 2 ? '#f07b1d' : '#f5a623'}"/>`; }
                s += `<circle cx="${x}" cy="${y}" r="3" fill="#c9971a"/>`;
            } else if (p.k === 'seed_forgetmenot') {  // 💙 a cluster of small blue stars
                [[-4, 0], [3, -3], [2, 4]].forEach(([dx, dy]) => {
                    for (let j = 0; j < 5; j++) { const a = j * 72 * Math.PI / 180; s += `<circle cx="${(p.x + dx + Math.cos(a) * 2).toFixed(1)}" cy="${(p.y + dy + Math.sin(a) * 2).toFixed(1)}" r="1.6" fill="#4aa8e8"/>`; }
                    s += `<circle cx="${p.x + dx}" cy="${p.y + dy}" r="1" fill="#f5cf3a"/>`;
                });
            } else if (p.k === 'seed_snowdrop') {  // 🤍 a nodding white bell
                s += `<path d="M${x} ${y} q4 -2 4 2" stroke="#3f8f2f" stroke-width="1.4" fill="none"/><path d="M${p.x + 1} ${p.y + 2} q3 -2 6 0 q-1 6 -3 7 q-2 -1 -3 -7Z" fill="#fbfbf7" stroke="#cfd6d0" stroke-width=".6"/>`;
            } else {  // a monstrous flower: spiky, purple, with a little mouth
                let d = '';
                for (let j = 0; j < 14; j++) { const a = j * Math.PI / 7, r = j % 2 ? 5 : 11; d += `${j ? 'L' : 'M'}${(p.x + Math.cos(a) * r).toFixed(1)} ${(p.y + Math.sin(a) * r).toFixed(1)}`; }
                s += `<path d="${d}Z" fill="#a04fd0"/><circle cx="${x}" cy="${y}" r="4.5" fill="#e04f9a"/><path d="M${p.x - 2.5} ${p.y + .5} q2.5 2.5 5 0" stroke="#3a1440" stroke-width="1.2" fill="none"/>`;
            }
        });
        const w = WRAP_LOOK[wrap];
        if (w) {
            s += `<path d="M26 70 L74 70 L54 118 L46 118 Z" fill="${w[0]}" stroke="${w[1]}" stroke-width="1.5"/>`;
            if (wrap === 'newspaper') s += [78, 84, 90, 96].map(y => `<path d="M${32 + (y - 70) * .45} ${y} H${68 - (y - 70) * .45}" stroke="#b9b3a6" stroke-width="1"/>`).join('');
            if (wrap === 'lace') s += [30, 38, 46, 54, 62, 70].map(x => `<circle cx="${x}" cy="71" r="3" fill="none" stroke="#d9cfc0"/>`).join('');
            if (wrap === 'kraft') s += '<path d="M38 92 Q50 98 62 92" stroke="#7a5432" stroke-width="1.5" fill="none"/>';
        }
        s += '<path d="M44 96 q-8 -6 -10 2 q6 4 10 -2 M56 96 q8 -6 10 2 q-6 4 -10 -2" fill="#d6283a"/><circle cx="50" cy="96" r="2.5" fill="#b01e2e"/>';
        return `<svg viewBox="0 0 100 122" width="${size}" height="${Math.round(size * 1.22)}" role="img" aria-label="A bouquet">${s}</svg>`;
    }
    function paintCrafts() {
        const box = $('gCrafts'), c = st.crafts;
        if (!box || !c) return;
        const shelf = st.shelf || {};
        Object.keys(bunch).forEach(k => { if (!shelf[k]) delete bunch[k]; });
        const total = Object.values(bunch).reduce((a, b) => a + b, 0);
        const flower = Object.keys(bunch).some(k => c.stems[k] === 'flower' && bunch[k] > 0);
        const label = { seed_sunflower: 'Sunflower', seed_monster: 'Monstrous flower', seed_carrot: 'Carrot tops', seed_tomato: 'Tomato sprig',
            seed_basil: 'Basil', seed_peas: 'Pea vine', seed_strawberry: 'Strawberries', seed_blueberry: 'Blueberries', seed_chili: 'A chili' };
        const have = Object.keys(c.stems).filter(k => shelf[k]);
        let html = `<div class="g-craft-cols"><div class="g-arrange"><h3 class="g-sub">Arrange a bouquet</h3>`;
        html += have.length ? `<p class="muted g-small">${c.min_stems} to ${c.max_stems} stems from the shelf, at least one flower. Variety makes it charming.</p>
            <div class="g-potpick">${have.map(k => `<div class="g-potrow"><span class="e">${cropImg(k, 22)}</span><span>${esc(label[k] || prizeOf(k).name.replace(/ (seeds|bulbs|cloves|runners|bush|sapling)$/i, ''))} <small class="muted">(${shelf[k]})</small></span>
                <button type="button" class="na-btn" data-stem="${k}" data-d="-1" ${bunch[k] ? '' : 'disabled'}>−</button><b>${bunch[k] || 0}</b>
                <button type="button" class="na-btn" data-stem="${k}" data-d="1" ${(bunch[k] || 0) < shelf[k] && total < c.max_stems ? '' : 'disabled'}>+</button></div>`).join('')}</div>
            <div class="g-wraps">${Object.entries(c.wraps).map(([k, t]) => `<label><input type="radio" name="gWrap" value="${k}" ${wrapPick === k ? 'checked' : ''}> ${esc(t)}</label>`).join('')}</div>
            <div class="g-bq-preview">${total ? bouquetSvg(bunch, wrapPick, 90) : ''}</div>
            <input type="text" id="gBqName" maxlength="${c.name_max}" placeholder="Name it (or not)" value="${esc(($('gBqName') || {}).value || '')}">
            <button type="button" class="na-btn na-primary" data-craft="arrange" ${total >= c.min_stems && total <= c.max_stems && flower && c.vase.length < c.max ? '' : 'disabled'}>💐 Arrange (${total})</button>
            ${c.vase.length >= c.max ? '<small class="muted">The vase is full: give one away first.</small>' : total && !flower ? '<small class="muted">It needs a flower.</small>' : ''}`
            : '<p class="muted g-small">Nothing for a bouquet on the shelf yet: grow sunflowers or monstrous flowers (carrot tops, basil, pea vines, berries, a tomato or a chili can join them).</p>';
        html += `</div><div class="g-vase"><h3 class="g-sub">The vase (${c.vase.length} of ${c.max})</h3>`;
        html += c.vase.length ? `<div class="g-bqs">${c.vase.map((b, i) => `<figure class="g-bq">${bouquetSvg(b.stems, b.wrap, 72)}
                <figcaption><b>${esc(b.name)}</b><small class="g-stars" title="${b.charm} of 5">${'★'.repeat(b.charm)}${'☆'.repeat(5 - b.charm)}</small>${i === 0 ? '<small class="muted">next to give</small>' : ''}</figcaption></figure>`).join('')}</div>
            <p class="muted g-small">Give one through the neighbours above. Someone who likes bouquets counts a ${c.charming}★ one as an extra heart.</p>`
            : '<p class="muted g-small">Empty for now.</p>';
        html += `</div></div><div class="g-postcard-row"><button type="button" class="na-btn" data-craft="postcard">📮 Make a postcard of the garden</button></div>`;
        box.innerHTML = html;
    }
    $('gCrafts')?.addEventListener('change', (e) => { if (e.target.name === 'gWrap') { wrapPick = e.target.value; paintCrafts(); } });
    $('gCrafts')?.addEventListener('click', async (e) => {
        const p = e.target.closest('[data-stem]');
        if (p) { bunch[p.dataset.stem] = Math.max(0, (bunch[p.dataset.stem] || 0) + Number(p.dataset.d)); paintCrafts(); return; }
        const b = e.target.closest('[data-craft]');
        if (!b) return;
        if (b.dataset.craft === 'postcard') { openPostcard(); return; }
        b.disabled = true;
        const tie = await timingGame({ title: 'Tie the ribbon', icon: '🎀', verb: 'Tie!', theme: 'tie',
            hint: 'Pull the ribbon while the bow is in the gold. Two in time: one more star. All three: two.' });
        try {
            take(await call({ action: 'arrange', stems: Object.fromEntries(Object.entries(bunch).filter(([, n]) => n > 0)), wrap: wrapPick, name: ($('gBqName') || {}).value || '', tie: tie === null ? undefined : tie }));
            Object.keys(bunch).forEach(k => delete bunch[k]);
            if ($('gBqName')) $('gBqName').value = '';
            paintCrafts();
        } catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });

    // 📮 A postcard: the garden as it is right now, framed, with a stamp, a postmark and a few words
    function wrapText(ctx, text, maxW) {
        const lines = [];
        String(text).split('\n').forEach(par => {
            let line = '';
            par.split(/\s+/).forEach(w => {
                const t = line ? line + ' ' + w : w;
                if (ctx.measureText(t).width > maxW && line) { lines.push(line); line = w; } else line = t;
            });
            lines.push(line);
        });
        return lines;
    }
    function drawPostcard(out, to, msg, bq) {
        const ctx = out.getContext('2d'), Wc = out.width, Hc = out.height;
        ctx.fillStyle = '#f7f0e1'; ctx.fillRect(0, 0, Wc, Hc);
        ctx.strokeStyle = '#d8c9a8'; ctx.lineWidth = 2; ctx.strokeRect(14, 14, Wc - 28, Hc - 28);
        // the photo, a little tilted, with a white border and a shadow
        ctx.save(); ctx.translate(60, 70); ctx.rotate(-0.02);
        ctx.shadowColor = 'rgba(0,0,0,.25)'; ctx.shadowBlur = 14; ctx.shadowOffsetY = 4;
        ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, 720, 425);
        ctx.shadowColor = 'transparent';
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(cv, 14, 14, 692, 389);
        ctx.restore();
        // the divider and the address side
        ctx.strokeStyle = '#c9b48a'; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(830, 60); ctx.lineTo(830, Hc - 60); ctx.stroke();
        // the stamp: a tomato on a perforated square
        const sx = Wc - 170, sy = 50;
        ctx.fillStyle = '#fff'; ctx.fillRect(sx, sy, 120, 140);
        ctx.fillStyle = '#f7f0e1';
        for (let i = 0; i <= 12; i++) { [[sx + i * 10, sy], [sx + i * 10, sy + 140]].forEach(([x, y]) => { ctx.beginPath(); ctx.arc(x, y, 4, 0, 7); ctx.fill(); }); }
        for (let i = 0; i <= 14; i++) { [[sx, sy + i * 10], [sx + 120, sy + i * 10]].forEach(([x, y]) => { ctx.beginPath(); ctx.arc(x, y, 4, 0, 7); ctx.fill(); }); }
        ctx.fillStyle = '#e9f3df'; ctx.fillRect(sx + 10, sy + 10, 100, 120);
        ctx.fillStyle = '#e0402f'; ctx.beginPath(); ctx.arc(sx + 60, sy + 72, 30, 0, 7); ctx.fill();
        ctx.fillStyle = '#ff9a86'; ctx.beginPath(); ctx.arc(sx + 50, sy + 62, 7, 0, 7); ctx.fill();
        ctx.fillStyle = '#3f8f2f'; ctx.beginPath(); ctx.moveTo(sx + 45, sy + 42); ctx.lineTo(sx + 60, sy + 50); ctx.lineTo(sx + 75, sy + 42); ctx.lineTo(sx + 60, sy + 38); ctx.fill();
        ctx.fillStyle = '#3a5a2a'; ctx.font = 'bold 13px Georgia, serif'; ctx.textAlign = 'center'; ctx.fillText('🍅 POSTA', sx + 60, sy + 124);
        // the postmark over the stamp's corner
        ctx.save(); ctx.strokeStyle = 'rgba(60,60,90,.55)'; ctx.fillStyle = 'rgba(60,60,90,.6)'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(sx - 20, sy + 120, 44, 0, 7); ctx.stroke(); ctx.beginPath(); ctx.arc(sx - 20, sy + 120, 34, 0, 7); ctx.stroke();
        ctx.font = 'bold 11px Georgia, serif';
        ctx.fillText('THE GARDEN', sx - 20, sy + 114);
        ctx.fillText(new Date().toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' }).toUpperCase(), sx - 20, sy + 130);
        for (let i = 0; i < 4; i++) { ctx.beginPath(); ctx.moveTo(sx - 170, sy + 102 + i * 12); for (let x = 0; x <= 100; x += 10) ctx.lineTo(sx - 170 + x, sy + 102 + i * 12 + (x % 20 ? 4 : -4)); ctx.stroke(); }
        ctx.restore();
        // the address lines
        ctx.textAlign = 'left'; ctx.fillStyle = '#5b4a33';
        ctx.strokeStyle = '#c9b48a'; ctx.lineWidth = 1;
        [330, 380, 430].forEach(y => { ctx.beginPath(); ctx.moveTo(870, y); ctx.lineTo(Wc - 60, y); ctx.stroke(); });
        ctx.font = 'italic 30px "Segoe Script", "Bradley Hand", "Comic Sans MS", cursive';
        ctx.fillText(to ? 'To ' + to : 'To whoever finds this', 875, 322);
        ctx.font = '15px Georgia, serif'; ctx.fillStyle = '#8a7656';
        ctx.fillText('The cottage by the tomato patch', 875, 372);
        ctx.fillText('Somewhere past the fence', 875, 422);
        // the bouquet in the corner, if there's one in the vase
        if (bq) ctx.drawImage(bq, 880, Hc - 260, 150, 183);
        // the greeting and the message under the photo
        ctx.fillStyle = '#3a5a2a'; ctx.font = 'bold 34px Georgia, serif';
        ctx.fillText('Greetings from the Garden', 70, 556);
        ctx.fillStyle = '#4a3b28'; ctx.font = 'italic 24px "Segoe Script", "Bradley Hand", "Comic Sans MS", cursive';
        wrapText(ctx, msg || 'The tomatoes say hello. The scarecrow does not, but he means it.', 720).slice(0, 5).forEach((l, i) => ctx.fillText(l, 70, 600 + i * 34));
    }
    function openPostcard() {
        let dlg = $('gPostcard');
        if (!dlg) {
            dlg = document.createElement('dialog');
            dlg.id = 'gPostcard'; dlg.className = 'g-postcard';
            dlg.innerHTML = `<form method="dialog" class="g-pc-form"><h2>📮 A postcard of the garden</h2>
                <p class="muted g-small">The garden as it looks right now. Write something on the back, then save it as a picture.</p>
                <canvas id="gPcCanvas" width="1400" height="800"></canvas>
                <div class="g-pc-fields"><label>To <input type="text" id="gPcTo" maxlength="40" placeholder="Nonna Lyuba"></label>
                <label>Message <textarea id="gPcMsg" rows="3" maxlength="240" placeholder="The tomatoes say hello…"></textarea></label></div>
                <div class="g-pc-actions"><button type="button" class="na-btn" id="gPcFresh">📸 Take the picture again</button>
                <a class="na-btn na-primary" id="gPcSave" download="garden-postcard.png">⬇ Save the postcard</a>
                <button class="na-btn" value="close">Close</button></div></form>`;
            document.body.appendChild(dlg);
        }
        const out = $('gPcCanvas');
        let bq = null;
        const redraw = () => { drawPostcard(out, $('gPcTo').value.trim(), $('gPcMsg').value.trim(), bq); $('gPcSave').href = out.toDataURL('image/png'); };
        const vase = (st.crafts || {}).vase || [];
        if (vase.length) {
            const last = vase.reduce((a, b) => (b.charm > a.charm ? b : a)), img = new Image();  // the most charming one
            img.onload = () => { bq = img; redraw(); };
            img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(bouquetSvg(last.stems, last.wrap, 150).replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" '));
        }
        $('gPcTo').oninput = $('gPcMsg').oninput = redraw;
        $('gPcFresh').onclick = redraw;
        redraw();
        if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
    }

    // 🏅 Earned things to wear (mainapp/tomato_awards.py): badges, a trail and a companion, with how far along each is
    function paintBadges() {
        const box = $('gBadges'), a = st.awards || [];
        if (!box) return;
        $('gBadgeCount').textContent = `${a.filter(x => x.got).length} of ${a.length}`;
        box.innerHTML = `<p class="muted g-small">Earned by what you do here, never pulled. Wear them from the machine's collection.</p>
            <div class="g-badges">${a.map(x => `<div class="g-badge${x.got ? ' got' : ''}" title="${esc(x.how)}">
                <span class="e">${x.emoji}</span><b>${esc(x.name.replace(/^(Badge|Cursor trail): /, '').replace(/^./, ch => ch.toUpperCase()))}</b><small class="muted">${esc(x.how)}</small>
                ${x.got ? '<small class="g-badge-done">✓ Earned</small>' : `<span class="g-badge-bar"><i style="width:${Math.round(100 * x.have / x.need)}%"></i></span><small class="muted">${x.have} / ${x.need}</small>`}</div>`).join('')}</div>`;
    }

    // 🎪 The village fair (mainapp/tomato_fair.py): three contests a week, judged on Sunday, ribbons on the wall
    const RIBBON_COL = { 1: ['#3a6fd8', '#244a9a'], 2: ['#d6463a', '#9e2a22'], 3: ['#e8b923', '#a8820f'], 0: ['#8e3fb8', '#5a2577'] };
    function ribbonSvg(place, size = 40, label = '') {
        const [c, d] = RIBBON_COL[place] || ['#9aa3ad', '#646d7a'];
        let petals = '';
        for (let i = 0; i < 12; i++) { const a = i * 30; petals += `<ellipse cx="20" cy="9" rx="4" ry="7" fill="${i % 2 ? c : d}" transform="rotate(${a} 20 18)"/>`; }
        return `<svg viewBox="0 0 40 54" width="${size}" height="${Math.round(size * 1.35)}" role="img" aria-label="${esc(label)}">
            <path d="M13 26 L7 52 L13 47 L17 53 L19 28Z" fill="${d}"/><path d="M27 26 L33 52 L27 47 L23 53 L21 28Z" fill="${c}"/>
            ${petals}<circle cx="20" cy="18" r="8.5" fill="#fbf6ea" stroke="${d}" stroke-width="1.5"/>
            <text x="20" y="22" text-anchor="middle" font-size="${place ? 11 : 9}" font-weight="700" font-family="Georgia, serif" fill="${d}">${place ? place : '★'}</text></svg>`;
    }
    function fairOptions(contest) {
        const out = [];
        if (contest === 'harvest') {
            Object.entries(st.shelf || {}).forEach(([k, n]) => out.push({ v: `crop:${k}`, t: `${prizeOf(k).name.replace(/ (seeds|cloves|runners|bush)$/, '')} (shelf, ${n})` }));
            (st.almanac || []).forEach(a => { const n = (st.basket || {})['seed_' + a.id]; if (n) out.push({ v: `mutation:${a.id}`, t: `${a.emoji} ${a.name} (${n})` }); });
        } else if (contest === 'dish') {
            ((st.kitchen || {}).pantry || []).forEach(d => out.push({ v: `dish:${d.id}`, t: `${d.emoji} ${d.name} (${d.n})` }));
        } else {
            ((st.crafts || {}).vase || []).forEach((b, i) => out.push({ v: `bouquet:${i}`, t: `💐 “${b.name}” ${'★'.repeat(b.charm)}` }));
        }
        return out;
    }
    function paintFair() {
        const box = $('gFair'), f = st.fair;
        if (!box || !f) return;
        $('gFairNote').textContent = f.unread ? '🎉 New results' : '';
        const when = f.open ? (f.days_left ? `Judging on Sunday, in ${f.days_left} day${f.days_left > 1 ? 's' : ''}.` : 'Judging today!') : 'This week is judged: the next fair opens on Monday.';
        let html = `<p class="muted g-small">${when}</p>`;
        if (f.theme) html += `<div class="g-theme"><b>${f.theme.emoji} This month: ${esc(f.theme.name)}</b><small class="muted">Entries that fit score +${f.theme.bonus}: ${f.theme.likes.map(esc).join(', ')}.</small></div>`;
        html += `<div class="g-judges">${f.judges.map(j => `<div class="g-judge"><b>${face(j.id, j.emoji, 22)} ${esc(j.name)}</b> <span class="g-hearts" title="${j.hearts} of 10 hearts">${heartsRow(j.hearts, 10)}</span>
            <small>${j.likes.length ? `Likes ${j.likes.map(esc).join(', ')}.` : '<span class="muted">Their taste is a mystery: give them things, or make friends.</span>'}${j.dislikes.length ? ` <span class="muted">Not ${j.dislikes.map(esc).join(', ')}.</span>` : ''}</small></div>`).join('')}</div>`;
        html += `<div class="g-contests">${f.contests.map(c => {
            const opts = fairOptions(c.id);
            return `<div class="g-contest"><b>${c.emoji} ${esc(c.name)}</b>
                ${c.entry ? `<small>Entered: ${esc(c.entry)}. Fingers crossed.</small>`
                    : !f.open ? '<small class="muted">Closed this week.</small>'
                    : opts.length ? `<small class="muted">Enter ${esc(c.ask)}. It's given up.</small><div class="g-giftrow"><select data-fair-for="${c.id}">${opts.map(o => `<option value="${o.v}">${esc(o.t)}</option>`).join('')}</select>
                        <button type="button" class="na-btn" data-fair="${c.id}">Enter</button></div>`
                    : `<small class="muted">Needs ${esc(c.ask)}.</small>`}</div>`;
        }).join('')}</div>`;
        const r = f.results;
        if (r) {
            html += `<details class="g-results"${f.unread ? ' open' : ''} data-fair-results><summary>📣 Results, week ${esc(r.week.split('-W')[1])}${r.best ? ' · 🏆 Best in show!' : ''}</summary>
                ${Object.values(r.contests).map(c => `<div class="g-result"><div class="g-result-head">${ribbonSvg(c.place <= 3 ? c.place : -1, 30, c.ribbon)}
                    <div><b>${c.emoji} ${esc(c.name)}: ${esc(c.ribbon)}</b><small>for ${esc(c.what)} · 🍅 +${c.prize}</small></div></div>
                    <ol class="g-board">${c.board.map(x => `<li class="${x.you ? 'you' : ''}">${esc(x.you ? 'You' : x.who)} <span class="muted">${x.score}</span></li>`).join('')}</ol>
                    <small class="muted">${c.notes.map(esc).join(' ')}</small></div>`).join('')}</details>`;
        }
        if (f.stall) {
            const pantry = (st.kitchen || {}).pantry || [];
            html += `<h3 class="g-sub">🧺 Your stall</h3>` + (!f.stall.open ? '<p class="muted g-small">Sold out for today: back tomorrow.</p>'
                : pantry.length ? `<p class="muted g-small">One dish a day, for tomatoes toward a spin (fine ones fetch half as much again).</p><div class="g-giftrow"><select data-stall-for>${pantry.map(d => `<option value="${d.id}">${d.emoji} ${esc(d.name)}${d.fine ? ' ✨' : ''} · 🍅 ${d.fine ? Math.floor(f.stall.prices[d.id] * 1.5) : f.stall.prices[d.id]}</option>`).join('')}</select>
                    <button type="button" class="na-btn" data-stall>Sell</button></div>`
                : '<p class="muted g-small">Nothing in the pantry to sell. Cook something first.</p>')
                + (f.stall.sales ? `<small class="muted">${f.stall.sales} sold so far.</small>` : '');
        }
        const t = f.trophies || [];
        html += `<h3 class="g-sub">Trophy wall</h3>` + (t.length
            ? `<div class="g-trophies">${t.slice().reverse().map(x => `<span class="g-trophy" title="${esc((x.place ? ['', 'First', 'Second', 'Third'][x.place] + ' place, ' : '') + (x.contest === 'best' ? 'Best in show' : (f.contests.find(c => c.id === x.contest) || {}).name || '') + ', week ' + x.week.split('-W')[1] + ': ' + x.what)}">${ribbonSvg(x.place, 30)}</span>`).join('')}</div>`
            : '<p class="muted g-small">Empty for now. Ribbons for the top three go here.</p>');
        box.innerHTML = html;
        const res = box.querySelector('[data-fair-results]');
        if (res && f.unread) res.addEventListener('toggle', () => { if (!res.open) call({ action: 'fair_read' }).then(take).catch(() => {}); }, { once: true });
        if (res && f.unread && res.open) call({ action: 'fair_read' }).then(s => { st.fair = s.fair; $('gFairNote').textContent = ''; }).catch(() => {});
    }
    $('gFair')?.addEventListener('click', async (e) => {
        const sb = e.target.closest('[data-stall]');
        if (sb) {
            sb.disabled = true;
            try { take(await call({ action: 'stall_sell', id: sb.parentElement.querySelector('select').value })); }
            catch (err) { if (window.NADialog) NADialog.alert(err.message); sb.disabled = false; }
            return;
        }
        const b = e.target.closest('[data-fair]');
        if (!b) return;
        const [kind, item] = (b.parentElement.querySelector('select').value || ':').split(':');
        b.disabled = true;
        try { take(await call({ action: 'fair_enter', contest: b.dataset.fair, kind, item })); }
        catch (err) { if (window.NADialog) NADialog.alert(err.message); b.disabled = false; }
    });

    // 📋 The order board and 🧬 the almanac
    function paintBoard() {
        const orders = st.orders || [], days = (s) => s >= 86400 ? `${Math.ceil(s / 86400)} days left` : `${Math.max(1, Math.round(s / 3600))} h left`;
        $('gFilled').textContent = st.filled ? `${st.filled} filled` : '';
        const icon = (seed) => cropImg(seed, 22);
        const total = (o) => Object.values(o.needs).reduce((a, b) => a + b, 0), have = (o) => Object.values(o.have).reduce((a, b) => a + b, 0);
        $('gOrders').innerHTML = (orders.length ? `<div class="g-orders">${orders.map(o => `<div class="g-order${o.dish ? ' dish' : ''}">
                <span class="e">${o.dish ? o.emoji : icon(Object.keys(o.needs)[0])}</span>
                <div><b>${o.dish ? esc(o.dish) : esc(o.what)}</b> <small>for ${esc(o.from)} · ${days(o.left)}</small>
                ${o.dish || Object.keys(o.needs).length > 1 ? `<small class="g-parts">${Object.entries(o.needs).map(([k, n]) => `${icon(k)} ${o.have[k] || 0}/${n}`).join(' · ')}</small>` : ''}</div>
                <span class="pay">🍅 ${o.reward}</span>
                ${Object.keys(o.needs).some(k => (o.have[k] || 0) < o.needs[k] && (st.shelf || {})[k])
                    || (o.dish && ((st.kitchen || {}).pantry || []).some(d => d.name === o.dish))
                    ? `<button type="button" class="na-btn na-primary g-give" data-give="${o.id}">${o.dish && ((st.kitchen || {}).pantry || []).some(d => d.name === o.dish) ? '🍲 Give the dish' : '🧺 Give'}</button>` : ''}
                <div class="g-bar"><i style="width:${Math.round(have(o) / total(o) * 100)}%"></i></div></div>`).join('')}</div>`
            : '<p class="muted g-small">No orders right now. A new one goes up each day.</p>')
            + `<p class="muted g-small">Up to ${st.orders_max} at a time, a new one each day. Give them crops from your shelf (🧺); tomatoes from orders count toward your next spin.</p>`;
        // 🧺 the shelf: what's been harvested and not given yet
        const shelf = Object.entries(st.shelf || {});
        if ($('gShelf')) $('gShelf').innerHTML = shelf.length
            ? `<div class="g-shelf">${shelf.map(([k, n]) => {
                // 🧬 mutations sit in jars of their own, looking like themselves; the ordinary ones share a jar
                const odd = (st.odd_shelf || {})[k] || [];
                const plain = n - odd.reduce((t, o) => t + o.n, 0);
                return (plain > 0 ? `<div class="g-jar" title="${esc(prizeOf(k).name.replace(/ seeds$/, ''))}"><span class="e">${icon(k)}</span><b>×${plain}</b></div>` : '')
                    + odd.map(o => `<div class="g-jar is-odd${o.rare ? ' is-rare' : ''}" title="🧬 ${esc(o.name)}${o.rare ? ' (rare)' : ''}: a mutation. The kitchen uses it first, for a fine dish.">
                        <span class="e">${icon(o.seed)}</span><b>×${o.n}</b><i class="g-jar-tag">${o.emoji}</i></div>`).join('');
              }).join('')}</div>
               <p class="muted g-small">Harvests land here (up to ${st.shelf_max} of each; more goes to the compost). Hand them to an order or to the cottage.</p>`
            : '<p class="muted g-small">Empty. Harvest something ripe and it lands here, ready to give to an order.</p>';
        const al = st.almanac || [], found = al.filter(a => a.got);
        $('gAlmanacCount').textContent = `${found.length} of ${al.length}`;
        $('gAlmanac').innerHTML = `<p class="muted g-small">About 1 harvest in ${st.mutation_odds} comes out strange. Most give triple compost; the gold-edged ones give a free spin. Each one also gives its seed: plant it to try for another.</p>
            <div class="g-almanac">${al.map(a => a.got ? `<div class="g-mut${a.rare ? ' rare' : ''}" title="${a.rare ? 'A free spin' : 'Triple compost'}"><span class="e">${a.emoji}</span>
                <div>${esc(a.name)}<small>${a.rare ? 'rare · a spin' : 'triple compost'}${a.got > 1 ? ` · ×${a.got}` : ''}</small></div></div>`
                : `<div class="g-mut unknown${a.rare ? ' rare' : ''}"><span class="e">❔</span><div>???<small>${esc(prizeOf(a.crop).name.replace(/ seeds$/, ''))}${a.rare ? ' · rare' : ''}</small></div></div>`).join('')}</div>`;
        // A new mutation since they last looked: say so once
        const m = st.mutation;
        let seen = null;
        try { seen = localStorage.getItem('na-garden-mutation'); } catch (e) { /* private window */ }
        if (seen === null) { try { localStorage.setItem('na-garden-mutation', m ? m.at : 1); } catch (e) { /* no memory here */ } }
        else if (m && m.at > +seen) {
            try { localStorage.setItem('na-garden-mutation', m.at); } catch (e) { /* this page only */ }
            const a = al.find(x => x.id === m.id);
            if (a && window.NATomato) NATomato.toast(`🧬 A mutation! ${a.emoji} ${a.name}`, a.rare ? 'A free spin is waiting at the Sauce-o-Matic.' : 'Triple compost. It went into the almanac.');
        }
    }

    load();
    setInterval(() => { if (!document.hidden) load(); }, 60000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && st) load(); });
})();
