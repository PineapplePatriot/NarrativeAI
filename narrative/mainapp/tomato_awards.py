"""
🏅 Things to wear that are earned, not pulled: badges, a trail and a companion for what's done in the garden (the
prizes with an "earned" line in mainapp/tomato_machine.py). Checked after every garden action; once given, kept.
"""
from mainapp import tomato_garden as G
from mainapp import tomato_machine as M


def _ribbons(g, place):
    return [t for t in (g.get("fair") or {}).get("trophies") or [] if t.get("place") == place]


def progress(g):
    """{prize id: (have, need)} for everything earned."""
    from mainapp import tomato_house as H, tomato_village as V
    v = V._village(g)
    stage = H._house(g)["stage"]
    porch = next(i for i, s in enumerate(H.STAGES, 1) if s["id"] == "porch")
    balcony = next(i for i, s in enumerate(H.STAGES, 1) if s["id"] == "balcony")
    return {
        "badge_ribbon": (len(_ribbons(g, 1)), 1),
        "badge_best": (len(_ribbons(g, 0)), 1),
        "badge_almanac": (len(g.get("almanac") or {}), 20),
        "badge_orders": (int(g.get("filled") or 0), 50),
        "badge_cookbook": (len(g.get("book") or {}), 15),
        "badge_cottage": (min(stage, porch), porch),
        "badge_feast": (stage, len(H.STAGES)),
        "badge_friend": (max(v["hearts"].values(), default=0), V.HEARTS_MAX),
        "badge_trader": (int((g.get("fair") or {}).get("sales") or 0), 20),
        "trail_petals": (min(stage, balcony), balcony),
        "companion_crow": (v["hearts"].get("corvin", 0), 6),
    }


def check(g, m):
    """Give whatever's newly earned (once), with a line in the log."""
    for pid, (have, need) in progress(g).items():
        if have >= need and not m["items"].get(pid):
            m["items"][pid] = 1
            p = M.BY_ID[pid]
            G._log(g, f"🏅 Earned: {p['emoji']} {p['name']}. It's in the machine's collection, to wear.")


def public(g, m):
    return [{"id": pid, "emoji": M.BY_ID[pid]["emoji"], "name": M.BY_ID[pid]["name"], "how": M.BY_ID[pid]["earned"],
             "have": min(have, need), "need": need, "got": bool(m["items"].get(pid))}
            for pid, (have, need) in progress(g).items()]
