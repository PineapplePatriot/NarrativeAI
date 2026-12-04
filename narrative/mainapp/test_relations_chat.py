"""💞 The matrix in a chat: settings, the after-reply update, the words in the prompt, rewinding (views.py)."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import chats, relations
from mainapp.models import Character


class MatrixChatTests(TestCase):
    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="ana", password="pw12345!")
        self.user.persona_name = "Ana"
        self.user.save()
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="sk-or-x", model="anthropic/claude-opus-5.5")
        self.client.force_login(self.user)
        self.c = Character.objects.create(author=self.user, name="Mara", slug="mara-rel", description="A pawnbroker.",
                                          initial_message="The shop is closed.")
        self.chat = chats.current(self.c)
        data = chats.read(self.chat)
        data["messages"] = [list(m) for m in data["messages"]] + [
            ["user", "10:00", "I promised I'd bring it back, didn't I? Here's your ledger.", "neutral", 1],
            ["assistant", "10:01", "Mara takes the ledger and almost smiles. \"You came back.\"", "neutral", 1]]
        chats.write(self.chat, data)
        self.url = reverse("chat", args=[self.c.slug]) + f"?chat={self.chat.id}"

    def post(self, **body):
        return self.client.post(self.url, json.dumps(body), content_type="application/json").json()

    def test_off_by_default_then_on_and_updated(self):
        self.assertEqual(self.post(action="relations")["settings"]["scope"], "off")
        self.assertEqual(self.post(action="relations_settings", scope="mine")["settings"]["scope"], "mine")
        answer = json.dumps({"events": [
            {"feeler": "Mara", "other": "Ana", "event": "kept_promise", "quote": "I promised I'd bring it back"},
            {"feeler": "Mara", "other": "Ana", "event": "betrayal", "quote": "not in the text"}]})
        with mock.patch("mainapp.ai_client.complete", return_value=answer):
            data = self.post(action="update_relations")
        mara = next(p for p in data["pairs"] if p["pair"] == "Mara→Ana")
        self.assertTrue(mara["hidden"])  # player view: Mara keeps it sealed for now
        data = self.post(action="relations_settings", view="director")
        mara = next(p for p in data["pairs"] if p["pair"] == "Mara→Ana")
        self.assertEqual(mara["axes"]["Pr"], 5)
        self.assertEqual([e["id"] for e in data["last"]["changes"][0]["events"]], ["kept_promise"])
        # the words reach the chat prompt
        from mainapp.utils import build_ai_request
        prompt = build_ai_request(self.user, self.c, chat=self.chat)
        text = json.dumps(prompt, ensure_ascii=False)
        self.assertIn("Mara → Ana", text)
        self.assertNotIn("Ana → Mara", text)

    def test_regenerate_rewinds_the_matrix(self):
        self.post(action="relations_settings", scope="mine")
        answer = json.dumps({"events": [{"feeler": "Mara", "other": "Ana", "event": "kept_promise",
                                         "quote": "I promised I'd bring it back"}]})
        with mock.patch("mainapp.ai_client.complete", return_value=answer):
            self.post(action="update_relations")
        data = chats.read(self.chat)
        self.assertEqual(relations.normalize(data["relations"])["turn"], 1)
        # delete the last reply: the matrix goes back to before it
        n = len(data["messages"])
        state, history = relations.at(data["relation_history"], data["relations"], n - 1)
        self.assertEqual(state["turn"], 0)
