import json
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from mainapp import ai_client, calls, desk, messenger
from mainapp.models import Character, ScreenDocumentProposal, ScreenEntry
from users.models import ConnectionProfile


class DeskBase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username="desker", persona_name="Rowan")
        ConnectionProfile.objects.create(user=self.user, name="Main OR", provider=ConnectionProfile.PROVIDER_OPENROUTER,
                                         api_key="sk-or-test-key", model="openai/gpt-4o-mini")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="dk-mira", description="Archivist.")
        self.thread = messenger.create_thread(self.user, [self.mira])
        data = messenger.thread_data(self.thread)
        data["messages"] = [{"id": "a1", "role": "assistant", "text": "hi", "ts": time.time() - 60},
                            {"id": "f1", "role": "assistant", "text": "", "ts": time.time() - 30,
                             "file": {"name": "plan.txt", "content": "Step one.\nStep two."}}]
        messenger.save_thread_data(self.thread, data)
        self.thread.refresh_from_db()
        self.client.force_login(self.user)

    def desk(self, **body):
        return self.client.post(reverse("screen_desk_api"), data=json.dumps({"thread_id": self.thread.id, **body}),
                                content_type="application/json")

    def call(self, **body):
        return self.client.post(reverse("screen_calls_api"), data=json.dumps(body), content_type="application/json")


