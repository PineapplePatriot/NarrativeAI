"""🖼️ Name frames and 💬 sticker packs from the Sauce-o-Matic (mainapp/tomato_machine.py)."""
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from mainapp import tomato_machine as M
from mainapp.models import TomatoScore

STATIC = Path(settings.BASE_DIR)


def pic(url):
    return STATIC / url.lstrip("/")


class ExtrasTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("framer", password="x" * 12)

    def test_every_picture_exists(self):
        for p in M.PRIZES:
            if p.get("img"):
                with self.subTest(p["id"]):
                    self.assertTrue(pic(p["img"]).exists(), p["img"])
        for _pack, (_title, stickers) in M.STICKER_PACKS.items():
            for name, _n, shows in stickers:
                self.assertTrue((STATIC / f"static/img/tomato/stickers/garden_{name}.svg").exists())
                self.assertTrue(shows)

    def test_a_frame_is_worn_like_a_badge(self):
        score = TomatoScore.objects.create(user=self.user, machine={"items": {"frame_laurel": 1}})
        M.equip(self.user, "frame", "frame_laurel")
        score.refresh_from_db()
        self.assertEqual(M.worn(score).get("frame"), "frame_laurel")
        with self.assertRaises(ValueError):
            M.equip(self.user, "frame", "frame_gilded")  # (not theirs)

    def test_stickers_only_once_won(self):
        self.assertEqual(M.won_stickers(self.user), [])
        TomatoScore.objects.create(user=self.user, machine={"items": {"stickers_garden": 1}})
        got = M.won_stickers(self.user)
        self.assertEqual(len(got), 8)
        self.assertTrue(all(s["seen"] and s["url"].endswith(".svg") and s["pack"] == "Garden gossip" for s in got))
