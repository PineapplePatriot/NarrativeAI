"""
🧪 Il Dattore's experiment field: cross-breeding.

- A small plot of its own (tomato_garden.AREAS["lab"]), built along with the greenhouse.
- Two different crops growing side by side there (up, down, left or right) are an experiment. When one of them is
  harvested, Il Dattore checks it against each neighbour: a pair that has a hybrid (HYBRIDS) gives one of its seeds
  HYBRID_ODDS of the time; a pair with none goes in the journal as a dead end, so it's not tried twice by mistake.
- Now and then (MISHAP_ODDS) an experiment goes comically wrong: the crop is lost (the compost is kept), and Il Dattore
  writes it up as a success anyway.
- Hybrids are crops (tomato_garden.CROPS with "hybrid": True): they grow anywhere ordinary crops grow, are harvested,
  given and cooked like any other, and give their own seed back half the time, so a line can go on. Their seeds come
  from nowhere else.
Kept in TomatoScore.garden["lab"]: {"journal": {"<a>+<b>": hybrid id or ""}, "made": {hybrid id: n}}.
"""
import random

ENABLED = True
HYBRID_ODDS = .5
MISHAP_ODDS = 1 / 8
SEED_BACK = .5
# (parent whose shape it grows in, parent whose colours it takes) → what it is. The page draws each one from its
# parents' pictures (tomato_garden.js hybridArt).
HYBRIDS = {
    "hy_tomarrot": {"parents": ("seed_carrot", "seed_tomato"), "name": "Tomarrot", "emoji": "🥕",
                    "about": "A carrot that blushes like a tomato. Tastes of both, argues with itself."},
    "hy_sunkin": {"parents": ("seed_pumpkin", "seed_sunflower"), "name": "Sunkin", "emoji": "🎃",
                  "about": "A pumpkin the colour of a sunflower. It turns, slowly, to follow the light."},
    "hy_strawblue": {"parents": ("seed_strawberry", "seed_blueberry"), "name": "Strawblue", "emoji": "🫐",
                     "about": "A strawberry, blue all through. Il Dattore calls it a triumph; Pantaleone calls it bruised."},
    "hy_sunsetbeet": {"parents": ("seed_beet", "seed_carrot"), "name": "Sunset beet", "emoji": "🟠",
                      "about": "A beetroot gone orange at the heart, like an evening sky."},
    "hy_firemelon": {"parents": ("seed_watermelon", "seed_chili"), "name": "Fire melon", "emoji": "🍉",
                     "about": "A watermelon with a chili's temper. Eat it cold. Eat it carefully."},
    "hy_tomaubergine": {"parents": ("seed_tomato", "seed_eggplant"), "name": "Tomaubergine", "emoji": "🍆",
                        "about": "A tomato in an aubergine's purple coat. Very elegant. Slightly smug."},
    "hy_monstrose": {"parents": ("seed_rose", "seed_monster"), "name": "Monstrose", "emoji": "🥀",
                     "about": "A rose with the monstrous flower's ambitions. Smells lovely. Do not pet."},
    "hy_bluebell": {"parents": ("seed_pepper", "seed_blueberry"), "name": "Blue bell pepper", "emoji": "🫑",
                    "about": "A bell pepper, berry-blue. Il Dattore insists the name was his idea."},
}
BY_PAIR = {frozenset(h["parents"]): hid for hid, h in HYBRIDS.items()}
FOUND = (  # Il Dattore's notes on a success…
    "“Eureka! Write it down. No, I'll write it down. Pantaleone, the ink.”",
    "“As predicted. I predicted it just now.”",
    "“Science! Also, mostly, luck. Don't tell Pantaleone about the luck.”",
)
NOTHING = (  # …on a dead end…
    "“Inconclusive. Which is to say: no. But a scientific no.”",
    "“Nothing. These two simply don't get along. I know the feeling.” (Pantaleone coughs.)",
    "“A negative result is still a result, Pantaleone. Put the purse away.”",
)
MISHAPS = (  # …and on a mishap (the crop is lost)
    "💥 A small bang in the experiment field. The {crop} is now a puff of purple smoke. Il Dattore: “Exactly as planned.”",
    "🫧 The {crop} dissolved into bubbles. Il Dattore takes careful notes. Pantaleone takes careful notes of the cost.",
    "🦗 The {crop} hopped away. Nobody has seen it since. Il Dattore: “A breakthrough in mobility.”",
)


