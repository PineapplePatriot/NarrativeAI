import json
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import ai_client, messenger
from mainapp.models import Character, MessengerThread
from users.models import ConnectionProfile


class GroupBase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="grouper", persona_name="Rowan")
        ConnectionProfile.objects.create(user=self.user, name="Main OR", provider=ConnectionProfile.PROVIDER_OPENROUTER,
                                         api_key="sk-or-test-key", model="openai/gpt-4o-mini")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="gc-mira", description="Archivist.")
        self.ivo = Character.objects.create(author=self.user, name="Ivo", slug="gc-ivo", description="Courier.")
        self.client.force_login(self.user)

    def create(self, **body):
        return self.client.post(reverse("messenger_api"), data=json.dumps({"action": "create_thread", **body}),
                                content_type="application/json").json()["thread"]


class GroupChatTests(GroupBase):
    def test_a_named_chat_with_one_person_is_not_a_group(self):
        first = self.create(character_slugs=[self.mira.slug], title="Night shift", force_new=True, is_group=True)
        self.assertFalse(MessengerThread.objects.get(pk=first["id"]).is_group)
        second = self.create(character_slugs=[self.mira.slug], force_new=True)
        self.assertEqual(MessengerThread.objects.get(pk=second["id"]).title, "Mira · chat 2")
        group = self.create(character_slugs=[self.mira.slug, self.ivo.slug], force_new=True, is_group=True)
        self.assertTrue(MessengerThread.objects.get(pk=group["id"]).is_group)

    def test_a_lively_group_talks_among_themselves_after_a_quiet_while_then_waits(self):
        thread = messenger.create_thread(self.user, [self.mira, self.ivo])
        data = messenger.thread_data(thread)
        data["group_mode"] = "lively"
        data["messages"] = [{"id": "u1", "role": "user", "text": "hi all", "ts": time.time() - 1200}]
        messenger.save_thread_data(thread, data)
        self.assertTrue(messenger.lively_due(thread, messenger.thread_data(thread)))
        reply = "Mira: did you see the rain|||BUBBLE|||Ivo: I was IN the rain"
        for _ in range(messenger.LIVELY_ROUNDS):
            with patch.object(ai_client, "complete", return_value=reply) as model:
                messenger.among_themselves(self.user, thread)
            self.assertIn("TALK AMONG THEMSELVES", str(model.call_args))
            thread.refresh_from_db()
            data = messenger.thread_data(thread)
            for m in data["messages"]:
                m["ts"] = time.time() - 1200
            messenger.save_thread_data(thread, data)
        self.assertFalse(messenger.lively_due(thread, messenger.thread_data(thread)))  # three rounds: they wait for you
        self.assertGreater(messenger.thread_data(thread)["unread"], 0)

    def test_conversation_mode_is_never_lively_on_its_own(self):
        thread = messenger.create_thread(self.user, [self.mira, self.ivo])
        data = messenger.thread_data(thread)
        data["messages"] = [{"id": "u1", "role": "user", "text": "hi", "ts": time.time() - 3600}]
        messenger.save_thread_data(thread, data)
        self.assertFalse(messenger.lively_due(thread, messenger.thread_data(thread)))

    def test_one_person_groups_are_fixed_by_the_migration(self):
        import importlib
        from django.apps import apps
        thread = messenger.create_thread(self.user, [self.mira], is_group=True)
        migration = importlib.import_module("mainapp.migrations.0052_one_person_chats_are_not_groups")
        migration.ungroup(apps, None)
        thread.refresh_from_db()
        self.assertFalse(thread.is_group)


class StatusTimingTests(GroupBase):
    def test_statuses_come_on_time_and_half_with_pictures(self):
        import random
        self.assertTrue(messenger.status_due(self.mira))  # never posted: due
        messenger.save_char_profile(self.mira, {"status_habit": "rarely", "stories": [{"id": "s", "ts": time.time() - 3600 * 40}]})
        self.assertTrue(messenger.status_due(self.mira))  # at most 120% of 30 hours, not days more
        with patch.object(messenger, "ask_json", return_value={"text": "Closed early.", "emoji": "🔒", "photo": "No people: the shut door"}) as m, \
             patch.object(random, "random", return_value=0.1):
            story = messenger.post_own_status(self.user, self.mira)
        self.assertIn("COMES WITH A PICTURE", m.call_args.args[1])
        self.assertEqual(story["photo_prompt"], "No people: the shut door")


