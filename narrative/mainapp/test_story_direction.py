"""🧭 Story direction: the card's, a chat's own, imports from tags, the prompt line, Bulba (story_direction.py)."""
import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import chats, story_direction as sd
from mainapp.models import Character


class DirectionBasicsTests(TestCase):
    def test_normalize(self):
        self.assertEqual(sd.normalize({"main": "Slice of life", "second": "comedy"}),
                         {"main": "slice_of_life", "second": "comedy"})
        self.assertEqual(sd.normalize({"main": "flexible", "second": "romance"}), {"main": "romance", "second": ""})
        self.assertEqual(sd.normalize({"main": "romance", "second": "romance"}), {"main": "romance", "second": ""})
        self.assertEqual(sd.normalize("nonsense"), {"main": "", "second": ""})
        self.assertEqual(sd.normalize({"main": "Hurt/comfort"})["main"], "hurt_comfort")

    def test_from_tags(self):
        self.assertEqual(sd.from_tags(["Male", "Dark Romance", "Mystery", "Horror"]),
                         {"main": "dark_romance", "second": "mystery"})
        self.assertEqual(sd.from_tags(["OC", "Fantasy"]), {"main": "", "second": ""})
        self.assertEqual(sd.from_tags(["slice-of-life", "Wholesome"])["main"], "slice_of_life")

    def test_line(self):
        self.assertEqual(sd.line_for({"main": ""}), "")
        line = sd.line_for({"main": "romance", "second": "adventure"}, "Ana")
        self.assertIn("Story direction: romance", line)
        self.assertIn("thread of adventure", line)
        self.assertIn("Ana", line)
        self.assertNotIn("{{user}}", line)


class DirectionCardTests(TestCase):
    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="ana", password="pw12345!")
        self.user.persona_name = "Ana"
        self.user.save()
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="sk-or-x", model="anthropic/claude-opus-5.5")
        self.client.force_login(self.user)
        self.c = Character.objects.create(author=self.user, name="Mara", slug="mara-dir", description="A pawnbroker.",
                                          initial_message="The shop is closed.")
        self.chat = chats.current(self.c)
        self.url = reverse("chat", args=[self.c.slug]) + f"?chat={self.chat.id}"

    def post(self, **body):
        return self.client.post(self.url, json.dumps(body), content_type="application/json").json()

    def prompt(self):
        from mainapp.utils import build_ai_request
        return json.dumps(build_ai_request(self.user, self.c, chat=self.chat), ensure_ascii=False)

    def test_card_direction_sets_tags_and_reaches_the_prompt(self):
        self.assertNotIn("Story direction", self.prompt())  # flexible: nothing
        sd.set_card(self.c, {"main": "romance", "second": "mystery"})
        self.c.refresh_from_db()
        self.assertEqual(sorted(t.tag for t in self.c.tags.all()), ["Mystery", "Romance"])
        self.assertIn("Story direction: romance", self.prompt())
        sd.set_card(self.c, {"main": "adventure"})
        self.assertEqual([t.tag for t in self.c.tags.all()], ["Adventure"])  # old direction tags go
        self.assertEqual(self.c.card_data["extensions"]["narrative"]["direction"]["main"], "adventure")

    def test_a_chat_picks_its_own_and_it_survives_a_save(self):
        sd.set_card(self.c, {"main": "romance"})
        data = self.post(action="direction", set={"main": "horror"})
        self.assertEqual((data["direction"]["main"], data["direction"]["from_chat"]), ("horror", True))
        self.assertEqual(data["card"]["main"], "romance")
        self.post(action="relations_settings", scope="mine")  # any other save of the chat keeps it
        self.assertEqual(chats.read(self.chat)["direction"]["main"], "horror")
        self.assertIn("Story direction: horror", self.prompt())
        data = self.post(action="direction", card={"main": "drama"}, set=None)
        self.assertEqual((data["direction"]["main"], data["direction"]["from_chat"]), ("drama", False))
        self.assertNotIn("direction", chats.read(self.chat))

    def test_a_flexible_card_takes_the_chats_pick_and_the_edit_page_lists_chats_with_their_own(self):
        data = self.post(action="direction", set={"main": "romance", "second": "drama"})
        self.assertEqual(data["card"], {"main": "romance", "second": "drama"})  # the card was Flexible: it follows
        self.c.refresh_from_db()
        self.assertEqual(sd.of_card(self.c)["main"], "romance")
        self.post(action="direction", set={"main": "horror"})
        self.c.refresh_from_db()
        self.assertEqual(sd.of_card(self.c)["main"], "romance")  # the card has its own now: kept
        page = self.client.get(reverse("character", args=[self.c.slug])).content.decode()
        self.assertIn('<option value="romance" selected>', page)
        self.assertIn(self.chat.title + ": ", page)
        self.assertIn("Horror", page)

    def test_import_takes_it_from_tags(self):
        from mainapp import cards
        raw = json.dumps({"spec": "chara_card_v2", "spec_version": "2.0", "data": {
            "name": "Vex", "description": "A thief.", "first_mes": "Hi.", "tags": ["Female", "Romance", "Comedy"]}})
        character = cards.import_file(self.user, raw.encode(), "vex.json")
        self.assertEqual(sd.of_card(character), {"main": "romance", "second": "comedy"})

    def test_the_edit_page_shows_and_saves_it(self):
        sd.set_card(self.c, {"main": "fluff"})
        page = self.client.get(reverse("character", args=[self.c.slug]))
        self.assertContains(page, "Story direction")
        self.assertContains(page, '<option value="fluff" selected>')
        from mainapp.forms import AddCharacterForm
        form = AddCharacterForm(instance=self.c, user=self.user)
        form.cleaned_data = {"direction_main": "thriller", "direction_second": ""}
        form.save_direction(self.c)
        self.assertEqual(sd.of_card(self.c)["main"], "thriller")

    def test_in_chat_bulba_sets_this_chats_direction(self):
        from mainapp.bulba import doctor
        from mainapp.models import BulbaSession
        session = BulbaSession.objects.create(user=self.user, mode="chat", chat=self.chat)
        result, _ = doctor.tool_set_chat_direction(session, {"main": "comedy"})
        self.assertEqual(result["whose"], "this chat's own")
        self.assertEqual(sd.of_chat(chats.read(self.chat), self.c)["main"], "comedy")
        result, _ = doctor.tool_set_chat_direction(session, {"reset": True})
        self.assertEqual(result["whose"], "the card's")
