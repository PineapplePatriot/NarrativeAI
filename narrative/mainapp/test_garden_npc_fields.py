"""🏘️ The neighbours' fields (mainapp/tomato_garden.py AREAS "tale"): lent once a neighbour's story is told."""
from django.test import SimpleTestCase

from mainapp import tomato_garden as G, tomato_tales as TA, tomato_village as V


def garden(done=()):
    g = {"log": [], "tiles": {}, "shelf": {}, "almanac": {}, "harvests": 0, "tales": {"done": list(done)}}
    return g, {"items": {}, "compost": 0, "bonus": 0, "crew": []}


class NeighbourFieldTests(SimpleTestCase):
    def test_every_story_has_a_field_with_real_crops(self):
        owners = {a["tale"] for a in G.AREAS.values() if a.get("tale")}
        self.assertEqual(owners, set(TA.TALES))
        for k, a in G.AREAS.items():
            if a.get("tale"):
                with self.subTest(k):
                    self.assertIn(a["tale"], V.NEIGHBOURS)
                    self.assertTrue(a["about"])
                    if isinstance(a.get("only"), tuple):
                        self.assertTrue(all(c in G.CROPS for c in a["only"]))

    def test_closed_until_the_story_is_told(self):
        g, _ = garden()
        self.assertFalse(G.area_open(g, "rosa"))
        g, _ = garden(["rosa"])
        self.assertTrue(G.area_open(g, "rosa"))
        self.assertFalse(G.area_open(g, "pepper"))

    def test_what_grows_where(self):
        self.assertTrue(G.grows_here("seed_rose", "rosa"))
        self.assertFalse(G.grows_here("seed_tomato", "rosa"))
        self.assertTrue(G.grows_here("seed_wheat", "mirela"))
        self.assertFalse(G.grows_here("seed_carrot", "mirela"))
        self.assertTrue(G.grows_here("seed_beet", "lyuba"))
        self.assertTrue(G.grows_here("seed_tomato", "pepper"))  # (no rule on what)
        self.assertTrue(G.grows_here("seed_tomato", "home"))

    def test_the_fields_rule_is_in_the_aura(self):
        g, _ = garden(["corvin", "lyuba", "pepper"])
        for area in ("corvin", "lyuba", "pepper", "home"):
            g["tiles"][f"{area}:1,1" if area != "home" else "1,1"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
        home = G.aura(g, "1,1")
        self.assertAlmostEqual(G.aura(g, "corvin:1,1")["mutation"], home["mutation"] * 3)
        self.assertEqual(G.aura(g, "lyuba:1,1")["compost"], home["compost"] + 2)
        self.assertAlmostEqual(G.aura(g, "pepper:1,1")["extra"], home["extra"] + .35)

    def test_the_finale_lends_the_field(self):
        g, m = garden()
        g["village"] = {"hearts": {"rosa": 2}}
        g["pantry"], g["bouquets"] = {"tomato_soup": 1}, []
        TA.tick(g, m)
        g["tales"]["now"]["chapter"] = 2
        g["bouquets"] = [{"stems": {"seed_sunflower": 3}, "wrap": "kraft", "name": "B", "charm": 2, "at": 0}]
        TA.give(g, m)
        self.assertTrue(G.area_open(g, "rosa"))
        self.assertIn("flower beds", g["log"][0]["text"])
