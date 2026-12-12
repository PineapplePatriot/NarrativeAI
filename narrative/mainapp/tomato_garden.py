"""
🌻 The garden: where the Sauce-o-Matic's seeds, decorations and gardeners go (a live page, tomato_garden.js).

- A plot of COLS × ROWS tiles. A tile holds a plant or a decoration.
- Plants grow over real time (CROPS: hours to ripe), through seed → sprout → leafy → bloom → ripe.
- Tomatoes thrown at chats and Penafora water the garden: each one adds WATER seconds of growth to every plant
  (mainapp/tomatoes.add_wild calls water()).
- A ripe plant is harvested for compost (the machine's: 10 compost = a spin). Planting uses up the seed.
- Decorations are placed from the basket and can go back into it (owned stays owned; placed ones are counted).
- Gardeners live in the garden once won, three at a time (CREW: they pick which; the rest rest in the shed), and
  each one at work helps:
    Grandpa Pomodoro  plants grow 25% faster
    Ribbit            +1 compost on every harvest (he carries the basket)
    Hoe-Bot 3000      harvests ripe plants by himself
    Basil             every second harvest gives the seed back
    Mr. Death         every third harvest brings 3 extra compost (Lantern Night banner)
    Babbo Natale      once a day leaves a present in the shed: a packet of seeds (First Snow banner)
- The shelf: every harvest gives its compost and puts the crop on the shelf (SHELF_MAX of each; past that it's
  composted). From there it's handed over by hand ("give"): to an order, or to the cottage builder.
- The order board: neighbours post orders for crops ("3 carrots"). A new one each day, at most ORDERS_OPEN open, each
  open for ORDER_DAYS days. Crops from the shelf are given to an order; a filled order pays 100-300 tomatoes, which
  count toward spins (not the leaderboard: TomatoScore.machine "earned").
- Mutations: 1 in MUTATION_ODDS harvests is a strange variant (MUTATIONS), kept in the almanac. The common ones
  give triple compost; the rare one of each crop gives a free spin. A mutation also gives one of its seeds
  (VARIANT_SEEDS): planted, it grows like its crop and comes out as the variant again KEEP of the time (with
  its seed back, so a line can go on); otherwise it's an ordinary harvest of that crop.
Everything is kept in TomatoScore.garden (JSON); the time is always the server's.
"""
from django.db import transaction
from django.utils import timezone

from mainapp import tomato_machine as M

COLS, ROWS = 8, 5
WATER = 120          # seconds of growth per chat tomato
LOG = 30
CROPS = {  # seed id → what grows
    "seed_tomato": {"name": "Tomato", "hours": 24, "compost": 2},
    "seed_carrot": {"name": "Carrot", "hours": 18, "compost": 2},
    "seed_sunflower": {"name": "Sunflower", "hours": 30, "compost": 3},
    "seed_pumpkin": {"name": "Pumpkin", "hours": 48, "compost": 6},
    "seed_monster": {"name": "Monstrous flower", "hours": 40, "compost": 8},
    # --- vegetables, fruit and berries, herbs and odd ones ---
    "seed_peas": {"name": "Pea pod", "hours": 16, "compost": 2},
    "seed_beet": {"name": "Beetroot", "hours": 20, "compost": 2},
    "seed_basil": {"name": "Basil", "hours": 14, "compost": 1, "plural": "bunches of basil", "one": "bunch of basil"},
    "seed_garlic": {"name": "Garlic bulb", "hours": 22, "compost": 2},
    "seed_strawberry": {"name": "Strawberry", "hours": 20, "compost": 2, "plural": "strawberries"},
    "seed_eggplant": {"name": "Eggplant", "hours": 36, "compost": 4},
    "seed_pepper": {"name": "Bell pepper", "hours": 30, "compost": 3},
    "seed_chili": {"name": "Chili", "hours": 28, "compost": 3, "plural": "chillies"},
    "seed_blueberry": {"name": "Blueberry", "hours": 34, "compost": 4, "plural": "blueberries"},
    "seed_watermelon": {"name": "Watermelon", "hours": 44, "compost": 6},
    "seed_mandrake": {"name": "Mandrake", "hours": 48, "compost": 8},
    # --- from the cottage quest's second chapter: wheat (the mill) and fruit trees (the orchard only) ---
    "seed_wheat": {"name": "Wheat sheaf", "hours": 20, "compost": 2},
    "tree_apple": {"name": "Apple", "hours": 96, "compost": 3, "tree": True, "regrow": 24},
    "tree_pear": {"name": "Pear", "hours": 96, "compost": 3, "tree": True, "regrow": 24},
    "tree_cherry": {"name": "Cherry", "hours": 84, "compost": 2, "tree": True, "regrow": 20, "plural": "cherries"},
    "tree_plum": {"name": "Plum", "hours": 90, "compost": 3, "tree": True, "regrow": 22},
    # --- 🌷 flowers: for bouquets and the bees; they pollinate what grows around them (FLOWER_HELP) ---
    "seed_rose": {"name": "Rose", "hours": 36, "compost": 3, "flower": True},
    "seed_tulip": {"name": "Tulip", "hours": 18, "compost": 2, "flower": True},
    "seed_lavender": {"name": "Lavender", "hours": 22, "compost": 2, "flower": True, "one": "sprig of lavender",
                      "plural": "sprigs of lavender"},
    "seed_poppy": {"name": "Poppy", "hours": 16, "compost": 2, "flower": True, "plural": "poppies"},
    "seed_marigold": {"name": "Marigold", "hours": 14, "compost": 1, "flower": True},
    "seed_forgetmenot": {"name": "Forget-me-not", "hours": 12, "compost": 1, "flower": True},
    "seed_snowdrop": {"name": "Snowdrop", "hours": 20, "compost": 2, "flower": True, "season": (12, 1, 2)},
    # --- 🍄 the gloomy forest's: grown from spores foraged there, and only there (mainapp/tomato_forest.py) ---
    "seed_chanterelle": {"name": "Chanterelle", "hours": 14, "compost": 2, "mushroom": True},
    "seed_inkcap": {"name": "Ink cap", "hours": 10, "compost": 1, "mushroom": True},
    "seed_porcini": {"name": "Porcini", "hours": 24, "compost": 3, "mushroom": True, "plural": "porcini"},
    "seed_morel": {"name": "Morel", "hours": 30, "compost": 4, "mushroom": True},
    "seed_glowcap": {"name": "Glowcap", "hours": 40, "compost": 6, "mushroom": True},
    # --- made, not grown: what the garden gives besides crops (on the shelf like one; never planted) ---
    "honey": {"name": "Jar of honey", "hours": 0, "compost": 0, "product": True, "one": "jar of honey", "plural": "jars of honey"},
    "flour": {"name": "Bag of flour", "hours": 0, "compost": 0, "product": True, "one": "bag of flour", "plural": "bags of flour"},
}
# 🧪 Il Dattore's hybrids (mainapp/tomato_lab.py): crossed in the experiment field, grown like any crop after that
from mainapp import tomato_lab as _LAB  # noqa: E402
CROPS.update(_LAB.crops())
HYBRIDS = tuple(_LAB.HYBRIDS)
FLOWERS = tuple(k for k, c in CROPS.items() if c.get("flower"))
# 🐝 What a flower does for the patches next to it: every flower pollinates (mutations a little likelier), a marigold
# keeps the pests off too (a chance of a second crop). A flower harvested next to a beehive brings a jar of honey.
FLOWER_HELP = {"pollen": 1.25, "marigold": .2}
# 🗺️ Places: the cottage garden, and what the cottage quest's second chapter opens (mainapp/tomato_house.py). Tiles
# outside the cottage garden are keyed "<place>:x,y". The greenhouse grows everything faster; the orchard is for trees
# (and trees grow nowhere else): a grown tree is picked again and again.
AREAS = {
    "home": {"name": "The cottage garden", "emoji": "🏡", "cols": 8},
    "field": {"name": "The far field", "emoji": "🌾", "cols": 8, "rows": 5, "unlock": "field"},
    "greenhouse": {"name": "The greenhouse", "emoji": "🪟", "cols": 6, "rows": 3, "unlock": "greenhouse", "grow": .5},
    "orchard": {"name": "The orchard", "emoji": "🌳", "cols": 4, "rows": 2, "unlock": "orchard", "trees": True},
    # 🍄 past the orchard, where Sir Corvin shows the way: mushrooms grow here and nowhere else (and only mushrooms)
    "forest": {"name": "The gloomy forest", "emoji": "🍄", "cols": 6, "rows": 3, "unlock": "orchard", "shade": True},
    # 🧪 built with the greenhouse: two different crops side by side here may cross (mainapp/tomato_lab.py)
    "lab": {"name": "Il Dattore's experiment field", "emoji": "🧪", "cols": 4, "rows": 2, "unlock": "greenhouse", "lab": True},
}
# 🏘️ The neighbours' fields: each lends you a small one once their story is told (mainapp/tomato_tales.py), with its
# own rule. "only": what grows there ("flowers", or base crop ids); "aura": added to every harvest there, like a
# decoration's (on top of the caps); "grow": faster, like the greenhouse.
SOUP = ("seed_tomato", "seed_carrot", "seed_beet", "seed_pumpkin", "seed_garlic", "seed_peas", "seed_pepper")
AREAS.update({
    "rosa": {"name": "Signora Rosa's flower beds", "emoji": "🌹", "cols": 4, "rows": 2, "tale": "rosa", "grow": .3,
             "only": "flowers", "about": "Flowers only, and they grow 30% faster: she sings to them from the balcony."},
    "pepper": {"name": "Old Man Pepper's bee meadow", "emoji": "🐝", "cols": 4, "rows": 2, "tale": "pepper",
               "aura": {"extra": .35}, "about": "His bees work it: about 1 in 3 harvests puts a second crop on the shelf."},
    "mirela": {"name": "Mirela's wheat strip", "emoji": "🌾", "cols": 4, "rows": 2, "tale": "mirela", "grow": .5,
               "only": ("seed_wheat", "seed_sunflower"), "about": "Wheat and sunflowers only, 50% faster: the best soil in the village, she says."},
    "corvin": {"name": "Sir Corvin's shiny patch", "emoji": "✨", "cols": 4, "rows": 2, "tale": "corvin",
               "aura": {"mutation": 3.0}, "about": "Mutations are three times as likely here: he buries shiny things under it."},
    "lyuba": {"name": "Nonna Lyuba's kitchen garden", "emoji": "🥕", "cols": 4, "rows": 2, "tale": "lyuba", "only": SOUP,
              "aura": {"compost": 2}, "about": "Soup vegetables only, and +2 compost a harvest: she knows her compost."},
})
MUSHROOMS = tuple(k for k, c in CROPS.items() if c.get("mushroom"))
EVERYDAY = ("seed_tomato", "seed_carrot", "seed_sunflower")  # always on the order board; the rest once their seeds were had
STAGES = ((0.15, "seed"), (0.4, "sprout"), (0.7, "leafy"), (1.0, "bloom"))
# 🪴 What a decoration does for the 8 patches around it: (kind, amount, what it says). Kinds: grow (that much faster,
# added as it goes, never backdated), compost (+n per harvest), extra (a chance of a second crop on the shelf),
# mutation (mutations that many times likelier), keep (a planted mutation comes out as itself that much more often).
# Different decorations add up (up to the caps); two of the same kind next to a patch count once.
DECOR_EFFECT = {
    "pond": ("grow", .10, "Plants around it grow 10% faster: frogs, and water close by."),
    "lantern": ("grow", .10, "Plants around it grow 10% faster: they keep going by its light at night."),
    "beehive": ("grow", .15, "Plants around it grow 15% faster: the bees see to the flowers."),
    "watering_can": ("grow", .10, "Plants around it grow 10% faster: Grandpa Pomodoro never forgets these."),
    "sundial": ("grow", .10, "Plants around it grow 10% faster: they know what time it is."),
    "wheelbarrow": ("compost", 1, "+1 compost from every harvest around it: it carries the scraps."),
    "bench": ("compost", 1, "+1 compost from every harvest around it: somebody sits here and sorts the heap."),
    "scarecrow": ("extra", .25, "Harvests around it: 1 in 4 puts a second crop on the shelf (nothing got pecked)."),
    "birdbath": ("extra", .15, "Harvests around it: about 1 in 7 puts a second crop on the shelf (the robin eats the pests)."),
    "gnome": ("mutation", 1.5, "Mutations around him are 50% likelier. He watches. Things get strange."),
    "fairy_arch": ("mutation", 2.0, "Mutations around it are twice as likely. Something lives in it."),
    "snowman": ("keep", .25, "A mutation's seed planted next to him comes out as itself more often."),
    "jack_lantern": ("mutation", 1.5, "Mutations around it are 50% likelier: it grins all night, and things grow strange."),
}
AURA_CAP = {"grow": .5, "compost": 3, "extra": .5, "mutation": 3.0, "keep": .4}
DECOR = ("gnome", "bench", "scarecrow", "pond", "lantern", "snowman", "birdbath", "wheelbarrow", "watering_can", "sundial", "beehive",
         "fairy_arch", "jack_lantern")
