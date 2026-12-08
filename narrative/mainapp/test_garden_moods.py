"""🍂 Seasons (crops in season grow faster, orders ask for them) and 😊 crop moods (neighbours, water, company)."""
import datetime
from unittest import mock

from django.test import SimpleTestCase

from mainapp import tomato_garden as G


def garden():
    return {"log": [], "tiles": {}, "shelf": {}, "almanac": {}, "harvests": 0}, {"items": {}, "compost": 0, "bonus": 0, "crew": []}


class Roll:
    def __init__(self, r=.99):
        self.r = r

    def random(self):
        return self.r

    def choice(self, seq):
        return seq[0]


class SeasonTests(SimpleTestCase):
    def test_every_season_names_real_crops_and_hybrids_follow_their_parents(self):
        for name, crops in G.IN_SEASON.items():
            with self.subTest(name):
                self.assertTrue(all(c in G.CROPS for c in crops))
        summer = datetime.date(2026, 7, 1)
        self.assertTrue(G.in_season("seed_tomato", summer))
        self.assertFalse(G.in_season("seed_pumpkin", summer))
        self.assertTrue(G.in_season("hy_tomarrot", summer))  # (a tomato's child)
        self.assertTrue(G.in_season("seed_heart_tomato", summer))  # (a mutation's seed, like its crop)

    def test_in_season_grows_faster(self):
        _, m = garden()
        with mock.patch.object(G, "in_season", lambda seed, today=None: seed == "seed_tomato"):
            self.assertAlmostEqual(G.growth("seed_tomato", m) - G.growth("seed_carrot", m), G.SEASON_GROW)


class MoodTests(SimpleTestCase):
    def plant(self, g, key, seed):
        g["tiles"][key] = {"kind": "plant", "seed": seed, "at": 0, "boost": 10 ** 7}

    def test_companions_water_and_company_make_it_happy(self):
        g, m = garden()
        self.plant(g, "1,1", "seed_tomato")
        self.assertEqual(G.mood(g, m, "1,1")[0], "content")
        self.plant(g, "0,0", "seed_basil")
        self.plant(g, "2,2", "seed_marigold")
        feel, why = G.mood(g, m, "1,1")
        self.assertEqual(feel, "happy")
        self.assertTrue(any("basil" in w and "marigold" in w for w in why))

    def test_rivals_and_thirst_make_it_sulk(self):
        g, m = garden()
        self.plant(g, "1,1", "seed_peas")
        self.plant(g, "1,2", "seed_garlic")
        self.assertEqual(G.mood(g, m, "1,1")[0], "sulky")
        g2, m2 = garden()
        self.plant(g2, "1,1", "seed_tomato")
        g2["water_at"] = G._now() - (G.DRY_HOURS + 1) * 3600
        self.assertEqual(G.mood(g2, m2, "1,1"), ("sulky", ["thirsty: no tomatoes thrown for two days"]))

    def test_a_happy_harvest_gives_more_and_a_sulky_one_less(self):
        g, m = garden()
        self.plant(g, "1,1", "seed_tomato")
        self.plant(g, "0,0", "seed_basil")
        self.plant(g, "2,2", "seed_marigold")
        with mock.patch.object(G, "MUTATION_ODDS", 10 ** 12):
            G._harvest(g, m, "1,1", rng=Roll())
            self.assertEqual(m["compost"], G.CROPS["seed_tomato"]["compost"] + G.MOOD_COMPOST)
            self.assertIn("happy tomato", g["log"][0]["text"])
            g, m = garden()
            self.plant(g, "1,1", "seed_peas")
            self.plant(g, "1,2", "seed_garlic")
            G._harvest(g, m, "1,1", rng=Roll())
            self.assertEqual(m["compost"], max(1, G.CROPS["seed_peas"]["compost"] - G.MOOD_COMPOST))

    def test_companions_and_rivals_are_real_crops_and_never_both(self):
        for pair in G.COMPANIONS | G.RIVALS:
            self.assertTrue(all(c in G.CROPS for c in pair), pair)
        self.assertFalse(G.COMPANIONS & G.RIVALS)
