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

    def hold(self, seen=False, minutes=2):
        """Make them leave the message: random() 0.0 says yes to the hold, then seen/busy."""
        rolls = iter([0.0, 0.1 if seen else 0.9])
        with patch("random.random", side_effect=lambda: next(rolls)), patch("random.choices", return_value=[minutes]), \
             patch.object(ai_client, "complete") as model:
            out = messenger.generate_turn(self.user, self.thread)
        self.thread.refresh_from_db()
        return out, model

    def say(self, text, mid):
        data = messenger.thread_data(self.thread)
        data["messages"].append({"id": mid, "role": "user", "text": text, "ts": time.time()})
        messenger.save_thread_data(self.thread, data)

    def due_now(self):
        data = messenger.thread_data(self.thread)
        data["pending"]["at"] = time.time() - 1
        messenger.save_thread_data(self.thread, data)

    def test_left_on_read_writes_nothing_until_its_due(self):
        out, model = self.hold(minutes=2)
        model.assert_not_called()  # wait first, write after
        self.assertGreater(out["later"], 100)
        data = messenger.thread_data(self.thread)
        self.assertEqual([m["role"] for m in data["messages"]], ["user"])
        self.assertFalse(messenger.waiting_seen(data))  # busy: not read yet
        self.assertEqual(messenger.presence(data)["state"], "busy")
        out, model = self.hold(seen=True)  # (already waiting: nothing new, nothing written)
        model.assert_not_called()

    def test_when_due_the_reply_answers_everything_sent_meanwhile(self):
        self.hold(seen=True)
        self.say("hello??", "u2")
        with patch("random.random", return_value=0.99):  # not cut short
            messenger.generate_turn(self.user, self.thread)
        self.due_now()
        with patch.object(ai_client, "complete", return_value="[LATER: petty] ok ok, yes, tonight works") as model:
            out = messenger.generate_turn(self.user, self.thread)
        self.assertIn("answer ALL of it", str(model.call_args))
        self.assertIn("hello??", str(model.call_args))  # written from the chat as it is now
        data = messenger.thread_data(self.thread)
        self.assertIsNone(data["pending"])
        self.assertEqual(out["bubbles"][-1]["text"], "ok ok, yes, tonight works")
        self.assertEqual(data["messages"][-1]["late_reason"], "petty")
        self.assertEqual(messenger.waiting_reply(data), 0)

    def test_texting_again_can_cut_the_wait_short(self):
        self.hold(minutes=5)
        self.say("are you ignoring me??", "u2")
        with patch("random.random", return_value=0.1), patch.object(ai_client, "complete") as model:
            out = messenger.generate_turn(self.user, self.thread)
        model.assert_not_called()
        self.assertLessEqual(out["later"], 41)
        self.assertTrue(messenger.thread_data(self.thread)["pending"]["cut"])
        with patch("random.random", return_value=0.0):  # the same message doesn't roll twice
            self.assertFalse(messenger.cut_short(messenger.thread_data(self.thread), [self.mira]))

    def test_the_background_poll_writes_it_once(self):
        self.hold()
        with patch.object(ai_client, "complete") as model:
            messenger.generate_turn(self.user, self.thread, due_only=True)  # not due yet
        model.assert_not_called()
        self.due_now()
        data = messenger.thread_data(self.thread)
        data["pending"]["writing"] = time.time()  # the open page is writing it right now
        messenger.save_thread_data(self.thread, data)
        with patch.object(ai_client, "complete") as model:
            messenger.generate_turn(self.user, self.thread, due_only=True)
        model.assert_not_called()
        data["pending"]["writing"] = 0
        messenger.save_thread_data(self.thread, data)
        with patch.object(ai_client, "complete", return_value="back. yes, tonight") as model:
            messenger.generate_turn(self.user, self.thread, due_only=True)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(messenger.thread_data(self.thread)["unread"], 1)

    def test_a_failed_write_is_tried_again(self):
        self.hold()
        self.due_now()
        with patch.object(ai_client, "complete", side_effect=ai_client.AIError("down")):
            with self.assertRaises(ai_client.AIError):
                messenger.generate_turn(self.user, self.thread)
        self.thread.refresh_from_db()
        self.assertEqual(messenger.thread_data(self.thread)["pending"]["writing"], 0)

    def test_a_message_sent_while_a_reply_is_written_isnt_lost(self):
        from mainapp.models import MessengerThread
        def model(*a, **k):  # the user texts again while the model writes (once)
            other = MessengerThread.objects.get(pk=self.thread.pk)
            d = messenger.thread_data(other)
            if not any(m.get("id") == "u9" for m in d["messages"]):
                d["messages"].append({"id": "u9", "role": "user", "text": "also, bring snacks", "ts": time.time()})
                messenger.save_thread_data(other, d)
            return "yes, tonight"
        with patch("random.random", return_value=0.99), patch.object(ai_client, "complete", side_effect=model):
            messenger.generate_turn(self.user, self.thread)
        self.thread.refresh_from_db()
        texts = [m.get("text") for m in messenger.thread_data(self.thread)["messages"]]
        self.assertEqual(texts, ["are you free tonight?", "also, bring snacks", "yes, tonight"])  # rewritten to answer it too

    def test_a_new_chat_doesnt_answer_the_old_chats_unanswered_message(self):
        new = messenger.new_chat_like(self.user, self.thread)
        block = messenger.linked_block(self.user, new, messenger.thread_data(new))
        self.assertIn("still unanswered in that chat", block)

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