GARDENERS = {
    "gardener_farmer": "Plants grow 25% faster: he waters everything, including things that aren't plants.",
    "gardener_frog": "+1 compost on every harvest: he carries the basket.",
    "gardener_robot": "Harvests ripe plants by himself, on schedule.",
    "gardener_witch": "Every second harvest gives the seed back. Nobody knows the song.",
    "gardener_death": "Every third harvest brings three extra compost: he collects his dues, very politely.",
    "gardener_babbo": "Once a day he leaves a present in the shed: a packet of seeds, wrapped badly, with love.",
    # 🎰 the standard banner's newer ones, at every rarity (tomato_machine.PRIZES)
    "gardener_kid": "Plants grow 10% faster: Pip waters them with a very small can, very often.",
    "gardener_hedgehog": "1 in 6 harvests turns up a seed in the hedge (into the basket): Mr. Prickles roots about.",
    "gardener_bees": "Flowers grow 40% faster, and 1 in 3 flower harvests puts a jar of honey on the shelf.",
    "gardener_beaver": "Chops wood for the stove: dishes cook 25% faster (from whichever place he works in).",
    "gardener_owl": "After dark (10 p.m. to 6 a.m.), mutations are twice as likely where Professor Hoot keeps watch.",
    "gardener_chef": "One dish in four comes out fine, whatever went in (from whichever place she works in).",
    "gardener_dragon": "Once a day breathes on the pot: whatever is cooking is ready at once. (Befriended, never pulled.)",
    "gardener_mine": "Tomatoes grow 15% faster: they're its favourite. (Yours from the start; dress it up below.)",
}
ORDERS_OPEN = 3
SHELF_MAX = 30  # of each crop on the shelf
ORDER_DAYS = 3
# 🍲 Dishes the cottage kitchen can make (orders for several crops at once, paid double)
DISHES = (
    {"name": "Tomato soup", "emoji": "🍲", "needs": {"seed_tomato": 3, "seed_carrot": 1}},
    {"name": "Sunflower bread", "emoji": "🍞", "needs": {"seed_sunflower": 2, "seed_tomato": 1}},
    {"name": "Carrot cake", "emoji": "🍰", "needs": {"seed_carrot": 3, "seed_sunflower": 1}},
    {"name": "Pumpkin risotto", "emoji": "🍚", "needs": {"seed_pumpkin": 1, "seed_tomato": 2}},
    {"name": "Monstrous salad (it bites back)", "emoji": "🥗", "needs": {"seed_monster": 1, "seed_carrot": 2}},
    {"name": "Ratatouille", "emoji": "🥘", "needs": {"seed_eggplant": 1, "seed_pepper": 1, "seed_tomato": 1}},
    {"name": "Strawberry tart", "emoji": "🍓", "needs": {"seed_strawberry": 3, "seed_sunflower": 1}},
)
NEIGHBOURS = ("Signora Rosa", "the bakery", "Old Man Pepper", "the pizzeria", "Penafora (suspicious)", "the soup kitchen",
              "a very polite crow", "the village fair")
