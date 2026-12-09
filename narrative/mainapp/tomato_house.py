"""
🏡 The cottage by the garden: a quest in five stages, built by Il Dattore (a scientist who over-engineers
everything) with Pantaleone's money (a banker who reads every receipt). A nod to two old commedia dell'arte
characters, the pompous Doctor and the miserly merchant.

How a stage goes
- It starts with Il Dattore buying the seeds it needs (with Pantaleone's money): they go into the basket.
- Its builder's order is pinned to the order board: crops are handed over from the shelf (🧺 Give).  
  The porch asks for something else: different mutations found (the almanac).
- When the order is complete they pay the compost (the "build" action) and Il Dattore builds for some hours.
- Done: the stage's unlock works from then on, the two have a word, and the next stage starts.
- Under budget (the crops in within BUDGET_DAYS of the stage starting): Pantaleone tips BONUS tomatoes toward spins.

Unlocks: mailbox (a 4th order slot), plot (a 6th row), barrel (thrown tomatoes water 25% more), kitchen (dish orders,
paid double), porch (the cottage dresses for the season; the gardeners sit out in the evening).
The second chapter (from CHAPTER_TWO) opens new places (mainapp/tomato_garden.py AREAS): field (a second plot),
greenhouse (everything grows 50% faster), mill (MILL_WHEAT wheat seeds a day, for bread, pizza, pasta), orchard (four
saplings; a grown tree fruits again and again).
Kept in TomatoScore.garden["house"]: stage (stages done), have {seed: n}, started, building_until, scene {key, at},
bonus (stages finished under budget).
"""
from mainapp import tomato_garden as G