class BranchAndExportTests(GroupBase):
    def chat(self):
        thread = messenger.create_thread(self.user, [self.mira])
        data = messenger.thread_data(thread)
        data["messages"] = [{"id": f"m{i}", "role": "user" if i % 2 == 0 else "assistant", "text": f"line {i}",
                             "ts": time.time() - 86400 * 3 + i * 60} for i in range(6)]
        data.update(memory="They argued, then made up.", memory_upto=6)
        messenger.save_thread_data(thread, data)
        return thread

    def post(self, **body):
        return self.client.post(reverse("messenger_api"), data=json.dumps(body), content_type="application/json")

    def test_a_branch_can_keep_its_memory_and_go_back_in_time(self):
        thread = self.chat()
        then = MessengerThread.objects.get(pk=self.post(action="branch_chat", thread_id=thread.id, message_id="m2", clock="then").json()["thread"]["id"])
        d = messenger.thread_data(then)
        self.assertTrue(d.get("memory_stale"))  # what it knew back then: redone
        self.assertLess(abs(messenger.chat_now(d) - (time.time() - 86400 * 3 + 180)), 120)  # the clock is back there
        knows = MessengerThread.objects.get(pk=self.post(action="branch_chat", thread_id=thread.id, message_id="m2", memory="now").json()["thread"]["id"])
        self.assertFalse(messenger.thread_data(knows).get("memory_stale"))

    def test_export_and_import_make_a_copy(self):
        thread = self.chat()
        file = self.post(action="export_chat", thread_id=thread.id).json()["file"]
        self.assertEqual(file["format"], "narrativeai-screen-chat")
        r = self.post(action="import_chat", file=file)
        copy = MessengerThread.objects.get(pk=r.json()["thread"]["id"])
        self.assertEqual([m["text"] for m in messenger.thread_data(copy)["messages"]], [f"line {i}" for i in range(6)])
        self.assertEqual(list(copy.characters.all()), [self.mira])
        file["characters"] = [{"slug": "nope", "name": "Nobody"}]
        self.assertIn("Nobody", self.post(action="import_chat", file=file).json()["error"])
        self.assertEqual(self.post(action="import_chat", file={"x": 1}).status_code, 400)


class PersonaTests(GroupBase):
    def post(self, **body):
        return self.client.post(reverse("messenger_api"), data=json.dumps(body), content_type="application/json")

    def test_personas_played_anywhere_can_be_used_again_with_their_picture(self):
        from mainapp.models import Story
        a = messenger.create_thread(self.user, [self.mira])
        self.post(action="thread_settings", thread_id=a.id, persona={"name": "Wren", "description": "A diver."})
        Story.objects.create(author=self.user, title="Salt", persona={"mode": "story", "name": "Kit", "description": "A thief."})
        names = [p["name"] for p in self.post(action="known_personas").json()["personas"]]
        self.assertEqual(set(names), {"Wren", "Kit"})
        messenger.set_persona_photo(a, "/media/messenger/personas/w.png")
        self.post(action="thread_settings", thread_id=a.id, persona={"name": "Wren", "description": "A deep-sea diver."})
        a.refresh_from_db()
        self.assertEqual(messenger.thread_data(a)["persona"]["photo"], "/media/messenger/personas/w.png")  # kept
        b = messenger.create_thread(self.user, [self.ivo])
        self.assertEqual(self.post(action="persona_photo_use", thread_id=b.id, url="/media/x.png").status_code, 400)
        r = self.post(action="persona_photo_use", thread_id=b.id, url="/media/messenger/personas/w.png")
        self.assertEqual(r.json()["thread"]["persona"]["photo"], "/media/messenger/personas/w.png")

    def test_a_persona_picture_is_drawn_from_the_words_in_the_chats_style(self):
        a = messenger.create_thread(self.user, [self.mira])
        self.assertEqual(self.post(action="persona_picture", thread_id=a.id).status_code, 400)  # nothing written yet
        self.post(action="thread_settings", thread_id=a.id, persona={"name": "Wren", "description": "Short black hair."})
        messenger.save_char_profile(self.mira, {"art_style_notes": "soft anime"})
        with patch.object(messenger, "make_picture", return_value=(b"png", 0)) as draw, \
             patch.object(messenger, "load_character_references", return_value=[(b"x", "image/png")]), \
             patch.object(messenger.default_storage, "save", return_value="messenger/personas/p.png"):
            r = self.post(action="persona_picture", thread_id=a.id)
        prompt = draw.call_args.args[1]
        self.assertIn("Short black hair", prompt)
        self.assertIn("STYLE REFERENCE ONLY", prompt)
        self.assertIn("soft anime", prompt)
        self.assertTrue(r.json()["thread"]["persona"]["photo"].endswith("p.png"))


