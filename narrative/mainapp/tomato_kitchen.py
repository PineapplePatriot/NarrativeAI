"""
🍲 The cottage kitchen (opens with the cottage's kitchen stage, mainapp/tomato_house.py): crops from the shelf go into
the pot, two to four of them, and after some real minutes a dish comes out.

- RECIPES: the five dishes the order board asks for, plus secret ones nobody tells you about: found by trying. Every
  dish cooked goes into the recipe book (a secret one shows as "???" with how many crops it takes until found).
- A pot that matches no recipe still cooks: "something brown", worth a little compost, and a line from the stove.
- A dish goes to the pantry. From there: a dish order takes it whole (🧺 Give fills it at once); a neighbour can be
  given it (mainapp/tomato_village.py); or it's eaten for a boost:
    grow     every plant in the ground grows that many hours at once (the dish's "growth")
    compost  +N compost on every harvest for some hours
    luck     mutations come 2× / 3× as often for some hours
    water    thrown tomatoes water more for some hours
Kept in TomatoScore.garden: "pot" {needs, recipe, ready}, "pantry" {dish: n}, "book" {dish: times cooked},
"boosts" {kind: {"until", "n"}}.
"""
from mainapp import tomato_garden as G

POT_MIN, POT_MAX = 2, 4
GRIND = 2           # wheat for a bag of flour, at the mill
FINE_BOOST = 1.5    # a fine dish (made with mutated crops) does this much more
HINT_CHANCE = .3    # a neighbour given something shares a secret recipe now and then
MINUTES_PER_CROP = 10
PANTRY_MAX = 12  # of each dish