ENABLED = True  # (tests about other things switch the quest off)
BUILDER, BANKER = "Il Dattore", "Pantaleone"
BUDGET_DAYS = 3
BONUS = 100
STAGES = (
    {"id": "foundation", "name": "Foundation", "emoji": "🧱", "needs": {"seed_tomato": 5}, "compost": 15, "hours": 6,
     "unlock": "mailbox", "about": "📮 A mailbox: the order board holds 4 orders."},
    {"id": "walls", "name": "Walls", "emoji": "🪵", "needs": {"seed_carrot": 6, "seed_sunflower": 4}, "compost": 30,
     "hours": 12, "unlock": "plot", "about": "🌱 A bigger plot: one more row of patches."},
    {"id": "roof", "name": "Roof", "emoji": "🏠", "needs": {"seed_sunflower": 6, "seed_tomato": 6}, "compost": 45,
     "hours": 24, "unlock": "barrel", "about": "🛢️ A rain barrel: every tomato you throw waters 25% more."},
    {"id": "kitchen", "name": "Chimney and kitchen", "emoji": "🍲", "needs": {"seed_tomato": 8, "seed_carrot": 6},
     "compost": 60, "hours": 24, "unlock": "kitchen", "about": "🍲 The kitchen: dish orders (several crops at once) pay double."},
    {"id": "porch", "name": "Porch", "emoji": "🪑", "needs": {}, "mutations": 3, "compost": 80, "hours": 36,
     "unlock": "porch", "about": "🪑 The porch: the cottage dresses up for the seasons, and the gardeners sit out in the evening."},
    # --- the second chapter: the garden grows (new places: mainapp/tomato_garden.py AREAS) ---
    {"id": "field", "name": "The far field", "emoji": "🌾", "needs": {"seed_peas": 6, "seed_beet": 6, "seed_carrot": 6},
     "compost": 100, "hours": 24, "unlock": "field", "about": "🌾 The far field: a second plot of 40 patches, through the gate."},
    {"id": "greenhouse", "name": "The greenhouse", "emoji": "🪟", "needs": {"seed_strawberry": 6, "seed_basil": 6, "seed_pepper": 3},
     "compost": 140, "hours": 36, "unlock": "greenhouse", "about": "🪟 The greenhouse: 18 patches under glass, where everything grows 50% faster."},
    {"id": "mill", "name": "The mill", "emoji": "⚙️", "needs": {"seed_sunflower": 10, "seed_pumpkin": 2, "seed_garlic": 4},
     "compost": 180, "hours": 48, "unlock": "mill", "about": "⚙️ The mill: wheat seeds every day, and bread, pizza and pancakes to discover in the kitchen."},
    {"id": "orchard", "name": "The orchard", "emoji": "🌳", "needs": {"seed_wheat": 8, "seed_blueberry": 4}, "mutations": 12,
     "compost": 240, "hours": 72, "unlock": "orchard", "about": "🌳 The orchard: four fruit trees that, once grown, give fruit again and again."},
    # --- the third chapter: the village wakes up (each stage asks for what the other parts of the garden make, and
    # makes one of them better). Besides crops: recipes (different dishes cooked), hearts {neighbour: n}, a bouquet of
    # at least this charm (taken), ribbons (first places at the fair), dishes (this many different ones from the pantry,
    # taken), fine (fine dishes, taken) ---
    {"id": "bakery", "name": "The bakery reopens", "emoji": "🥖", "needs": {"flour": 4, "honey": 2}, "recipes": 6,
     "compost": 260, "hours": 48, "unlock": "oven",
     "about": "🔥 The oven: everything in the kitchen cooks twice as fast."},
    {"id": "balcony", "name": "Rosa's balcony concert", "emoji": "🎭", "needs": {"seed_rose": 3}, "bouquet": 4, "hearts": {"rosa": 6},
     "compost": 280, "hours": 24, "unlock": "vase",
     "about": "💐 A bigger vase: it holds ten bouquets, and Rosa sends roses now and then."},
    {"id": "stall", "name": "A stall at the fair", "emoji": "🎪", "needs": {"seed_sunflower": 6}, "ribbons": 1, "fine": 2,
     "compost": 300, "hours": 36, "unlock": "stall",
     "about": "🎪 Your own stall: sell one dish a day at the fair, for tomatoes."},
    {"id": "spices", "name": "The spice garden", "emoji": "🧂", "needs": {"seed_basil": 6, "seed_garlic": 4, "seed_chili": 4, "seed_marigold": 4},
     "mutations": 20, "compost": 340, "hours": 48, "unlock": "spice_rack",
     "about": "🧂 The spice rack: one dish in three comes out fine, whatever went in."},
    {"id": "feast", "name": "The village feast", "emoji": "🍽️", "needs": {"seed_tomato": 10, "seed_pumpkin": 3}, "dishes": 6,
     "hearts": {"rosa": 3, "pepper": 3, "mirela": 3, "corvin": 3, "lyuba": 3}, "compost": 400, "hours": 72, "unlock": "table",
     "about": "🍽️ The village table: every order pays a quarter more, from now on."},
)
CHAPTER_TWO = 5  # the stage the second chapter starts at
CHAPTER_THREE = 9  # ...and the third
MILL_WHEAT = 2  # wheat seeds a day from the mill
ORCHARD_TREES = ("tree_apple", "tree_pear", "tree_cherry", "tree_plum")
D, P = BUILDER, BANKER
SCENES = {
    "intro": [(P, "Ah. So this is the “garden”. Charming. Small. Muddy."),
              (D, "Mud is a feature. Soil is merely a very slow laboratory."),
              (P, "Il Dattore is going to build you a cottage. I am paying for it. I will be reading the receipts."),
              (D, "I have taken the liberty of buying the seeds for the foundation. With his money."),
              (P, "…With my money.")],
    "foundation": [(D, "The foundation is laid. I reinforced it. Slightly."),
                   (P, "How slightly?"),
                   (D, "It would survive a small meteor."),
                   (P, "I did not budget for meteors. I did, however, budget for a mailbox. You may have it.")],
    "walls": [(D, "Walls! I added a window that only opens on Tuesdays."),
              (P, "Why."),
              (D, "Science does not answer to “why”. Science answers to funding."),
              (P, "Then science answers to me. The garden gets one more row. Nothing that opens on Tuesdays.")],
    "roof": [(P, "A roof. Red. Reasonable. Who approved the lightning rod?"),
             (D, "Nobody. That is what made it exciting."),
             (P, "Remove it."),
             (D, "It is load-bearing now. Also it fills the rain barrel. You're welcome.")],
    "kitchen": [(D, "The kitchen works. The stove has three settings: warm, hot, and “please step back”."),
                (P, "Can it make soup?"),
                (D, "It can make anything into soup."),
                (P, "Keep it away from the ledger. And tell the neighbours: dishes cost double.")],
    "porch": [(P, "Finished. I am almost moved. Almost."),
              (D, "I built you a rocking chair. It rocks by itself."),
              (P, "Of course it does."),
              (D, "Same time next year? I have plans for a mill."),
              (P, "I have plans for an audit.")],
    "bonus": [(P, "Under budget. Remarkable. Here: a hundred tomatoes. Don't tell him.")],
    "chapter2": [(D, "It's next year. Well. It's next week. Close enough. I have plans."),
                 (P, "You always have plans. I have a ledger."),
                 (D, "A field! A greenhouse! A mill! An orchard! The garden must grow."),
                 (P, "The garden may grow by one field. Then we talk."),
                 (D, "I bought the seeds already."),
                 (P, "…With my money.")],
    "field": [(D, "I moved the fence. Forty new patches, and a gate that only squeaks on purpose."),
              (P, "Why would a gate squeak on purpose?"),
              (D, "So you know someone's coming. Security."),
              (P, "It's a vegetable field.")],
    "greenhouse": [(P, "Glass. So much glass. Do you know what glass costs?"),
                   (D, "Everything grows half again as fast in there. I calculated it."),
                   (P, "And the windows?"),
                   (D, "Self-cleaning. Mostly by rain. Occasionally by Ribbit.")],
    "mill": [(D, "The mill turns! It grinds! It occasionally sings, which I didn't plan."),
             (P, "Does it make money?"),
             (D, "It makes wheat. Two seeds a day, every day. And flour, for pizza."),
             (P, "Pizza. Finally, something I understand.")],
    "orchard": [(P, "Four trees. I counted. Four."),
                (D, "Apple, pear, cherry, plum. Once they're grown they fruit again, and again, and again."),
                (P, "Forever?"),
                (D, "Longer than your audit, certainly."),
                (P, "…I'll allow it."),
                # the third chapter begins
                (D, "The garden is finished. The village, however, is asleep. I intend to wake it."),
                (P, "With what?"),
                (D, "Bread. Music. A stall. Spices. And then a feast."),
                (P, "A feast. For everyone. Paid for by…"),
                (D, "You, yes. But they will bring the food. Mostly the gardener will. I have a list.")],
    "bakery": [(D, "The bakery's oven was cold for eleven years. I relit it. It sighed."),
               (P, "Ovens don't sigh."),
               (D, "This one does. Also it cooks twice as fast now. I may have overdone the chimney."),
               (P, "Mirela says it's the best bread in the valley. She said it to the bread, not to us.")],
    "balcony": [(P, "Signora Rosa sang from her balcony for an hour. The whole street came out."),
                (D, "I tuned the railings. They resonate in A."),
                (P, "She cried at the bouquet. She says the vase is too small for what she's feeling."),
                (D, "So I built a bigger one. Ten bouquets. And she'll send roses.")],
    "stall": [(D, "A stall! Striped awning, a little bell, a scale that weighs in tomatoes."),
              (P, "And a cash box. Locked. I have the key."),
              (D, "One dish a day, sold at the fair. The village is already queueing."),
              (P, "For the dishes, or for the bell?"),
              (D, "Yes.")],
    "spices": [(D, "The spice garden is planted in a spiral. For flavour."),
               (P, "Spirals don't add flavour."),
               (D, "Then why does everything taste better now? One dish in three comes out fine. Explain that."),
               (P, "…I'll put it in the ledger as “miscellaneous”.")],
    "feast": [(P, "Long tables down the whole street. Lanterns. Everyone came."),
              (D, "Rosa sang. Pepper danced. Corvin bowed to every single guest. Lyuba fed them all twice."),
              (P, "Mirela brought bread and said nothing. Then she said “thank you”. To you."),
              (D, "From now on every order pays a quarter more. The village owes the garden. Happily."),
              (P, "I checked. We're in profit. Don't tell him I smiled.")],
}


