import json
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import ai_client, messenger
from mainapp.models import Character, MessengerThread
from users.models import ConnectionProfile


class GroupChatTests(TestCase):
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