MUTATION_ODDS = 20
# crop → its strange variants: (id, emoji, name, rare). A rare one gives a spin; the others triple the compost.
MUTATIONS = {
    "seed_tomato": [("heart_tomato", "❤️", "Heart-shaped tomato", False), ("stripy_tomato", "🦓", "Stripy tomato", False),
                    ("golden_tomato", "🌟", "Golden tomato", True)],
    "seed_carrot": [("twin_carrot", "🥕", "Twin carrots, holding hands", False), ("purple_carrot", "🟣", "Purple carrot", False),
                    ("legs_carrot", "🦵", "A carrot with legs", True)],
    "seed_sunflower": [("giant_sunflower", "🌻", "Giant sunflower", False), ("night_sunflower", "🌙", "Moonflower (it faces the moon)", False),
                       ("winking_sunflower", "😉", "A sunflower that winks", True)],
    "seed_pumpkin": [("giant_pumpkin", "🎃", "Giant pumpkin", False), ("smiling_pumpkin", "😊", "A pumpkin that smiles back", False),
                     ("glass_pumpkin", "🔮", "Glass pumpkin", True)],
    "seed_monster": [("glowing_monster", "✨", "Glowing monstrous flower", False), ("sleepy_monster", "😴", "Sleepy monstrous flower", False),
                     ("polite_monster", "🎩", "A very polite monstrous flower", True)],
    "seed_peas": [("giant_peas", "🫛", "A pea pod the length of a forearm", False), ("rainbow_peas", "🌈", "Rainbow peas", False),
                  ("chatty_peas", "💬", "Peas that gossip in their pod", True)],
    "seed_beet": [("heart_beet", "💗", "Heart-shaped beetroot", False), ("golden_beet", "🟡", "Golden beetroot", False),
                  ("vampire_beet", "🧛", "A beetroot that only comes out at night", True)],
    "seed_basil": [("purple_basil", "🟣", "Purple basil", False), ("giant_basil", "🌳", "Basil the size of a shrub", False),
                   ("singing_basil", "🎵", "Basil that hums (Basil the witch is flattered)", True)],
    "seed_garlic": [("twin_garlic", "🧄", "Garlic twins", False), ("black_garlic", "⚫", "Black garlic", False),
                    ("ward_garlic", "🛡️", "Garlic of warding (Sir Corvin keeps his distance)", True)],
    "seed_strawberry": [("giant_strawberry", "🍓", "A strawberry the size of a fist", False), ("white_strawberry", "🤍", "White strawberries", False),
                        ("heart_strawberry", "💘", "A strawberry in love", True)],
    "seed_eggplant": [("stripy_eggplant", "🦓", "Striped eggplant", False), ("white_eggplant", "🥚", "White eggplant, like an egg", False),
                      ("smug_eggplant", "😏", "A smug eggplant", True)],
    "seed_pepper": [("rainbow_pepper", "🌈", "A pepper of every colour", False), ("tiny_pepper", "🤏", "A tiny pepper", False),
                    ("lantern_pepper", "🏮", "A pepper that glows like a lantern", True)],
    "seed_chili": [("ghost_chili", "👻", "Ghost chili", False), ("blue_chili", "🔵", "Blue chili", False),
                   ("dragon_chili", "🐉", "Dragon chili (it smokes a little)", True)],
    "seed_blueberry": [("giant_blueberry", "🫐", "Blueberries the size of plums", False), ("pink_blueberry", "🩷", "Pink blueberries (it's confused)", False),
                       ("starry_blueberry", "✨", "Blueberries with stars inside", True)],
    "seed_watermelon": [("yellow_watermelon", "🟨", "Yellow watermelon", False), ("giant_watermelon", "🍉", "A prize-winning watermelon", False),
                        ("smiling_watermelon", "😁", "A watermelon that grins", True)],
    "seed_mandrake": [("sleepy_mandrake", "😴", "A sleepy mandrake (blessedly quiet)", False), ("crowned_mandrake", "👑", "Mandrake royalty", False),
                      ("screaming_mandrake", "😱", "A mandrake that screams at harvest", True)],
    "seed_wheat": [("golden_wheat", "🌾", "Golden wheat", False), ("blue_wheat", "🔷", "Blue wheat (the mill is confused)", False),
                   ("singing_wheat", "🎶", "Wheat that whistles in the wind", True)],
    "tree_apple": [("golden_apple", "🍏", "A golden apple", False), ("giant_apple", "🍎", "An apple the size of a melon", False),
                   ("wise_apple", "🦉", "An apple that knows things", True)],
    "tree_pear": [("glass_pear", "🔮", "A glass pear", False), ("twin_pear", "🍐", "Twin pears", False),
                  ("singing_pear", "🎵", "A pear that hums when picked", True)],
    "tree_cherry": [("white_cherry", "🤍", "White cherries", False), ("heart_cherry", "💞", "Cherries in pairs, in love", False),
                    ("star_cherry", "🌟", "Star-shaped cherries", True)],
    "tree_plum": [("blue_plum", "🫐", "Midnight plums", False), ("giant_plum", "🟣", "A plum like a fist", False),
                  ("sleepy_plum", "😴", "A plum that dozes on the branch", True)],
    # --- 🌷 flowers ---
    "seed_rose": [("black_rose", "🖤", "A black rose", False), ("striped_rose", "🍬", "A rose striped like a sweet", False),
                  ("bowing_rose", "🎩", "A rose that bows when you pass", True)],
    "seed_tulip": [("parrot_tulip", "🦜", "A parrot tulip, feathered at the edges", False), ("twin_tulip", "🌷", "Two tulips on one stem", False),
                   ("shy_tulip", "😴", "A tulip that closes when you look at it", True)],
    "seed_lavender": [("white_lavender", "🤍", "White lavender", False), ("giant_lavender", "🪻", "Lavender as tall as you", False),
                      ("humming_lavender", "🎵", "Lavender the bees sing to", True)],
    "seed_poppy": [("white_poppy", "🤍", "A white poppy", False), ("giant_poppy", "🌺", "A poppy the size of a plate", False),
                   ("dreaming_poppy", "✨", "A poppy that dreams out loud", True)],
    "seed_marigold": [("red_marigold", "🔴", "A red marigold", False), ("twin_marigold", "🌼", "Twin marigolds", False),
                      ("crowned_marigold", "👑", "A marigold that thinks it's a queen", True)],
    "seed_forgetmenot": [("pink_forgetmenot", "🩷", "Pink forget-me-nots", False), ("giant_forgetmenot", "💙", "Forget-me-nots you can't miss", False),
                         ("remembering_forgetmenot", "💭", "Forget-me-nots that remember everything", True)],
    "seed_snowdrop": [("golden_snowdrop", "🌟", "A golden snowdrop", False), ("twin_snowdrop", "❄️", "Twin snowdrops", False),
                      ("glass_snowdrop", "🔮", "A glass snowdrop", True)],
}
MUTANT = {mid: {"id": mid, "crop": crop, "emoji": e, "name": n, "rare": r} for crop, ms in MUTATIONS.items() for mid, e, n, r in ms}
# Seeds of the variants: they grow like their crop (seed id "seed_<mutation id>")
KEEP = {False: .5, True: .25}  # how often a planted variant comes out as itself (common / rare)
VARIANT_SEEDS = {f"seed_{mid}": mid for mid in MUTANT}
for _sid, _mid in VARIANT_SEEDS.items():
    _base = CROPS[MUTANT[_mid]["crop"]]
    CROPS[_sid] = {"name": MUTANT[_mid]["name"], "hours": _base["hours"], "compost": _base["compost"],
                   "base": MUTANT[_mid]["crop"], "variant": _mid}


def base(seed):
    """The ordinary crop a seed belongs to (a variant's crop, or itself)."""
    return CROPS.get(seed, {}).get("base") or seed


# 🍂 Seasons (the server's month, tomato_machine.SEASONS): a crop in season grows SEASON_GROW faster, and orders ask
# for what's in season more often and pay SEASON_PAY for it. A hybrid is in season when either parent is.
IN_SEASON = {
    "spring": ("seed_peas", "seed_strawberry", "seed_basil", "seed_tulip", "seed_poppy", "seed_forgetmenot", "tree_cherry"),
    "summer": ("seed_tomato", "seed_sunflower", "seed_watermelon", "seed_pepper", "seed_chili", "seed_eggplant",
               "seed_blueberry", "seed_lavender", "seed_marigold", "seed_rose"),
    "autumn": ("seed_pumpkin", "seed_beet", "seed_wheat", "seed_mandrake", "tree_apple", "tree_pear", "tree_plum",
               "seed_chanterelle", "seed_porcini", "seed_inkcap", "seed_morel", "seed_glowcap"),
    "winter": ("seed_carrot", "seed_garlic", "seed_snowdrop", "seed_monster"),
}
SEASON_GROW = .2
SEASON_PAY = 1.2
SEASON_EMOJI = {"spring": "🌸", "summer": "☀️", "autumn": "🍂", "winter": "❄️"}


def season(today=None):
    return M.season(today)


def in_season(seed, today=None):
    crop = CROPS.get(seed) or {}
    now = IN_SEASON[season(today)]
    return base(seed) in now or any(p in now for p in crop.get("parents") or ())


# 😊 Crop moods: a plant is happy, content or sulky, from what grows beside it (the 8 around it), the watering and the
# company. Happy: +MOOD_COMPOST compost and a MOOD_EXTRA chance of a second crop; sulky: −MOOD_COMPOST (at least 1).
COMPANIONS = {frozenset(p) for p in (
    ("seed_tomato", "seed_basil"), ("seed_tomato", "seed_marigold"), ("seed_carrot", "seed_peas"), ("seed_carrot", "seed_garlic"),
    ("seed_beet", "seed_garlic"), ("seed_pumpkin", "seed_sunflower"), ("seed_pumpkin", "seed_peas"), ("seed_rose", "seed_garlic"),
    ("seed_pepper", "seed_basil"), ("seed_eggplant", "seed_marigold"), ("seed_strawberry", "seed_forgetmenot"),
    ("seed_blueberry", "seed_lavender"), ("seed_wheat", "seed_poppy"), ("seed_chanterelle", "seed_porcini"))}
