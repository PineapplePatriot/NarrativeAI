"""🍄 The gloomy forest: it opens with the orchard, mushrooms grow only there, and a moody dragon becomes a gardener."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import tomato_forest as FO, tomato_garden as G, tomato_house as H
from mainapp.models import TomatoScore
from mainapp.tests import quiet_garden


class Rolls:  # random.Random stand-in: random() and choice() in turn; choices() the first ones
    def __init__(self, pick=0):
        self.pick = pick

    def random(self):
        return .5

    def choice(self, seq):
        return seq[min(self.pick, len(seq) - 1)]

    def choices(self, seq, weights=None, k=1):
        return list(seq[:k])


class ForestTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="forager", password="pw12345!")
        self.client.force_login(self.user)
        self.score = TomatoScore.objects.create(user=self.user, machine={"items": {"seed_tomato": 3}},
                                                garden={"house": {"stage": 9, "begun": 1, "have": {}}, "log": []})
        quiet_garden(self)
        p = mock.patch.object(H, "ENABLED", True)
        p.start(); self.addCleanup(p.stop)

    def do(self, **body):
        return self.client.post(reverse("tomato_garden_state"), json.dumps(body), content_type="application/json")

    def test_closed_before_the_orchard(self):
        g, m = {"house": {"stage": 8, "begun": 1, "have": {}}, "log": [], "tiles": {}, "shelf": {}}, {"items": {}}
        FO.tick(g, m)
        self.assertEqual(FO.public(g, m), {"open": False})
        self.assertNotIn("seed_chanterelle", m["items"])

    def test_corvin_shows_the_way_and_mushrooms_grow_only_in_the_shade(self):
        state = self.client.get(reverse("tomato_garden_state")).json()
        self.assertIn("forest", [a["id"] for a in state["areas"]])
        self.assertTrue(state["forest"]["open"])
        self.assertEqual(state["basket"]["seed_chanterelle"], 3)  # Sir Corvin's pouch of spores
        self.assertTrue(any("Today it wants" in l["text"] for l in state["log"]))
        self.assertEqual(self.do(action="plant", area="home", x=0, y=0, id="seed_chanterelle").json()["error"],
                         "Mushrooms need the forest's shade.")
        self.assertEqual(self.do(action="plant", area="forest", x=0, y=0, id="seed_tomato").json()["error"],
                         "Only mushrooms grow in the forest's shade.")
        self.assertEqual(self.do(action="plant", area="forest", x=0, y=0, id="seed_chanterelle").status_code, 200)
        self.assertEqual(self.do(action="forage").status_code, 200)
        self.assertIn("searched the forest floor today", self.do(action="forage").json()["error"])

    def test_the_dragon_is_moody_and_wakes_up_a_gardener(self):
        g = {"house": {"stage": 9, "begun": 1, "have": {}}, "log": [], "tiles": {}, "shelf": {"seed_chanterelle": 20, "seed_carrot": 3}}
        m = {"items": {}, "compost": 0}
        FO.tick(g, m, rng=Rolls())
        ask = g["forest"]["ask"]
        self.assertEqual((ask["kind"], ask["id"], ask["n"]), ("crop", "seed_chanterelle", 2))  # mushrooms first
        self.assertFalse(FO.offer(g, m, "crop", "seed_carrot", rng=Rolls()))  # the wrong thing: eaten, crossly
        self.assertEqual((g["forest"]["mood"], g["shelf"]["seed_carrot"]), (0, 2))
        self.assertTrue(FO.offer(g, m, "crop", "seed_chanterelle", rng=Rolls()))
        self.assertEqual((g["forest"]["mood"], g["shelf"]["seed_chanterelle"]), (1, 18))
        with self.assertRaisesMessage(ValueError, "Come back tomorrow"):
            FO.offer(g, m, "crop", "seed_chanterelle")
        g["forest"]["ask"]["day"] = "2000-01-01"  # a new day, its wish met: no grudge
        g["forest"]["ask"]["done"] = False  # …or not: it waited all day for nothing
        FO.tick(g, m, rng=Rolls())
        self.assertEqual(g["forest"]["mood"], 0)
        for _ in range(FO.MOOD_MAX):  # five good days
            g["forest"]["ask"] = {"kind": "crop", "id": "seed_chanterelle", "n": 2, "day": FO._today(), "done": False}
            FO.offer(g, m, "crop", "seed_chanterelle", rng=Rolls())
        self.assertTrue(g["forest"]["awake"])
        self.assertEqual(m["items"]["gardener_dragon"], 1)
        self.assertIn("gardener_dragon", G.GARDENERS)
        with self.assertRaisesMessage(ValueError, "Smoulder is your friend"):
            FO.offer(g, m, "crop", "seed_chanterelle")

    def test_smoulder_breathes_on_the_pot_once_a_day(self):
        g = {"house": {"stage": 9, "begun": 1, "have": {}}, "log": [], "tiles": {}, "shelf": {},
             "forest": {"met": True, "awake": True, "mood": 5}, "pot": {"needs": {}, "ready": int(G._now()) + 3600}}
        m = {"items": {"gardener_dragon": 1}, "crew": ["gardener_dragon"]}
        FO.tick(g, m)
        self.assertLessEqual(g["pot"]["ready"], G._now())
        g["pot"]["ready"] = int(G._now()) + 3600
        FO.tick(g, m)  # (once a day)
        self.assertGreater(g["pot"]["ready"], G._now())
