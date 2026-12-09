import datetime as dt
from unittest import mock

from pathlib import Path

from django.test import SimpleTestCase, TestCase

from mainapp import tomato_garden as G
from mainapp import tomato_machine as M

ROOT = Path(__file__).resolve().parents[1]


class SeedPacketTests(SimpleTestCase):
    def test_every_seed_has_its_packet_and_every_mutation_seed_too(self):
        for p in M.PRIZES:
            if p["kind"] == "seed":
                with self.subTest(p["id"]):
                    self.assertTrue((ROOT / p["img"].lstrip("/")).is_file(), p["img"])
        for crop, variants in G.MUTATIONS.items():
            for vid, *_ in variants:
                self.assertTrue((ROOT / f"static/img/tomato/seeds/seed_{vid}.png").is_file(), vid)

    def test_monstrous_seeds_are_always_in_the_machine(self):
        self.assertNotIn("banner", M.BY_ID["seed_monster"])
        self.assertNotIn("seed_monster", M.BANNERS["lantern"]["featured"]["rare"])


def garden(tiles):
    return {"tiles": tiles, "shelf": {}, "log": [], "almanac": {}, "harvests": 0}


class FlowerTests(SimpleTestCase):
    def test_flowers_pollinate_and_marigolds_keep_pests_off(self):
        g = garden({"0,0": {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0},
                    "1,0": {"kind": "plant", "seed": "seed_marigold", "at": 0, "boost": 0}})
        near = G.aura(g, "0,0")
        self.assertAlmostEqual(near["mutation"], G.FLOWER_HELP["pollen"])
        self.assertAlmostEqual(near["extra"], G.FLOWER_HELP["marigold"])
        self.assertEqual(near["flowers"], ["seed_marigold"])
        self.assertNotIn("flowers", G.aura(g, "5,4"))

    def test_a_flower_by_the_beehive_brings_honey(self):
        from unittest import mock
        import random
        g = garden({"0,0": {"kind": "plant", "seed": "seed_lavender", "at": 0, "boost": 0},
                    "1,0": {"kind": "decor", "id": "beehive"}})
        m = {"items": {}, "compost": 0, "crew": [], "bonus": 0}
        rng = mock.Mock(random=mock.Mock(return_value=.9), choice=random.choice)
        G._harvest(g, m, "0,0", rng=rng)
        self.assertEqual(g["shelf"], {"seed_lavender": 1, "honey": 1})

    def test_every_flower_is_a_seed_a_stem_and_has_mutations(self):
        from mainapp import tomato_crafts as C
        for f in G.FLOWERS:
            with self.subTest(f):
                self.assertEqual(M.BY_ID[f]["kind"], "seed")
                self.assertEqual(C.STEMS[f], "flower")
                self.assertEqual(len(G.MUTATIONS[f]), 3)


class WinterOnlyTests(TestCase):
    def test_snowdrops_only_go_in_in_winter(self):
        from datetime import date
        from unittest import mock
        from django.contrib.auth import get_user_model
        from mainapp.models import TomatoScore
        user = get_user_model().objects.create_user(username="snowy")
        score, _ = TomatoScore.objects.get_or_create(user=user)
        machine = dict(score.machine or {})
        machine["items"] = {"seed_snowdrop": 2}
        score.machine = machine
        score.save()
        with mock.patch("mainapp.tomato_garden.timezone.localdate", return_value=date(2026, 7, 1)):
            with self.assertRaisesMessage(ValueError, "only grow in winter"):
                G.act(user, {"action": "plant", "id": "seed_snowdrop", "x": 0, "y": 0})
        with mock.patch("mainapp.tomato_garden.timezone.localdate", return_value=date(2026, 12, 5)):
            G.act(user, {"action": "plant", "id": "seed_snowdrop", "x": 0, "y": 0})


