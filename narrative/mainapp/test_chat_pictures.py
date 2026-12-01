import io
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from PIL import Image

from mainapp import messenger, picture_checks
from mainapp.models import Character


def png():
    out = io.BytesIO()
    Image.new("RGB", (4, 4)).save(out, format="PNG")
    return out.getvalue()


class ChatPictureTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        storage = override_settings(MEDIA_ROOT=media.name)
        storage.enable()
        self.addCleanup(storage.disable)
        self.user = get_user_model().objects.create_user(username="snapper")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="pic-mira", description="Silver hair.")
        messenger.save_char_profile(self.mira, {"art_style_notes": "soft anime"})
        self.thread = messenger.create_thread(self.user, [self.mira])
        data = messenger.thread_data(self.thread)
        data["scene"] = {"Mira": {"where": "the archive reading room", "doing": "", "around": "", "wearing": ""}}
        messenger.save_thread_data(self.thread, data)

    def snap(self, desc):
        with patch.object(picture_checks, "draw_checked", return_value=(png(), 0.01, {})) as draw:
            url, _ = messenger.generate_messenger_photo(self.user, self.mira, description=desc, thread=self.thread)
        return url, draw.call_args.args[1], draw.call_args.args[2]

    def test_the_photo_is_the_photo_and_scenery_has_no_stray_hand(self):
        _, prompt, _ = self.snap("No people: a mug of tea on a desk by the window")
        self.assertIn("Not a picture of a phone or screen", prompt)
        self.assertIn("no hands or arms", prompt)
        self.assertNotIn("at most a hand", prompt)
        self.assertNotIn("sent in a private chat app", prompt)

    def test_the_same_place_looks_the_same_the_next_time(self):
        first, _, refs = self.snap("No people: the shelves")
        self.assertEqual(refs, [])
        self.thread.refresh_from_db()
        self.assertEqual(messenger.thread_data(self.thread)["place_photos"], {"the archive reading room": first})
        _, prompt, refs = self.snap("No people: the window seat")
        self.assertIn("PLACE REFERENCE", prompt)
        self.assertEqual(len(refs), 1)

    def test_references_are_different_shots(self):
        shots = messenger.ONE_REF_SHOTS[1:]
        self.assertEqual(len({s.split(",")[0] for s in shots}), 4)  # full body, profile, seated, from behind
        self.assertTrue(any("FULL BODY" in s for s in shots))

    def test_part_of_them_in_the_shot_brings_their_picture(self):
        self.mira.photo_neutral.save("n.png", __import__("django.core.files.base", fromlist=["ContentFile"]).ContentFile(png()))
        _, prompt, refs = self.snap("No people: notes on the bench, her gloved hand holding a pen")
        self.assertIn("ONLY PART OF MIRA", prompt)
        self.assertIn("gloved hand", prompt)
        self.assertEqual(len(refs), 1)
        _, prompt, refs = self.snap("No people: the rain on the window")
        self.assertIn("no hands or arms", prompt)
        self.assertEqual(messenger.part_of_them("my boots on the dashboard"), "my boots")
