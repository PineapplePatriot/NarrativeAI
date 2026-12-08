import time

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import desk, messenger, subtext
from mainapp.models import Character, ScreenEntry


class AlertsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="alerted", persona_name="Rowan")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="al-mira", description="Archivist.")
        self.thread = messenger.create_thread(self.user, [self.mira])
        self.client.force_login(self.user)

    def feed(self):
        r = self.client.get(reverse("screen_alerts_api"))
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_nothing_waiting(self):
        out = self.feed()
        self.assertEqual((out["now"], out["items"], out["count"], out["failed"]), ([], [], 0, []))

    def test_everything_waiting_in_one_list(self):
        now = time.time()
        data = messenger.thread_data(self.thread)
        data["messages"] = [
            {"id": "r1", "role": "system", "text": "📞 Mira is calling", "ts": now - 3 * 3600,
             "call_ring": {"slug": "al-mira", "about": "the draft", "at": now - 3 * 3600}},
            {"id": "r2", "role": "system", "text": "📞 Mira is calling", "ts": now - 30,
             "call_ring": {"slug": "al-mira", "about": "right now", "at": now - 30}},
            {"id": "old", "role": "system", "text": "📞", "ts": now - 5 * 86400, "call_ring": {"slug": "al-mira", "at": now - 5 * 86400}},
            {"id": "m1", "role": "assistant", "sender_slug": "al-mira", "text": "are you up?", "ts": now - 10},
        ]
        data["unread"] = 2
        messenger.save_thread_data(self.thread, data)
        desk.save_chat_event(self.user, self.thread, {"title": "Coffee", "at": now + 2 * 3600})
        desk.save_chat_event(self.user, self.thread, {"title": "Next week", "at": now + 7 * 86400})
        ScreenEntry.objects.create(owner=self.user, thread=self.thread, kind="mail", title="About Friday", data={"messages": [
            {"id": "l1", "sender": "Rowan", "sender_slug": "user", "body": "Hi Mira", "ts": now - 600, "read": True},
            {"id": "l2", "sender": "Mira", "sender_slug": "al-mira", "body": "Hi  Rowan,\nyes.", "ts": now - 300, "read": False}]})
        ScreenEntry.objects.create(owner=self.user, thread=self.thread, kind="mail", title="Old news", data={"messages": [
            {"id": "l3", "sender": "Mira", "sender_slug": "al-mira", "body": "Read already", "ts": now - 900, "read": True}]})
        state = subtext.load(self.user)
        subtext.note(state, "mention", {"id": "p1", "text": "@rowan look"}, "al-mira")
        subtext.note(state, "reply", {"id": "p2", "text": "seen"}, "al-mira")
        state["notes"][0]["seen"] = True
        subtext.save(self.user, state)

        out = self.feed()
        now_kinds = [(i["kind"], i.get("title")) for i in out["now"]]
        self.assertEqual(now_kinds, [("call", "Mira"), ("plan", "Coffee")])  # ringing first, then what's soon
        self.assertTrue(out["now"][0]["ringing"])
        kinds = [i["kind"] for i in out["items"]]
        self.assertEqual(sorted(kinds), ["call", "chat", "mail", "subtext"])  # the old ring and next week's plan aren't here
        chat = next(i for i in out["items"] if i["kind"] == "chat")
        self.assertEqual((chat["count"], chat["text"], chat["thread_id"]), (2, "are you up?", self.thread.id))
        mail = next(i for i in out["items"] if i["kind"] == "mail")
        self.assertEqual((mail["subject"], mail["title"], mail["text"]), ("About Friday", "Mira", "Hi Rowan, yes."))
        note = next(i for i in out["items"] if i["kind"] == "subtext")
        self.assertEqual((note["title"], note["what"], note["post"]), ("Mira", "mentioned you", "p1"))
        self.assertFalse(next(i for i in out["items"] if i["kind"] == "call")["ringing"])
        self.assertEqual(out["count"], 2 + 1 + 1 + 1 + 1)  # 2 messages, the mail, the note, two rings
        self.assertEqual([i["at"] for i in out["items"]], sorted((i["at"] for i in out["items"]), reverse=True))

    def test_answered_calls_leave(self):
        now = time.time()
        data = messenger.thread_data(self.thread)
        data["messages"] = [{"id": "r1", "role": "system", "text": "📞", "ts": now - 120, "call_ring": {"slug": "al-mira", "at": now - 120}}]
        messenger.save_thread_data(self.thread, data)
        self.assertEqual(len(self.feed()["now"]), 1)
        ScreenEntry.objects.create(owner=self.user, thread=self.thread, kind="call", title="hi", data={"slug": "al-mira", "incoming": True})
        out = self.feed()
        self.assertEqual((out["now"], out["items"]), ([], []))

    def test_one_app_failing_keeps_the_rest(self):
        from unittest.mock import patch
        data = messenger.thread_data(self.thread)
        data["messages"] = [{"id": "m1", "role": "assistant", "sender_slug": "al-mira", "text": "hi", "ts": time.time()}]
        data["unread"] = 1
        messenger.save_thread_data(self.thread, data)
        with patch("mainapp.subtext.load", side_effect=RuntimeError("boom")):
            out = self.feed()
        self.assertEqual(out["failed"], ["subtext"])
        self.assertEqual([i["kind"] for i in out["items"]], ["chat"])

    def test_private_and_get_only(self):
        self.assertEqual(self.client.post(reverse("screen_alerts_api")).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("screen_alerts_api")).status_code, 302)
