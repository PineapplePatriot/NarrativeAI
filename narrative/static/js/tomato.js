/* 🍅 The tomato: a long wait (a slow reply, a long Penafora turn, a book job) shows a tomato to throw at the screen.
   Each throw lands on a random spot and splats for a moment. Throw enough and the secret Tomato Pit opens: a page
   for throwing as many as you like, with achievements and skins (colours, vegetables, objects) and a share card.
   Progress is kept on the account (tomatoes/state/): this browser keeps a copy and sends what it threw since the
   last sync every few seconds, so two devices add up instead of overwriting each other.
   Pages say when they're waiting: NATomato.watch(() => isWaiting, 'chat' | 'bulba').
   Throws from the waiting tomato on a chat or Penafora count twice over: in the total, and "in the wild" (`wild`), which
   the leaderboard ranks (mainapp/tomatoes.py). The Pit's own field and the splat wall add to the total only. */
(function () {
    if (window.NATomato) return;
    const PIT = (document.currentScript && document.currentScript.dataset.pit) || '';
    const SHOW_AFTER = 10;   // seconds of waiting before the tomato shows up
    const LINGER = 5;        // seconds it stays after the wait ends (so it doesn't vanish under the cursor)
    const KEY = 'na-tomatoes';
    const PENDING = 'na-tomatoes-pending';  // thrown here, not yet on the account
    const STATE = (document.currentScript && document.currentScript.dataset.state) || '';
    const CSRF = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || '';

    // --- Skins: colours, vegetables, objects. `at`: total throws to unlock; `ach`: an achievement unlocks it ---
    const FRAMES = ['frame_vine', 'frame_tomato', 'frame_laurel', 'frame_lace', 'frame_starry', 'frame_gilded'];
    const SKINS = [
        { id: 'tomato', name: 'Tomato', emoji: '🍅', color: '#e0352b', at: 0, kind: 'Colours' },
        { id: 'green', name: 'Green tomato', emoji: '🍅', filter: 'hue-rotate(95deg) saturate(1.2)', color: '#5aa83a', at: 25, kind: 'Colours' },
        { id: 'golden', name: 'Golden tomato', emoji: '🍅', filter: 'hue-rotate(38deg) saturate(1.6) brightness(1.15)', color: '#f2b72c', at: 75, kind: 'Colours' },
        { id: 'heirloom', name: 'Purple heirloom', emoji: '🍅', filter: 'hue-rotate(275deg) saturate(1.1)', color: '#8e3fb8', at: 150, kind: 'Colours' },
        { id: 'ghost', name: 'Ghost tomato', emoji: '🍅', filter: 'grayscale(1) brightness(1.6) opacity(.75)', color: '#dfe6ee', at: 400, kind: 'Colours' },
        { id: 'carrot', name: 'Carrot', emoji: '🥕', color: '#f07b1d', at: 50, kind: 'Vegetables' },
        { id: 'eggplant', name: 'Eggplant', emoji: '🍆', color: '#6b2f87', at: 100, kind: 'Vegetables' },
        { id: 'broccoli', name: 'Broccoli', many: 'Broccoli', emoji: '🥦', color: '#3f9b3a', at: 200, kind: 'Vegetables' },
        { id: 'corn', name: 'Corn', many: 'Corncobs', emoji: '🌽', color: '#f5cf3a', at: 300, kind: 'Vegetables' },
        { id: 'pepper', name: 'Chili', many: 'Chilies', emoji: '🌶️', color: '#d4231c', at: 500, kind: 'Vegetables' },
        { id: 'onion', name: 'Onion', emoji: '🧅', color: '#e9c9a8', at: 750, kind: 'Vegetables' },
        { id: 'potato', name: 'Potato', emoji: '🥔', color: '#b98a4e', at: 1000, kind: 'Vegetables', note: "Bulba's cousin. Bulba is not amused." },
        { id: 'egg', name: 'Egg', emoji: '🥚', color: '#f7e27a', ach: 'patient', kind: 'Objects' },
        { id: 'pie', name: 'Cream pie', emoji: '🥧', color: '#f6ecd2', ach: 'night', kind: 'Objects' },
        { id: 'balloon', name: 'Water balloon', emoji: '🎈', color: '#4aa8e8', ach: 'rage', kind: 'Objects' },
        { id: 'sock', name: 'Old sock', emoji: '🧦', color: '#9aa3ad', at: 1500, kind: 'Objects' },
        { id: 'fish', name: 'Fish', many: 'Fish', emoji: '🐟', color: '#6f9fc2', at: 2500, kind: 'Objects' },
        { id: 'floppy', name: 'Floppy disk', emoji: '💾', color: '#3a4250', at: 5000, kind: 'Objects' },
        { id: 'trophy', name: 'Trophy', emoji: '🏆', color: '#e8b923', at: 10000, kind: 'Objects' },
        { id: 'star', name: 'Lucky star', emoji: '🌟', color: '#ffe066', ach: 'lucky', kind: 'Objects' },
        // Wild
        { id: 'cheese', name: 'Cheese wheel', emoji: '🧀', color: '#f6c445', at: 125, kind: 'Wild' },
        { id: 'pizza', name: 'Pizza slice', emoji: '🍕', color: '#e8743b', at: 250, kind: 'Wild' },
        { id: 'banana', name: 'Banana peel', emoji: '🍌', color: '#f5d547', at: 350, kind: 'Wild', note: 'Classic.' },
        { id: 'watermelon', name: 'Watermelon', emoji: '🍉', color: '#e94b5a', at: 600, kind: 'Wild' },
        { id: 'cake', name: 'Birthday cake', emoji: '🎂', color: '#f5b8d0', at: 900, kind: 'Wild' },
        { id: 'rainbow', name: 'Rainbow tomato', emoji: '🍅', random: true, color: '#e0352b', at: 1250, kind: 'Wild', note: 'A different colour every throw.' },
        { id: 'duck', name: 'Duck', emoji: '🦆', color: '#7fb069', at: 2000, kind: 'Wild', note: 'It volunteered.' },
        { id: 'octopus', name: 'Octopus', emoji: '🐙', color: '#2a1f3d', at: 3500, kind: 'Wild', note: 'Splats in ink.' },
        { id: 'sneaker', name: 'Sneaker', emoji: '👟', color: '#d9dde3', at: 4000, kind: 'Wild' },
        { id: 'unicorn', name: 'Unicorn', emoji: '🦄', random: true, color: '#f5b8d0', ach: 'wardrobe', kind: 'Wild' },
        // Weird
        { id: 'invisible', name: 'Invisible tomato', emoji: '🍅', filter: 'opacity(.12)', color: 'rgba(255,255,255,.12)', at: 6000, kind: 'Weird', note: 'Are you sure you threw something?' },
        { id: 'brain', name: 'Brain', emoji: '🧠', color: '#f1a7b5', at: 7500, kind: 'Weird', note: 'Big brain move.' },
        { id: 'tooth', name: 'Tooth', emoji: '🦷', color: '#f2efe6', at: 15000, kind: 'Weird', note: "Don't ask where it came from." },
        { id: 'mushroom', name: 'Mushroom', emoji: '🍄', color: '#d6453d', at: 25000, kind: 'Weird' },
        { id: 'planet', name: 'Small planet', emoji: '🪐', color: '#d9a35b', at: 50000, kind: 'Weird', note: 'Throwing is relative.' },
        { id: 'eye', name: 'Eye', emoji: '👁️', color: '#e8eef5', ach: 'midnight', kind: 'Weird', note: 'It saw you.' },
        { id: 'melting', name: 'Melting face', emoji: '🫠', color: '#f5c542', ach: 'answer', kind: 'Weird' },
        { id: 'crystal', name: 'Crystal ball', emoji: '🔮', color: '#8e6ee6', ach: 'boo', kind: 'Weird', note: 'It predicted this.' },
        { id: 'ufo', name: 'UFO', emoji: '🛸', color: '#9fb3c8', ach: 'hundredk', kind: 'Weird' },
        { id: 'realghost', name: 'An actual ghost', emoji: '👻', color: '#eef2f7', ach: 'million', kind: 'Weird', note: 'It was always going to be this.' },
        // 🎰 From the Sauce-o-Matic (mainapp/tomato_machine.py PRIZES): unlocked by winning them
        { id: 'pickle', name: 'Pickle', emoji: '🥒', img: '/static/img/tomato/skins/pickle.svg', color: '#6a9f3a', prize: true, kind: 'Sauce-o-Matic', note: 'Briny. Aerodynamic.' },
        { id: 'dumpling', name: 'Dumpling', emoji: '🥟', img: '/static/img/tomato/skins/dumpling.svg', color: '#f1dcb0', prize: true, kind: 'Sauce-o-Matic', note: 'Too cute to throw. Throw it anyway.' },
        { id: 'duckling', name: 'Rubber duckling', emoji: '🐤', img: '/static/img/tomato/skins/duckling.svg', color: '#ffd43b', prize: true, kind: 'Sauce-o-Matic', note: 'Squeaks on impact.' },
        { id: 'snow', name: 'Snow tomato', emoji: '🍅', img: '/static/img/tomato/skins/snow.svg', color: '#dff3ff', prize: true, kind: 'Sauce-o-Matic', note: 'Winter only, in the machine.' },
        { id: 'blossom', name: 'Blossom tomato', emoji: '🌸', img: '/static/img/tomato/skins/blossom.svg', color: '#f7a8c8', prize: true, kind: 'Sauce-o-Matic', note: 'Spring only, in the machine.' },
        { id: 'sunburnt', name: 'Sunburnt tomato', emoji: '🍅', img: '/static/img/tomato/skins/sunburnt.svg', color: '#b3140c', prize: true, kind: 'Sauce-o-Matic', note: 'Summer only, in the machine.' },
        { id: 'jack', name: "Jack-o'-tomato", emoji: '🎃', img: '/static/img/tomato/skins/jack.svg', color: '#f08a1c', prize: true, kind: 'Sauce-o-Matic', note: 'Autumn only, in the machine.' },
        { id: 'lantern_tomato', name: 'Lantern tomato', emoji: '🍅', img: '/static/img/tomato/skins/lantern_tomato.svg', color: '#ff9a3c', prize: true, kind: 'Sauce-o-Matic', note: 'Lantern Night banner. Glows from the inside.' },
        { id: 'tomarrot', name: 'Tomarrot', emoji: '🥕', img: '/static/img/tomato/skins/tomarrot.svg', color: '#ee5a25', prize: true, kind: 'Sauce-o-Matic', note: "Il Dattore's finest cross. Flies true, lands confused." },
        { id: 'mandrake', name: 'Mandrake', emoji: '🫚', img: '/static/img/tomato/skins/mandrake.svg', color: '#d8b98a', prize: true, kind: 'Sauce-o-Matic', note: 'Screams on impact. Earmuffs advised.' },
        { id: 'baguette', name: 'Baguette', emoji: '🥖', img: '/static/img/tomato/skins/baguette.svg', color: '#d99a4e', prize: true, kind: 'Sauce-o-Matic', note: "Mirela's day-old. Still crusty. Still dangerous." },
        { id: 'spoon', name: 'Silver spoon', emoji: '🥄', img: '/static/img/tomato/skins/spoon.svg', color: '#c2cad6', prize: true, kind: 'Sauce-o-Matic', note: "Sir Corvin's. Borrowed. He'll want it back." },
        { id: 'globe_tomato', name: 'Snow globe tomato', emoji: '🔮', img: '/static/img/tomato/snow_globe.png', color: '#e9f4ff', prize: true, kind: 'Sauce-o-Matic', note: 'First Snow banner. A whole winter inside a tomato.' },
    ];
    // A skin drawn from a picture (img) instead of an emoji, as HTML; canvases draw the picture themselves
    const face = (s) => s.img ? `<img class="na-tom-img" src="${s.img}" alt="">` : s.emoji;
    // How a skin looks on this throw: most always the same, "random" ones (rainbow, unicorn) a new colour each time
    function look(s, lucky) {
        if (lucky) return { color: '#ffd23f', filter: 'hue-rotate(38deg) saturate(1.8) brightness(1.2)' };
        if (!s.random) return { color: s.color, filter: s.filter || '' };
        const h = Math.floor(Math.random() * 360);
        return { color: `hsl(${h}, 85%, 58%)`, filter: s.emoji === '🍅' ? `hue-rotate(${h}deg) saturate(1.4)` : '' };
    }

    const ACHIEVEMENTS = [
        { id: 'first', name: 'First blood', about: 'Threw your first tomato.' },
        { id: 'pit', name: 'Down the pit', about: 'Found the Tomato Pit.' },
        { id: 'hundred', name: 'Sauce', about: '100 tomatoes.' },
        { id: 'thousand', name: 'Passata', about: '1,000 tomatoes.' },
        { id: 'tenk', name: 'Salad bar', about: '10,000 tomatoes. Please go outside.' },
        { id: 'patient', name: 'Patient critic', about: 'Threw something during 10 real waits.', unlocks: 'egg' },
        { id: 'long', name: 'Long haul', about: 'Kept throwing through a wait over a minute.' },
        { id: 'rage', name: 'Rage', about: '30 throws in 10 seconds.', unlocks: 'balloon' },
        { id: 'berserk', name: 'Berserk', about: '60 throws in 10 seconds. Is your hand okay?' },
        { id: 'night', name: 'Night owl', about: 'Threw between 2 and 5 in the morning.', unlocks: 'pie' },
        { id: 'regular', name: 'Regular', about: 'Threw on 7 different days.' },
        { id: 'collector', name: 'Collector', about: 'Unlocked 10 skins.' },
        { id: 'lucky', name: 'Lucky splat', about: 'A one-in-500 golden splat.', unlocks: 'star' },
        { id: 'fivek', name: 'Ketchup factory', about: '5,000 tomatoes.' },
        { id: 'fiftyk', name: 'Harvest season', about: '50,000 tomatoes.' },
        { id: 'hundredk', name: 'Greenhouse', about: '100,000 tomatoes. That was a whole field.' },
        { id: 'marathon', name: 'Marathon', about: 'Kept throwing through a wait over three minutes.' },
        { id: 'devoted', name: 'Devoted critic', about: 'Threw on 30 different days.' },
        { id: 'wardrobe', name: 'Wardrobe', about: 'Threw with 5 different skins.' },
        { id: 'everything', name: 'Completionist', about: 'Unlocked every skin (secrets aside).' },
        // 👻 Secrets: hidden until earned
        { id: 'million', name: 'A Million', about: '1,000,000 tomatoes. We are impressed. And a little worried.', secret: true },
        { id: 'traitor', name: 'Traitor', about: 'Threw 100 potatoes. Bulba saw that.', secret: true },
        { id: 'boo', name: 'Boo', about: 'Threw 100 ghost tomatoes.', secret: true },
        { id: 'midnight', name: 'Witching hour', about: 'Threw at exactly midnight.', secret: true },
        { id: 'answer', name: 'The answer', about: 'The 42nd throw of a single wait.', secret: true },
        { id: 'leet', name: '1337', about: 'Your 1,337th tomato.', secret: true },
    ];

    const css = `
.na-tom-btn { position: fixed; right: 0; top: 42%; z-index: 9000; display: flex; align-items: center; gap: 8px;
    background: rgba(20, 22, 34, .92); color: #f1f5f9; border: 1px solid rgba(255,255,255,.15); border-right: none;
    border-radius: 999px 0 0 999px; padding: 6px 12px 6px 6px; box-shadow: 0 8px 24px rgba(0,0,0,.4); font: inherit;
    font-size: .85rem; cursor: pointer; animation: naTomIn .35s cubic-bezier(.2,1.6,.4,1); transition: opacity .4s; }
.na-tom-btn .na-tom-face { font-size: 1.9rem; line-height: 1; display: inline-block; transition: transform .1s; }
.na-tom-btn:active .na-tom-face { transform: scale(.85) rotate(-15deg); }
.na-tom-btn small { opacity: .7; display: block; font-size: .72rem; }
.na-tom-btn.thrown .na-tom-line { display: none; }  /* after the first throw: just the tomato and the count */
/* On a phone it's a small tab at the edge, low and see-through, so the story stays readable */
@media (max-width: 600px) {
    .na-tom-btn { top: auto; bottom: 150px; padding: 4px 8px 4px 4px; gap: 4px; opacity: .85; }
    .na-tom-btn .na-tom-line { display: none; }
    .na-tom-btn .na-tom-face { font-size: 1.5rem; }
    .na-tom-btn small { font-size: .66rem; }
    .na-tom-pit-link { top: auto; bottom: 200px; }
}
.na-tom-btn.fading { opacity: 0; pointer-events: none; }
.na-tom-pit-link { position: fixed; right: 8px; top: calc(42% - 54px); z-index: 9000; background: #7c3aed; color: #fff; padding: 8px 14px;
    border-radius: 12px; text-decoration: none; font-size: .85rem; box-shadow: 0 8px 24px rgba(0,0,0,.4); animation: naTomIn .4s ease-out; }
.na-tom-fly { position: fixed; z-index: 9001; pointer-events: none; font-size: 2rem; line-height: 1; will-change: transform;
    transition: transform .32s cubic-bezier(.3,.1,.6,1); }
.na-tom-splat { position: fixed; z-index: 8999; pointer-events: none; width: 120px; height: 120px; margin: -60px 0 0 -60px;
    animation: naTomSplat 1.5s ease-out forwards; }
.na-tom-splat .na-tom-bit { position: absolute; left: 50%; top: 50%; font-size: 1.6rem; transform: translate(-50%,-50%) rotate(var(--r)); opacity: .85; }
.na-tom-toasts { position: fixed; left: 50%; top: 18px; transform: translateX(-50%); z-index: 9002; display: flex;
    flex-direction: column; align-items: center; gap: 8px; pointer-events: none; width: max-content; max-width: calc(100vw - 32px); }
.na-tom-toast { background: rgba(20,22,34,.95);
    color: #f8fafc; border: 1px solid rgba(255,255,255,.18); border-radius: 12px; padding: 10px 16px; font-size: .9rem;
    box-shadow: 0 10px 30px rgba(0,0,0,.45); animation: naTomToast 3.2s ease-in-out forwards; pointer-events: none; text-align: center; }
.na-tom-toast b { display: block; }
@keyframes naTomIn { from { transform: scale(.4) translateY(30px); opacity: 0; } to { transform: none; opacity: 1; } }
@keyframes naTomSplat { 0% { transform: scale(.3); opacity: 1; } 12% { transform: scale(1.08); } 20% { transform: scale(1); opacity: 1; }
    100% { transform: scale(1.04) translateY(14px); opacity: 0; } }
@keyframes naTomToast { 0% { opacity: 0; transform: translateY(-10px); } 10%, 85% { opacity: 1; transform: none; }
    100% { opacity: 0; transform: translateY(-6px); } }
@media (prefers-reduced-motion: reduce) { .na-tom-btn, .na-tom-pit-link { animation: none; } .na-tom-fly { transition: none; }
    .na-tom-splat { animation: naTomFade .9s linear forwards; } }
@keyframes naTomFade { from { opacity: 1; } to { opacity: 0; } }
.na-hatted .potato, .na-hatted #bulbaBtn .emoji-icon { position: relative; display: inline-block; }
.na-hatted .potato::before, .na-hatted #bulbaBtn .emoji-icon::before { content: var(--na-bulba-hat); position: absolute; left: 50%;
    top: -.5em; transform: translateX(-50%) rotate(-10deg); font-size: .62em; line-height: 1; pointer-events: none; }
.na-tr { position: fixed; z-index: 9003; pointer-events: none; font-size: 14px; line-height: 1; margin: -7px 0 0 -7px;
    animation: naTr 1s ease-out forwards; }
.na-tr-ketchup { width: 7px; height: 9px; margin: -4px 0 0 -3px; background: #d4231c; border-radius: 50% 50% 50% 50% / 60% 60% 40% 40%;
    animation-name: naTrDrip; }
.na-tr-leaf { animation-name: naTrLeaf; }
@keyframes naTr { from { opacity: 1; transform: scale(1); } to { opacity: 0; transform: translate(var(--dx), -18px) scale(.4) rotate(90deg); } }
@keyframes naTrDrip { from { opacity: .95; transform: none; } to { opacity: 0; transform: translateY(26px) scaleY(1.5); } }
@keyframes naTrLeaf { from { opacity: 1; transform: none; } to { opacity: 0; transform: translate(var(--dx), 30px) rotate(200deg); } }
/* 🖼️ Name frames (mainapp/tomato_machine.py, kind "frame"): an ornament each side (static/img/tomato/frames), a border */
.na-frame { position: relative; display: inline-block; padding: 0 9px; margin: 0 14px; border-radius: 999px; border: 1.5px solid var(--na-fc, #888); line-height: 1.5; }
.na-frame::before, .na-frame::after { content: ''; position: absolute; top: 50%; width: 15px; height: 22px; margin-top: -11px; background: var(--na-fo) center / contain no-repeat; pointer-events: none; }
.na-frame::before { left: -15px; } .na-frame::after { right: -15px; transform: scaleX(-1); }
.na-frame.frame_vine { --na-fc: #3f9b3a; --na-fo: url(/static/img/tomato/frames/frame_vine.svg); }
.na-frame.frame_tomato { --na-fc: #e0352b; --na-fo: url(/static/img/tomato/frames/frame_tomato.svg); }
.na-frame.frame_laurel { --na-fc: #e8b923; --na-fo: url(/static/img/tomato/frames/frame_laurel.svg); }
.na-frame.frame_lace { --na-fc: #ff9fb8; --na-fo: url(/static/img/tomato/frames/frame_lace.svg); border-style: dotted; border-width: 2px; }
.na-frame.frame_starry { --na-fc: #7b8cf0; --na-fo: url(/static/img/tomato/frames/frame_starry.svg); background: linear-gradient(90deg, #1c2347, #2c2f6b); color: #eef2ff; animation: na-twinkle 3s ease-in-out infinite; }
.na-frame.frame_gilded { --na-fc: #e8b923; --na-fo: url(/static/img/tomato/frames/frame_gilded.svg); border-width: 2.5px; box-shadow: inset 0 0 0 1px #9c7412, 0 0 6px rgba(232, 185, 35, .35); }
@keyframes na-twinkle { 50% { box-shadow: 0 0 8px rgba(123, 140, 240, .6); } }
@media (prefers-reduced-motion: reduce) { .na-frame.frame_starry { animation: none; } }
.na-tom-img { display: inline-block; width: 1.2em; height: 1.2em; object-fit: contain; vertical-align: -.25em; }
.na-tr-snow { color: #ffffff; text-shadow: 0 0 4px rgba(120, 180, 255, .9); font-size: 13px; animation-name: naTrSnow; animation-duration: 1.6s; }
@keyframes naTrSnow { from { opacity: 1; transform: none; } to { opacity: 0; transform: translate(var(--dx), 38px) rotate(180deg); } }
.na-companion-globe { width: 46px; height: 56px; animation: naGlBob 5s ease-in-out infinite; transform-origin: 50% 100%; bottom: 6px; }
.na-companion-globe img { width: 100%; height: 100%; object-fit: contain; filter: drop-shadow(0 3px 6px rgba(0, 0, 0, .35)); }
.na-companion-globe.shake { animation: naGlShake .7s ease-in-out; }
@keyframes naGlBob { 0%, 100% { transform: rotate(-2deg); } 50% { transform: rotate(2deg) translateY(-2px); } }
@keyframes naGlShake { 0%, 100% { transform: none; } 15% { transform: rotate(-16deg) translateX(-4px); } 35% { transform: rotate(14deg) translateX(4px); }
    55% { transform: rotate(-10deg); } 75% { transform: rotate(6deg); } }
.na-snowfall { position: fixed; top: -20px; z-index: 9001; pointer-events: none; color: #fff; text-shadow: 0 0 5px rgba(110, 170, 255, .9);
    animation: naSnowfall linear forwards; }
@keyframes naSnowfall { from { transform: translate(0, 0) rotate(0); opacity: 0; } 8% { opacity: 1; } 85% { opacity: .9; }
    to { transform: translate(var(--dx), 105vh) rotate(var(--r)); opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .na-companion-globe, .na-companion-globe.shake { animation: none; } }
.na-tr-wisp { width: 11px; height: 15px; margin: -8px 0 0 -5px; border-radius: 50% 50% 45% 45% / 65% 65% 35% 35%;
    background: radial-gradient(circle at 50% 68%, #ffffff 0 22%, #9ff8ef 40%, #3fc6ff 70%, rgba(62, 120, 255, .3) 90%);
    box-shadow: 0 0 12px 5px rgba(98, 220, 255, .75), 0 0 26px 8px rgba(62, 140, 255, .35); animation-name: naTrWisp; animation-duration: 1.3s; }
@keyframes naTrWisp { from { opacity: .95; transform: scale(1); } 50% { opacity: .8; transform: translate(calc(var(--dx) * .4), -14px) scale(.9) skewX(8deg); }
    to { opacity: 0; transform: translate(var(--dx), -34px) scale(.3) skewX(-10deg); } }
.na-companion { position: fixed; left: 14px; bottom: 0; z-index: 9002; width: 34px; height: 76px; padding: 0; border: 0; background: none;
    cursor: pointer; transform-origin: 50% 0; animation: naClSway 4.5s ease-in-out infinite; }
.na-companion i { position: absolute; left: 50%; transform: translateX(-50%); display: block; }
.na-cl-string { top: 0; width: 2px; height: 26px; background: #6b4a2a; }
.na-cl-body { top: 24px; width: 30px; height: 34px; border-radius: 40% 40% 42% 42%; background:
    repeating-linear-gradient(90deg, rgba(120, 20, 10, .35) 0 2px, transparent 2px 8px), radial-gradient(circle at 50% 55%, #ffd36b, #ff8a2a 45%, #c8321c 85%);
    box-shadow: 0 0 18px 4px rgba(255, 150, 60, .45), inset 0 -3px 0 rgba(90, 20, 10, .35); }
.na-cl-body::before, .na-cl-body::after { content: ''; position: absolute; left: 3px; right: 3px; height: 4px; background: #3d2414; border-radius: 2px; }
.na-cl-body::before { top: -2px; } .na-cl-body::after { bottom: -2px; }
.na-cl-tassel { top: 60px; width: 6px; height: 12px; background: linear-gradient(#c8321c, #ffb347); border-radius: 0 0 3px 3px; }
.na-companion.flicker .na-cl-body { animation: naClFlicker .9s ease-out; }
@keyframes naClSway { 0%, 100% { transform: rotate(-4deg); } 50% { transform: rotate(4deg); } }
@keyframes naClFlicker { 0%, 100% { filter: none; } 15% { filter: brightness(.55); } 30% { filter: brightness(1.6); } 45% { filter: brightness(.8); } 60% { filter: brightness(1.35); } }
@media (prefers-reduced-motion: reduce) { .na-companion { animation: none; } .na-companion.flicker .na-cl-body { animation: none; } }
@media (max-width: 760px) { .na-companion { transform: scale(.8); left: 6px; } .na-companion-globe { transform: none; width: 38px; height: 46px; } }
@media print { .na-companion { display: none; } }
.na-tr-notes { color: #b06ad8; font-size: 13px; font-weight: 700; animation-name: naTrNote; animation-duration: 1.3s; }
@keyframes naTrNote { from { opacity: 1; transform: none; } to { opacity: 0; transform: translate(var(--dx), -30px) rotate(-15deg); } }
.na-tr-fly { width: 5px; height: 5px; margin: -2px 0 0 -2px; border-radius: 50%; background: #fff6a8;
    box-shadow: 0 0 6px 3px rgba(255, 226, 90, .75), 0 0 14px 5px rgba(255, 190, 60, .3); animation-name: naTrFly; animation-duration: 1.8s; }
@keyframes naTrFly { 0% { opacity: 0; } 20% { opacity: 1; } 60% { opacity: .4; } 75% { opacity: .9; }
    100% { opacity: 0; transform: translate(var(--dx), -40px); } }
.na-tr-seed { width: 4px; height: 6px; margin: -3px 0 0 -2px; border-radius: 50% 50% 50% 50% / 60% 60% 40% 40%; background: #8a5a2b;
    animation-name: naTrSeed; animation-duration: .9s; animation-timing-function: cubic-bezier(.4, 0, 1, 1); }
@keyframes naTrSeed { from { opacity: 1; transform: none; } to { opacity: 0; transform: translate(var(--dx), 34px) rotate(160deg); } }
.na-tr-petal { width: 8px; height: 6px; margin: -3px 0 0 -4px; border-radius: 80% 10% 80% 10%; background: linear-gradient(135deg, #ff9fb5, #e0446a);
    animation-name: naTrPetal; animation-duration: 1.7s; }
@keyframes naTrPetal { from { opacity: 1; transform: none; } 50% { transform: translate(calc(var(--dx) * -.5), 14px) rotate(140deg); }
    to { opacity: 0; transform: translate(var(--dx), 36px) rotate(320deg); } }
.na-companion.na-companion-peek { width: 44px; height: 44px; bottom: -4px; animation: naPeek 7s ease-in-out infinite; transform-origin: 50% 100%; }
.na-companion-peek .na-pk { position: static; transform: none; font-size: 34px; line-height: 44px; filter: drop-shadow(0 2px 4px rgba(0, 0, 0, .35)); }
.na-companion-peek.na-pk-perch .na-pk { transform: scaleX(-1); }
.na-companion-peek.hop { animation: naPkHop .7s ease-out; }
@keyframes naPeek { 0%, 100% { transform: translateY(14px); } 18%, 70% { transform: translateY(0) rotate(-3deg); } 44% { transform: translateY(0) rotate(3deg); } }
@keyframes naPkHop { 0%, 100% { transform: none; } 35% { transform: translateY(-22px) rotate(-8deg); } 60% { transform: translateY(-6px) rotate(5deg); } }
@media (prefers-reduced-motion: reduce) { .na-companion.na-companion-peek, .na-companion-peek.hop { animation: none; } }`;
    const style = document.createElement('style');
    style.textContent = css;
    document.head.appendChild(style);

    // --- What's kept: the account's state, a copy here, and the throws not yet sent ---
    const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } };
    const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* private window */ } };
    const blank = () => ({ count: 0, wild: 0, skin: 'tomato', ach: {}, days: [], waits: 0, found: false, best10: 0 });
    let data = Object.assign(blank(), read(KEY) || {});
    let pending = Object.assign({ add: 0, add_waits: 0, add_wild: 0, add_golden: 0 }, read(PENDING) || {});
    if (STATE && !data.synced && data.count) {  // kept only in this browser before: it goes to the account once
        pending.add += data.count;
        pending.add_waits += data.waits || 0;
    }
    function save() { write(KEY, data); write(PENDING, pending); }

    function merge(server) {  // the account's state plus what's still on its way there
        const badges = server.new_badges || [];  // 🏅 each achievement is also a badge to wear (in the Sauce-o-Matic)
        delete server.new_badges;
        if (badges.length === 1) toast('🏅 New badge', `${badges[0]}. Wear it next to your name in the Sauce-o-Matic.`);
        else if (badges.length) toast(`🏅 ${badges.length} new badges`, `${badges.slice(0, 4).map(b => b.split(' ')[0]).join(' ')}${badges.length > 4 ? ' …' : ''} Wear one next to your name in the Sauce-o-Matic.`);
        const ach = Object.assign({}, data.ach, server.ach || {});
        const bySkin = data.bySkin || {};  // kept in this browser (what it unlocks is on the account)
        data = Object.assign(blank(), server, { bySkin,
            count: (server.count || 0) + pending.add, waits: (server.waits || 0) + pending.add_waits,
            wild: (server.wild || 0) + (pending.add_wild || 0),
            prize_skins: server.prize_skins || data.prize_skins || [], worn: server.worn || {},
            ach, days: [...new Set([...(server.days || []), ...data.days])].slice(-30),
            best10: Math.max(server.best10 || 0, data.best10 || 0), found: !!(server.found || data.found),
            skin: pending.skin || server.skin || data.skin, synced: true,
        });
        save();
        changed();
        wear();
    }
    let syncTimer = null, syncing = false;
    function later() { clearTimeout(syncTimer); syncTimer = setTimeout(sync, 3000); }
    async function sync(leaving = false) {
        if (!STATE || syncing) return;
        clearTimeout(syncTimer);
        const sent = pending;
        pending = { add: 0, add_waits: 0, add_wild: 0, add_golden: 0 };
        save();
        const body = { add: sent.add, add_waits: sent.add_waits, add_wild: sent.add_wild || 0, add_golden: sent.add_golden || 0, ach: data.ach, days: data.days, best10: data.best10,
                       found: data.found, ...(sent.skin ? { skin: sent.skin } : {}) };
        syncing = true;
        try {
            const resp = await fetch(STATE, { method: 'POST', keepalive: leaving, credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF() }, body: JSON.stringify(body) });
            if (!resp.ok) throw new Error('not saved');
            if (!leaving) merge(await resp.json());
        } catch (e) {  // not saved: it goes with the next sync
            pending = { add: pending.add + sent.add, add_waits: pending.add_waits + sent.add_waits,
                        add_wild: (pending.add_wild || 0) + (sent.add_wild || 0),
                        add_golden: (pending.add_golden || 0) + (sent.add_golden || 0),
                        ...(pending.skin || sent.skin ? { skin: pending.skin || sent.skin } : {}) };
            save();
        } finally { syncing = false; }
    }
    addEventListener('pagehide', () => { if (pending.add || pending.add_waits || pending.add_wild || pending.skin) sync(true); });
    document.addEventListener('visibilitychange', () => { if (document.hidden && (pending.add || pending.skin)) sync(true); });

    const skin = (id = data.skin) => SKINS.find(s => s.id === id) || SKINS[0];
    const unlocked = s => (s.prize ? (data.prize_skins || []).includes(s.id) : s.ach ? !!data.ach[s.ach] : data.count >= s.at);
    const listeners = [];
    const changed = () => listeners.forEach(fn => { try { fn(data); } catch (e) { /* a page's own problem */ } });

    function toast(title, text) {
        const t = document.createElement('div');
        t.className = 'na-tom-toast';
        t.innerHTML = `<b></b><span></span>`;
        t.querySelector('b').textContent = title;
        t.querySelector('span').textContent = text || '';
        let stack = document.querySelector('.na-tom-toasts');  // several at once (an achievement and a skin) stack up
        if (!stack) { stack = document.createElement('div'); stack.className = 'na-tom-toasts'; document.body.appendChild(stack); }
        stack.appendChild(t);
        setTimeout(() => t.remove(), 3300);
    }

    function award(id) {
        if (data.ach[id]) return;
        const a = ACHIEVEMENTS.find(x => x.id === id);
        data.ach[id] = Date.now();
        const s = a.unlocks && SKINS.find(x => x.id === a.unlocks);
        toast((a.secret ? '👻 ' : '🏅 ') + a.name, a.about + (s ? ` Unlocked: ${s.emoji} ${s.name}.` : ''));
    }

    // --- One throw: a flight from `from` (or nowhere) to a random spot, then a splat that fades fast ---
    const recent = [];
    let waitThrows = 0;
    function spot() {
        const m = 50;
        return { x: m + Math.random() * Math.max(1, innerWidth - 2 * m), y: m + Math.random() * Math.max(1, innerHeight - 2 * m) };
    }
    function splat(x, y, s, lk) {
        const el = document.createElement('div');
        el.className = 'na-tom-splat';
        el.style.left = x + 'px';
        el.style.top = y + 'px';
        const color = lk.color;
        const drops = Array.from({ length: 7 }, () => {
            const a = Math.random() * Math.PI * 2, r = 30 + Math.random() * 26, size = 4 + Math.random() * 9;
            return `<circle cx="${60 + Math.cos(a) * r}" cy="${60 + Math.sin(a) * r}" r="${size}"/>`;
        }).join('');
        const blob = Array.from({ length: 10 }, (_, i) => {
            const a = i / 10 * Math.PI * 2, r = 22 + Math.random() * 14;
            return `${60 + Math.cos(a) * r},${60 + Math.sin(a) * r}`;
        }).join(' ');
        el.innerHTML = `<svg viewBox="0 0 120 120" width="120" height="120" aria-hidden="true"><g fill="${color}" opacity=".9">
            <polygon points="${blob}" stroke="${color}" stroke-width="10" stroke-linejoin="round"/>${drops}</g></svg>
            <span class="na-tom-bit" style="--r:${Math.round(Math.random() * 360)}deg;${lk.filter ? 'filter:' + lk.filter : ''}">${face(s)}</span>`;
        document.body.appendChild(el);
        setTimeout(() => el.remove(), 1600);
        // held down, the throws come faster than they fade: the oldest go early, so the screen never piles up
        const all = document.querySelectorAll('.na-tom-splat');
        for (let i = 0; i < all.length - MAX_SPLATS; i++) all[i].remove();
    }
    const MAX_SPLATS = 18;
    function throwOne(from, wild = false) {
        const s = skin();
        const to = spot();
        const lucky = Math.random() < 1 / 500;
        const lk = look(s, lucky);
        const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
        // for the Pit's sounds (pit_sound.js listens; nothing happens on other pages)
        document.dispatchEvent(new CustomEvent('na-tomato-throw', { detail: { lucky, flight: !!from && !reduce } }));
        if (from && !reduce) {
            const fly = document.createElement('div');
            fly.className = 'na-tom-fly';
            fly.innerHTML = face(s);
            if (lk.filter) fly.style.filter = lk.filter;
            fly.style.left = (from.x - 16) + 'px';
            fly.style.top = (from.y - 16) + 'px';
            document.body.appendChild(fly);
            requestAnimationFrame(() => requestAnimationFrame(() => {
                fly.style.transform = `translate(${to.x - from.x}px, ${to.y - from.y}px) rotate(${Math.random() > .5 ? '' : '-'}540deg)`;
            }));
            setTimeout(() => { fly.remove(); splat(to.x, to.y, s, lk); }, 330);
        } else {
            splat(to.x, to.y, s, lk);
        }
        count(lucky, wild);
    }

    function count(lucky, wild = false) {
        const before = SKINS.filter(unlocked).length;
        data.count++;
        pending.add++;
        if (wild) { data.wild = (data.wild || 0) + 1; pending.add_wild = (pending.add_wild || 0) + 1; }
        if (wild && lucky) {  // 🌟 a golden splat at a chat or Penafora: a free spin at the Sauce-o-Matic
            pending.add_golden = (pending.add_golden || 0) + 1;
            toast('🌟 A golden tomato!', 'A free spin is waiting at the Sauce-o-Matic in the Tomato Pit.');
            setTimeout(sync, 400);
        }
        const now = Date.now();
        recent.push(now);
        while (recent.length && now - recent[0] > 10000) recent.shift();
        data.best10 = Math.max(data.best10 || 0, recent.length);
        const day = new Date().toISOString().slice(0, 10);
        if (!data.days.includes(day)) data.days = [...data.days, day].slice(-30);
        if (waiting) {
            if (!waitThrows) { data.waits++; pending.add_waits++; }
            waitThrows++;
        }
        data.bySkin = data.bySkin || {};
        data.bySkin[data.skin] = (data.bySkin[data.skin] || 0) + 1;
        award('first');
        [[100, 'hundred'], [1000, 'thousand'], [5000, 'fivek'], [10000, 'tenk'], [50000, 'fiftyk'],
         [100000, 'hundredk'], [1000000, 'million']].forEach(([n, id]) => { if (data.count >= n) award(id); });
        if (data.count === 1337) award('leet');
        if (waiting && waited >= 180) award('marathon');
        if (waiting && waitThrows === 42) award('answer');
        if (data.days.length >= 30) award('devoted');
        if (Object.keys(data.bySkin).length >= 5) award('wardrobe');
        if ((data.bySkin.potato || 0) >= 100) award('traitor');
        if ((data.bySkin.ghost || 0) >= 100) award('boo');
        const t = new Date();
        if (t.getHours() === 0 && t.getMinutes() === 0) award('midnight');
        if (data.waits >= 10) award('patient');
        if (waiting && waited >= 60) award('long');
        if (recent.length >= 30) award('rage');
        if (recent.length >= 60) award('berserk');
        const h = new Date().getHours();
        if (h >= 2 && h < 5) award('night');
        if (data.days.length >= 7) award('regular');
        if (lucky) award('lucky');
        const after = SKINS.filter(unlocked);
        if (after.length >= 10) award('collector');
        const secret = new Set(ACHIEVEMENTS.filter(a => a.secret).map(a => a.id));
        if (SKINS.every(x => x.prize || (x.ach && secret.has(x.ach)) || unlocked(x))) award('everything');
        if (after.length > before) {
            const fresh = after.filter(s => !s.ach && s.at === data.count)[0];
            if (fresh) toast('New skin: ' + (fresh.img ? '' : fresh.emoji + ' ') + fresh.name, PIT ? 'Pick it in the Tomato Pit.' : '');
        }
        if (!data.found && PIT && data.count >= 10) showPitLink();
        save();
        changed();
        later();
    }

    // --- The tomato that shows up during a long wait ---
    const LINES = ['Slow, huh? Throw a tomato.', 'Go on. Nobody is watching.', "Penafora won't take it personally.",
                   'Waiting builds character. Tomatoes help.', 'Express your feedback. Visually.'];
    const watchers = [];
    let waiting = false, waited = 0, idle = 0, btn = null, pitLink = null;
    let wildWait = false;  // this wait is a chat's or Penafora's: its throws count for the leaderboard
    let resumed = false;   // they came back to a wait that had been going on (resume()): no 10 seconds again
    function showButton() {
        if (btn) { btn.classList.remove('fading'); return; }
        btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'na-tom-btn';
        btn.setAttribute('aria-label', 'Throw a tomato');
        btn.innerHTML = `<span class="na-tom-face"></span><span><span class="na-tom-line"></span><small></small></span>`;
        btn.querySelector('.na-tom-line').textContent = LINES[Math.floor(Math.random() * LINES.length)];
        paintButton();
        btn.addEventListener('click', () => {
            const r = btn.querySelector('.na-tom-face').getBoundingClientRect();
            throwOne({ x: r.left + r.width / 2, y: r.top + r.height / 2 }, wildWait);
            btn.classList.add('thrown');
            paintButton();
        });
        document.body.appendChild(btn);
    }
    function paintButton() {
        if (!btn) return;
        const s = skin(), el = btn.querySelector('.na-tom-face');
        el.innerHTML = face(s);
        el.style.filter = s.filter || '';
        btn.querySelector('small').textContent = data.count ? `${data.count.toLocaleString()} thrown` : 'Click to throw';
    }
    function hideButton() {
        if (!btn) return;
        btn.classList.add('fading');
        const gone = btn;
        btn = null;
        setTimeout(() => gone.remove(), 450);
        if (pitLink) { pitLink.remove(); pitLink = null; }
    }
    function showPitLink() {
        if (pitLink || !btn) return;
        pitLink = document.createElement('a');
        pitLink.className = 'na-tom-pit-link';
        pitLink.href = PIT;
        pitLink.target = '_top';
        pitLink.textContent = '🕳️ You found something: the Tomato Pit →';
        document.body.appendChild(pitLink);
    }
    setInterval(() => {
        const active = watchers.filter(w => { try { return !!w.fn(); } catch (e) { return false; } });
        if (active.length) {
            if (!waiting) { waiting = true; waited = resumed ? SHOW_AFTER : 0; waitThrows = 0; resumed = false; }
            wildWait = active.some(w => w.kind === 'chat' || w.kind === 'bulba');
            waited++;
            idle = 0;
            if (waited >= SHOW_AFTER) showButton();
        } else if (waiting || btn) {
            waiting = false;
            if (++idle >= LINGER) { hideButton(); wildWait = false; }
        }
    }, 1000);

    // The account's state when a page opens (the pit always; elsewhere only once tomatoes have been thrown here)
    function fetchState() {
        if (!STATE) return;
        fetch(STATE, { credentials: 'same-origin' }).then(r => (r.ok ? r.json() : null)).then(st => {
            if (!st) return;
            if (pending.add || pending.add_waits || pending.skin) sync(); else merge(st);
        }).catch(() => { /* offline: the copy here will do */ });
    }
    if (PIT && location.pathname === PIT) fetchState();
    else if (data.count || pending.add) setTimeout(fetchState, 1500);

    // --- 🎰 What they won and wear: Penafora's hat (on every 🪶) and a cursor trail (mainapp/tomato_machine.py) ---
    const TRAILS = { trail_sparkle: ['✨', 'na-tr-sparkle'], trail_ketchup: ['', 'na-tr-ketchup'], trail_leaves: ['🍃', 'na-tr-leaf'],
                     trail_wisp: ['', 'na-tr-wisp'], trail_snow: ['❄', 'na-tr-snow'], trail_notes: ['♪', 'na-tr-notes'],
                     trail_fireflies: ['', 'na-tr-fly'], trail_seeds: ['', 'na-tr-seed'], trail_petals: ['', 'na-tr-petal'] };
    // 🏮 A companion hangs in the corner of every page (the corner lantern from Lantern Night)
    // ❄️ ...or a little snow globe sits there (First Snow): tap it and it snows over the page
    const COMPANIONS = {
        companion_lantern: { cls: 'na-companion-lantern', title: 'Your corner lantern', anim: 'flicker',
                             html: '<i class="na-cl-string"></i><i class="na-cl-body"><b></b></i><i class="na-cl-tassel"></i>',
                             lines: ['🏮 *flickers politely*', '🏮 The slow replies are that way.', '🏮 Mr. Death says hello.',
                                     '🏮 Still lit. Still here.', '🏮 Throw something. It helps.'] },
        companion_globe: { cls: 'na-companion-globe', title: 'Your corner snow globe', anim: 'shake', snow: true,
                           html: '<img src="/static/img/tomato/snow_globe.png" alt="">',
                           lines: ['❄️ *swirl swirl*', '❄️ Babbo Natale says buon Natale.', '❄️ It’s snowing on the slow replies.',
                                   '❄️ Shaken, not stirred.', '❄️ The little tomato inside is fine. Probably.'] },
        // 🐈 ...or someone peeks up from the corner (a cat, Penafora, Sir Corvin): tap them and they hop
        companion_cat: { cls: 'na-companion-peek', title: 'Your corner cat', anim: 'hop', html: '<i class="na-pk">🐈</i>',
                         lines: ['🐈 *does not care*', '🐈 Mrrp.', '🐈 *knocks a tomato off the table*', '🐈 *slow blink*', '🐈 It was asleep. Now it is judging you.'] },
        companion_bulba: { cls: 'na-companion-peek', title: 'Bulba, peeking', anim: 'hop', html: '<i class="na-pk">🥔</i>',
                           lines: ['🥔 Just checking.', '🥔 Carry on. Bulba is watching.', '🥔 Have you watered the garden?', '🥔 *peeks harder*', '🥔 Bulba was never here.'] },
        companion_crow: { cls: 'na-companion-peek na-pk-perch', title: 'Sir Corvin, perched', anim: 'hop', html: '<i class="na-pk">🐦‍⬛</i>',
                          lines: ['🐦‍⬛ “Caw.” (He means it kindly.)', '🐦‍⬛ Sir Corvin has found a button. It is his now.', '🐦‍⬛ “Shiny?”',
                                  '🐦‍⬛ *inspects the cursor thoroughly*', '🐦‍⬛ He bows. Very slightly.'] },
    };
    function snowfall() {
        if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
        for (let i = 0; i < 46; i++) {
            const f = document.createElement('span');
            f.className = 'na-snowfall';
            f.textContent = Math.random() < .3 ? '❅' : '❄';
            f.style.left = (Math.random() * 100) + 'vw';
            f.style.fontSize = (9 + Math.random() * 13) + 'px';
            f.style.setProperty('--dx', ((Math.random() - .5) * 120) + 'px');
            f.style.setProperty('--r', ((Math.random() - .5) * 540) + 'deg');
            const t = 3.2 + Math.random() * 2.6, wait = Math.random() * 1.6;
            f.style.animationDuration = t + 's';
            f.style.animationDelay = wait + 's';
            document.body.appendChild(f);
            setTimeout(() => f.remove(), (t + wait) * 1000 + 100);
        }
    }
    let companionEl = null;
    function companion(id) {
        const c = window.parent === window ? COMPANIONS[id] : null;  // not inside an embedded frame (in-chat Penafora)
        if (!c) { if (companionEl) { companionEl.remove(); companionEl = null; } return; }
        if (companionEl && companionEl.dataset.id === id) return;
        if (companionEl) companionEl.remove();
        companionEl = document.createElement('button');
        companionEl.type = 'button';
        companionEl.className = 'na-companion ' + c.cls;
        companionEl.dataset.id = id;
        companionEl.title = c.title;
        companionEl.setAttribute('aria-label', c.title);
        companionEl.innerHTML = c.html;
        companionEl.addEventListener('click', () => {
            companionEl.classList.remove(c.anim); void companionEl.offsetWidth; companionEl.classList.add(c.anim);
            if (c.snow) snowfall();
            toast(c.lines[Math.floor(Math.random() * c.lines.length)]);
        });
        document.body.appendChild(companionEl);
    }
    let trail = null, trailAt = 0;
    function wear() {
        const worn = data.worn || {};
        const root = document.documentElement;
        if (worn.hat) root.style.setProperty('--na-bulba-hat', JSON.stringify(worn.hat)); else root.style.removeProperty('--na-bulba-hat');
        root.classList.toggle('na-hatted', !!worn.hat);
        trail = TRAILS[worn.trail] || null;
        const framed = () => document.querySelectorAll('.na-username').forEach(el => {  // 🖼️ a frame around your name
            el.classList.remove('na-frame', ...FRAMES); if (FRAMES.includes(worn.frame)) el.classList.add('na-frame', worn.frame); });
        if (document.body) framed(); else addEventListener('DOMContentLoaded', framed);
        if (document.body) companion(worn.companion); else addEventListener('DOMContentLoaded', () => companion(worn.companion));
    }
    addEventListener('pointermove', (e) => {
        if (!trail || e.pointerType === 'touch' || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
        const now = Date.now();
        if (now - trailAt < 45) return;
        trailAt = now;
        const d = document.createElement('span');
        d.className = 'na-tr ' + trail[1];
        d.textContent = trail[0];
        d.style.left = (e.clientX + (Math.random() - .5) * 10) + 'px';
        d.style.top = (e.clientY + (Math.random() - .5) * 10) + 'px';
        d.style.setProperty('--dx', ((Math.random() - .5) * 40) + 'px');
        document.body.appendChild(d);
        setTimeout(() => d.remove(), 1900);
    }, { passive: true });
    wear();

    window.NATomato = {
        SKINS, ACHIEVEMENTS,
        watch(fn, kind = '') { watchers.push({ fn, kind }); },
        throwOne, toast, unlocked, look, face,
        // One throw that something else drew (the splat wall): counted like any other; says if it was lucky
        tally() { const lucky = Math.random() < 1 / 500; count(lucky); return lucky; },
        data: () => data,
        skin,
        pick(id) { const s = SKINS.find(x => x.id === id); if (s && unlocked(s)) { data.skin = pending.skin = id; save(); changed(); paintButton(); sync(); } },
        found() { if (!data.found) { data.found = true; award('pit'); save(); changed(); sync(); } },
        onChange(fn) { listeners.push(fn); },
        refresh: fetchState,  // after the machine hands out something to wear or throw
        resume() { resumed = true; if (waiting) waited = Math.max(waited, SHOW_AFTER); },  // back to an old wait
        wear,
    };
})();