RECIPES = {
    # --- 🍄 from the gloomy forest (the dragon has opinions about these) ---
    "mushroom_soup": {"name": "Mushroom soup", "emoji": "🍄", "needs": {"seed_chanterelle": 2, "seed_carrot": 1},
                      "boost": ("grow", 3, "every plant grows 3 hours at once"),
                      "line": "It smells of rain and moss. Somewhere in the forest, something big sniffs the air."},
    "porcini_risotto": {"name": "Porcini risotto", "emoji": "🍚", "needs": {"seed_porcini": 2, "seed_wheat": 1},
                        "boost": ("compost", 1, "+1 compost on every harvest for 6 hours"),
                        "line": "Stirred for exactly as long as it takes. Chef Marguerite would allow it."},
    "morel_tart": {"name": "Morel tart", "emoji": "🥧", "needs": {"seed_morel": 1, "flour": 1, "seed_garlic": 1},
                   "boost": ("luck", 2, "mutations twice as likely for 6 hours"),
                   "line": "Crisp, dark, a little wild. Il Dattore asks what's in it, then asks for seconds."},
    "glow_stew": {"name": "Glowing stew", "emoji": "✨", "needs": {"seed_glowcap": 1, "seed_inkcap": 2, "seed_basil": 1}, "secret": True,
                  "boost": ("luck", 3, "mutations three times as likely for 4 hours"),
                  "line": "It glows in the bowl. It glows in you a little, too. Pantaleone refuses to be billed for it."},
    # --- the ones the order board asks for (names match tomato_garden.DISHES) ---
    "tomato_soup": {"name": "Tomato soup", "emoji": "🍲", "needs": {"seed_tomato": 3, "seed_carrot": 1},
                    "boost": ("grow", 2, "every plant grows 2 hours at once"),
                    "line": "The stove says “warm”. It means “hot”."},
    "sunflower_bread": {"name": "Sunflower bread", "emoji": "🍞", "needs": {"seed_sunflower": 2, "seed_tomato": 1},
                        "boost": ("compost", 1, "+1 compost on every harvest for 6 hours"),
                        "line": "The crust cracks when you press it. Correct."},
    "carrot_cake": {"name": "Carrot cake", "emoji": "🍰", "needs": {"seed_carrot": 3, "seed_sunflower": 1},
                    "boost": ("luck", 2, "mutations twice as likely for 6 hours"),
                    "line": "Ribbit has asked, formally, for a slice."},
    "pumpkin_risotto": {"name": "Pumpkin risotto", "emoji": "🍚", "needs": {"seed_pumpkin": 1, "seed_tomato": 2},
                        "boost": ("grow", 4, "every plant grows 4 hours at once"),
                        "line": "Stirred for exactly as long as it took. Not a second more."},
    "monstrous_salad": {"name": "Monstrous salad (it bites back)", "emoji": "🥗", "needs": {"seed_monster": 1, "seed_carrot": 2},
                        "boost": ("luck", 3, "mutations three times as likely for 4 hours"),
                        "line": "It is eating the croutons. Let it."},
    "ratatouille": {"name": "Ratatouille", "emoji": "🥘", "needs": {"seed_eggplant": 1, "seed_pepper": 1, "seed_tomato": 1},
                    "boost": ("grow", 4, "every plant grows 4 hours at once"),
                    "line": "Layered in a spiral, because you were raised right."},
    "strawberry_tart": {"name": "Strawberry tart", "emoji": "🍓", "needs": {"seed_strawberry": 3, "seed_sunflower": 1},
                        "boost": ("luck", 2, "mutations twice as likely for 6 hours"),
                        "line": "Mirela would call it “acceptable”. That's her highest praise."},
    # --- with the mill's wheat and the orchard's fruit (the cottage quest's second chapter) ---
    "bread": {"name": "Country bread", "emoji": "🥖", "needs": {"seed_wheat": 3}, "secret": True,
              "boost": ("compost", 1, "+1 compost on every harvest for 6 hours"),
              "line": "The whole cottage smells of it. Pantaleone pretends not to notice. He takes two slices."},
    "pizza": {"name": "Pizza Margherita", "emoji": "🍕", "needs": {"seed_wheat": 1, "seed_tomato": 2, "seed_basil": 1}, "secret": True,
              "boost": ("grow", 5, "every plant grows 5 hours at once"),
              "line": "Signora Rosa sings a whole aria from her balcony. Nobody asked. Everybody listened."},
    "pancakes": {"name": "Strawberry pancakes", "emoji": "🥞", "needs": {"seed_wheat": 2, "seed_strawberry": 1}, "secret": True,
                 "boost": ("luck", 2, "mutations twice as likely for 6 hours"),
                 "line": "Stacked. Slightly lopsided. Perfect."},
    "pasta": {"name": "Pasta al pomodoro", "emoji": "🍝", "needs": {"seed_wheat": 2, "seed_tomato": 1, "seed_garlic": 1}, "secret": True,
              "boost": ("grow", 4, "every plant grows 4 hours at once"),
              "line": "Il Dattore measured the water to the millilitre. It's still just pasta. It's very good pasta."},
    "apple_pie": {"name": "Apple pie", "emoji": "🥧", "needs": {"tree_apple": 2, "seed_wheat": 1}, "secret": True,
                  "boost": ("compost", 2, "+2 compost on every harvest for 6 hours"),
                  "line": "Lattice on top. Mirela would cry, but she'd never admit it."},
    "cherry_jam": {"name": "Cherry jam", "emoji": "🍒", "needs": {"tree_cherry": 3}, "secret": True,
                   "boost": ("water", 2, "every tomato you throw waters twice as much for 6 hours"),
                   "line": "The crow watched the whole time. You gave it one. It was polite about it."},
    "pear_tart": {"name": "Pear and walnut tart", "emoji": "🍐", "needs": {"tree_pear": 2, "seed_wheat": 1, "seed_sunflower": 1}, "secret": True,
                  "boost": ("luck", 3, "mutations three times as likely for 4 hours"),
                  "line": "Pantaleone asks what it cost. You tell him. He asks for the recipe."},
    "plum_dumplings": {"name": "Plum dumplings", "emoji": "🥟", "needs": {"tree_plum": 2, "seed_wheat": 2}, "secret": True,
                       "boost": ("grow", 6, "every plant grows 6 hours at once"),
                       "line": "Nonna Lyuba's recipe, from a letter. You followed it exactly. Almost."},
    "fruit_salad": {"name": "Orchard fruit salad", "emoji": "🥗", "needs": {"tree_apple": 1, "tree_pear": 1, "tree_cherry": 1, "tree_plum": 1},
                    "secret": True, "boost": ("luck", 3, "mutations three times as likely for 4 hours"),
                    "line": "Four trees in one bowl. The orchard approves."},
    # --- with honey (the bees, by the beehive) and flour (the mill), and flowers ---
    "honey_cake": {"name": "Honey cake", "emoji": "🍯", "needs": {"flour": 1, "honey": 1, "seed_carrot": 1}, "secret": True,
                   "boost": ("compost", 2, "+2 compost on every harvest for 6 hours"),
                   "line": "Eleven thin layers. Il Dattore counted. Pantaleone ate three of them."},
    "lavender_tea": {"name": "Lavender and honey tea", "emoji": "🫖", "needs": {"seed_lavender": 1, "honey": 1}, "secret": True,
                     "boost": ("grow", 3, "every plant grows 3 hours at once"),
                     "line": "The whole garden slows down for a minute. So do you."},
    "rose_jelly": {"name": "Rose jelly", "emoji": "🌹", "needs": {"seed_rose": 2, "honey": 1}, "secret": True,
                   "boost": ("luck", 3, "mutations three times as likely for 4 hours"),
                   "line": "Pink, wobbling, faintly scandalous. Signora Rosa approves."},
    "poppy_roll": {"name": "Poppy-seed roll", "emoji": "🥐", "needs": {"flour": 1, "seed_poppy": 1, "honey": 1}, "secret": True,
                   "boost": ("water", 3, "every tomato you throw waters three times as much for 4 hours"),
                   "line": "Nonna Lyuba's, from a letter. It rolled itself. Almost."},
    "flower_salad": {"name": "Forget-me-not salad", "emoji": "🥗", "needs": {"seed_forgetmenot": 1, "seed_basil": 1, "seed_tomato": 1},
                     "secret": True, "boost": ("luck", 2, "mutations twice as likely for 6 hours"),
                     "line": "Too pretty to eat. You ate it anyway. You'll remember it."},
    "marigold_rice": {"name": "Marigold rice", "emoji": "🍛", "needs": {"seed_marigold": 1, "flour": 1, "seed_garlic": 1}, "secret": True,
                      "boost": ("compost", 1, "+1 compost on every harvest for 6 hours"),
                      "line": "Golden, a little peppery. The crow wants the recipe."},
    "flatbread": {"name": "Flatbread", "emoji": "🫓", "needs": {"flour": 2}, "secret": True,
                  "boost": ("grow", 2, "every plant grows 2 hours at once"),
                  "line": "Flour, water, a hot stone. The oldest recipe there is."},
    # --- secret: found by trying ---
    "pesto": {"name": "Pesto", "emoji": "🌿", "needs": {"seed_basil": 2, "seed_garlic": 1}, "secret": True,
              "boost": ("compost", 1, "+1 compost on every harvest for 6 hours"),
              "line": "Signora Rosa can smell it from her balcony. She sings a little louder."},
    "borscht": {"name": "Borscht", "emoji": "🍲", "needs": {"seed_beet": 2, "seed_carrot": 1, "seed_garlic": 1}, "secret": True,
                "boost": ("grow", 5, "every plant grows 5 hours at once"),
                "line": "The colour of a good winter. Nonna Lyuba would nod once. That's enough."},
    "pea_soup": {"name": "Pea soup", "emoji": "🥣", "needs": {"seed_peas": 3}, "secret": True,
                 "boost": ("compost", 1, "+1 compost on every harvest for 6 hours"),
                 "line": "Thick enough to stand a spoon in. The spoon is fine with this."},
    "strawberry_jam": {"name": "Strawberry jam", "emoji": "🍯", "needs": {"seed_strawberry": 3}, "secret": True,
                       "boost": ("water", 2, "every tomato you throw waters twice as much for 6 hours"),
                       "line": "Six jars. Four by tomorrow. You know why."},
    "chili_sauce": {"name": "Chili sauce", "emoji": "🌶️", "needs": {"seed_chili": 2, "seed_tomato": 1}, "secret": True,
                    "boost": ("water", 3, "every tomato you throw waters three times as much for 4 hours"),
                    "line": "Penafora tasted it and has not spoken since. Respectfully."},
    "blueberry_pie": {"name": "Blueberry pie", "emoji": "🥧", "needs": {"seed_blueberry": 2, "seed_strawberry": 1}, "secret": True,
                      "boost": ("luck", 2, "mutations twice as likely for 6 hours"),
                      "line": "Your teeth are blue now. It was worth it."},
    "melon_salad": {"name": "Watermelon and basil", "emoji": "🍉", "needs": {"seed_watermelon": 1, "seed_basil": 1}, "secret": True,
                    "boost": ("grow", 3, "every plant grows 3 hours at once"),
                    "line": "Cold, sweet, green-smelling. Summer, in a bowl."},
    "stuffed_peppers": {"name": "Stuffed peppers", "emoji": "🫑", "needs": {"seed_pepper": 2, "seed_tomato": 1, "seed_garlic": 1}, "secret": True,
                        "boost": ("compost", 2, "+2 compost on every harvest for 6 hours"),
                        "line": "Each one a small, warm, generous house."},
    "mandrake_tonic": {"name": "Mandrake tonic", "emoji": "🧪", "needs": {"seed_mandrake": 1, "seed_garlic": 1}, "secret": True,
                       "boost": ("luck", 3, "mutations three times as likely for 4 hours"),
                       "line": "It screamed going in. It's quiet now. Drink it before it changes its mind."},
    "ketchup": {"name": "Homemade ketchup", "emoji": "🥫", "needs": {"seed_tomato": 4}, "secret": True,
                "boost": ("water", 2, "every tomato you throw waters twice as much for 6 hours"),
                "line": "Penafora looks at the jar for a long time. It says nothing. It is moved."},
    "roasted_seeds": {"name": "Roasted sunflower seeds", "emoji": "🌰", "needs": {"seed_sunflower": 2}, "secret": True,
                      "boost": ("compost", 1, "+1 compost on every harvest for 6 hours"),
                      "line": "Salted. The crow outside has noticed."},
    "carrot_crisps": {"name": "Carrot crisps", "emoji": "🥕", "needs": {"seed_carrot": 2}, "secret": True,
                      "boost": ("grow", 1, "every plant grows 1 hour at once"),
                      "line": "Crunchy. Suspiciously orange."},
    "tomato_salad": {"name": "Tomato salad", "emoji": "🍅", "needs": {"seed_tomato": 2, "seed_sunflower": 1}, "secret": True,
                     "boost": ("grow", 2, "every plant grows 2 hours at once"),
                     "line": "Olive oil, salt, a sunflower petal for no reason."},
    "pumpkin_pie": {"name": "Pumpkin pie", "emoji": "🥧", "needs": {"seed_pumpkin": 1, "seed_carrot": 1, "seed_sunflower": 1},
                    "secret": True, "boost": ("luck", 2, "mutations twice as likely for 6 hours"),
                    "line": "The kitchen smells like an autumn that hasn't happened yet."},
    "monster_jam": {"name": "Monstrous jam", "emoji": "🫙", "needs": {"seed_monster": 1, "seed_pumpkin": 1}, "secret": True,
                    "boost": ("compost", 2, "+2 compost on every harvest for 6 hours"),
                    "line": "It glows a little in the jar. That's fine. That's probably fine."},
    "garden_stew": {"name": "Whole-garden stew", "emoji": "🫕", "needs": {"seed_tomato": 1, "seed_carrot": 1,
                    "seed_sunflower": 1, "seed_pumpkin": 1}, "secret": True,
                    "boost": ("grow", 6, "every plant grows 6 hours at once"),
                    "line": "Everyone in the garden stops working to smell it. Even Hoe-Bot."},
    "sunflower_tea": {"name": "Moon tea", "emoji": "🍵", "needs": {"seed_sunflower": 1, "seed_monster": 1}, "secret": True,
                      "boost": ("luck", 3, "mutations three times as likely for 4 hours"),
                      "line": "You drink it and, for a moment, the flowers seem to be looking at you."},
}
FAILED = {"name": "Something brown", "emoji": "🟤", "line": "The stove made a noise you'll be thinking about tonight."}
HOURS = {"compost": 6, "luck": 6, "water": 6}
for _r in RECIPES.values():
    if _r["boost"][0] != "grow" and "4 hours" in _r["boost"][2]:
        _r["hours"] = 4