RIVALS = {frozenset(p) for p in (
    ("seed_peas", "seed_garlic"), ("seed_watermelon", "seed_pumpkin"), ("seed_chili", "seed_strawberry"), ("seed_beet", "seed_tulip"))}
MOOD_COMPOST = 1
MOOD_EXTRA = .15
WET_HOURS, DRY_HOURS = 3, 48
MOODS = {"happy": "😊", "content": "🙂", "sulky": "😒"}


def mood(g, m, key, now=None):
    """(mood, reasons): what the plant on this patch feels, and why."""
    t = g["tiles"].get(key) or {}
    mine = base(t.get("seed") or "")
    if not mine:
        return "content", []
    area, x, y = split_key(key)
    pre = "" if area == "home" else f"{area}:"
    score, why, friends = 0, [], set()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            n = g["tiles"].get(f"{pre}{x + dx},{y + dy}")
            if not (dx or dy) or not n or n.get("kind") != "plant":
                continue
            other = base(n.get("seed"))
            pair = frozenset((mine, other))
            if pair in COMPANIONS and other not in friends:
                friends.add(other)
            elif pair in RIVALS:
                score -= 2
                why.append(f"doesn't get on with the {CROPS[other]['name'].lower()} next to it")
            elif other == "seed_mandrake" and mine != "seed_mandrake":
                score -= 1
                why.append("the mandrake next to it mutters all night")
            elif other == "seed_monster" and mine in FLOWERS:
                score -= 1
                why.append("the monstrous flower next to it is showing off")
    if friends:
        score += min(2, len(friends))
        why.append("likes growing beside " + " and ".join(f"the {CROPS[f]['name'].lower()}" for f in sorted(friends)))
    now = now or _now()
    wet = g.get("water_at")
    if wet and now - wet < WET_HOURS * 3600:
        score += 1
        why.append("freshly watered")
    elif wet and now - wet > DRY_HOURS * 3600 and not CROPS.get(mine, {}).get("mushroom"):
        score -= 1
        why.append("thirsty: no tomatoes thrown for two days")
    if crew(m, area):
        score += 1
        why.append("enjoys the gardeners' chatter")
    return ("happy" if score >= 2 else "sulky" if score <= -1 else "content"), why


# Babbo Natale's presents: mostly everyday seeds, now and then a pumpkin
GIFTS = (("seed_tomato", 3), ("seed_carrot", 3), ("seed_sunflower", 2), ("seed_pumpkin", 1))


def _now():
    return timezone.now().timestamp()


def _state(score):
    g = dict(score.garden or {})
    g["tiles"] = {k: dict(v) for k, v in (g.get("tiles") or {}).items() if isinstance(v, dict)}
    g["log"] = list(g.get("log") or [])
    for k in ("harvests", "watered", "filled", "order_seq"):
        g[k] = int(g.get(k) or 0)
    orders = []
    for o in g.get("orders") or []:
        if not isinstance(o, dict):
            continue
        o = dict(o)
        if "needs" not in o and o.get("seed"):  # an order from before dishes: one crop
            o["needs"], o["have"] = {o["seed"]: int(o.get("n") or 1)}, {o["seed"]: int(o.get("got") or 0)}
        o["needs"] = {k: int(v) for k, v in (o.get("needs") or {}).items() if k in CROPS and int(v) > 0}
        o["have"] = {k: min(int((o.get("have") or {}).get(k) or 0), n) for k, n in o["needs"].items()}
        for k in ("seed", "n", "got"):
            o.pop(k, None)
        if o["needs"]:
            orders.append(o)
    g["orders"] = orders
    g["almanac"] = {k: int(v) for k, v in (g.get("almanac") or {}).items() if k in MUTANT}
    g["shelf"] = {k: int(v) for k, v in (g.get("shelf") or {}).items() if k in CROPS and int(v) > 0}
    tidy_odd_shelf(g)
    return g


def tidy_odd_shelf(g):
    """🧬 Which mutations sit on the shelf ({crop: {mutation: n}}), never more than the fine ones of that crop
    (a mutation used up in the pot, given or composted leaves; ordinary ones go first everywhere else)."""
    fine = {k: min(int(v), g["shelf"].get(k, 0)) for k, v in (g.get("fine") or {}).items()}
    out = {}
    for crop, kinds in (g.get("odd_shelf") or {}).items():
        room = fine.get(crop, 0)
        kept = {}
        for mid, n in sorted(((k, int(v)) for k, v in (kinds or {}).items() if k in MUTANT and int(v) > 0),
                             key=lambda kv: MUTANT[kv[0]]["rare"], reverse=True):  # (the rare ones stay longest)
            take = min(n, room)
            if take:
                kept[mid] = take
                room -= take
        if kept:
            out[crop] = kept
    g["odd_shelf"] = out
    return out


def _key(x, y, n_rows=ROWS, area="home", g=None):
    a = AREAS.get(area or "home")
    if not a:
        raise ValueError("No such place.")
    if area not in ("home", None) and not (g is not None and area_open(g, area)):
        raise ValueError(f"{a['name']} isn't built yet.")
    cols, n = (a["cols"], n_rows) if area in ("home", None) else (a["cols"], a["rows"])
    if not (isinstance(x, int) and isinstance(y, int) and 0 <= x < cols and 0 <= y < n):
        raise ValueError("That's outside the garden.")
    return f"{x},{y}" if area in ("home", None) else f"{area}:{x},{y}"


def split_key(key):
    """"field:3,2" → ("field", 3, 2); "3,2" → ("home", 3, 2)."""
    area, _, xy = key.rpartition(":")
    x, y = (int(v) for v in xy.split(","))
    return area or "home", x, y


def area_open(g, area):
    from mainapp import tomato_house as H
    a = AREAS.get(area)
    if a and a.get("tale"):  # 🏘️ a neighbour's field: lent once their story is told
        return a["tale"] in ((g.get("tales") or {}).get("done") or [])
    return bool(a) and (not a.get("unlock") or H.has(g, a["unlock"]))


def grows_here(seed, area):
    """A neighbour's field may take only some crops (AREAS "only")."""
    only = AREAS.get(area, {}).get("only")
    if not only:
        return True
    return base(seed) in FLOWERS if only == "flowers" else base(seed) in only


CREW = 3  # gardeners working at once: they pick which, the others rest in the shed (no stacking every bonus)

# 🧑‍🌾 Their own little gardener: everyone has one from the start, dressed in the maker (g["me"]); tomatoes grow
# MINE_TOMATO faster while it's at work. The looks are pixel parts the page draws (tomato_garden.js mineArt).
MINE = "gardener_mine"
MINE_TOMATO = 0.15
MINE_NAME = "Your little gardener"
ME_OPTIONS = {
    "hat": ["none", "straw", "cap", "beanie", "flower", "bow"],
    "hair": ["short", "long", "bun", "spiky", "bald"],
    "hair_color": ["k", "b", "h", "o", "r", "w", "p", "q", "m"],
    "skin": ["s", "S", "t", "T", "b"],
    "shirt": ["r", "u", "g", "y", "p", "m", "w", "o", "n"],
    "pants": ["u", "U", "b", "k", "g", "n"],
    "hat_color": ["r", "u", "g", "y", "p", "m", "k", "w"],
}
ME_DEFAULT = {"name": "", "hat": "straw", "hair": "short", "hair_color": "b", "skin": "s", "shirt": "g", "pants": "u",
              "hat_color": "r"}


def me(g):
    """Their gardener's look and name, every part a known option."""
    raw = g.get("me") if isinstance(g.get("me"), dict) else {}
    look = {k: raw.get(k) if raw.get(k) in opts else ME_DEFAULT[k] for k, opts in ME_OPTIONS.items()}
    look["name"] = str(raw.get("name") or "").strip()[:24]
    return look


def gardener_name(g, pid):
    if pid == MINE:
        return me(g)["name"] or MINE_NAME
    return M.BY_ID[pid]["name"]


def owns(m, pid):
    return pid == MINE or bool(m["items"].get(pid))


def _far_crews(m):
    """🗺️ The other places' crews ({place: [gardener]}): up to CREW each, a gardener in one place at a time."""
    raw = m.get("crews") if isinstance(m.get("crews"), dict) else {}
    out, taken = {}, set()
    for area, ids in raw.items():
        if area == "home" or area not in AREAS or not isinstance(ids, list):
            continue
        keep = [pid for pid in ids if pid in GARDENERS and owns(m, pid) and pid not in taken][:CREW]
        taken.update(keep)
        if keep:
            out[area] = keep
    return out


