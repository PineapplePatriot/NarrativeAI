"""
🍄 The gloomy forest: past the orchard (it opens with it), where Sir Corvin shows the way. Mushrooms grow here and
nowhere else, from spores foraged here once a day. And a dragon sleeps under the biggest tree.

The dragon (moody, never lost for good):
- Each day it wants one thing: a few mushrooms, a dish, or a bouquet (what it wants grows with its mood).
- The right thing: its mood goes up a step. The wrong thing: it eats it anyway and its mood goes down a step (the wish
  stays open). A day it waited for nothing: down a step at the next day's first visit.
- At MOOD_MAX it wakes up for good and joins the garden as a gardener (gardener_dragon: earned, never pulled), who
  breathes on the pot once a day so whatever is cooking is ready at once.

Kept in TomatoScore.garden["forest"]: met, mood, awake, ask {kind, id, n, day, done}, forage_day, breath_day, said.
"""
import random

from django.utils import timezone

from mainapp import tomato_garden as G

MOOD_MAX = 5
MOODS = ("Sulking", "Grumpy", "Suspicious", "Curious", "Warming up", "Friendly")
FORAGE = (("seed_chanterelle", 40), ("seed_inkcap", 30), ("seed_porcini", 18), ("seed_morel", 10), ("seed_glowcap", 2))
FORAGE_N = 2
WELCOME = {"seed_chanterelle": 3, "seed_inkcap": 2}  # the spores Sir Corvin brings on the first visit
DRAGON = "gardener_dragon"
# What it says: mostly smoke, a few words (it's been asleep a long time)
HAPPY = ("*A warm puff of smoke.* …Good.", "*It purrs. The ground shakes a little.*", "*One eye closes slowly. A smile? Maybe.*",
         "Mm. *crunch* Again tomorrow.", "*Its tail thumps twice.* Yes. That.")
CROSS = ("*Smoke from both nostrils.* …No.", "*It eats it anyway, glaring.*", "*A low rumble. The mushrooms flinch.*",
         "Not. That. *crunch*", "*It turns its back. Its tail twitches.*")
SNUBBED = ("*It waited all day. The forest is very quiet this morning.*", "*Scorch marks on the path. It noticed you didn't come.*")


def _today():
    return timezone.localdate().isoformat()


def is_open(g):
    return G.area_open(g, "forest")


def _forest(g):
    f = g.get("forest") if isinstance(g.get("forest"), dict) else {}
    f["met"] = bool(f.get("met"))
    f["awake"] = bool(f.get("awake"))
    f["mood"] = max(0, min(MOOD_MAX, int(f.get("mood") or 0)))
    ask = f.get("ask")
    f["ask"] = ask if isinstance(ask, dict) and ask.get("kind") in ("crop", "dish", "bouquet") else None
    g["forest"] = f
    return f


def _label(kind, item, n=1):
    from mainapp import tomato_kitchen as K
    if kind == "bouquet":
        return "a bouquet"
    if kind == "dish":
        return K.RECIPES[item]["name"].lower()
    crop = G.CROPS[item]
    return f"{n} {(crop.get('plural') or crop['name'].lower() + 's') if n != 1 else crop['name'].lower()}"


def _can_have(g, m, crop):
    return crop in G.EVERYDAY or crop in m["items"] or crop in g["shelf"] or crop in ("seed_chanterelle", "seed_inkcap")


def _wish(g, m, mood, rng):
    """Today's wish: mushrooms early on; dishes and bouquets as it warms up."""
    from mainapp import tomato_kitchen as K
    crops = [("crop", c, 2 if G.CROPS[c]["hours"] <= 16 else 1) for c in G.MUSHROOMS
             if c in ("seed_chanterelle", "seed_inkcap") or c in m["items"] or c in g["shelf"]]
    dishes = [("dish", rid, 1) for rid, r in K.RECIPES.items() if K.is_open(g) and not r.get("secret")
              and any(c in G.MUSHROOMS for c in r["needs"]) and all(_can_have(g, m, c) for c in r["needs"])]
    pool = crops if mood < 2 else crops + dishes * 2 + [("bouquet", "bouquet", 1)]
    return rng.choice(pool or [("crop", "seed_chanterelle", 2)])


def tick(g, m, rng=None):
    """The forest's day: the first visit (Corvin), a missed wish, today's wish; and a befriended dragon's breath."""
    if not is_open(g):
        return
    rng = rng or random.SystemRandom()
    f, today = _forest(g), _today()
    if not f["met"]:
        f["met"] = True
        for seed, n in WELCOME.items():
            m["items"][seed] = m["items"].get(seed, 0) + n
        G._log(g, "🐦‍⬛ Sir Corvin lands on the orchard gate and looks at you, then at the dark trees behind it, then at you. "
                  "You follow. 🍄 The gloomy forest: mushrooms grow in its shade, and something very large is asleep under "
                  "the biggest tree. He leaves you a pouch of spores and does not stay.")
    if f["awake"]:
        _breath(g, m, f, today)
        return
    ask = f["ask"]
    if ask and ask.get("day") != today:
        if not ask.get("done") and f["mood"] > 0:
            f["mood"] -= 1
            G._log(g, f"🐉 {rng.choice(SNUBBED)} (Its mood: {MOODS[f['mood']].lower()}.)")
        f["ask"] = None
    if not f["ask"]:
        kind, item, n = _wish(g, m, f["mood"], rng)
        f["ask"] = {"kind": kind, "id": item, "n": n, "day": today, "done": False}
        G._log(g, f"🐉 The dragon opens one eye. Today it wants {_label(kind, item, n)}. *A curl of smoke.*")


