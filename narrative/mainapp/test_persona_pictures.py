import base64
import io
import json
from unittest import mock

from PIL import Image

from mainapp import persona_pictures as PP
from mainapp.tests import ChatPromptTests


def png_data_url():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 30, 30)).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


class ChatPersonaPictureTests(ChatPromptTests):
    def act(self, body):
        return self.client.post(self.url, json.dumps(body), content_type="application/json")

    def test_pictures_need_a_chat_persona_first(self):
        resp = self.act({"action": "persona_picture_set", "slot": "neutral", "upload": png_data_url()})
        self.assertEqual(resp.status_code, 400)

    def test_upload_shows_in_the_chat_and_survives_a_rename(self):
        self.act({"action": "chat_persona", "name": "Vex", "description": "A lizard."})
        d = self.act({"action": "persona_picture_set", "slot": "neutral", "upload": png_data_url()}).json()
        self.assertTrue(d["success"])
        self.assertTrue(d["photo_user"])
        self.assertEqual(d["avatar"], d["photo_user"])  # no avatar of its own: the neutral one stands in
        self.assertIn("neutral", d["pics"]["pictures"])
        d = self.act({"action": "chat_persona", "name": "Vex the Bold", "description": "A lizard."}).json()
        self.assertIn("neutral", d["pics"]["pictures"])
        page = self.client.get(self.url).content.decode()
        self.assertIn(d["photo_user"], page)  # the side picture and the avatars by their messages
        # a mood with no picture shows the neutral one
        persona = d["persona"]
        self.assertEqual(PP.picture(persona, "angry"), PP.picture(persona, "neutral"))

    def test_bad_uploads_are_refused_and_removing_works(self):
        self.act({"action": "chat_persona", "name": "Vex", "description": "A lizard."})
        bad = self.act({"action": "persona_picture_set", "slot": "happy", "upload": "data:image/png;base64,bm90IGEgcGljdHVyZQ=="})
        self.assertEqual(bad.status_code, 400)
        self.act({"action": "persona_picture_set", "slot": "avatar", "upload": png_data_url()})
        d = self.act({"action": "persona_picture_set", "slot": "avatar", "remove": True}).json()
        self.assertEqual(d["pics"]["avatar"], "")

    def test_moods_are_made_from_the_neutral_picture(self):
        self.act({"action": "chat_persona", "name": "Vex", "description": "A lizard."})
        resp = self.act({"action": "persona_picture_set", "slot": "happy"})
        self.assertEqual(resp.status_code, 400)  # no neutral yet
        self.act({"action": "persona_picture_set", "slot": "neutral", "upload": png_data_url()})
        raw = base64.b64decode(png_data_url().split(",", 1)[1])
        with mock.patch("mainapp.ai_client.generate_image", return_value=(raw, 0.01)) as gen:
            d = self.act({"action": "persona_picture_set", "slot": "happy"}).json()
        self.assertTrue(d["success"])
        self.assertIn("happy", gen.call_args[0][1])
        self.assertIsNotNone(gen.call_args[0][2])  # drawn from the neutral picture

    def test_story_persona_carries_the_pictures_to_new_chats(self):
        self.act({"action": "chat_persona", "name": "Vex", "description": "A lizard."})
        self.act({"action": "persona_picture_set", "slot": "neutral", "upload": png_data_url()})
        self.assertTrue(self.act({"action": "persona_to_story"}).json()["success"])
        self.character.refresh_from_db()
        self.assertIn("neutral", self.character.theme["story_persona"]["pictures"])

    def test_making_it_usual_brings_the_pictures_to_the_profile(self):
        self.act({"action": "chat_persona", "name": "Vex", "description": "A lizard."})
        self.act({"action": "persona_picture_set", "slot": "neutral", "upload": png_data_url()})
        self.act({"action": "persona_picture_set", "slot": "avatar", "upload": png_data_url()})
        d = self.act({"action": "persona_to_account", "name": "Vex", "description": "A lizard."}).json()
        self.assertTrue(d["pictures_moved"])
        self.user.refresh_from_db()
        self.assertTrue(self.user.persona_photo_neutral)
        self.assertFalse(self.user.persona_photo_happy)
        self.assertTrue(self.user.photo)
        self.assertTrue(d["photo_user"])  # the chat now shows the usual persona's (copied) picture

    def test_a_persona_without_pictures_leaves_the_profile_pictures_alone(self):
        from django.core.files.base import ContentFile
        raw = base64.b64decode(png_data_url().split(",", 1)[1])
        self.user.persona_photo_neutral.save("old.png", ContentFile(raw), save=True)
        self.act({"action": "chat_persona", "name": "Vex", "description": "A lizard."})
        d = self.act({"action": "persona_to_account", "name": "Vex", "description": "A lizard."}).json()
        self.assertFalse(d["pictures_moved"])
        self.user.refresh_from_db()
        self.assertTrue(self.user.persona_photo_neutral)

    def test_someone_played_on_the_screen_brings_their_picture_here_and_back(self):
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage
        from mainapp import messenger
        from mainapp.models import MessengerThread
        raw = base64.b64decode(png_data_url().split(",", 1)[1])
        url = default_storage.url(default_storage.save("messenger/personas/x.png", ContentFile(raw)))
        thread = messenger.create_thread(self.user, [self.character])
        thread.data = {**(thread.data or {}), "persona": {"name": "Kit", "description": "A thief.", "photo": url}}
        thread.save()
        listed = self.act({"action": "known_personas"}).json()["personas"]
        self.assertTrue(any(p["name"] == "Kit" and p["photo"] for p in listed))
        d = self.act({"action": "persona_use_known", "name": "Kit", "description": "A thief."}).json()
        self.assertTrue(d["success"])
        self.assertIn("neutral", d["pics"]["pictures"])  # a copy, stored as this chat's own neutral picture
        # …and a persona made here shows with its picture in the Screen's list
        self.act({"action": "chat_persona", "name": "Mara", "description": "A medic."})
        self.act({"action": "persona_picture_set", "slot": "neutral", "upload": png_data_url()})
        self.assertTrue(any(p["name"] == "Mara" and p["photo"] and "chat with" in p["where"]
                            for p in messenger.known_personas(self.user)))
        bad = self.act({"action": "persona_use_known", "name": "Nobody", "description": ""})
        self.assertEqual(bad.status_code, 400)
