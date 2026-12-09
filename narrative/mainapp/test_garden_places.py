"""🗺️ The cottage quest's second chapter: new places (field, greenhouse, orchard), the mill's wheat, fruit trees."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import tomato_garden as G, tomato_house as H
from mainapp.models import TomatoScore
from mainapp.tests import quiet_garden


class PlacesTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="farmer2", password="pw12345!")
        self.client.force_login(self.user)
        self.score = TomatoScore.objects.create(
            user=self.user, machine={"items": {"seed_tomato": 3, "tree_apple": 1}},
            garden={"house": {"stage": 5, "begun": 1, "have": {}}, "log": []})
        quiet_garden(self)
        p = mock.patch.object(H, "ENABLED", True)
        p.start(); self.addCleanup(p.stop)

    def do(self, **body):
        return self.client.post(reverse("tomato_garden_state"), json.dumps(body), content_type="application/json")

    def set_stage(self, n):
        self.score.refresh_from_db()
        g = self.score.garden
        g["house"]["stage"] = n
        self.score.garden = g
        self.score.save()

    def test_places_open_with_the_quest(self):
        state = self.client.get(reverse("tomato_garden_state")).json()
        self.assertEqual([a["id"] for a in state["areas"]], ["home"])
        self.assertEqual(self.do(action="plant", area="field", x=0, y=0, id="seed_tomato").status_code, 400)
        self.set_stage(7)  # field and greenhouse built
        state = self.do(action="plant", area="field", x=7, y=4, id="seed_tomato").json()
        self.assertEqual([a["id"] for a in state["areas"]], ["home", "field", "greenhouse", "lab"])  # (🧪 the lab comes with the greenhouse)
        t = next(t for t in state["tiles"] if t["area"] == "field")
        self.assertEqual((t["x"], t["y"]), (7, 4))
        self.assertEqual(self.do(action="plant", area="greenhouse", x=6, y=0, id="seed_tomato").status_code, 400)  # 6 wide
        state = self.do(action="plant", area="greenhouse", x=0, y=0, id="seed_tomato").json()
        gh = next(t for t in state["tiles"] if t["area"] == "greenhouse")
        self.assertGreater(gh["rate"], next(t for t in state["tiles"] if t["area"] == "field")["rate"] * 1.4)

    def test_trees_only_in_the_orchard_and_they_fruit_again(self):
        self.set_stage(9)
        self.assertEqual(self.do(action="plant", area="home", x=0, y=0, id="tree_apple").status_code, 400)
        self.assertEqual(self.do(action="plant", area="orchard", x=0, y=0, id="seed_tomato").status_code, 400)
        self.do(action="plant", area="orchard", x=0, y=0, id="tree_apple")
        self.score.refresh_from_db()
        g = self.score.garden
        g["tiles"]["orchard:0,0"]["at"] -= 100 * 3600
        self.score.garden = g
        self.score.save()
        state = self.do(action="harvest", area="orchard", x=0, y=0).json()
        self.assertEqual(state["shelf"]["tree_apple"], 1)
        tree = next(t for t in state["tiles"] if t["area"] == "orchard")
        self.assertAlmostEqual(tree["progress"], 1 - 24 / 96, places=2)  # still there, fruiting again in a day

    def test_the_mill_and_the_saplings(self):
        g, m = {"house": {"stage": 7, "begun": 1, "have": {}}, "log": [], "tiles": {}}, {"items": {}, "compost": 0}
        H.tick(g, m)
        self.assertNotIn("seed_wheat", m["items"])
        g["house"]["stage"] = 8
        H.tick(g, m); H.tick(g, m)  # once a day
        self.assertEqual(m["items"]["seed_wheat"], H.MILL_WHEAT)
        g["house"].update(stage=8, building_until=1)  # the orchard finishes building
        H.tick(g, m)
        self.assertTrue(all(m["items"].get(t) == 1 for t in H.ORCHARD_TREES))
        self.assertEqual(H.current(g)["id"], "bakery")  # the third chapter starts

    def test_chapter_two_follows_the_porch(self):
        self.assertEqual(H.STAGES[H.CHAPTER_TWO]["id"], "field")
        self.assertIn("I have plans", " ".join(t for _, t in H.SCENES["porch"]))
        self.assertTrue(all(a.get("unlock") in {s["unlock"] for s in H.STAGES} for a in G.AREAS.values() if a.get("unlock")))


class FoundDishOrderTests(TestCase):
    def test_a_found_secret_dish_can_be_ordered(self):
        import random
        from mainapp import tomato_kitchen as K
        g = {"orders": [], "order_seq": 0, "filled": 0, "shelf": {}, "log": [], "book": {"pizza": 1}, "house": {"stage": 9, "begun": 1, "have": {}}, "tiles": {}}
        m = {"items": {"seed_wheat": 1, "seed_basil": 1}}
        seen = set()
        with mock.patch.object(H, "ENABLED", True):
            for i in range(60):
                g.update(orders=[], order_day=None)
                G._orders(g, m, rng=random.Random(i))
                seen |= {o.get("dish") for o in g["orders"]}
        self.assertIn(K.RECIPES["pizza"]["name"], seen)
        self.assertNotIn(K.RECIPES["apple_pie"]["name"], seen)  # not found yet


class FarCrewTests(TestCase):
    """🧑‍🌾 Each place has its own crew of up to three; a gardener works in one place at a time."""
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="farmer3", password="pw12345!")
        self.client.force_login(self.user)
        items = {"seed_tomato": 3, "gardener_farmer": 1, "gardener_frog": 1, "gardener_witch": 1, "gardener_robot": 1}
        self.score = TomatoScore.objects.create(
            user=self.user, machine={"items": items, "crew": ["gardener_mine", "gardener_frog", "gardener_witch"]},
            garden={"house": {"stage": 7, "begun": 1, "have": {}}, "log": []})
        quiet_garden(self)
        p = mock.patch.object(H, "ENABLED", True)
        p.start(); self.addCleanup(p.stop)

    def do(self, **body):
        return self.client.post(reverse("tomato_garden_state"), json.dumps(body), content_type="application/json")

    def test_a_crew_of_their_own_in_the_field(self):
        ids = lambda xs: [x["id"] for x in xs]
        state = self.do(action="plant", area="field", x=0, y=0, id="seed_tomato").json()
        slow = next(t for t in state["tiles"] if t["area"] == "field")["rate"]
        self.assertEqual(state["crews"]["field"], [])
        self.assertIn("gardener_farmer", ids(state["shed"]))
        state = self.do(action="crew", id="gardener_farmer", on=True, area="field").json()
        self.assertEqual(ids(state["crews"]["field"]), ["gardener_farmer"])
        self.assertNotIn("gardener_farmer", ids(state["shed"]))
        self.assertEqual(ids(state["gardeners"]), ["gardener_mine", "gardener_frog", "gardener_witch"])  # the cottage's: as was
        self.assertGreater(next(t for t in state["tiles"] if t["area"] == "field")["rate"], slow * 1.2)  # helps the field...
        self.do(action="plant", area="home", x=0, y=0, id="seed_tomato")
        state = self.do(action="plant", area="home", x=1, y=0, id="seed_tomato").json()
        home = next(t for t in state["tiles"] if t["area"] == "home" and t["x"] == 1)
        self.assertLess(home["rate"], 1.3 / (G.CROPS["seed_tomato"]["hours"] * 3600))  # ...not the cottage garden
        # no doubles: the frog already works at the cottage
        resp = self.do(action="crew", id="gardener_frog", on=True, area="field")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("already works", resp.json()["error"])
        self.do(action="crew", id="gardener_frog", on=False)  # to the shed, then out to the field
        state = self.do(action="crew", id="gardener_frog", on=True, area="field").json()
        self.assertEqual(ids(state["crews"]["field"]), ["gardener_farmer", "gardener_frog"])
        self.assertEqual(ids(state["gardeners"]), ["gardener_mine", "gardener_witch"])
        self.do(action="crew", id="gardener_robot", on=True, area="field")
        self.do(action="crew", id="gardener_witch", on=False)
        resp = self.do(action="crew", id="gardener_witch", on=True, area="field")  # three at most per place
        self.assertEqual(resp.status_code, 400)
        state = self.do(action="crew", id="gardener_farmer", on=False).json()  # back to the shed, from wherever
        self.assertEqual(ids(state["crews"]["field"]), ["gardener_frog", "gardener_robot"])
        self.assertIn("gardener_farmer", ids(state["shed"]))
        self.assertEqual(self.do(action="crew", id="gardener_witch", on=True, area="orchard").status_code, 400)  # not built
