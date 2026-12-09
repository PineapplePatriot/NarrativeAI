"""🧪 Il Dattore's experiment field: two different crops side by side may cross into a hybrid when one is harvested."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import tomato_garden as G, tomato_house as H, tomato_lab as L
from mainapp.models import TomatoScore
from mainapp.tests import quiet_garden


class Roll:  # random.Random stand-in: always the same number, the first choice
    def __init__(self, r):
        self.r = r

    def random(self):
        return self.r

    def choice(self, seq):
        return seq[0]


def garden(stage=7):
    return {"house": {"stage": stage, "begun": 1, "have": {}}, "log": [], "tiles": {}, "shelf": {}, "almanac": {},
            "harvests": 0}, {"items": {}, "compost": 0, "bonus": 0}


class LabTests(TestCase):
    def setUp(self):
        quiet_garden(self)

    def plant(self, g, key, seed):
        g["tiles"][key] = {"kind": "plant", "seed": seed, "at": 0, "boost": 10 ** 7}

    def test_opens_with_the_greenhouse(self):
        g, _ = garden(stage=6)
        self.assertFalse(G.area_open(g, "lab"))
        g, _ = garden(stage=7)
        self.assertTrue(G.area_open(g, "lab"))

    def test_hybrids_are_crops_drawn_from_their_parents(self):
        for hid, h in L.HYBRIDS.items():
            with self.subTest(hid):
                self.assertTrue(G.CROPS[hid]["hybrid"])
                self.assertTrue(all(p in G.CROPS and not G.CROPS[p].get("hybrid") for p in h["parents"]))
        pairs = [frozenset(h["parents"]) for h in L.HYBRIDS.values()]
        self.assertEqual(len(pairs), len(set(pairs)))  # one hybrid a pair

    def test_a_working_pair_gives_a_seed_and_a_journal_entry(self):
        g, m = garden()
        self.plant(g, "lab:0,0", "seed_carrot")
        self.plant(g, "lab:1,0", "seed_tomato")
        with mock.patch.object(L, "MISHAP_ODDS", 0):
            G._harvest(g, m, "lab:0,0", rng=Roll(.1))
        self.assertEqual(m["items"].get("hy_tomarrot"), 1)
        self.assertEqual(g["lab"]["journal"]["seed_carrot+seed_tomato"], "hy_tomarrot")
        self.assertEqual(g["shelf"]["seed_carrot"], 1)
        pub = L.public(g)
        self.assertTrue(next(h for h in pub["hybrids"] if h["id"] == "hy_tomarrot")["found"])
        self.assertNotIn("name", next(h for h in pub["hybrids"] if h["id"] == "hy_sunkin"))  # (unknown till found)

    def test_a_dead_end_is_written_down_once(self):
        g, m = garden()
        self.plant(g, "lab:0,0", "seed_carrot")
        self.plant(g, "lab:0,1", "seed_garlic")
        with mock.patch.object(L, "MISHAP_ODDS", 0):
            G._harvest(g, m, "lab:0,0", rng=Roll(.1))
        self.assertEqual(g["lab"]["journal"], {"seed_carrot+seed_garlic": ""})
        self.assertEqual(L.public(g)["dead_ends"], [["seed_carrot", "seed_garlic"]])
        self.assertFalse(any(k.startswith("hy_") for k in m["items"]))

    def test_only_in_the_lab_and_only_side_by_side(self):
        g, m = garden()
        self.plant(g, "0,0", "seed_carrot")
        self.plant(g, "1,0", "seed_tomato")
        G._harvest(g, m, "0,0", rng=Roll(.1))  # the cottage garden: no experiments
        self.plant(g, "lab:0,0", "seed_carrot")
        self.plant(g, "lab:1,1", "seed_tomato")  # diagonal: not side by side
        G._harvest(g, m, "lab:0,0", rng=Roll(.1))
        self.assertFalse(any(k.startswith("hy_") for k in m["items"]))
        self.assertFalse((g.get("lab") or {}).get("journal"))

    def test_a_mishap_loses_the_crop_but_not_the_compost(self):
        g, m = garden()
        self.plant(g, "lab:0,0", "seed_carrot")
        self.plant(g, "lab:1,0", "seed_tomato")
        G._harvest(g, m, "lab:0,0", rng=Roll(0))  # 0 < MISHAP_ODDS
        self.assertNotIn("seed_carrot", g["shelf"])
        self.assertGreater(m["compost"], 0)
        self.assertNotIn("hy_tomarrot", m["items"])

    def test_a_hybrid_grows_anywhere_and_may_give_its_seed_back(self):
        g, m = garden()
        self.plant(g, "0,0", "hy_sunkin")
        G._harvest(g, m, "0,0", rng=Roll(.1))
        self.assertEqual(g["shelf"]["hy_sunkin"], 1)
        self.assertEqual(m["items"]["hy_sunkin"], 1)

    def test_the_page_gets_the_lab(self):
        user = get_user_model().objects.create_user(username="scientist", password="pw12345!")
        self.client.force_login(user)
        TomatoScore.objects.create(user=user, machine={"items": {"seed_tomato": 1, "seed_carrot": 1}},
                                   garden={"house": {"stage": 7, "begun": 1, "have": {}}, "log": []})
        with mock.patch.object(H, "ENABLED", True):
            state = self.client.get(reverse("tomato_garden_state")).json()
            self.assertTrue(state["lab"]["open"])
            self.assertIn("lab", [a["id"] for a in state["areas"]])
            self.assertTrue(state["crops"]["hy_tomarrot"]["hybrid"])
            r = self.client.post(reverse("tomato_garden_state"), json.dumps({"action": "plant", "area": "lab", "x": 0, "y": 0,
                                                                            "id": "seed_tomato"}), content_type="application/json")
            self.assertEqual(r.status_code, 200)