class KitchenReworkTests(SimpleTestCase):
    def setUp(self):
        from unittest import mock
        from mainapp import tomato_house as H
        self.patch = mock.patch.object(H, "has", return_value=True)  # everything built
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def g(self, **shelf):
        return {"tiles": {}, "shelf": dict(shelf), "log": [], "almanac": {}, "harvests": 0, "orders": []}

    def test_the_mill_grinds_flour_and_the_oven_halves_the_time(self):
        from unittest import mock
        from mainapp import tomato_kitchen as K
        g = self.g(seed_wheat=5, honey=1, seed_carrot=1)
        K.grind(g, {}, 2)
        self.assertEqual((g["shelf"]["seed_wheat"], g["shelf"]["flour"]), (1, 2))
        with mock.patch.object(G, "_now", return_value=1000):
            K.cook(g, {}, {"flour": 1, "honey": 1, "seed_carrot": 1})
        self.assertEqual(g["pot"]["recipe"], "honey_cake")
        self.assertEqual(g["pot"]["ready"], 1000 + 3 * K.MINUTES_PER_CROP * 60 // 2)

    def test_mutated_crops_make_a_fine_dish_that_does_more(self):
        from unittest import mock
        from mainapp import tomato_kitchen as K
        g = self.g(seed_tomato=3, seed_carrot=1)
        g["fine"] = {"seed_tomato": 1}
        with mock.patch.object(G, "_now", return_value=0):
            K.cook(g, {}, {"seed_tomato": 3, "seed_carrot": 1})
        with mock.patch.object(G, "_now", return_value=10 ** 6):
            K.collect(g, {})
        self.assertEqual(g["fine_dishes"], {"tomato_soup": 1})
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
        K.eat(g, {}, "tomato_soup")
        self.assertEqual(g["tiles"]["0,0"]["boost"], 2 * 3600 * K.FINE_BOOST)

    def test_a_neighbour_can_share_a_secret_recipe(self):
        from mainapp import tomato_kitchen as K
        g = self.g()
        g["book"] = {}
        rid = K.hint(g, "Signora Rosa")
        self.assertIn(rid, g["hints"])
        book = {b["id"]: b for b in K.public(g)["book"]}
        self.assertNotIn("crops", book[rid]["needs"])  # its ingredients show, its name doesn't yet
        self.assertEqual(book[rid]["name"], "???")


class ChapterThreeTests(SimpleTestCase):
    def test_the_third_chapter_asks_the_other_parts_of_the_garden(self):
        from unittest import mock
        from mainapp import tomato_house as H, tomato_kitchen as K
        g = {"tiles": {}, "shelf": {}, "log": [], "almanac": {}, "harvests": 0, "orders": [],
             "house": {"stage": H.CHAPTER_THREE, "begun": 1, "have": {"flour": 4, "honey": 2}, "started": 0, "building_until": 0}}
        m = {"compost": 999, "items": {}}
        self.assertEqual(H.current(g)["id"], "bakery")
        ok, why = H.ready(g, m)
        self.assertFalse(ok)
        self.assertIn("6 different recipes", why)
        g["book"] = {rid: 1 for rid in list(K.RECIPES)[:6]}
        self.assertEqual(H.ready(g, m), (True, ""))
        with mock.patch.object(G, "_now", return_value=10 ** 6):
            H.build(g, m)
        g["house"]["building_until"] = 1
        with mock.patch.object(G, "_now", return_value=10 ** 7):
            H.tick(g, m)
        self.assertTrue(H.has(g, "oven"))
        self.assertEqual(H.current(g)["id"], "balcony")
        ok, why = H.ready(g, m)
        self.assertIn("still to give", why.lower())

    def test_the_feast_takes_six_dishes_and_raises_every_order(self):
        from mainapp import tomato_house as H, tomato_kitchen as K
        feast = next(i for i, s in enumerate(H.STAGES) if s["id"] == "feast")
        g = {"tiles": {}, "shelf": {}, "log": [], "almanac": {}, "harvests": 0, "orders": [], "book": {},
             "village": {"hearts": {w: 5 for w in ("rosa", "pepper", "mirela", "corvin", "lyuba")}},
             "pantry": {rid: 1 for rid in list(K.RECIPES)[:7]},
             "house": {"stage": feast, "begun": 1, "have": {"seed_tomato": 10, "seed_pumpkin": 3}, "started": 0, "building_until": 0}}
        m = {"compost": 999, "items": {}}
        self.assertEqual(H.ready(g, m), (True, ""))
        H.build(g, m)
        self.assertEqual(len(g["pantry"]), 1)  # six went to the tables


class FairReworkTests(SimpleTestCase):
    """🎪 Themes, fine entries, flowers in bouquets, judges' tastes through friendship, and the stall."""

    def test_every_month_has_a_theme_of_real_things(self):
        from mainapp import tomato_fair as F, tomato_kitchen as K
        self.assertEqual(sorted(F.THEMES), list(range(1, 13)))
        for mo, (_name, _emoji, likes) in F.THEMES.items():
            for t in likes:
                self.assertTrue(t in G.CROPS or t in K.RECIPES or t == "mutation", f"{mo}: {t}")

    def test_fine_and_themed_entries_score_more(self):
        from mainapp import tomato_fair as F
        plain = {"kind": "dish", "item": "tomato_soup"}
        self.assertEqual(F._quality("dish", {**plain, "fine": True}), F._quality("dish", plain) + F.FINE_BONUS)
        dec = F.theme(dt.date(2026, 12, 3))
        self.assertTrue(F._themed("dish", {"kind": "dish", "item": "honey_cake"}, dec))
        self.assertFalse(F._themed("dish", plain, dec))

    def test_real_flowers_make_a_better_bouquet(self):
        from mainapp import tomato_fair as F
        greens = {"bouquet": {"charm": 3, "stems": {"seed_carrot": 3, "seed_basil": 3}}}
        flowers = {"bouquet": {"charm": 3, "stems": {"seed_rose": 2, "seed_tulip": 2, "seed_poppy": 2}}}
        self.assertGreater(F._quality("bouquet", flowers), F._quality("bouquet", greens))

    def test_friendship_shows_a_judges_taste(self):
        from mainapp import tomato_fair as F, tomato_village as V
        who = "rosa"
        g = {"village": {"hearts": {who: 0}}}
        self.assertEqual(F.tastes(g, who), ([], []))
        g["village"]["hearts"][who] = 3
        self.assertEqual(len(F.tastes(g, who)[0]), 1)
        g["village"]["hearts"][who] = 6
        self.assertEqual(F.tastes(g, who), (V.NEIGHBOURS[who]["likes"], V.NEIGHBOURS[who]["dislikes"]))

    def test_the_stall_sells_one_dish_a_day_once_built(self):
        from mainapp import tomato_fair as F, tomato_house as H
        g = {"pantry": {"tomato_soup": 2}, "fine_dishes": {"tomato_soup": 1}, "log": []}
        m = {"items": {}, "earned": 0}
        day = dt.date(2026, 12, 2)
        with mock.patch.object(H, "has", return_value=False), self.assertRaises(ValueError):
            F.sell(g, m, "tomato_soup", today=day)
        with mock.patch.object(H, "has", return_value=True):
            F.sell(g, m, "tomato_soup", today=day)
            self.assertEqual(m["earned"], F.stall_price("tomato_soup", fine=True))  # the fine one goes first
            self.assertEqual(g["pantry"]["tomato_soup"], 1)
            with self.assertRaises(ValueError):
                F.sell(g, m, "tomato_soup", today=day)
            F.sell(g, m, "tomato_soup", today=day + dt.timedelta(days=1))
        self.assertEqual(g["fair"]["sales"], 2)


class EarnedTests(SimpleTestCase):
    """🏅 Badges, a trail and a companion earned in the garden; more trails and companions in the machine."""

    def test_earned_things_are_never_pulled(self):
        earned = {p["id"] for p in M.PRIZES if p.get("earned")}
        self.assertTrue(earned)
        for tier in ("common", "rare", "legendary"):
            self.assertFalse(earned & {p["id"] for p in M.pool(tier)})

    def test_every_trail_and_companion_is_drawn(self):
        js = (ROOT / "static/js/tomato.js").read_text(encoding="utf-8")
        for p in M.PRIZES:
            if p["kind"] in ("trail", "companion"):
                self.assertRegex(js, rf"\b{p['id']}: ", p["id"])

    def test_earning_once_with_a_log_line(self):
        from mainapp import tomato_awards as A
        g = {"log": [], "filled": 50, "almanac": {}, "fair": {"trophies": [{"place": 1}]}, "village": {"hearts": {"corvin": 6}}}
        m = {"items": {}}
        A.check(g, m)
        self.assertEqual({k for k in m["items"]}, {"badge_orders", "badge_ribbon", "companion_crow"})
        A.check(g, m)
        self.assertEqual(sum("Earned" in x if isinstance(x, str) else "Earned" in str(x) for x in g["log"]), 3)
        got = {x["id"]: x for x in A.public(g, m)}
        self.assertTrue(got["badge_orders"]["got"])
        self.assertEqual((got["badge_almanac"]["have"], got["badge_almanac"]["need"]), (0, 20))


class MiniGameAndFriendTests(SimpleTestCase):
    """🥄 Stirring and 🎀 tying pay off; 🤝 friends help the garden; ❤️ the fair makes friends."""

    def test_a_perfect_stir_makes_the_dish_fine(self):
        from mainapp import tomato_kitchen as K, tomato_house as H
        for stir, fine in ((3, True), (2, False), (None, False)):
            g = {"pot": {"needs": {"seed_tomato": 3}, "recipe": "tomato_soup", "ready": 0, "fine": 0}, "pantry": {}, "book": {}, "log": [], "shelf": {}}
            with mock.patch.object(H, "has", return_value=False):
                K.collect(g, {"items": {}, "compost": 0}, stir=stir)
            self.assertEqual(bool(g["fine_dishes"].get("tomato_soup")), fine, stir)

    def test_tying_the_ribbon_well_adds_stars(self):
        from mainapp import tomato_crafts as C
        base_c = C.charm({"seed_rose": 3}, "kraft")
        for tie, plus in ((3, 2), (2, 1), (1, 0), (None, 0)):
            g = {"shelf": {"seed_rose": 3}, "log": []}
            self.assertEqual(C.arrange(g, {}, {"seed_rose": 3}, "kraft", "", tie=tie), min(5, base_c + plus), tie)

    def test_friends_help_the_garden(self):
        g = {"tiles": {"0,0": {"kind": "plant", "seed": "seed_rose"}, "2,0": {"kind": "plant", "seed": "seed_tomato"}},
             "village": {"hearts": {}}}
        before_rose, before_tom = G.aura(g, "0,0"), G.aura(g, "2,0")
        g["village"]["hearts"] = {"rosa": 6, "lyuba": 6, "corvin": 6}
        self.assertAlmostEqual(G.aura(g, "0,0")["grow"], before_rose["grow"] + .2)
        self.assertAlmostEqual(G.aura(g, "2,0")["extra"], before_tom["extra"] + .25)
        self.assertAlmostEqual(G.aura(g, "2,0")["mutation"], before_tom["mutation"] * 1.25)

    def test_the_fair_makes_friends(self):
        from mainapp import tomato_fair as F, tomato_village as V
        week = "2026-W49"
        panel = F.judges(week)
        likes = next(t for t in V.NEIGHBOURS[panel[0]]["likes"] if t.startswith("seed_") and t in F.SIZE)
        g = {"log": [], "fair": {"week": week, "entries": {"harvest": {"kind": "crop", "item": likes, "what": "x"}}}}
        m = {"items": {}, "earned": 0}
        F.judge(g, m, week)
        self.assertGreaterEqual(g["village"]["hearts"].get(panel[0], 0), 1)


class BakeryStageBasketTests(SimpleTestCase):
    def test_flour_and_honey_are_never_bought_as_seeds_and_old_ones_leave_the_basket(self):
        from mainapp import tomato_house as H
        g = {"tiles": {}, "shelf": {}, "log": [], "almanac": {}, "harvests": 0, "orders": [],
             "house": {"stage": H.CHAPTER_THREE, "begun": 1, "have": {}, "started": 0, "building_until": 0}}
        m = {"compost": 0, "items": {"flour": 4, "honey": 2, "seed_tomato": 1}}
        g["shelf"] = {"honey": 3}
        H.tick(g, m)  # the old slip: moved from the basket onto the shelf
        self.assertNotIn("flour", m["items"])
        self.assertNotIn("honey", m["items"])
        self.assertEqual((g["shelf"]["flour"], g["shelf"]["honey"]), (4, 5))
        self.assertEqual(m["items"]["seed_tomato"], 1)
        H._start(g, m)
        self.assertNotIn("flour", m["items"])
        self.assertNotIn("honey", m["items"])
        self.assertIn("mill", g["log"][0]["text"])