def crew(m, area="home"):
    """The gardeners at work in a place. The cottage garden: the ones they picked (still owned), else the first CREW
    they own that aren't working somewhere else. Elsewhere: the ones sent there (none by default)."""
    far = _far_crews(m)
    if area != "home":
        return far.get(area, [])
    away = {pid for ids in far.values() for pid in ids}
    owned = [pid for pid in GARDENERS if owns(m, pid) and pid not in away]
    picked = m.get("crew")
    if isinstance(picked, list):
        return [pid for pid in picked if pid in owned][:CREW]
    return owned[:CREW]


def working_at(m, pid):
    """The place a gardener works in, or None (in the shed)."""
    return next((area for area in AREAS if pid in crew(m, area)), None)


def _night(now=None):
    """🦉 10 p.m. to 6 a.m. (the server's local time)."""
    import datetime
    hour = datetime.datetime.fromtimestamp(now or _now(), tz=timezone.get_current_timezone()).hour
    return hour >= 22 or hour < 6


def _has(m, pid, area="home"):
    if pid in GARDENERS:  # a gardener helps only while at work, and only in the place they work
        return pid in crew(m, area)
    return bool(m["items"].get(pid))


def _anywhere(m, pid):
    return working_at(m, pid) is not None


def growth(seed, m, area="home"):
    """How fast a crop grows with the gardeners at work there: Grandpa Pomodoro for everything, theirs for tomatoes."""
    speed = 1.25 if _has(m, "gardener_farmer", area) else 1.0
    if _has(m, "gardener_kid", area):
        speed += .10
    if base(seed) in FLOWERS and _has(m, "gardener_bees", area):
        speed += .40
    if base(seed) == "seed_tomato" and _has(m, MINE, area):
        speed += MINE_TOMATO
    if in_season(seed):  # 🍂
        speed += SEASON_GROW
    return speed


def progress(tile, m, now=None, area="home"):
    """0..1: how grown a plant is (time since planting, faster with Grandpa Pomodoro, plus watering)."""
    crop = CROPS.get(tile.get("seed"))
    if not crop:
        return 0.0
    speed = growth(tile.get("seed"), m, area)
    grown = max(0.0, ((now or _now()) - tile.get("at", 0)) * speed + tile.get("boost", 0))
    return min(1.0, grown / (crop["hours"] * 3600))


def aura(g, key, n_rows=None):
    """What the decorations around this patch (the 8 next to it) do for it."""
    area, x, y = split_key(key)
    pre = "" if area == "home" else f"{area}:"
    near = set()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            t = g["tiles"].get(f"{pre}{x + dx},{y + dy}")
            if (dx or dy) and t and t.get("kind") == "decor" and t.get("id") in DECOR_EFFECT:
                near.add(t["id"])
    out = {"grow": 0.0, "compost": 0, "extra": 0.0, "mutation": 1.0, "keep": 0.0, "by": sorted(near)}
    for d in near:
        kind, n, _ = DECOR_EFFECT[d]
        out[kind] = out[kind] * n if kind == "mutation" else out[kind] + n
    blooms = set()  # 🌷 the flowers growing next to it (a flower doesn't count for itself)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            t = g["tiles"].get(f"{pre}{x + dx},{y + dy}")
            if (dx or dy) and t and t.get("kind") == "plant" and base(t.get("seed")) in FLOWERS:
                blooms.add(base(t["seed"]))
    if blooms:
        out["mutation"] *= FLOWER_HELP["pollen"]
        out["flowers"] = sorted(blooms)
    if "seed_marigold" in blooms:
        out["extra"] += FLOWER_HELP["marigold"]
    for k, cap in AURA_CAP.items():
        out[k] = min(cap, out[k])
    out["grow"] += AREAS[area].get("grow", 0)  # 🪟 the greenhouse, on top
    for k, v in AREAS[area].get("aura", {}).items():  # 🏘️ a neighbour's field's own rule, on top too
        out[k] = out[k] * v if k == "mutation" else out[k] + v
    # 🤝 neighbours who are friends help too (mainapp/tomato_village.py PERKS), on top of the decorations
    from mainapp import tomato_village as V
    own = base((g["tiles"].get(key) or {}).get("seed") or "")
    if own in FLOWERS and V.friend(g, "rosa"):
        out["grow"] += .2
    if own in ("seed_pumpkin", "seed_sunflower") and V.friend(g, "pepper"):
        out["extra"] += .25
    if own == "seed_tomato" and V.friend(g, "lyuba"):
        out["extra"] += .25
    if V.friend(g, "corvin"):
        out["mutation"] *= 1.25
    return out


def _aura_tick(g, m, now=None):
    """Decorations' growth, added for the time since the last look (so moving one never backdates anything)."""
    now = now or _now()
    last = g.get("aura_at") or now
    g["aura_at"] = int(now)
    for key, t in g["tiles"].items():
        if t.get("kind") != "plant":
            continue
        bonus = aura(g, key)["grow"]
        if bonus and progress(t, m, now, split_key(key)[0]) < 1:
            t["boost"] = t.get("boost", 0) + max(0, now - max(last, t.get("at", 0))) * bonus


def stage(p):
    return next((name for limit, name in STAGES if p < limit), "ripe")


def _log(g, text):
    g["log"] = ([{"at": int(_now()), "text": text}] + g["log"])[:LOG]


def _mutate(g, m, seed, rng=None, near=None):
    """1 in MUTATION_ODDS harvests: a strange variant (a rare one a quarter of the time); a planted variant comes
    out as itself KEEP of the time. Each one gives a seed of itself. Returns it or None."""
    import random
    rng = rng or random.SystemRandom()
    planted = CROPS.get(seed, {}).get("variant")
    near = near or {"mutation": 1.0, "keep": 0.0}
    if planted and rng.random() < KEEP[MUTANT[planted]["rare"]] + near["keep"]:  # ⛄ the snowman helps
        mid = planted
    else:
        variants = MUTATIONS.get(base(seed))
        from mainapp import tomato_kitchen as K  # 🍰 a dish eaten for luck makes them likelier
        if not variants or rng.random() >= max(1, K.boost(g, "luck")) * near["mutation"] / MUTATION_ODDS:  # 🗿 ✨
            return None
        common = [v for v in variants if not v[3]]
        rare = [v for v in variants if v[3]]
        mid = (rng.choice(rare) if rare and rng.random() < .25 else rng.choice(common or rare))[0]
    g["almanac"][mid] = g["almanac"].get(mid, 0) + 1
    m["items"][f"seed_{mid}"] = m["items"].get(f"seed_{mid}", 0) + 1
    g["mutation"] = {"id": mid, "at": int(_now())}  # the page shows it once
    if MUTANT[mid]["rare"]:
        m["bonus"] += 1
    return MUTANT[mid]


def describe(needs):
    """{"seed_carrot": 2, "seed_tomato": 1} → "2 carrots and 1 tomato"."""
    def name(k, n):
        c = CROPS[k]
        word = c["name"].lower()
        if n == 1:
            return c.get("one") or word
        return c.get("plural") or word + ("es" if word.endswith("o") else "s")
    parts = [f"{n} {name(k, n)}" for k, n in needs.items()]
    return " and ".join(parts) if len(parts) < 3 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _shelve(g, seed):
    """🧺 A harvested crop onto the shelf (past SHELF_MAX it was composted anyway). True if it went on."""
    if g["shelf"].get(seed, 0) >= SHELF_MAX:
        return False
    g["shelf"][seed] = g["shelf"].get(seed, 0) + 1
    return True


def give(g, m, target):
    """🧺 Crops from the shelf handed over: to the cottage builder ("house") or to an order (its id), as many as it
    still needs and the shelf has. Returns how many went. Raises ValueError for the person."""
    from mainapp import tomato_house as H
    given = 0
    if target == "house":
        stage = H.current(g)
        if not stage or not stage["needs"]:
            raise ValueError("Il Dattore doesn't need crops right now.")
        for seed in stage["needs"]:
            while g["shelf"].get(seed, 0) > 0 and H.deliver(g, seed):
                g["shelf"][seed] -= 1
                given += 1
    else:
        order = next((o for o in g["orders"] if str(o["id"]) == str(target)), None)
        if order is None:
            raise ValueError("That order is gone.")
        from mainapp import tomato_kitchen as K
        rid = K.for_order(g, order)
        if rid:  # 🍲 a dish order takes the cooked dish whole
            K._tidy(g)
            K.take(g, rid)
            order["have"] = dict(order["needs"])
            g["orders"].remove(order)
            m["earned"] = int(m.get("earned") or 0) + order["reward"]
            g["filled"] += 1
            _log(g, f"📋 You brought {order['from']} the {order['dish'].lower()} straight from the pantry. "
                    f"🍅 +{order['reward']} tomatoes toward your next spin.")
            return 1
        for seed in list(order["needs"]):
            while g["shelf"].get(seed, 0) > 0 and order in g["orders"] and order["have"].get(seed, 0) < order["needs"][seed]:
                g["shelf"][seed] -= 1
                _deliver(g, m, seed, order=order)
                given += 1
    g["shelf"] = {k: v for k, v in g["shelf"].items() if v > 0}
    if not given:
        raise ValueError("Nothing on the shelf for that yet: harvest some first.")
    if target == "house" or any(o["id"] == order["id"] for o in g["orders"]):
        _log(g, f"🧺 You handed over {given} from the shelf" + (" to Il Dattore." if target == "house" else f" to {order['from']}."))
    return given


