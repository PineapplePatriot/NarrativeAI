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
        self.assertEqual(mara["axes"]["Pr"], 6)  # +2, half again while they're new (first impressions)
        self.assertEqual([e["id"] for e in data["last"]["changes"][0]["events"]], ["kept_promise"])
        # the words reach the chat prompt
        from mainapp.utils import build_ai_request
        prompt = build_ai_request(self.user, self.c, chat=self.chat)
        text = json.dumps(prompt, ensure_ascii=False)
        self.assertIn("Mara → Ana", text)
        self.assertNotIn("Ana → Mara", text)

    def test_impressions_from_the_story_and_by_hand(self):
        self.post(action="relations_settings", scope="mine", view="director")
        answer = json.dumps({"events": [], "impressions": [
            {"who": "Mara", "of": "Ana", "text": "keeps her word", "quote": "I promised I'd bring it back"},
            {"who": "Ana", "of": "Mara", "text": "cold", "quote": "almost smiles"}]})  # the user's own: theirs to play
        with mock.patch("mainapp.ai_client.complete", return_value=answer):
            data = self.post(action="update_relations")
        pairs = {p["pair"]: p for p in data["pairs"]}
        self.assertEqual(pairs["Mara→Ana"]["impression"]["text"], "keeps her word")
        self.assertEqual(pairs["Ana→Mara"]["impression"]["text"], "")  # the user's own: theirs to play
        data = self.post(action="relations_impression", pair="Mara→Ana", text="a soft touch, for a thief")
        mara = next(p for p in data["pairs"] if p["pair"] == "Mara→Ana")
        self.assertEqual((mara["impression"]["text"], mara["impression"]["hand"]), ("a soft touch, for a thief", True))

    def test_a_couple_from_the_card_starts_as_lovers_and_can_start_over(self):
        self.c.description = "Mara and Ana have been married for ten years."
        self.c.save()
        self.post(action="relations_settings", scope="mine", view="director")
        seed = json.dumps({"pairs": [{"feeler": "Mara", "other": "Ana", "kind": "committed", "quote": "married for ten years"}]})
        with mock.patch("mainapp.ai_client.complete", side_effect=[seed, json.dumps({"events": []})]) as call:
            data = self.post(action="update_relations")
        self.assertEqual(call.call_count, 2)  # the starting point once, then the usual read
        mara = next(p for p in data["pairs"] if p["pair"] == "Mara→Ana")
        self.assertEqual((mara["mode"], mara["start"]), ("committed", "married or a long-term couple"))
        with mock.patch("mainapp.ai_client.complete", return_value=json.dumps({"events": []})) as call:
            self.post(action="update_relations")
        self.assertEqual(call.call_count, 1)  # nobody new: no second read
        with mock.patch("mainapp.ai_client.complete", return_value=seed):
            data = self.post(action="relations_reseed")
        self.assertEqual(next(p for p in data["pairs"] if p["pair"] == "Mara→Ana")["mode"], "committed")

    def test_story_memory_gives_way_to_the_matrix(self):
        from mainapp import story_memory as M
        mem = M.fold(M.clean({}), {"continues": False, "title": "Shop", "who": ["Ana", "Mara"], "summary": "Talk.",
                                   "relationships": [{"from": "Mara", "to": "Ana", "step": 1, "trust": 2, "warmth": 1,
                                                      "tension": 0, "why": "she came back"}]}, 0, 2)
        chat = {"summary_mode": "memory", "memory": mem, "relations": {"pairs": {"Mara→Ana": {}}}}
        self.assertIn("trust", M.story_text(self.user, chat, ""))  # the matrix is off: memory's numbers stay
        self.post(action="relations_settings", scope="mine")
        self.assertNotIn("trust", M.story_text(self.user, chat, ""))
        self.assertIn("Talk.", M.story_text(self.user, chat, ""))

    def test_a_renamed_persona_keeps_its_relationships(self):
        self.post(action="relations_settings", scope="all", view="director")
        answer = json.dumps({"events": [
            {"feeler": "Mara", "other": "Ana", "event": "kept_promise", "quote": "I promised I'd bring it back"}]})
        with mock.patch("mainapp.ai_client.complete", return_value=answer):
            self.post(action="update_relations")
        self.user.persona_name = "Bea"  # renamed on the profile
        self.user.save()
        from mainapp.utils import build_ai_request
        text = json.dumps(build_ai_request(self.user, self.c, chat=self.chat), ensure_ascii=False)
        self.assertIn("Mara → Bea", text)  # the reply already knows, before the matrix is opened
        with mock.patch("mainapp.ai_client.complete", return_value="{}"):
            data = self.post(action="relations")
        pairs = {p["pair"]: p for p in data["pairs"]}
        self.assertNotIn("Mara→Ana", pairs)
        self.assertEqual(pairs["Mara→Bea"]["axes"]["Pr"], 6)
        saved = chats.read(self.chat)["relations"]
        self.assertEqual(saved["user"], "Bea")
        self.assertIn("Mara→Bea", saved["pairs"])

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