def _breath(g, m, f, today):
    """🔥 Once a day, whatever is cooking is ready at once (while Smoulder works anywhere)."""
    pot = g.get("pot")
    if not (G._anywhere(m, DRAGON) and isinstance(pot, dict) and f.get("breath_day") != today and pot.get("ready", 0) > G._now()):
        return
    pot["ready"] = int(G._now())
    f["breath_day"] = today
    G._log(g, "🔥 Smoulder breathed on the pot. It's ready. The lid is a little melted.")


def forage(g, m, rng=None):
    """Once a day: a couple of spores from the forest floor. Raises ValueError for the person."""
    if not is_open(g):
        raise ValueError("The forest is past the orchard: build the orchard first.")
    f, today = _forest(g), _today()
    if f.get("forage_day") == today:
        raise ValueError("You've searched the forest floor today. More comes up overnight.")
    rng = rng or random.SystemRandom()
    found = rng.choices([k for k, _ in FORAGE], weights=[w for _, w in FORAGE], k=FORAGE_N)
    for seed in found:
        m["items"][seed] = m["items"].get(seed, 0) + 1
    f["forage_day"] = today
    G._log(g, "🍄 You searched the forest floor: " + ", ".join(f"{G.CROPS[s]['name'].lower()} spores" for s in found)
           + ("! A glowcap, glowing faintly in your hand." if "seed_glowcap" in found else ". Into the basket."))
    return found


def offer(g, m, kind, item, rng=None):
    """Give the dragon something. Its wish: mood +1 (and the wish is met for today). Anything else: eaten, mood −1."""
    from mainapp import tomato_village as V
    if not is_open(g):
        raise ValueError("The forest is past the orchard: build the orchard first.")
    f = _forest(g)
    if f["awake"]:
        raise ValueError("Smoulder is your friend now: find it in the shed or at work in the garden.")
    ask = f["ask"]
    if not ask or ask.get("done"):
        raise ValueError("The dragon is asleep, and full. Come back tomorrow.")
    if kind not in ("crop", "dish", "bouquet"):
        raise ValueError("The dragon takes crops, dishes and bouquets.")
    rng = rng or random.SystemRandom()
    right = kind == ask["kind"] and (kind == "bouquet" or item == ask["id"])
    if right:
        n = ask["n"]
        if kind == "crop" and g["shelf"].get(item, 0) < n:
            raise ValueError(f"It wants {_label(kind, item, n)}: you have {g['shelf'].get(item, 0)} on the shelf.")
        for _ in range(n):
            V._take(g, m, kind, item)
        ask["done"] = True
        f["mood"] = min(MOOD_MAX, f["mood"] + 1)
        f["said"] = rng.choice(HAPPY)
        G._log(g, f"🐉 You gave the dragon {_label(kind, item, n)}. {f['said']} (Its mood: {MOODS[f['mood']].lower()}.)")
        if f["mood"] >= MOOD_MAX:
            f["awake"] = True
            m["items"][DRAGON] = 1
            G._log(g, "🐉 The dragon stretches, yawns a little fire and follows you out of the forest. Its name, it rumbles, is "
                      "Smoulder. It's in the shed now: put it to work and it will breathe on the pot once a day.")
        return True
    V._take(g, m, kind, item)
    f["mood"] = max(0, f["mood"] - 1)
    f["said"] = rng.choice(CROSS)
    G._log(g, f"🐉 You gave the dragon {_label(kind, item)}. {f['said']} It still wants {_label(ask['kind'], ask['id'], ask['n'])}. "
              f"(Its mood: {MOODS[f['mood']].lower()}.)")
    return False


def public(g, m):
    if not is_open(g):
        return {"open": False}
    f, today = _forest(g), _today()
    ask = f["ask"] if f["ask"] and f["ask"].get("day") == today else None
    return {"open": True, "mood": f["mood"], "max": MOOD_MAX, "mood_name": MOODS[f["mood"]], "awake": f["awake"],
            "said": f.get("said", ""), "can_forage": f.get("forage_day") != today,
            "ask": ({"kind": ask["kind"], "id": ask["id"], "n": ask["n"], "done": bool(ask.get("done")),
                     "what": _label(ask["kind"], ask["id"], ask["n"])} if ask and not f["awake"] else None)}