class WhoAnswersTests(GroupBase):
    """👥 Conversation groups: one (sometimes two) answer, picked for free by who you talked to."""

    def setUp(self):
        super().setUp()
        self.sol = Character.objects.create(author=self.user, name="Sol", slug="gc-sol", description="Barista.")
        self.chars = [self.mira, self.ivo, self.sol]

    def pick(self, *texts, reply_to=None, roll=0.9):
        import random
        msgs = [{"id": "a0", "role": "assistant", "sender_slug": "gc-ivo", "text": "sup"}]
        msgs += [{"id": f"u{i}", "role": "user", "text": t, **({"reply_to_id": reply_to} if reply_to else {})}
                 for i, t in enumerate(texts)]
        rnd = random.Random(1)
        with patch.object(rnd, "random", return_value=roll):
            return [c.name for c in messenger.pick_speakers({"messages": msgs}, self.chars, rnd)]

    def test_whoever_you_name_or_reply_to_answers(self):
        self.assertEqual(self.pick("sol, coffee later?"), ["Sol"])
        self.assertEqual(self.pick("Mira and @gc_sol come here"), ["Mira", "Sol"])
        self.assertEqual(self.pick("lol", reply_to="a0"), ["Ivo"])
        self.assertNotIn("Sol", self.pick("solid plan", roll=0.3))  # a word that starts with a name isn't the name

    def test_otherwise_mostly_the_one_you_were_talking_with(self):
        self.assertEqual(self.pick("haha true", roll=0.3), ["Ivo"])  # (0.3 < 0.65: the one you talked with)
        self.assertNotEqual(self.pick("haha true", roll=0.9), ["Ivo"])  # sometimes someone else picks it up
        self.assertEqual(len(self.pick("hey guys, who's up?")), 2)

    def test_only_the_picked_ones_write(self):
        thread = messenger.create_thread(self.user, self.chars)
        data = messenger.thread_data(thread)
        data["messages"] = [{"id": "u1", "role": "user", "text": "Sol, you there?", "ts": time.time()}]
        messenger.save_thread_data(thread, data)
        with patch("random.random", return_value=0.9), \
             patch.object(ai_client, "complete", return_value="Sol: yeah |||BUBBLE||| Mira: she's here |||BUBBLE||| Sol: what's up") as model:
            out = messenger.generate_turn(self.user, thread)
        self.assertIn("THIS TURN: Sol answers the user", str(model.call_args))
        self.assertIn("ONLY when this really pulls them in", str(model.call_args))  # joining in depends on what was said
        sol, mira = (messenger.char_profile(c)["display_name"] for c in (self.sol, self.mira))
        self.assertEqual([b["sender_name"] for b in out["bubbles"]], [sol, mira, sol])  # one may join in

    def test_at_most_one_joins_in_and_briefly(self):
        thread = messenger.create_thread(self.user, self.chars)
        data = messenger.thread_data(thread)
        data["messages"] = [{"id": "u1", "role": "user", "text": "Sol, you there?", "ts": time.time()}]
        messenger.save_thread_data(thread, data)
        reply = "Ivo: me first |||BUBBLE||| Sol: yeah |||BUBBLE||| Mira: hi |||BUBBLE||| Ivo: me too |||BUBBLE||| Mira: and |||BUBBLE||| Mira: more"
        with patch("random.random", return_value=0.9), patch.object(ai_client, "complete", return_value=reply):
            out = messenger.generate_turn(self.user, thread)
        self.assertEqual([b["text"] for b in out["bubbles"]], ["yeah", "hi", "and"])
