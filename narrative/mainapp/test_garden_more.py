from pathlib import Path

from django.test import SimpleTestCase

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