def _deliver(g, m, seed, by="", order=None):
    """One crop toward an order (the given one, else the oldest open one that needs it); a filled order pays its
    tomatoes."""
    order = order or next((o for o in g["orders"] if o["have"].get(seed, 0) < o["needs"].get(seed, 0)), None)
    if not order:
        return None
    order["have"][seed] += 1
    if all(order["have"][k] >= n for k, n in order["needs"].items()):
        g["orders"].remove(order)
        m["earned"] = int(m.get("earned") or 0) + order["reward"]
        g["filled"] += 1
        what = order.get("dish") or describe(order["needs"])
        _log(g, f"📋 Order filled for {order['from']}: {what}. 🍅 +{order['reward']} tomatoes toward your next spin.")
    return order


def _harvest(g, m, key, by="", rng=None):
    tile = g["tiles"][key]
    crop = CROPS[tile["seed"]]
    feel, _why = mood(g, m, key)  # 😊 (while it's still in the ground, among its neighbours)
    if crop.get("tree"):  # 🌳 a tree stays, and fruits again in a while
        tile["at"], tile["boost"] = int(_now() - (crop["hours"] - crop["regrow"]) * 3600), 0
    else:
        g["tiles"].pop(key)
    from mainapp import tomato_kitchen as K
    near = aura(g, key)  # 🪴 the decorations around it
    area = split_key(key)[0]
    got = crop["compost"] + (1 if _has(m, "gardener_frog", area) else 0) + K.boost(g, "compost") + near["compost"]  # 🍞 🛒
    import random
    if _has(m, "gardener_owl", area) and _night():  # 🦉 after dark, strange things are likelier
        near = {**near, "mutation": near["mutation"] * 2}
    odd = _mutate(g, m, tile["seed"], rng, near)
    if odd and not odd["rare"]:
        got *= 3
    g["harvests"] += 1
    dues = _has(m, "gardener_death", area) and g["harvests"] % 3 == 0
    if dues:
        got += 3
    if feel == "happy":  # 😊 a happy plant gives a little more; a sulky one, a little less
        got += MOOD_COMPOST
        near = {**near, "extra": near["extra"] + MOOD_EXTRA}
    elif feel == "sulky":
        got = max(1, got - MOOD_COMPOST)
    m["compost"] += got
    back = _has(m, "gardener_witch", area) and g["harvests"] % 2 == 0
    if back:  # (an ordinary seed: a variant's own seed only comes back when it comes out as itself)
        m["items"][base(tile["seed"])] = m["items"].get(base(tile["seed"]), 0) + 1
    _log(g, f"{by or 'You'} harvested a {'happy ' if feel == 'happy' else 'sulky ' if feel == 'sulky' else ''}{crop['name'].lower()}: ♻ +{got} compost" + (" and Basil hummed the seed back" if back else "")
         + (" (Mr. Death collected his dues: +3)" if dues else "") + ".")
    if odd:
        _log(g, f"🧬 A mutation! {odd['emoji']} {odd['name']}: " + ("a free spin at the Sauce-o-Matic." if odd["rare"]
                                                                     else "triple compost.") + " Into the almanac, and its seed into the basket.")
    if odd:  # ✨ a mutation is a fine one of its crop: the kitchen uses fine ones first (a fine dish)
        g.setdefault("fine", {})[base(tile["seed"])] = g.get("fine", {}).get(base(tile["seed"]), 0) + 1
        kinds = g.setdefault("odd_shelf", {}).setdefault(base(tile["seed"]), {})  # 🧬 and it shows as itself
        kinds[odd["id"]] = kinds.get(odd["id"], 0) + 1
    if not _shelve(g, base(tile["seed"])):
        _log(g, f"(The shelf is full of {crop['name'].lower()}s: that one went straight to the compost.)")
    elif near["extra"] and (rng or random.SystemRandom()).random() < near["extra"] and _shelve(g, base(tile["seed"])):
        _log(g, f"🌾 Nothing got pecked: a second {crop['name'].lower()} went on the shelf.")
    roll = (rng or random.SystemRandom()).random
    if base(tile["seed"]) in FLOWERS and _has(m, "gardener_bees", area) and roll() < 1 / 3 and _shelve(g, "honey"):
        _log(g, "🍯 Ottilie's bees were busy: a jar of honey on the shelf.")
    if _has(m, "gardener_hedgehog", area) and roll() < 1 / 6:  # 🦔
        found = (rng or random.SystemRandom()).choice(EVERYDAY)
        m["items"][found] = m["items"].get(found, 0) + 1
        _log(g, f"🦔 Mr. Prickles found {CROPS[found]['name'].lower()} seeds in the hedge. Into the basket.")
    if base(tile["seed"]) in FLOWERS and "beehive" in near["by"] and _shelve(g, "honey"):  # 🐝
        _log(g, "🍯 The bees were busy: a jar of honey on the shelf.")
    if crop.get("hybrid") and _LAB.seed_back(m, tile["seed"], rng):  # 🧪 a hybrid's line goes on
        _log(g, f"🧪 The {crop['name'].lower()} left a seed behind. Into the basket.")
    if AREAS.get(area, {}).get("lab"):  # 🧪 the experiment field: did it cross with a neighbour?
        _LAB.after_harvest(g, m, key, tile["seed"], rng)
    return got


def _robot(g, m, now=None):
    """Hoe-Bot 3000 harvests whatever is ripe in the place he works."""
    where = working_at(m, "gardener_robot")
    if not where:
        return 0
    ripe = [k for k, t in g["tiles"].items() if t.get("kind") == "plant" and split_key(k)[0] == where
            and progress(t, m, now, where) >= 1]
    return sum(_harvest(g, m, k, by="Hoe-Bot 3000") for k in ripe)


def _babbo(g, m, rng=None, today=None):
    """Babbo Natale's present: one a day while he's at work (the server's date)."""
    if not _anywhere(m, "gardener_babbo"):  # (the shed is the shed, whichever place he works in)
        return None
    day = (today or timezone.localdate()).isoformat()
    if g.get("gift_day") == day:
        return None
    import random
    rng = rng or random.SystemRandom()
    seed = rng.choices([k for k, _ in GIFTS], weights=[w for _, w in GIFTS])[0]
    g["gift_day"] = day
    m["items"][seed] = m["items"].get(seed, 0) + 1
    _log(g, f"Babbo Natale left a present in the shed: 🎁 {CROPS[seed]['name'].lower()} seeds. The wrapping is a disaster.")
    return seed


def _orders(g, m, rng=None, today=None):
    """The order board: expired orders come down; a new one goes up once a day while there's room."""
    import random
    rng = rng or random.SystemRandom()
    now = _now()
    for o in [o for o in g["orders"] if o["due"] <= now]:
        g["orders"].remove(o)
        _log(g, f"📋 {o['from'].capitalize()} gave up waiting for {o.get('dish') or describe(o['needs'])}.")
    day = (today or timezone.localdate()).isoformat()
    from mainapp import tomato_house as H
    if g.get("order_day") == day or len(g["orders"]) >= order_slots(g):
        return None
    # Crops they can grow: everyday ones always, the rarer ones once they've had their seeds
    crops = list(EVERYDAY) + [c for c in CROPS if c not in EVERYDAY and not CROPS[c].get("base") and (c in m["items"] or c in g["shelf"])]
    dish = None
    if H.has(g, "kitchen") and rng.random() < .5:  # 🍲 with the kitchen: half the new orders are dishes, paid double
        from mainapp import tomato_kitchen as K  # (plus the secret dishes already found, once all their crops grow here)
        found = [{"name": r["name"], "emoji": r["emoji"], "needs": r["needs"]} for rid, r in K.RECIPES.items()
                 if r.get("secret") and rid in (g.get("book") or {})]
        dishes = [d for d in list(DISHES) + found if all(k in crops for k in d["needs"])]
        dish = rng.choice(dishes) if dishes else None
    if dish:
        needs = dict(dish["needs"])
        hours = sum(CROPS[k]["hours"] * n for k, n in needs.items())
        reward = max(200, min(600, int(round(hours * 3.4 / 10)) * 20))
    else:
        fresh = [c for c in crops if in_season(c)]
        seed = rng.choice(fresh if fresh and rng.random() < .5 else crops)  # 🍂 half the time, something in season
        n = rng.choice((1, 2, 2, 3)) if CROPS[seed]["hours"] <= 30 else 1
        needs = {seed: n}
        reward = max(100, min(300, int(round(CROPS[seed]["hours"] * n * 3.4 / 10)) * 10))
        if in_season(seed):
            reward = int(round(reward * SEASON_PAY / 10)) * 10
    g["order_seq"] += 1
    from mainapp import tomato_house as H
    if H.has(g, "table"):  # 🍽️ after the village feast: every order pays a quarter more
        reward = int(round(reward * 1.25 / 10)) * 10
    order = {"id": g["order_seq"], "needs": needs, "have": {k: 0 for k in needs}, "reward": reward,
             "from": rng.choice(NEIGHBOURS), "posted": int(now), "due": int(now + ORDER_DAYS * 86400),
             **({"dish": dish["name"], "emoji": dish["emoji"]} if dish else {})}
    g["orders"].append(order)
    g["order_day"] = day
    _log(g, f"📋 New order from {order['from']}: " + (f"{dish['emoji']} {dish['name']} ({describe(needs)})" if dish
                                                      else describe(needs)) + f" for 🍅 {reward}.")
    return order