# the porch's scene runs on into the second chapter ("Same time next year? I have plans for a mill.")
SCENES["porch"] = SCENES["porch"] + SCENES.pop("chapter2")


def _house(g):
    """The quest's state, tidied in place (so every helper works on the same dict)."""
    if not isinstance(g.get("house"), dict):
        g["house"] = {}
    h = g["house"]
    h["stage"] = max(0, min(len(STAGES), int(h.get("stage") or 0)))
    h["have"] = {k: int(v) for k, v in (h.get("have") or {}).items()}
    for k in ("started", "building_until", "bonus"):
        h[k] = int(h.get(k) or 0)
    return h


def has(g, unlock):
    """Whether a stage with this unlock is built."""
    done = _house(g)["stage"]
    return any(s["unlock"] == unlock for s in STAGES[:done])


def current(g):
    h = _house(g)
    return STAGES[h["stage"]] if h["stage"] < len(STAGES) else None


def _scene(g, key):
    _house(g)["scene"] = {"key": key, "at": int(G._now())}


def _start(g, m):
    """A new stage: Il Dattore buys its seeds (Pantaleone pays) and pins its order to the board."""
    h, stage = _house(g), current(g)
    h["have"], h["started"], h["building_until"] = {k: 0 for k in stage["needs"]}, int(G._now()), 0
    seeds = {k: n for k, n in stage["needs"].items() if not G.CROPS.get(k, {}).get("product")}
    made = {k: n for k, n in stage["needs"].items() if k not in seeds}  # 🍯 flour and honey are made, not bought as seeds
    for seed, n in seeds.items():
        m["items"][seed] = m["items"].get(seed, 0) + n
    if seeds:
        G._log(g, f"🏡 {BUILDER} bought seeds for the {stage['name'].lower()} with {BANKER}'s money: "
                  f"{G.describe(seeds)}. They're in the basket.")
    if made:
        G._log(g, f"🏡 “{stage['name']}” also needs what no shop sells, so you'll make it yourself: {G.describe(made)}. "
                  "Flour comes from the mill, honey from the bees.")


