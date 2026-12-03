import random
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from mainapp import ai_client, messenger
from mainapp.models import Character
from users.models import ConnectionProfile


class LeaveOnReadTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="reader", persona_name="Rowan")
        ConnectionProfile.objects.create(user=self.user, name="Main OR", provider=ConnectionProfile.PROVIDER_OPENROUTER,
                                         api_key="sk-or-test-key", model="openai/gpt-4o-mini")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="lor-mira", description="Archivist.")
        self.thread = messenger.create_thread(self.user, [self.mira])
        data = messenger.thread_data(self.thread)
        data["leave_on_read"] = True
        data["messages"] = [{"id": "u1", "role": "user", "text": "are you free tonight?", "ts": time.time() - 10}]
        messenger.save_thread_data(self.thread, data)

    def turn(self, reply, hold=True):
        with patch.object(ai_client, "complete", return_value=reply) as model, \
             patch.object(random.Random, "random", return_value=0.0 if hold else 0.99):
            out = messenger.generate_turn(self.user, self.thread)
        self.thread.refresh_from_db()
        return out, model

    def test_the_app_picks_the_wait_and_busy_means_unread(self):
        with patch("random.random", return_value=0.0), patch("random.choices", return_value=[2]):
            with patch.object(ai_client, "complete", return_value="[LATER: 5, at work] sorry, shift ran long"):
                out = messenger.generate_turn(self.user, self.thread)
        self.assertEqual(out["later"], 120)  # not the model's 5
        data = messenger.thread_data(self.thread)
        self.assertFalse(messenger.waiting_seen(data))  # busy: not read yet
        data["messages"][-1]["late_reason"] = "petty"
        self.assertTrue(messenger.waiting_seen(data))

    def test_a_new_message_while_waiting_rewrites_the_reply_and_brings_it_closer(self):
        with patch("random.random", return_value=0.0), patch("random.choices", return_value=[3]):
            with patch.object(ai_client, "complete", return_value="[LATER: petty] maybe"):
                messenger.generate_turn(self.user, self.thread)
        first_at = messenger.thread_data(self.thread)["messages"][-1]["deliver_at"]
        data = messenger.thread_data(self.thread)
        data["messages"].append({"id": "u2", "role": "user", "text": "hello??", "ts": time.time()})
        messenger.save_thread_data(self.thread, data)
        with patch.object(ai_client, "complete", return_value="[LATER: petty] ok ok, yes, tonight works") as model:
            out = messenger.generate_turn(self.user, self.thread)
        self.assertIn("Answer ALL of it", str(model.call_args))
        texts = [m["text"] for m in messenger.thread_data(self.thread)["messages"] if m.get("role") == "assistant"]
        self.assertEqual(texts[-1], "ok ok, yes, tonight works")
        self.assertNotIn("maybe", texts)  # the stale reply is gone
        self.assertIn("texted again 1 time", str(model.call_args))  # 📳 they know they were double-texted
        left_before = first_at - time.time()
        new_at = messenger.thread_data(self.thread)["messages"][-1]["deliver_at"]
        self.assertAlmostEqual(new_at - time.time(), max(messenger.NUDGE_MIN, left_before * messenger.NUDGE_CUT), delta=3)
        self.assertGreater(out["later"], 0)

    def test_a_message_sent_while_they_write_is_answered_and_kept(self):
        """✉️ Texted again while the reply was being written: the reply is written again with it, and saving keeps it."""
        from mainapp.models import MessengerThread
        calls = []

        def model(*a, **k):
            calls.append(a)
            if len(calls) == 1:  # while the first reply is being written, another message lands
                t = MessengerThread.objects.get(pk=self.thread.pk)
                d = t.data
                d["messages"].append({"id": "mid", "role": "user", "text": "also, bring cake", "ts": time.time()})
                t.data = d
                t.save()
                return "sure"
            return "sure, and cake"
        with patch("random.random", return_value=0.99), patch.object(ai_client, "complete", side_effect=model):
            messenger.generate_turn(self.user, self.thread)
        self.assertEqual(len(calls), 2)
        self.assertIn("bring cake", str(calls[1]))
        msgs = messenger.thread_data(MessengerThread.objects.get(pk=self.thread.pk))["messages"]
        self.assertIn("mid", [m.get("id") for m in msgs])
        self.assertEqual([m["text"] for m in msgs if m.get("role") == "assistant"][-1], "sure, and cake")

    def test_nothing_new_means_no_second_reply(self):
        with patch("random.random", return_value=0.0):
            with patch.object(ai_client, "complete", return_value="[LATER: busy] later"):
                messenger.generate_turn(self.user, self.thread)
        with patch.object(ai_client, "complete") as model:
            out = messenger.generate_turn(self.user, self.thread)
        model.assert_not_called()
        self.assertGreater(out["later"], 0)

    def test_a_new_chat_doesnt_answer_the_old_chats_unanswered_message(self):
        new = messenger.new_chat_like(self.user, self.thread)
        block = messenger.linked_block(self.user, new, messenger.thread_data(new))
        self.assertIn("still unanswered in that chat", block)
