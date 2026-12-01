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