def order_slots(g):
    from mainapp import tomato_house as H
    return ORDERS_OPEN + (1 if H.has(g, "mailbox") else 0)


def rows(g):
    from mainapp import tomato_house as H
    return ROWS + (1 if H.has(g, "plot") else 0)


def _locked(user, fn):
    from mainapp import tomatoes
    from mainapp.models import TomatoScore
    with transaction.atomic():
        tomatoes.score_of(user)
        score = TomatoScore.objects.select_for_update().get(user=user)
        m, g = M._state(score), _state(score)
        from mainapp import tomato_house as H
        H.tick(g, m)
        _aura_tick(g, m)
        from mainapp import tomato_village as V
        V.tick(g, m)
        from mainapp import tomato_tales as TA
        TA.tick(g, m)
        from mainapp import tomato_fair as F
        F.tick(g, m)
        from mainapp import tomato_forest as FO
        FO.tick(g, m)
        fn(g, m)
        H.tick(g, m)
        _orders(g, m)
        _babbo(g, m)
        _robot(g, m)
        from mainapp import tomato_awards as A
        A.check(g, m)
        score.machine, score.garden = m, g
        score.save(update_fields=["machine", "garden"])
    return public(score)


def water(score, n):
    """Chat tomatoes water every growing plant (called while add_wild holds the score; the caller saves)."""
    if n <= 0 or not score.garden:
        return
    g = _state(score)
    plants = [t for t in g["tiles"].values() if t.get("kind") == "plant"]
    if not plants:
        return
    from mainapp import tomato_house as H
    from mainapp import tomato_kitchen as K
    each = WATER * (1.25 if H.has(g, "barrel") else 1) * max(1, K.boost(g, "water"))  # 🛢️ the rain barrel, 🥫 ketchup
    for t in plants:
        t["boost"] = t.get("boost", 0) + n * each
    g["watered"] += n
    g["water_at"] = int(_now())  # 😊 freshly watered plants are happier
    score.garden = g


def placed(g, pid):
    return sum(1 for t in g["tiles"].values() if t.get("kind") == "decor" and t.get("id") == pid)


def act(user, body):
    """One thing done in the garden: plant, place, harvest, dig, remove. Raises ValueError for the person."""
    action = body.get("action")
    pid = body.get("id")
    if action == "crew":  # a gardener to work (in the cottage garden or another place), or to the shed
        area = body.get("area") or "home"

        def put(m, where, ids):
            if where == "home":
                m["crew"] = ids
            else:
                crews = {**_far_crews(m), where: ids}
                m["crews"] = {k: v for k, v in crews.items() if v}

        def shift(g, m):
            if pid not in GARDENERS or not owns(m, pid):
                raise ValueError("You don't have that gardener.")
            if area not in AREAS or not area_open(g, area):
                raise ValueError("No such place.")
            if body.get("on"):
                now = crew(m, area)
                if pid in now:
                    return
                there = working_at(m, pid)
                if there:  # no doubles: one place at a time
                    raise ValueError(f"{gardener_name(g, pid)} already works in {AREAS[there]['name'].lower()}: "
                                     "send them to the shed first.")
                if len(now) >= CREW:
                    raise ValueError(f"{CREW} gardeners at a time in {AREAS[area]['name'].lower()}: send one to the shed first.")
                if area == "home":
                    m["crew"] = crew(m, "home") + [pid]
                else:
                    m["crew"] = crew(m, "home")  # (the cottage's crew stays as it was)
                    put(m, area, now + [pid])
                _log(g, f"{gardener_name(g, pid)} came out to work" + ("" if area == "home" else f" in {AREAS[area]['name'].lower()}") + ".")
            else:
                there = working_at(m, pid)
                if not there:
                    return
                home_now = crew(m, "home")
                put(m, there, [x for x in crew(m, there) if x != pid])
                if there != "home":
                    m["crew"] = home_now  # (the cottage's crew doesn't fill up with whoever comes back)
                _log(g, f"{gardener_name(g, pid)} went to rest in the shed.")
        return _locked(user, shift)
    if action == "me_look":  # 🧑‍🌾 their gardener's name and clothes, from the maker
        look = body.get("look") if isinstance(body.get("look"), dict) else {}

        def dress(g, m):
            for k, opts in ME_OPTIONS.items():
                if k in look and look[k] not in opts:
                    raise ValueError("That isn't one of the maker's options.")
            g["me"] = {**me(g), **{k: look[k] for k in ME_OPTIONS if k in look},
                       "name": str(look.get("name") or "").strip()[:24]}
            _log(g, f"{gardener_name(g, MINE)} got a new look.")
        return _locked(user, dress)
    if action == "give":  # 🧺 crops from the shelf to an order or to the cottage
        return _locked(user, lambda g, m: give(g, m, body.get("to")))
    if action in ("gift", "help_visitor", "read_letters"):  # 🏘️ the neighbours (mainapp/tomato_village.py)
        from mainapp import tomato_village as V
        if action == "gift":
            return _locked(user, lambda g, m: V.gift(g, m, str(body.get("to") or ""), str(body.get("kind") or ""),
                                                     str(body.get("item") or "")))
        if action == "help_visitor":
            return _locked(user, lambda g, m: V.help_visitor(g, m))
        return _locked(user, lambda g, m: V.read_letters(g))
    if action == "tale_give":  # 📜 a story order's chapter (mainapp/tomato_tales.py)
        from mainapp import tomato_tales as TA
        return _locked(user, lambda g, m: TA.give(g, m))
    if action in ("forage", "dragon"):  # 🍄 the gloomy forest and its dragon (mainapp/tomato_forest.py)
        from mainapp import tomato_forest as FO
        if action == "forage":
            return _locked(user, lambda g, m: FO.forage(g, m))
        return _locked(user, lambda g, m: FO.offer(g, m, str(body.get("kind") or ""), str(body.get("item") or "")))
    if action == "grind":  # ⚙️ the mill: wheat into flour
        from mainapp import tomato_kitchen as K
        return _locked(user, lambda g, m: K.grind(g, m, body.get("n")))
    if action in ("cook", "collect", "eat"):  # 🍲 the kitchen (mainapp/tomato_kitchen.py)
        from mainapp import tomato_kitchen as K
        if action == "cook":
            return _locked(user, lambda g, m: K.cook(g, m, body.get("needs") if isinstance(body.get("needs"), dict) else {}))
        if action == "collect":
            return _locked(user, lambda g, m: K.collect(g, m, stir=body.get("stir")))
        return _locked(user, lambda g, m: K.eat(g, m, str(body.get("id") or "")))
    if action in ("fair_enter", "fair_read", "stall_sell"):  # 🎪 the village fair (mainapp/tomato_fair.py)
        from mainapp import tomato_fair as F
        if action == "fair_read":
            return _locked(user, lambda g, m: F.read(g))
        if action == "stall_sell":
            return _locked(user, lambda g, m: F.sell(g, m, str(body.get("id") or "")))
        return _locked(user, lambda g, m: F.enter(g, m, str(body.get("contest") or ""), str(body.get("kind") or ""),
                                                  str(body.get("item") if body.get("item") is not None else "")))
    if action == "arrange":  # 💐 a bouquet from the shelf (mainapp/tomato_crafts.py)
        from mainapp import tomato_crafts as C
        return _locked(user, lambda g, m: C.arrange(g, m, body.get("stems") if isinstance(body.get("stems"), dict) else {},
                                                    str(body.get("wrap") or ""), str(body.get("name") or ""), tie=body.get("tie")))
    if action == "build":  # 🏡 pay the compost and let Il Dattore build the next stage of the cottage
        from mainapp import tomato_house as H
        return _locked(user, lambda g, m: H.build(g, m))

    def go(g, m):
        area = str(body.get("area") or "home")
        key = _key(body.get("x"), body.get("y"), rows(g), area, g)
        tile = g["tiles"].get(key)
        if action == "plant":
            if tile:
                raise ValueError("Something is already there.")
            if pid not in CROPS or CROPS[pid].get("product") or not m["items"].get(pid):
                raise ValueError("You have no seeds of that kind. The Sauce-o-Matic does.")
            season = CROPS[pid].get("season")
            if season and timezone.localdate().month not in season:  # ❄️ snowdrops: winter only
                raise ValueError(f"{CROPS[pid]['name']}s only grow in winter (December to February). Keep the seeds till then.")
            if bool(CROPS[pid].get("mushroom")) != bool(AREAS[area].get("shade")):
                raise ValueError("Only mushrooms grow in the forest's shade." if AREAS[area].get("shade")
                                 else "Mushrooms need the forest's shade.")
            if bool(CROPS[pid].get("tree")) != bool(AREAS[area].get("trees")):
                raise ValueError("Trees go in the orchard, and only trees do." if AREAS[area].get("trees")
                                 else "A tree needs the orchard.")
            if not grows_here(pid, area):
                raise ValueError(f"Not in {AREAS[area]['name']}. {AREAS[area]['about']}")
            m["items"][pid] -= 1
            g["tiles"][key] = {"kind": "plant", "seed": pid, "at": int(_now()), "boost": 0}
            _log(g, f"You planted a {CROPS[pid]['name'].lower()}.")
        elif action == "place":
            if tile:
                raise ValueError("Something is already there.")
            if pid not in DECOR or m["items"].get(pid, 0) - placed(g, pid) < 1:
                raise ValueError("You don't have one of those to place.")
            g["tiles"][key] = {"kind": "decor", "id": pid}
            _log(g, f"You placed the {M.BY_ID[pid]['name'].lower()}.")
        elif action == "harvest":
            if not tile or tile.get("kind") != "plant" or progress(tile, m, area=split_key(key)[0]) < 1:
                raise ValueError("Nothing ripe there yet.")
            _harvest(g, m, key)
        elif action == "dig":
            if not tile or tile.get("kind") != "plant":
                raise ValueError("No plant there.")
            g["tiles"].pop(key)
            _log(g, f"You dug up a {CROPS[tile['seed']]['name'].lower()}" + (" tree." if CROPS[tile["seed"]].get("tree") else " before it was ready."))
        elif action == "remove":
            if not tile or tile.get("kind") != "decor":
                raise ValueError("No decoration there.")
            g["tiles"].pop(key)
            _log(g, f"The {M.BY_ID[tile['id']]['name'].lower()} went back into the basket.")
        else:
            raise ValueError("Unknown action.")
    return _locked(user, go)