def tick(g, m):
    """The quest moves on by itself: it begins on the first visit, and a stage being built finishes in time."""
    if not ENABLED:
        return
    h = _house(g)
    for k in [k for k in m["items"] if G.CROPS.get(k, {}).get("product")]:  # an old slip put flour and honey in the
        n = m["items"].pop(k)                                             # basket: they belong on the shelf (for cooking)
        put = sum(1 for _ in range(max(0, int(n or 0))) if G._shelve(g, k))
        if put:
            G._log(g, f"🧺 Found in the basket and moved to the shelf: {G.describe({k: put})}.")
    if "begun" not in h:
        h["begun"] = int(G._now())
        _scene(g, "intro")
        _start(g, m)
        return
    if h["building_until"] and G._now() >= h["building_until"]:
        stage = current(g)
        h["stage"] += 1
        h["building_until"] = 0
        _scene(g, stage["id"])
        G._log(g, f"🏡 The {stage['name'].lower()} is finished! {stage['about']}")
        if stage["id"] == "orchard":  # four saplings for the orchard
            for t in ORCHARD_TREES:
                m["items"][t] = m["items"].get(t, 0) + 1
            G._log(g, f"🌳 {BUILDER} left four saplings in the basket: apple, pear, cherry and plum. They go in the orchard.")
        if current(g):
            _start(g, m)
    week = G.timezone.localdate().isocalendar()[1]
    if has(g, "vase") and h.get("rose_week") != week:  # 🌹 Rosa's roses, once a week, after the concert
        h["rose_week"] = week
        m["items"]["seed_rose"] = m["items"].get("seed_rose", 0) + 2
        G._log(g, "🌹 A note from Signora Rosa, with two rose seeds: “For the vase, cara. Bigger is better.”")
    if has(g, "mill") and h.get("mill_day") != G.timezone.localdate().isoformat():  # ⚙️ the mill's wheat, daily
        h["mill_day"] = G.timezone.localdate().isoformat()
        m["items"]["seed_wheat"] = m["items"].get("seed_wheat", 0) + MILL_WHEAT
        G._log(g, f"⚙️ The mill left {MILL_WHEAT} wheat seeds in the basket. It sang a little while doing it.")


