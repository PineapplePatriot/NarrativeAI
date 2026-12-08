"""
📜 Story orders: each neighbour has one small story, told over three chapters, each one an order of its own.

- A story starts once its neighbour likes you a little (START_HEARTS), one story at a time; the best friend's first.
- A chapter asks for a few things (crops from the shelf, a dish from the pantry, a bouquet from the vase). They're
  handed over together ("tale_give"); there's no deadline.
- The next chapter opens the day after (a story needs time to happen); a finished story lets the next one start the
  day after that.
- Every chapter: +1 heart and a few tomatoes; the last one: the story's ending, more tomatoes, a keepsake, and the
  neighbour's own field to grow in (mainapp/tomato_garden.py AREAS, "tale").
Kept in TomatoScore.garden["tales"]: {"now": {"who", "chapter", "ready" (day)}, "done": [who…], "next" (day)}.
"""
from django.utils import timezone

ENABLED = True
START_HEARTS = 2
CHAPTER_PAY = 120
FINALE_PAY = 400
# who → (title, [chapter: (what they say, [(kind, id, n)], what they say once it's done)], ending, keepsake {item: n})
TALES = {
    "rosa": ("The comeback concert", [
        ("“Cara, I am going to sing again. In public. My voice is rusty: soup, my old teacher always said, hot soup.”",
         [("dish", "tomato_soup", 1)], "“Ahh. The voice remembers. Tomorrow, we think about the stage.”"),
        ("“The stage needs sunflowers, all facing the audience. Like I used to.”",
         [("crop", "seed_sunflower", 3)], "“Magnificent. They are better at facing an audience than the tenor ever was.”"),
        ("“And at the end someone must throw me a bouquet. You. Throw it to me, cara, not at me.”",
         [("bouquet", "bouquet", 1)], "“Perfect. Now go home and do not be late.”"),
    ], "She sang. One aria, no encore, and the whole street opened its windows to hear it. She caught the bouquet.",
        {"seed_rose": 3}),
    "pepper": ("The runaway swarm", [
        ("“The bees left. Sulking. Sunflowers fetch them back. Don't laugh.”",
         [("crop", "seed_sunflower", 4)], "“Hmph. Some of them came back. The rest are being difficult.”"),
        ("“The queen's in your pumpkin patch, I'd bet my hat. A pumpkin coaxes her. A good one.”",
         [("crop", "seed_pumpkin", 1)], "“There she is. Look at her. Like she owns the place.”"),
        ("“Bread. For me. Chasing bees is hungry work and I'm not getting any younger.”",
         [("dish", "sunflower_bread", 1)], "“…That's good bread. Don't make it a thing.”"),
    ], "The swarm went home to Old Man Pepper's hives, and the next morning there was a hive at your gate. "
       "“They wanted to stay near the sunflowers,” he says, not smiling. Nearly smiling.", {"beehive": 1}),
    "mirela": ("The wedding cake", [
        ("“My cousin's getting married and she wants carrot cake. Five tiers. I need carrots. So many carrots.”",
         [("crop", "seed_carrot", 4)], "“That's the first tier sorted. Four to go. I'm fine.”"),
        ("“Bake me a test cake? I'm too nervous to taste my own. Be honest. Be kind.”",
         [("dish", "carrot_cake", 1)], "“Oh, that's better than mine. Don't tell anyone. Don't tell her.”"),
        ("“Flowers for the top tier. Pretty ones. Pretty and small, she said, and also big.”",
         [("bouquet", "bouquet", 1)], "“They're perfect. She'll cry. I'll cry. Everyone will cry.”"),
    ], "The cake stood five tiers high and nobody dropped it. Mirela danced with the bride's grandmother, then with "
       "yours, and sent you home with seeds from the wedding wheat.", {"seed_wheat": 6}),
    "corvin": ("The case of the missing spoon", [
        ("“A spoon was stolen. My spoon. Informants must be paid: sunflower seeds, the currency of the hedge.”",
         [("crop", "seed_sunflower", 2)], "“The sparrows talked. They always talk. It was a magpie.”"),
        ("“The magpie will trade. It wants a carrot. Magpies have no taste. Do not tell it I said so.”",
         [("crop", "seed_carrot", 1)], "“The magpie is negotiating. I despise negotiating.”"),
        ("“A feast to seal the treaty. Roasted seeds, salted. Diplomacy is mostly snacks.”",
         [("dish", "roasted_seeds", 1)], "“The treaty is signed. In beak.”"),
    ], "The spoon came home, polished, and Sir Corvin hung it in pride of place. He brought you something from the "
       "magpie's hoard by way of thanks: a seed that hums.", {"seed_monster": 1, "seed_sunflower": 4}),
    "lyuba": ("Grandmother's recipe book", [
        ("“I'm writing my recipes down for my granddaughter. First I cook them again, to be sure. Tomatoes.”",
         [("crop", "seed_tomato", 5)], "“Page one. My mother's sauce. You stay for dinner.”"),
        ("“Page two is the autumn soup. A pumpkin, carrots. Don't argue with page two.”",
         [("crop", "seed_pumpkin", 1), ("crop", "seed_carrot", 3)], "“Good. Write it down. No, I'll write it down.”"),
        ("“The last page. You cook this one. Then it's yours too.”",
         [("dish", "garden_stew", 1)], "“There. Now it's in two kitchens. That's how you keep a recipe.”"),
    ], "The book went to her granddaughter in the city, wrapped in a tea towel. A copy came to you, in two languages, "
       "with a jar of something you're not to open before winter.", {"seed_tomato": 6, "seed_garlic": 3}),
}


def _today():
    return timezone.localdate().isoformat()


def _tomorrow():
    return (timezone.localdate() + timezone.timedelta(days=1)).isoformat()