def visit(user):
    """The garden as it is now (Hoe-Bot gets to work first)."""
    return _locked(user, lambda g, m: None)


def public(score):
    m, g = M._state(score), _state(score)
    now = _now()
    tiles = []
    for key, t in g["tiles"].items():
        area, x, y = split_key(key)
        item = {"x": x, "y": y, "area": area, "kind": t.get("kind")}
        if t.get("kind") == "plant":
            p = progress(t, m, now, area)
            crop = CROPS[t["seed"]]
            near = aura(g, key)
            speed = growth(t["seed"], m, area) + near["grow"]
            feel, why = mood(g, m, key, now)
            item.update(mood=feel, mood_why=why)
            item.update(near=[d for d in near["by"]], flowers=near.get("flowers", []), seed=t["seed"], look=base(t["seed"]), variant=crop.get("variant", ""), name=crop["name"], progress=round(p, 4), stage=stage(p),
                        left=int(max(0, (1 - p) * crop["hours"] * 3600 / speed)), rate=speed / (crop["hours"] * 3600))
        else:
            item["id"] = t.get("id")
        tiles.append(item)
    basket = {pid: n for pid, n in m["items"].items() if pid in CROPS and not CROPS[pid].get("product") and n > 0}
    basket.update({pid: m["items"][pid] - placed(g, pid) for pid in DECOR if m["items"].get(pid, 0) - placed(g, pid) > 0})
    from mainapp import tomato_house as H, tomato_kitchen as K, tomato_village as V, tomato_crafts as C, tomato_fair as F
    crafts = C.public(g)
    return {"crafts": crafts, "bouquets": crafts["vase"], "fair": F.public(g),"cols": COLS, "rows": rows(g), "tiles": tiles,
            "areas": [{"id": k, "name": a["name"], "emoji": a["emoji"], "cols": a["cols"], "rows": a.get("rows") or rows(g),
                       "grow": a.get("grow", 0), "trees": bool(a.get("trees")), "shade": bool(a.get("shade")), "lab": bool(a.get("lab")),
                       "only": (sorted(FLOWERS) if a.get("only") == "flowers" else list(a.get("only") or [])), "about": a.get("about", ""),
                       "owner": a.get("tale", "")} for k, a in AREAS.items() if area_open(g, k)], "house": H.public(g, m), "basket": basket, "compost": m["compost"],
            "kitchen": K.public(g), "village": V.public(g), "forest": __import__("mainapp.tomato_forest", fromlist=["public"]).public(g, m), "lab": _LAB.public(g), "tales": __import__("mainapp.tomato_tales", fromlist=["public"]).public(g, m), "awards": __import__("mainapp.tomato_awards", fromlist=["public"]).public(g, m),
            "gardeners": [{"id": pid, "about": GARDENERS[pid]} for pid in crew(m)],
            "crews": {a: [{"id": pid, "about": GARDENERS[pid]} for pid in crew(m, a)] for a in AREAS if area_open(g, a)},
            "shed": [{"id": pid, "about": about} for pid, about in GARDENERS.items()
                     if owns(m, pid) and not _anywhere(m, pid)], "crew_max": CREW,
            "me": me(g), "me_options": ME_OPTIONS,
            "hat": M.worn(score).get("hat", ""), "log": g["log"][:12], "harvests": g["harvests"],
            "water": int(WATER * (1.25 if H.has(g, "barrel") else 1)), "crops": CROPS, "now": int(now),
            "decor_effect": {d: e[2] for d, e in DECOR_EFFECT.items()},
            "orders": [{**o, "what": describe(o["needs"]), "left": max(0, o["due"] - int(now))} for o in g["orders"]],
            "orders_max": order_slots(g), "filled": g["filled"], "shelf": g["shelf"], "shelf_max": SHELF_MAX,
            "odd_shelf": {crop: [{**MUTANT[mid], "n": n, "seed": f"seed_{mid}"} for mid, n in kinds.items()]
                          for crop, kinds in tidy_odd_shelf(g).items()}, "mutation": g.get("mutation"), "mutation_odds": MUTATION_ODDS,
            "almanac": [{**v, "got": g["almanac"].get(mid, 0)} for mid, v in MUTANT.items()],
            "prizes": {**{p["id"]: {"name": p["name"], "emoji": p["emoji"], "img": p.get("img", "")} for p in M.PRIZES
                          if p["kind"] in ("seed", "decor", "gardener")},
                       MINE: {"name": gardener_name(g, MINE), "emoji": "🧑‍🌾", "img": ""},
                       **{sid: {"name": f"{MUTANT[mid]['name']} seeds", "emoji": MUTANT[mid]["emoji"],
                                "img": f"/static/img/tomato/seeds/{sid}.png"} for sid, mid in VARIANT_SEEDS.items()},
                       **{sid: {"name": f"{CROPS[sid]['name']} spores", "emoji": "🍄", "img": f"/static/img/tomato/seeds/{sid}.png"}
                          for sid in MUSHROOMS},
                       **{hid: {"name": f"{CROPS[hid]['name']} seeds", "emoji": _LAB.HYBRIDS[hid]["emoji"],
                                "img": f"/static/img/tomato/seeds/{hid}.png"} for hid in HYBRIDS},
                       "honey": {"name": "Jar of honey", "emoji": "🍯", "img": ""},
                       "flour": {"name": "Bag of flour", "emoji": "🌾", "img": ""}},
            "keep": {"common": KEEP[False], "rare": KEEP[True]},
            "moods": MOODS, "mood_effect": {"compost": MOOD_COMPOST, "extra": MOOD_EXTRA},
            "companions": [sorted(p) for p in COMPANIONS], "rivals": [sorted(p) for p in RIVALS],
            "season": {"name": season(), "emoji": SEASON_EMOJI[season()], "grow": SEASON_GROW,
                       "crops": [c for c in CROPS if not CROPS[c].get("base") and not CROPS[c].get("product") and in_season(c)]}}