def deliver(g, seed):
    """A harvest for the builder's order (before any other order). True if it went there."""
    h, stage = _house(g), current(g)
    if not ENABLED or not stage or "begun" not in h or h["building_until"] or h["have"].get(seed, 0) >= stage["needs"].get(seed, 0):
        return False
    h["have"][seed] = h["have"].get(seed, 0) + 1
    if all(h["have"].get(k, 0) >= n for k, n in stage["needs"].items()):
        G._log(g, f"🏡 Everything for the {stage['name'].lower()} is in. Pay the compost and {BUILDER} gets to work.")
    return True


def _found(g):
    return sum(1 for n in g.get("almanac", {}).values() if n)


def ready(g, m):
    """(ready to build, what's missing)."""
    h, stage = _house(g), current(g)
    if not stage:
        return False, "The cottage is finished."
    if h["building_until"]:
        return False, f"{BUILDER} is building."
    missing = {k: n - h["have"].get(k, 0) for k, n in stage["needs"].items() if h["have"].get(k, 0) < n}
    if missing:
        return False, f"Still to give from the shelf: {G.describe(missing)}."
    if _found(g) < stage.get("mutations", 0):
        return False, f"{BUILDER} needs {stage['mutations']} different mutations for it ({_found(g)} found so far)."
    lack = _village_lacks(g, stage)
    if lack:
        return False, lack
    if m["compost"] < stage["compost"]:
        return False, f"It costs ♻ {stage['compost']} compost; you have {m['compost']}."
    return True, ""


def _recipes(g):
    return sum(1 for n in (g.get("book") or {}).values() if n)


def _ribbons(g):
    return sum(1 for t in (g.get("fair") or {}).get("trophies") or [] if t.get("place") == 1)


def _village_lacks(g, stage):
    """What a third-chapter stage still needs from the kitchen, the vase, the neighbours and the fair ('' if nothing)."""
    from mainapp import tomato_crafts as C, tomato_kitchen as K, tomato_village as V
    K._tidy(g)
    if _recipes(g) < stage.get("recipes", 0):
        return f"{BUILDER} wants {stage['recipes']} different recipes cooked first ({_recipes(g)} so far)."
    for who, n in (stage.get("hearts") or {}).items():
        have = V._village(g)["hearts"].get(who, 0)
        if have < n:
            return f"{V.NEIGHBOURS[who]['name']} needs to like you a bit more: {n} hearts ({have} now)."
    if stage.get("bouquet") and not any(b.get("charm", 0) >= stage["bouquet"] for b in C._vase(g)):
        return f"A bouquet of {stage['bouquet']}★ or more in the vase (arrange one with several kinds of stems)."
    if _ribbons(g) < stage.get("ribbons", 0):
        return f"A first place at the village fair ({_ribbons(g)} so far)."
    if sum(g["fine_dishes"].values()) < stage.get("fine", 0):
        return f"{stage['fine']} fine dishes in the pantry (cooked with mutated crops), {sum(g['fine_dishes'].values())} now."
    if len(g["pantry"]) < stage.get("dishes", 0):
        return f"{stage['dishes']} different dishes in the pantry for the tables ({len(g['pantry'])} now)."
    return ""