def _state(g):
    t = g.get("tales") if isinstance(g.get("tales"), dict) else {}
    now = t.get("now") if isinstance(t.get("now"), dict) and t["now"].get("who") in TALES else None
    t = {"now": now, "done": [w for w in (t.get("done") or []) if w in TALES], "next": str(t.get("next") or "")}
    g["tales"] = t
    return t


def tick(g, m):
    """A new story starts when none is running, one may (after the last one's day off), and a neighbour likes you."""
    from mainapp import tomato_garden as G, tomato_village as V
    if not ENABLED or not V.ENABLED:
        return
    t = _state(g)
    now = t["now"]
    if now and now["ready"] <= _today() and now.get("told") != now["chapter"]:  # the next chapter opens: they say so
        n = V.NEIGHBOURS[now["who"]]
        now["told"] = now["chapter"]
        G._log(g, f"📜 {n['emoji']} {n['name']}, chapter {now['chapter'] + 1} of “{TALES[now['who']][0]}”: "
                  f"{TALES[now['who']][1][now['chapter']][0]}")
    if t["now"] or (t["next"] and t["next"] > _today()):
        return
    hearts = V._village(g)["hearts"]
    ready = [w for w in TALES if w not in t["done"] and hearts.get(w, 0) >= START_HEARTS]
    if not ready:
        return
    who = max(ready, key=lambda w: (hearts.get(w, 0), -list(TALES).index(w)))
    t["now"] = {"who": who, "chapter": 0, "ready": _today(), "told": 0}
    n = V.NEIGHBOURS[who]
    G._log(g, f"📜 {n['emoji']} {n['name']} has a favour to ask: “{TALES[who][0]}”, a story in three chapters. "
              f"{TALES[who][1][0][0]}")


def _have(g, m, kind, item, n):
    if kind == "crop":
        return g["shelf"].get(item, 0) >= n
    if kind == "dish":
        return (g.get("pantry") or {}).get(item, 0) >= n
    if kind == "bouquet":
        from mainapp import tomato_crafts as C
        return len(C._vase(g)) >= n
    return False


def _what(kind, item, n):
    from mainapp import tomato_garden as G, tomato_kitchen as K
    if kind == "crop":
        return G.describe({item: n})
    if kind == "dish":
        return (f"{n} × " if n > 1 else "") + K.RECIPES[item]["name"].lower()
    return "a bouquet" if n == 1 else f"{n} bouquets"


def give(g, m):
    """The current chapter's order, handed over whole. Raises ValueError for the person."""
    from mainapp import tomato_garden as G, tomato_village as V
    t = _state(g)
    now = t["now"]
    if not now:
        raise ValueError("No story is waiting on you right now.")
    if now["ready"] > _today():
        raise ValueError("The next chapter starts tomorrow.")
    who = now["who"]
    title, chapters, ending, keepsake = TALES[who]
    said, needs, done = chapters[now["chapter"]]
    missing = [_what(k, i, n) for k, i, n in needs if not _have(g, m, k, i, n)]
    if missing:
        raise ValueError("Still needed: " + ", ".join(missing) + ".")
    for k, i, n in needs:
        for _ in range(n):
            V._take(g, m, k, i)
    n = V.NEIGHBOURS[who]
    m["earned"] = int(m.get("earned") or 0) + CHAPTER_PAY
    G._log(g, f"📜 {n['emoji']} {n['name']}, chapter {now['chapter'] + 1} of “{title}”: {done} 🍅 +{CHAPTER_PAY} tomatoes.")
    V._heart(g, m, who, 1)
    if now["chapter"] + 1 < len(chapters):
        now["chapter"] += 1
        now["ready"] = _tomorrow()
        return
    for item, k in keepsake.items():
        m["items"][item] = m["items"].get(item, 0) + k
    m["earned"] = int(m.get("earned") or 0) + FINALE_PAY
    from mainapp import tomato_machine as M
    gifts = ", ".join(f"{k} × {M.BY_ID[i]['name'] if i in M.BY_ID else G.CROPS[i]['name']}" for i, k in keepsake.items())
    G._log(g, f"📜 The end of “{title}”. {ending} 🍅 +{FINALE_PAY} tomatoes, and into the basket: {gifts}.")
    V._heart(g, m, who, 1)
    t["done"].append(who)
    t["now"] = None
    t["next"] = _tomorrow()
    field = next((a for a in G.AREAS.values() if a.get("tale") == who), None)
    if field:  # 🏘️ and they lend you a field of theirs (mainapp/tomato_garden.py AREAS)
        G._log(g, f"{field['emoji']} {n['name']} lends you a corner of theirs: {field['name']}. {field['about']} (A new tab above the garden.)")


def public(g, m):
    from mainapp import tomato_village as V
    t = _state(g)
    now = t["now"]
    out = {"done": [{"who": w, "title": TALES[w][0], "name": V.NEIGHBOURS[w]["name"], "emoji": V.NEIGHBOURS[w]["emoji"],
                     "ending": TALES[w][2]} for w in t["done"]],
           "total": len(TALES), "start_hearts": START_HEARTS, "now": None}
    if now:
        title, chapters, _ending, _keep = TALES[now["who"]]
        said, needs, _done = chapters[now["chapter"]]
        out["now"] = {"who": now["who"], "name": V.NEIGHBOURS[now["who"]]["name"], "emoji": V.NEIGHBOURS[now["who"]]["emoji"],
                      "title": title, "chapter": now["chapter"] + 1, "chapters": len(chapters),
                      "waiting": now["ready"] > _today(), "said": said,
                      "needs": [{"kind": k, "id": i, "n": n, "what": _what(k, i, n), "have": _have(g, m, k, i, n)} for k, i, n in needs]}
    return out
