"""Penafora's history in a shape and size every provider takes, and one retry when a provider turns it away."""
import json
from unittest import mock

from django.test import SimpleTestCase

from mainapp import tests as base
from mainapp.bulba import agent


def call(cid):
    return {"id": cid, "type": "function", "function": {"name": "x", "arguments": "{}"}}


class TidyTests(SimpleTestCase):
    def test_two_user_messages_become_one(self):
        out = agent._tidy([{"role": "user", "content": "a"}, {"role": "user", "content": "b"},
                           {"role": "assistant", "content": "ok"}])
        self.assertEqual(out, [{"role": "user", "content": "a\n\nb"}, {"role": "assistant", "content": "ok"}])

    def test_empty_turns_and_lost_tool_results_go(self):
        out = agent._tidy([{"role": "user", "content": "a"}, {"role": "assistant", "content": ""},
                           {"role": "tool", "tool_call_id": "zz", "content": "orphan"},
                           {"role": "assistant", "content": "", "tool_calls": [call("c1")]},
                           {"role": "tool", "tool_call_id": "c1", "content": "kept"}])
        self.assertEqual([m.get("content") for m in out], ["a", "", "kept"])

    def test_size_budget_and_clipped_old_tool_results(self):
        msgs = []
        for i in range(10):
            msgs += [{"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": "", "tool_calls": [call(f"c{i}")]},
                     {"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 20000}, {"role": "assistant", "content": "ok"}]
        out = agent._trimmed(msgs, clip=1000)
        self.assertEqual(out[0]["role"], "user")
        self.assertLessEqual(sum(len(str(m.get("content") or "")) for m in out), agent.HISTORY_CHARS)
        self.assertEqual(len(out[-2]["content"]), 20000)  # the newest result whole
        self.assertTrue(all(len(m["content"]) < 1100 for m in out[:-2] if m["role"] == "tool"))
        short = agent._trimmed(msgs, limit=16, chars=30000, clip=1500)
        self.assertLessEqual(sum(len(str(m.get("content") or "")) for m in short), 30000)


class BrokenCallTests(SimpleTestCase):
    def test_broken_arguments_are_repaired(self):
        bad = {"id": "c1", "type": "function", "function": {"name": "propose_character", "arguments": '{"name": "Mura'}}
        out = agent._tidy([{"role": "user", "content": "a"}, {"role": "assistant", "content": "", "tool_calls": [bad]},
                           {"role": "tool", "tool_call_id": "c1", "content": "bad arguments"}])
        self.assertEqual(out[1]["tool_calls"][0]["function"]["arguments"], "{}")
        self.assertEqual(out[2]["content"], "bad arguments")  # its answer stays paired

    def test_a_missing_id_or_type(self):
        out = agent._clean_calls([{"function": {"name": "x", "arguments": "[1]"}}])
        self.assertEqual(out, [{"id": "call_0", "type": "function", "function": {"name": "x", "arguments": "{}"}}])


class RetryTests(base.BulbaTests):
    def test_a_turned_away_request_is_tried_once_more_short(self):
        sizes, n = [], {"i": 0}

        def post(url, headers=None, json=None, timeout=None, **kw):
            resp = mock.Mock(status_code=200)
            if "tools" in json:
                sizes.append(len(json["messages"]))
                n["i"] += 1
                if n["i"] == 1:
                    resp.status_code = 400
                    resp.text = '{"error":{"message":"Provider returned error (Xiaomi): Invalid request parameters"}}'
                    resp.json.return_value = {"error": {"message": "Provider returned error (Xiaomi): Invalid request parameters"}}
                    return resp
                resp.json.return_value = {"choices": [{"message": {"role": "assistant", "content": "Here I am."}}],
                                          "usage": {"cost": 0.01}}
                return resp
            resp.json.return_value = {"choices": [{"message": {"content": "x"}}]}
            return resp
        from django.urls import reverse
        with mock.patch("mainapp.ai_client.requests.post", side_effect=post):
            data = self.client.post(reverse("bulba_api"), json.dumps({"action": "say", "text": "hi"}),
                                    content_type="application/json").json()
        self.assertEqual(n["i"], 2)
        self.assertTrue(any(e.get("text") == "Here I am." for e in data["events"]))


class EmptyAnswerTests(base.BulbaTests):
    def test_an_empty_answer_is_asked_again_without_thinking(self):
        self.script = [("", []), ("Here, properly.", [])]
        data = self.api(action="say", text="hi").json()
        self.assertEqual(len(self.bulba_calls), 2)
        self.assertEqual(self.bulba_calls[1].get("reasoning"), {"enabled": False})
        self.assertTrue(any(e.get("text") == "Here, properly." for e in data["events"]))

    def test_empty_twice_shows_a_note_with_try_again(self):
        self.script = [("", []), ("", [])]
        data = self.api(action="say", text="hi").json()
        self.assertTrue(any(e["type"] == "error" and "came back empty" in e["text"] for e in data["events"]))
        from mainapp.models import BulbaSession
        from mainapp.bulba import agent
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        self.assertIsNotNone(agent.failed_tail(session))  # so the page offers Try again


for _name in [n for n in vars(base.BulbaTests) if n.startswith("test_")]:
    setattr(RetryTests, _name, None)
    setattr(EmptyAnswerTests, _name, None)