def _take_for(g, stage):
    """The bouquet, dishes and fine dishes a stage uses up when it's built."""
    from mainapp import tomato_crafts as C, tomato_kitchen as K
    if stage.get("bouquet"):
        vase = C._vase(g)
        i = next(i for i, b in enumerate(vase) if b.get("charm", 0) >= stage["bouquet"])
        vase.pop(i)
        g["bouquets"] = vase
    for _ in range(stage.get("fine", 0)):
        rid = next(k for k, n in g["fine_dishes"].items() if n)
        K.take(g, rid)
    for rid in list(g["pantry"])[:stage.get("dishes", 0)]:
        K.take(g, rid)


def build(g, m):
    ok, why = ready(g, m)
    if not ok:
        raise ValueError(why)
    h, stage = _house(g), current(g)
    m["compost"] -= stage["compost"]
    _take_for(g, stage)
    now = int(G._now())
    h["building_until"] = now + stage["hours"] * 3600
    if now - h["started"] <= BUDGET_DAYS * 86400:
        m["earned"] = int(m.get("earned") or 0) + BONUS
        h["bonus"] += 1
        _scene(g, "bonus")
        G._log(g, f"💰 {BANKER}: “Under budget. Remarkable.” 🍅 +{BONUS} tomatoes toward your next spin.")
    G._log(g, f"🏡 {BUILDER} started on the {stage['name'].lower()}. ♻ −{stage['compost']} compost. "
              f"Ready in about {stage['hours']} hours.")


def public(g, m):
    h, stage = _house(g), current(g)
    now = int(G._now())
    ok, why = ready(g, m)
    scene = h.get("scene") or {}
    out = {"stage": h["stage"], "stages": [{k: s[k] for k in ("id", "name", "emoji", "about")} for s in STAGES],
           "building": max(0, h["building_until"] - now) if h["building_until"] else 0, "ready": ok, "why": why,
           "builder": BUILDER, "banker": BANKER, "bonus": h["bonus"],
           "scene": {"key": scene.get("key"), "at": scene.get("at", 0),
                     "lines": [{"who": who, "text": text} for who, text in SCENES.get(scene.get("key"), [])]}}
    if stage:
        out["current"] = {**{k: stage[k] for k in ("id", "name", "emoji", "about", "compost", "hours")},
                          "extra": [x for x in (
                              f"📖 {stage['recipes']} recipes cooked ({_recipes(g)})" if stage.get("recipes") else "",
                              f"💐 a {stage['bouquet']}★ bouquet" if stage.get("bouquet") else "",
                              f"🎀 {stage['ribbons']} first place at the fair ({_ribbons(g)})" if stage.get("ribbons") else "",
                              f"✨ {stage['fine']} fine dishes" if stage.get("fine") else "",
                              f"🍽️ {stage['dishes']} different dishes" if stage.get("dishes") else "",
                              *[f"💗 {__import__('mainapp.tomato_village', fromlist=['NEIGHBOURS']).NEIGHBOURS[who]['name']} at {n} hearts"
                                for who, n in (stage.get('hearts') or {}).items()]) if x],
                          "needs": [{"seed": k, "name": G.CROPS[k]["name"], "n": n, "have": min(n, h["have"].get(k, 0))}
                                    for k, n in stage["needs"].items()],
                          "mutations": stage.get("mutations", 0), "found": _found(g),
                          "budget_left": max(0, h["started"] + BUDGET_DAYS * 86400 - now) if not h["building_until"] else 0}
    return out
