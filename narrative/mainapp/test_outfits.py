"""👗 Outfits: other picture sets of a character, picked per chat (mainapp/outfits.py)."""
import io
import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from mainapp import chats
from mainapp.models import Character

MEDIA = tempfile.mkdtemp()


def png(color=(200, 30, 30)):
    out = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(out, "PNG")
    return out.getvalue()


@override_settings(MEDIA_ROOT=MEDIA)
class OutfitTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="dresser", password="pw12345!")
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="sk-or-x", model="anthropic/claude-opus-5.5")
        self.client.force_login(self.user)
        self.c = Character.objects.create(author=self.user, name="Ada", slug="ada-dresser", description="x",
                                          initial_message="Hi.")
        self.c.photo_neutral.save("usual.png", SimpleUploadedFile("usual.png", png((0, 0, 200))), save=True)
        self.url = reverse("character_outfits", args=[self.c.slug])

    def make(self):
        data = self.client.post(self.url, json.dumps({"action": "create", "name": "Modern AU"}),
                                content_type="application/json").json()
        oid = data["outfits"][0]["id"]
        self.client.post(self.url, {"outfit": oid, "slot": "photo_neutral",
                                    "file": SimpleUploadedFile("n.png", png(), content_type="image/png")})
        return oid

    def test_make_upload_rename_remove(self):
        oid = self.make()
        data = self.client.get(self.url).json()
        self.assertEqual(data["outfits"][0]["name"], "Modern AU")
        self.assertIn("photo_neutral", data["outfits"][0]["pictures"])
        data = self.client.post(self.url, json.dumps({"action": "rename", "id": oid, "name": "Uniform"}),
                                content_type="application/json").json()
        self.assertEqual(data["outfits"][0]["name"], "Uniform")
        data = self.client.post(self.url, {"outfit": oid, "slot": "photo_neutral", "remove": "1"}).json()
        self.assertEqual(data["outfits"][0]["pictures"], {})
        bad = self.client.post(self.url, {"outfit": oid, "slot": "photo_happy",
                                          "file": SimpleUploadedFile("x.png", b"not a picture")})
        self.assertEqual(bad.status_code, 400)
        data = self.client.post(self.url, json.dumps({"action": "delete", "id": oid}), content_type="application/json").json()
        self.assertEqual(data["outfits"], [])

    def test_a_chat_wears_its_outfit_and_others_keep_the_usual(self):
        oid = self.make()
        first = chats.current(self.c)
        second = chats.create(self.c) if hasattr(chats, "create") else None
        page = self.client.get(reverse("chat", args=[self.c.slug]) + f"?chat={first.id}").content.decode()
        self.assertIn("usual", page)
        resp = self.client.post(reverse("chat", args=[self.c.slug]) + f"?chat={first.id}",
                                json.dumps({"action": "set_outfit", "outfit": oid}), content_type="application/json")
        self.assertTrue(resp.json()["success"])
        page = self.client.get(reverse("chat", args=[self.c.slug]) + f"?chat={first.id}").content.decode()
        self.assertIn("/outfits/", page)
        self.assertIn('data-outfit="%s"' % oid, page)
        if second:
            page = self.client.get(reverse("chat", args=[self.c.slug]) + f"?chat={second.id}").content.decode()
            self.assertNotIn("/outfits/", page.split('id="outfitChoice"')[0])
        # other pages don't wear it
        from mainapp import outfits
        self.assertIsNone(outfits.url_for(self.c, "photo", "neutral"))

    def test_an_unknown_outfit(self):
        chats.current(self.c)
        resp = self.client.post(reverse("chat", args=[self.c.slug]), json.dumps({"action": "set_outfit", "outfit": "nope"}),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_make_redo_and_redo_with_a_note(self):
        from unittest import mock
        oid = self.client.post(self.url, json.dumps({"action": "create", "name": "Modern AU"}),
                               content_type="application/json").json()["outfits"][0]["id"]
        calls = []

        def fake(user, prompt, reference=None, kind="image/png", **kw):
            calls.append((prompt, reference))
            return png((10, 200, 10)), 0.03
        mk = lambda slot, note="": self.client.post(self.url, json.dumps({"action": "make", "id": oid, "slot": slot, "note": note}),
                                                    content_type="application/json")
        with mock.patch("mainapp.ai_client.generate_image", side_effect=fake):
            self.assertEqual(mk("photo_happy").status_code, 400)  # the outfit's neutral picture first
            first = mk("avatar").json()  # the profile picture doesn't wait for it: their usual picture, dressed for it
            self.assertTrue(first["outfits"][0]["avatar"])
            self.assertIn("Modern AU", calls[-1][0])
            self.assertIsNotNone(calls[-1][1])
            calls.clear()
            data = mk("photo_neutral").json()
            self.assertIn("photo_neutral", data["outfits"][0]["pictures"])
            self.assertIn("Modern AU", calls[-1][0])
            self.assertIsNotNone(calls[-1][1])  # drawn from the usual neutral picture: the same person
            mk("photo_happy")
            self.assertIn("happy", calls[-1][0])
            mk("photo_happy", note="no glasses")
            self.assertIn("no glasses", calls[-1][0])
            data = mk("avatar").json()
            self.assertTrue(data["outfits"][0]["avatar"])
        self.assertEqual(len(calls), 4)