def _match(needs):
    """The recipe these crops make, or None."""
    return next((rid for rid, r in RECIPES.items() if r["needs"] == needs), None)


def _tidy(g):
    g["pantry"] = {k: int(v) for k, v in (g.get("pantry") or {}).items() if k in RECIPES and int(v) > 0}
    g["fine_dishes"] = {k: min(int(v), g["pantry"].get(k, 0)) for k, v in (g.get("fine_dishes") or {}).items() if g["pantry"].get(k)}
    g["fine"] = {k: min(int(v), g["shelf"].get(k, 0)) for k, v in (g.get("fine") or {}).items() if g.get("shelf", {}).get(k)}
    g["hints"] = [h for h in (g.get("hints") or []) if h in RECIPES]
    g["book"] = {k: int(v) for k, v in (g.get("book") or {}).items() if k in RECIPES}
    g["boosts"] = {k: v for k, v in (g.get("boosts") or {}).items() if isinstance(v, dict) and v.get("until", 0) > G._now()}
    if g.get("pot") is not None and not isinstance(g.get("pot"), dict):
        g["pot"] = None


def is_open(g):
    from mainapp import tomato_house as H
    return H.has(g, "kitchen") or not H.ENABLED


def cook(g, m, needs):
    """The pot gets these crops from the shelf and starts cooking. Raises ValueError for the person."""
    _tidy(g)
    if not is_open(g):
        raise ValueError("The kitchen isn't built yet: it's the cottage's fourth stage.")
    if g.get("pot"):
        raise ValueError("Something is already cooking.")
    needs = {G.base(k): int(n) for k, n in (needs or {}).items() if k in G.CROPS and int(n) > 0}
    total = sum(needs.values())
    if not POT_MIN <= total <= POT_MAX:
        raise ValueError(f"The pot takes {POT_MIN} to {POT_MAX} crops.")
    short = {k: n for k, n in needs.items() if g["shelf"].get(k, 0) < n}
    if short:
        raise ValueError(f"Not enough on the shelf: {G.describe(short)}.")
    fine = 0
    for k, n in needs.items():  # ✨ fine ones (from mutations) go in first
        used = min(n, g["fine"].get(k, 0))
        fine += used
        if used:
            g["fine"][k] -= used
        g["shelf"][k] -= n
    g["shelf"] = {k: v for k, v in g["shelf"].items() if v > 0}
    g["fine"] = {k: v for k, v in g["fine"].items() if v > 0}
    from mainapp import tomato_house as H
    minutes = total * MINUTES_PER_CROP // (2 if H.has(g, "oven") else 1)  # 🔥 the oven: twice as fast
    from mainapp import tomato_village as V
    if V.friend(g, "mirela"):  # 🥖 Mirela's tricks: a quarter faster
        minutes = max(1, minutes * 3 // 4)
    if (m or {}).get("items") and G._anywhere(m, "gardener_beaver"):  # 🦫 Bertram's firewood: a quarter faster again
        minutes = max(1, minutes * 3 // 4)
    g["pot"] = {"needs": needs, "recipe": _match(needs), "ready": int(G._now() + minutes * 60), "fine": fine}
    G._log(g, f"🍲 Into the pot: {G.describe(needs)}" + (f" ({fine} fine)" if fine else "") + f". Ready in {minutes} minutes.")


def grind(g, m, n=1):
    """⚙️ The mill grinds wheat from the shelf into flour (GRIND wheat a bag)."""
    from mainapp import tomato_house as H
    _tidy(g)
    if H.ENABLED and not H.has(g, "mill"):
        raise ValueError("The mill isn't built yet: it's in the cottage's second chapter.")
    try:
        n = max(1, min(10, int(n or 1)))
    except (TypeError, ValueError):
        n = 1
    if g["shelf"].get("seed_wheat", 0) < GRIND * n:
        raise ValueError(f"A bag of flour takes {GRIND} wheat sheaves from the shelf.")
    g["shelf"]["seed_wheat"] -= GRIND * n
    g["shelf"] = {k: v for k, v in g["shelf"].items() if v > 0}
    made = sum(1 for _ in range(n) if G._shelve(g, "flour"))
    G._log(g, f"⚙️ The mill turned: {made} bag{'s' if made != 1 else ''} of flour on the shelf. It sang a little.")


def hint(g, who="", rng=None, log=True):
    """📖 Someone shares a secret recipe: its ingredients show in the book. Returns the recipe id or None."""
    import random
    rng = rng or random.SystemRandom()
    unknown = [k for k, r in RECIPES.items() if r.get("secret") and k not in (g.get("book") or {}) and k not in (g.get("hints") or [])]
    if not unknown:
        return None
    rid = rng.choice(unknown)
    g.setdefault("hints", []).append(rid)
    if log:
        G._log(g, f"📖 {who or 'Someone'} told you a recipe: {G.describe(RECIPES[rid]['needs'])} make something good. It's in the book.")
    return rid


STIR_ROUNDS = 3  # 🥄 the stirring mini-game: all three in time and the dish comes out fine


def collect(g, m, stir=None):
    """The dish out of the pot, into the pantry (or, a failure, into the compost). Returns its name. `stir` is how
    many of the STIR_ROUNDS stirs were in time (None: collected without stirring)."""
    _tidy(g)
    pot = g.get("pot")
    if not pot:
        raise ValueError("The pot is empty.")
    if pot["ready"] > G._now():
        raise ValueError("Not ready yet.")
    g["pot"] = None
    rid = pot.get("recipe")
    if not rid:
        back = sum(pot["needs"].values())
        m["compost"] += back
        G._log(g, f"{FAILED['emoji']} {FAILED['name']}. {FAILED['line']} (♻ +{back} compost: it went on the heap.)")
        return FAILED["name"]
    r = RECIPES[rid]
    new = rid not in g["book"]
    g["book"][rid] = g["book"].get(rid, 0) + 1
    import random
    from mainapp import tomato_house as H
    stirred = int(stir) if str(stir).isdigit() else 0
    fine = (bool(pot.get("fine")) or stirred >= STIR_ROUNDS
            or (H.has(g, "spice_rack") and random.SystemRandom().random() < 1 / 3)  # 🧂
            or ((m or {}).get("items") and G._anywhere(m, "gardener_chef") and random.SystemRandom().random() < 1 / 4))  # 👩‍🍳
    if g["pantry"].get(rid, 0) < PANTRY_MAX:
        g["pantry"][rid] = g["pantry"].get(rid, 0) + 1
        if fine:
            g["fine_dishes"][rid] = g["fine_dishes"].get(rid, 0) + 1
    g["hints"] = [h for h in g.get("hints") or [] if h != rid]
    G._log(g, f"{r['emoji']} {'A fine ' + r['name'].lower() if fine else r['name']} is ready. {r['line']}"
              + (" 🥄 Stirred just right." if stirred >= STIR_ROUNDS else "")
              + (" 📖 A new recipe for the book!" if new and r.get("secret") else ""))
    return r["name"]


def take(g, rid):
    """One dish out of the pantry (the fine one first). Returns whether it was fine."""
    g["pantry"][rid] -= 1
    fine = g["fine_dishes"].get(rid, 0) > 0
    if fine:
        g["fine_dishes"][rid] -= 1
    g["pantry"] = {k: v for k, v in g["pantry"].items() if v > 0}
    g["fine_dishes"] = {k: v for k, v in g["fine_dishes"].items() if v > 0}
    return fine


def eat(g, m, rid):
    """A dish from the pantry, eaten for its boost."""
    _tidy(g)
    if g["pantry"].get(rid, 0) < 1:
        raise ValueError("There's none of that in the pantry.")
    fine = take(g, rid)
    r = RECIPES[rid]
    kind, n, about = r["boost"]
    if kind == "grow":  # every plant in the ground grows n hours at once (a fine dish: half as much again)
        for t in g["tiles"].values():
            if t.get("kind") == "plant":
                t["boost"] = t.get("boost", 0) + n * 3600 * (FINE_BOOST if fine else 1)
    else:
        hours = r.get("hours", HOURS[kind]) * (FINE_BOOST if fine else 1)  # a fine one lasts longer
        g["boosts"][kind] = {"n": n, "until": int(G._now() + hours * 3600)}
    G._log(g, f"{r['emoji']} You ate the {'fine ' if fine else ''}{r['name'].lower()}: {about}" + (", and for longer" if fine else "") + ".")


def boost(g, kind):
    """The active boost of this kind (its n), or 0."""
    b = (g.get("boosts") or {}).get(kind)
    return b["n"] if isinstance(b, dict) and b.get("until", 0) > G._now() else 0


def for_order(g, order):
    """The recipe id of a dish order (by its name), if it's in the pantry."""
    rid = next((k for k, r in RECIPES.items() if r["name"] == order.get("dish")), None)
    return rid if rid and (g.get("pantry") or {}).get(rid, 0) > 0 else None


def public(g):
    _tidy(g)
    now = int(G._now())
    pot = g.get("pot")
    return {
        "open": is_open(g), "min": POT_MIN, "max": POT_MAX, "minutes": MINUTES_PER_CROP,
        "pot": ({"needs": pot["needs"], "what": G.describe(pot["needs"]), "left": max(0, pot["ready"] - now)} if pot else None),
        "pantry": [{"id": k, "n": n, "fine": g["fine_dishes"].get(k, 0), "name": RECIPES[k]["name"], "emoji": RECIPES[k]["emoji"],
                    "boost": RECIPES[k]["boost"][2]} for k, n in g["pantry"].items()],
        "fine": g["fine"], "grind": GRIND, "mill": (lambda H: H.has(g, "mill") or not H.ENABLED)(__import__("mainapp.tomato_house", fromlist=["has"])),
        "book": [{"id": k, "known": k in g["book"] or not r.get("secret"), "cooked": g["book"].get(k, 0), "hinted": k in g["hints"],
                  "name": r["name"] if (k in g["book"] or not r.get("secret")) else "???",
                  "emoji": r["emoji"] if (k in g["book"] or not r.get("secret")) else "❔",
                  "needs": G.describe(r["needs"]) if (k in g["book"] or not r.get("secret") or k in g["hints"]) else f"{sum(r['needs'].values())} crops",
                  "boost": r["boost"][2] if (k in g["book"] or not r.get("secret")) else ""} for k, r in RECIPES.items()],
        "boosts": [{"kind": k, "n": v["n"], "left": max(0, v["until"] - now)} for k, v in g["boosts"].items()],
    }
