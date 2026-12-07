import json
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from mainapp import ai_client, mail, messenger
from mainapp.models import Character, ScreenEntry
from users.models import ConnectionProfile

LETTER = json.dumps({"subject": "about last night", "body": "Rowan,\n\nI owe you a proper explanation.\n\nM.",
                     "attachments": [{"kind": "file", "name": "list.txt", "content": "1. sorry\n2. coffee"},
                                     {"kind": "photo", "prompt": "No people: the café table"}]})


class MailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username="writer", persona_name="Rowan")
        ConnectionProfile.objects.create(user=self.user, name="Main OR", provider=ConnectionProfile.PROVIDER_OPENROUTER,
                                         api_key="sk-or-test-key", model="openai/gpt-4o-mini")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="ml-mira", description="Archivist.")
        self.thread = messenger.create_thread(self.user, [self.mira])
        data = messenger.thread_data(self.thread)
        data["messages"] = [{"id": "a1", "role": "assistant", "text": "we need to talk", "ts": time.time() - 60}]
        messenger.save_thread_data(self.thread, data)
        self.client.force_login(self.user)

    def api(self, **body):
        return self.client.post(reverse("screen_mail_api"), data=json.dumps(body), content_type="application/json")

    def compose(self, **extra):
        return self.api(action="compose", thread_id=self.thread.id, to=[self.mira.slug], subject="Last night",
                        body="Can you explain what happened?", **extra)

    def test_a_letter_gets_its_answer_later_written_when_due(self):
        out = self.compose().json()
        conv = out["mail"][0]
        self.assertEqual(conv["subject"], "Last night")
        self.assertEqual([m["sender_slug"] for m in conv["letters"]], ["user"])
        self.assertEqual(conv["writing"], ["Mira"])  # ✍️ she'll answer, later
        entry = ScreenEntry.objects.get(pk=conv["id"])
        self.assertGreater(entry.data["pending"][0]["at"], time.time() + 60)
        with patch.object(ai_client, "complete") as model:
            self.assertEqual(mail.deliver_due(self.user), 0)  # not due yet: no model call
        model.assert_not_called()
        entry.data["pending"][0]["at"] = time.time() - 1
        entry.save()
        with patch.object(ai_client, "complete", return_value=LETTER) as model:
            self.assertEqual(mail.deliver_due(self.user), 1)
        prompt = json.dumps(model.call_args.args[2])
        self.assertIn("Can you explain what happened?", prompt)
        self.assertIn("MAIL, NOT TEXTING", prompt)
        entry.refresh_from_db()
        reply = mail.letters(entry)[-1]
        self.assertEqual(reply["sender_slug"], self.mira.slug)
        self.assertFalse(reply["read"])
        self.assertEqual([a["kind"] for a in reply["attachments"]], ["file", "photo"])
        self.assertEqual(entry.data["pending"], [])
        self.assertEqual(mail.unread_count(self.user), 1)
        self.thread.refresh_from_db()
        notice = messenger.thread_data(self.thread)["messages"][-1]
        self.assertIn("emailed you", notice["text"])  # 📧 the chat shows it
        self.assertEqual(notice["mail_id"], entry.pk)
        self.api(action="read", id=entry.pk)
        self.assertEqual(mail.unread_count(self.user), 0)
        self.assertIn("I owe you a proper explanation", mail.chat_block(self.thread))  # the chat remembers

    def test_reply_now_and_attachments(self):
        doc = ScreenEntry.objects.create(owner=self.user, thread=self.thread, kind="document", title="Plan", body="Step one.")
        conv = self.compose(attachments=[{"kind": "doc", "id": doc.pk}, {"kind": "photo", "url": "/media/x.png", "caption": "me"}],
                            ask_reply=False).json()["mail"][0]
        atts = conv["letters"][0]["attachments"]
        self.assertEqual(atts[0], {"kind": "file", "name": "Plan.txt", "content": "Step one."})
        self.assertEqual(atts[1]["url"], "/media/x.png")
        self.assertEqual(conv["writing"], [])
        self.assertEqual(self.compose(attachments=[{"kind": "photo", "url": "javascript:alert(1)"}]).status_code, 400)
        with patch.object(ai_client, "complete", return_value=LETTER) as model:
            out = self.api(action="reply_now", id=conv["id"]).json()
        self.assertIn("Step one.", json.dumps(model.call_args.args[2]))  # she read the attachment
        letters = out["mail"][0]["letters"]
        self.assertEqual(letters[-1]["sender"], "Mira")
        self.assertTrue(letters[-1]["read"])  # opened as it came
        with patch.object(messenger, "generate_messenger_photo", return_value=("/media/cafe.png", 0)) as draw:
            out = self.api(action="draw", id=conv["id"], letter=letters[-1]["id"], index=1).json()
        self.assertEqual(draw.call_args.args[2], "No people: the café table")
        self.assertEqual(out["mail"][0]["letters"][-1]["attachments"][1]["url"], "/media/cafe.png")
        r = self.api(action="forward", id=conv["id"])
        self.assertTrue(r.json()["forwarded"])
        self.thread.refresh_from_db()
        self.assertIn("Forwarded email", messenger.thread_data(self.thread)["messages"][-1]["text"])

    def test_an_email_promised_in_the_chat_arrives(self):
        with patch.object(ai_client, "complete", return_value="sending the details now [EMAIL: Saturday plan | the trains and the address]"):
            messenger.generate_turn(self.user, self.thread)
        entry = ScreenEntry.objects.get(owner=self.user, kind="mail")
        self.assertEqual(entry.title, "Saturday plan")
        self.assertLess(entry.data["pending"][0]["at"], time.time() + 26 * 60)
        texts = [m.get("text") for m in messenger.thread_data(self.thread)["messages"]]
        self.assertIn("sending the details now", texts)
        self.assertEqual(self.client.get(reverse("screen_mail_api")).json()["mail"][0]["writing"], ["Mira"])
        entry.data["pending"][0]["at"] = 0
        entry.save()
        with patch.object(ai_client, "complete", return_value=LETTER) as model:
            mail.deliver_due(self.user)
        self.assertIn("the trains and the address", json.dumps(model.call_args.args[2]))

    def test_on_its_own_only_where_the_chat_said_yes_and_within_the_cap(self):
        def busy_chat():
            data = messenger.thread_data(self.thread)
            data["messages"] = [{"id": f"m{i}", "role": "user" if i % 2 else "assistant", "text": f"line {i}",
                                 "ts": time.time() - 3600 + i} for i in range(10)]
            messenger.save_thread_data(self.thread, data)
            self.thread.refresh_from_db()
        busy_chat()
        with patch.object(ai_client, "complete") as model:
            self.assertIsNone(mail.live_tick(self.user, [self.thread]))
        model.assert_not_called()  # the chat never said yes
        self.thread.data = {**self.thread.data, "mail_live": True, "mail_mark": 0}
        self.thread.save()
        answer = json.dumps({"send": True, "from": self.mira.slug, "subject": "I'm sorry", "body": "I should have said it in person."})
        with patch.object(ai_client, "complete", return_value=answer):
            entry = mail.live_tick(self.user, [self.thread])
        self.assertEqual(entry.title, "I'm sorry")
        self.thread.refresh_from_db()
        self.assertEqual(self.thread.data["mail_mark"], 10)
        self.assertTrue(messenger.thread_data(self.thread)["mail_live"])  # kept through the chat's own saves
        with patch.object(ai_client, "complete") as model:
            self.assertIsNone(mail.live_tick(self.user, [self.thread]))  # nothing new since
        model.assert_not_called()
        with patch.object(ai_client, "complete", return_value=json.dumps({"send": False})):
            cache.clear()
            self.thread.data = {**self.thread.data, "mail_mark": 0}
            self.thread.save()
            self.assertIsNone(mail.live_tick(self.user, [self.thread]))  # the model said no
        mail._spend(self.user)
        self.assertEqual(mail.today_count(self.user), 2)
        with patch.object(ai_client, "complete") as model:
            cache.clear()
            self.thread.data = {**self.thread.data, "mail_mark": 0}
            self.thread.save()
            self.assertIsNone(mail.live_tick(self.user, [self.thread]))  # the daily cap
        model.assert_not_called()

    def test_live_toggle_and_write_for_me(self):
        self.api(action="live", thread_id=self.thread.id, on=True)
        self.thread.refresh_from_db()
        self.assertTrue(self.thread.data["mail_live"])
        self.assertEqual(self.thread.data["mail_mark"], 1)  # counted from now
        self.assertTrue(self.client.get(reverse("screen_mail_api")).json()["chats"][0]["live"])
        with patch.object(messenger, "ask_json", return_value={"subject": "Sorry", "body": "Dear Mira, ..."}) as ask:
            out = self.api(action="write_for_me", thread_id=self.thread.id, hint="say sorry but keep my pride").json()
        self.assertEqual(out["body"], "Dear Mira, ...")
        self.assertIn("keep my pride", ask.call_args.args[1])

    def test_old_letters_still_read(self):
        entry = ScreenEntry.objects.create(owner=self.user, thread=self.thread, kind="mail", title="Old",
                                           data={"messages": [{"sender": "Mira", "sender_slug": self.mira.slug, "body": "hi", "at": "x"}]})
        conv = self.client.get(reverse("screen_mail_api")).json()["mail"][0]
        self.assertEqual(conv["id"], entry.pk)
        self.assertEqual(conv["letters"][0]["id"], "old0")
        self.assertEqual(conv["unread"], 0)