def crops():
    """The hybrids as crops (for tomato_garden.CROPS): grown like their shape parent, a little longer."""
    from mainapp import tomato_garden as G
    out = {}
    for hid, h in HYBRIDS.items():
        a, b = (G.CROPS[p] for p in h["parents"])
        out[hid] = {"name": h["name"], "hours": round((a["hours"] + b["hours"]) / 2 + 4), "compost": max(a["compost"], b["compost"]) + 2,
                    "hybrid": True, "parents": list(h["parents"]), "about": h["about"]}
    return out


def _state(g):
    lab = g.get("lab") if isinstance(g.get("lab"), dict) else {}
    lab = {"journal": {str(k): (v if v in HYBRIDS else "") for k, v in (lab.get("journal") or {}).items()},
           "made": {k: int(v) for k, v in (lab.get("made") or {}).items() if k in HYBRIDS}}
    g["lab"] = lab
    return lab


def pair_key(a, b):
    return "+".join(sorted((a, b)))


def after_harvest(g, m, key, seed, rng=None):
    """Called by tomato_garden._harvest for a crop picked in the lab (the tile is already gone; its neighbours are
    not). Returns the hybrid made, or None."""
    from mainapp import tomato_garden as G
    if not ENABLED:
        return None
    rng = rng or random.SystemRandom()
    lab = _state(g)
    area, x, y = G.split_key(key)
    mine = G.base(seed)
    if G.CROPS.get(mine, {}).get("hybrid"):
        return None  # (a hybrid's crossed already)
    partners = []
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        t = g["tiles"].get(f"{area}:{x + dx},{y + dy}")
        if t and t.get("kind") == "plant":
            other = G.base(t.get("seed"))
            if other != mine and not G.CROPS.get(other, {}).get("hybrid") and other not in partners:
                partners.append(other)
    if not partners:
        return None
    name = G.CROPS[mine]["name"].lower()
    if rng.random() < MISHAP_ODDS:
        if g["shelf"].get(mine, 0) > 0:
            g["shelf"][mine] -= 1
            if not g["shelf"][mine]:
                g["shelf"].pop(mine)
        G._log(g, rng.choice(MISHAPS).format(crop=name))
        return None
    for other in partners:
        hid = BY_PAIR.get(frozenset((mine, other)))
        pk = pair_key(mine, other)
        what = f"{G.CROPS[mine]['name']} × {G.CROPS[other]['name']}"
        if not hid:
            if pk not in lab["journal"]:
                lab["journal"][pk] = ""
                G._log(g, f"🧪 {what}: nothing came of it. {rng.choice(NOTHING)}")
            continue
        if rng.random() < HYBRID_ODDS:
            first = pk not in lab["journal"] or not lab["journal"][pk]
            lab["journal"][pk] = hid
            lab["made"][hid] = lab["made"].get(hid, 0) + 1
            m["items"][hid] = m["items"].get(hid, 0) + 1
            G._log(g, f"🧪 {what}: " + (f"a new hybrid, the {HYBRIDS[hid]['name']}! " if first else f"another {HYBRIDS[hid]['name']} seed. ")
                   + f"Its seed went into the basket. {rng.choice(FOUND) if first else ''}".rstrip())
            return hid
        G._log(g, f"🧪 {what}: something stirred, but no seed this time. Il Dattore: “Again! Science is repetition.”")
    return None


def seed_back(m, seed, rng=None):
    """A harvested hybrid gives its seed back SEED_BACK of the time. True if it did."""
    if (rng or random.SystemRandom()).random() < SEED_BACK:
        m["items"][seed] = m["items"].get(seed, 0) + 1
        return True
    return False


def public(g):
    from mainapp import tomato_garden as G
    lab = _state(g)
    found = set(lab["made"])
    return {
        "open": G.area_open(g, "lab"),
        "hybrids": [{"id": hid, "found": hid in found, "made": lab["made"].get(hid, 0),
                     **({"name": h["name"], "about": h["about"], "parents": list(h["parents"])} if hid in found else {})}
                    for hid, h in HYBRIDS.items()],
        "dead_ends": sorted(k.split("+") for k, v in lab["journal"].items() if not v),
    }
