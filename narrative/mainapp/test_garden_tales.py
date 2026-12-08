"""📜 Story orders (mainapp/tomato_tales.py): a neighbour's three-chapter story, one order per chapter."""
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from mainapp import tomato_garden as G, tomato_kitchen as K, tomato_machine as M, tomato_tales as TA, tomato_village as V


def garden(hearts=None):
    g = {"log": [], "tiles": {}, "shelf": {}, "almanac": {}, "harvests": 0, "pantry": {}, "bouquets": [],
         "village": {"hearts": dict(hearts or {})}}
    return g, {"items": {}, "compost": 0, "bonus": 0, "crew": [], "earned": 0}


def stock(g, needs):
    for kind, item, n in needs:
        if kind == "crop":
            g["shelf"][item] = g["shelf"].get(item, 0) + n
        elif kind == "dish":
            g["pantry"][item] = g["pantry"].get(item, 0) + n
        else:
            g["bouquets"] += [{"stems": {"seed_sunflower": 3}, "wrap": "kraft", "name": "B", "charm": 2, "at": 0}] * n


def tomorrow():
    return mock.patch.object(TA, "_today", lambda: (timezone.localdate() + timezone.timedelta(days=1)).isoformat())


class TaleDataTests(SimpleTestCase):
    def test_every_story_asks_for_real_things_and_gives_real_keepsakes(self):
        for who, (title, chapters, ending, keep) in TA.TALES.items():
            with self.subTest(who):
                self.assertIn(who, V.NEIGHBOURS)
                self.assertEqual(len(chapters), 3)
                for said, needs, done in chapters:
                    for kind, item, n in needs:
                        self.assertTrue(item in G.CROPS if kind == "crop" else item in K.RECIPES if kind == "dish" else kind == "bouquet")
                for item in keep:
                    self.assertTrue(item in M.BY_ID or item in G.CROPS, item)


class TaleFlowTests(SimpleTestCase):
    def test_no_story_until_a_neighbour_likes_you(self):
        g, m = garden({"rosa": 1})
        TA.tick(g, m)
        self.assertIsNone(g["tales"]["now"])
        g["village"]["hearts"]["rosa"] = TA.START_HEARTS
        TA.tick(g, m)
        self.assertEqual(g["tales"]["now"]["who"], "rosa")
        self.assertIn("favour", g["log"][0]["text"] if isinstance(g["log"][0], dict) else g["log"][0])

    def test_the_best_friend_goes_first(self):
        g, m = garden({"rosa": 2, "pepper": 4})
        TA.tick(g, m)
        self.assertEqual(g["tales"]["now"]["who"], "pepper")

    def test_missing_things_are_named_and_nothing_is_taken(self):
        g, m = garden({"rosa": 3})
        TA.tick(g, m)
        with self.assertRaisesRegex(ValueError, "Still needed: .*soup"):
            TA.give(g, m)
        self.assertEqual(g["tales"]["now"]["chapter"], 0)

    def test_a_whole_story_pays_waits_a_day_between_chapters_and_ends_with_a_keepsake(self):
        g, m = garden({"rosa": 2})
        TA.tick(g, m)
        title, chapters, ending, keep = TA.TALES["rosa"]
        stock(g, chapters[0][1])
        TA.give(g, m)
        self.assertEqual(m["earned"], TA.CHAPTER_PAY)
        self.assertEqual(g["village"]["hearts"]["rosa"], 3)
        self.assertNotIn("tomato_soup", {k: v for k, v in g["pantry"].items() if v})
        stock(g, chapters[1][1])
        with self.assertRaisesRegex(ValueError, "tomorrow"):
            TA.give(g, m)  # (the next chapter waits a day)
        with tomorrow():
            TA.tick(g, m)
            self.assertIn("chapter 2", str(g["log"][0]))
            TA.give(g, m)
        with mock.patch.object(TA, "_today", lambda: "2999-01-01"):
            stock(g, chapters[2][1])
            TA.give(g, m)
            self.assertIsNone(g["tales"]["now"])
            self.assertEqual(g["tales"]["done"], ["rosa"])
            for item, n in keep.items():
                self.assertEqual(m["items"][item], n)
            self.assertGreaterEqual(m["earned"], 3 * TA.CHAPTER_PAY + TA.FINALE_PAY)
            pub = TA.public(g, m)
            self.assertEqual(pub["done"][0]["title"], title)
            self.assertIsNone(pub["now"])

    def test_public_shows_the_chapter_and_what_you_have(self):
        g, m = garden({"lyuba": 2})
        TA.tick(g, m)
        g["shelf"]["seed_tomato"] = 5
        pub = TA.public(g, m)["now"]
        self.assertEqual((pub["chapter"], pub["chapters"], pub["waiting"]), (1, 3, False))
        self.assertTrue(pub["needs"][0]["have"])

    def test_a_broken_save_is_tidied(self):
        g, m = garden()
        g["tales"] = {"now": {"who": "nobody"}, "done": ["nobody", "rosa"]}
        TA.tick(g, m)
        self.assertEqual(g["tales"]["done"], ["rosa"])

    def test_switched_off_with_the_village(self):
        g, m = garden({"rosa": 5})
        with mock.patch.object(V, "ENABLED", False):
            TA.tick(g, m)
        self.assertIsNone((g.get("tales") or {}).get("now"))
