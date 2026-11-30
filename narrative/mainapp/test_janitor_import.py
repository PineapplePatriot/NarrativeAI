"""📥 JanitorAI cards through the user's own browser (mainapp/janitor_import.py)."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp.models import Character

CARD = {"name": "Vex", "chat_name": "Vex", "personality": "A smuggler with a soft spot for strays.",
        "scenario": "A rainy dock.", "first_message": "*Vex flicks ash into the river.* \"Lost?\"",
        "example_dialogs": "", "description": "<p>Public blurb</p>", "avatar": "abc.png", "tags": [{"name": "Sci-fi"}]}


class JanitorImportTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="jan", password="pw12345!")
        self.client.force_login(self.user)
        self.url = reverse("janitor_import")

    def post(self, body):
        with mock.patch("mainapp.janitor_import.avatar", return_value=None):
            return self.client.post(self.url, json.dumps(body), content_type="application/json")

    def test_the_page_has_the_guide(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn("Send to NarrativeAI", html)
        self.assertIn("Paste the page", html)
        self.assertIn("Android", html)

    def test_a_card_from_the_bookmark(self):
        data = self.post({"card": CARD}).json()
        self.assertEqual(data["name"], "Vex")
        c = Character.objects.get(author=self.user, name="Vex")
        self.assertIn("smuggler", c.description)
        self.assertEqual(c.scenario, "A rainy dock.")
        self.assertIn("Lost?", c.initial_message)
        self.assertEqual(c.creator_notes, "Public blurb")

    def test_a_hidden_definition_stays_hidden(self):
        resp = self.post({"card": {**CARD, "showdefinition": False}})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("hid", resp.json()["error"])
        self.assertFalse(Character.objects.filter(author=self.user).exists())

    def test_a_pasted_page(self):
        answer = json.dumps({"name": "Vex", "personality": "A smuggler.", "scenario": "", "first_message": "Lost?",
                             "example_dialogs": "", "creator_notes": "", "definition_hidden": False})
        with mock.patch("mainapp.ai_client.complete", return_value=answer) as ask:
            data = self.post({"page": "JanitorAI menu login ... Vex ... Personality: A smuggler. " * 3}).json()
        self.assertEqual(data["name"], "Vex")
        self.assertIn("JanitorAI menu", ask.call_args[0][2][1]["content"])

    def test_a_pasted_page_with_the_definition_hidden(self):
        answer = json.dumps({"name": "Vex", "personality": "", "definition_hidden": True})
        with mock.patch("mainapp.ai_client.complete", return_value=answer):
            resp = self.post({"page": "Vex. Character definition is hidden by the creator. " * 3})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Character.objects.filter(author=self.user).exists())

    def test_too_short(self):
        resp = self.post({"page": "hi"})
        self.assertEqual(resp.status_code, 400)