class CalendarTests(DeskBase):
    def test_chat_events_and_plans_in_one_calendar(self):
        at = time.time() + 3600
        e = self.desk(action="event_save", title="Coffee", at=at, notes="the café", call=True).json()["event"]
        self.assertTrue(e["call"])
        got = self.client.get(reverse("screen_desk_api"), {"what": "calendar"}).json()["events"]
        self.assertEqual([(x["source"], x["title"]) for x in got], [("chat", "Coffee")])
        self.assertAlmostEqual(got[0]["at"], at, delta=1)
        self.assertEqual(got[0]["with"], ["Mira"])
        out = self.desk(action="event_to_plan", id=e["id"]).json()
        plan = ScreenEntry.objects.get(pk=out["plan"])
        self.assertTrue(plan.data["call"])
        self.assertEqual([x["source"] for x in out["events"]], ["plan"])  # moved, not doubled
        self.assertAlmostEqual(out["events"][0]["at"], at, delta=60)

    def test_done_delete_and_errors(self):
        e = self.desk(action="event_save", title="Call mum", at=time.time() + 60).json()["event"]
        self.assertTrue(self.desk(action="event_done", id=e["id"]).json()["events"][0]["done"])
        self.assertEqual(self.desk(action="event_delete", id=e["id"]).json()["events"], [])
        self.assertEqual(self.desk(action="event_save", title="", at=1).status_code, 400)
        self.assertEqual(self.desk(action="event_done", id="nope").status_code, 400)
        r = self.client.post(reverse("screen_desk_api"), data=json.dumps({"thread_id": 99999, "action": "event_done"}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 404)

    def test_a_due_call_rings_without_a_model_call(self):
        data = messenger.thread_data(self.thread)
        data["events"] = [{"id": "c1", "title": "Call: the plan", "when": "now", "at": messenger.chat_now(data) - 5,
                           "call": True, "by": "Mira"}]
        messenger.save_thread_data(self.thread, data)
        with patch.object(ai_client, "complete") as model:
            self.assertEqual(messenger.send_reminders(self.user, self.thread), 1)
        model.assert_not_called()
        msg = messenger.thread_data(self.thread)["messages"][-1]
        self.assertEqual(msg["call_ring"]["slug"], self.mira.slug)
        self.assertIn("is calling", msg["text"])

    def test_the_call_tag_puts_a_call_on_the_calendar(self):
        with patch.object(ai_client, "complete", return_value="I'll ring you [CALL: in 10 minutes | the trip]"):
            messenger.generate_turn(self.user, self.thread)
        self.thread.refresh_from_db()
        ev = messenger.thread_data(self.thread)["events"]
        self.assertTrue(ev and ev[-1]["call"])
        self.assertIn("the trip", ev[-1]["title"])
        texts = [m.get("text") or "" for m in messenger.thread_data(self.thread)["messages"]]
        self.assertFalse(any("[CALL" in t for t in texts))


class DriveTests(DeskBase):
    def test_chat_files_import_once(self):
        got = self.client.get(reverse("screen_desk_api"), {"what": "files", "thread_id": self.thread.id}).json()
        self.assertEqual([f["name"] for f in got["chat_files"]], ["plan.txt"])
        out = self.desk(action="import_file", message_id="f1").json()
        doc = ScreenEntry.objects.get(pk=out["document"])
        self.assertEqual(doc.body, "Step one.\nStep two.")
        self.assertEqual(out["chat_files"][0]["doc"], doc.pk)
        self.assertEqual(self.desk(action="import_file", message_id="f1").json()["document"], doc.pk)
        self.assertEqual(self.desk(action="import_file", message_id="zz").status_code, 400)

    def test_mail_attachments_show_and_open(self):
        ScreenEntry.objects.create(owner=self.user, thread=self.thread, kind="mail", title="The invoice", data={"messages": [
            {"id": "a", "sender": "You", "sender_slug": "user", "body": "Here.", "ts": 100,
             "attachments": [{"kind": "file", "name": "notes.txt", "content": "Line one."}]},
            {"id": "b", "sender": "Mira", "sender_slug": self.mira.slug, "body": "Look.", "ts": 200,
             "attachments": [{"kind": "photo", "prompt": "a printed invoice"}]}]})
        got = self.client.get(reverse("screen_desk_api"), {"what": "files", "thread_id": self.thread.id}).json()
        self.assertEqual([(f["kind"], f["sender"], f["subject"]) for f in got["mail_files"]],
                         [("photo", "Mira", "The invoice"), ("file", "user", "The invoice")])
        self.assertEqual(got["mail_files"][0]["url"], "")
        fid = got["mail_files"][1]["message_id"]
        out = self.desk(action="import_file", message_id=fid).json()
        doc = ScreenEntry.objects.get(pk=out["document"])
        self.assertEqual((doc.title, doc.body), ("notes", "Line one."))
        self.assertEqual(out["mail_files"][1]["doc"], doc.pk)
        self.assertEqual(self.desk(action="import_file", message_id=got["mail_files"][0]["message_id"]).status_code, 400)


REPLY = lambda say, **kw: json.dumps({"say": say, **kw})  # noqa: E731


class CallTests(DeskBase):
    def test_a_call_with_a_shared_document(self):
        doc = ScreenEntry.objects.create(owner=self.user, thread=self.thread, kind="document", title="Speech", body="Hello all.\nThanks.")
        with patch.object(ai_client, "complete", return_value=REPLY("hey, you called?")):
            c = self.call(action="start", thread_id=self.thread.id, about="the speech", doc=doc.pk).json()["call"]
        self.assertEqual(c["status"], "live")
        self.assertEqual(c["lines"][0]["text"], "hey, you called?")
        edits = [{"find": "Thanks.", "replace": "Thank you, truly."}]
        with patch.object(ai_client, "complete", return_value=REPLY("let me fix the ending…", edits=edits)) as model:
            out = self.call(action="turn", id=c["id"], text="can you fix the end?", doc_body="Hello everyone.\nThanks.").json()
        prompt = json.dumps(model.call_args.args[2])
        self.assertIn("VOICE CALL", prompt)
        self.assertIn("Hello everyone.", prompt)  # she sees what you typed on the shared screen
        doc.refresh_from_db()
        self.assertEqual(doc.body, "Hello everyone.\nThanks.")
        self.assertEqual(out["proposal"]["after"] if "after" in out["proposal"] else
                         ScreenDocumentProposal.objects.get().after, "Hello everyone.\nThank you, truly.")
        self.assertEqual(out["call"]["turns_left"], calls.TURNS - 1)
        self.call(action="end", id=c["id"])
        self.thread.refresh_from_db()
        log = messenger.thread_data(self.thread)["messages"][-1]
        self.assertEqual(log["call_log"]["id"], c["id"])
        self.assertIn("can you fix the end?", log["file"]["content"])
        self.assertIn("can you fix the end?", calls.chat_block(self.thread))
        self.assertEqual(self.call(action="turn", id=c["id"], text="hello?").status_code, 400)  # it ended

    def test_calls_are_short_and_one_at_a_time(self):
        with patch.object(ai_client, "complete", return_value=REPLY("hi")):
            first = self.call(action="start", thread_id=self.thread.id).json()["call"]
            second = self.call(action="start", thread_id=self.thread.id, incoming=True, about="news").json()["call"]
        self.assertEqual(ScreenEntry.objects.get(pk=first["id"]).data["status"], "ended")
        entry = ScreenEntry.objects.get(pk=second["id"])
        entry.data["lines"] += [{"who": "user", "text": f"t{i}", "ts": 0} for i in range(calls.TURNS - 1)]
        entry.save()
        with patch.object(ai_client, "complete", return_value=REPLY("gotta go, bye")) as model:
            out = self.call(action="turn", id=entry.pk, text="last one").json()
        self.assertIn("hang up now", json.dumps(model.call_args.args[2]))
        self.assertEqual(out["call"]["status"], "ended")

    def test_decline_and_hangup_by_them(self):
        self.assertTrue(self.call(action="decline", thread_id=self.thread.id, slug=self.mira.slug).json()["declined"])
        self.assertIn("declined", messenger.thread_data(type(self.thread).objects.get(pk=self.thread.pk))["messages"][-1]["text"])
        with patch.object(ai_client, "complete", return_value=REPLY("hi")):
            c = self.call(action="start", thread_id=self.thread.id).json()["call"]
        with patch.object(ai_client, "complete", return_value=REPLY("ok bye!", end=True)):
            self.assertEqual(self.call(action="turn", id=c["id"], text="bye").json()["call"]["status"], "ended")
        hist = self.client.get(reverse("screen_desk_api"), {"what": "calls", "thread_id": self.thread.id}).json()["calls"]
        self.assertEqual(hist[0]["id"], c["id"])
