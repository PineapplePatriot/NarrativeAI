"""🪶 Penafora's preset changes: settings first, read first, one language, no stacking; the original kept; changes
removed one by one or all at once, settings untouched (mainapp/bulba/doctor.py)."""
import json
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import presets
from mainapp.bulba import doctor
from mainapp.models import Preset


def block(name, content, kind="prompt"):
    return presets.normalize_block({"name": name, "kind": kind, "content": content})


def read_call(name):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "r", "type": "function", "function": {
        "name": "read_block", "arguments": json.dumps({"block": name})}}]}


class PresetChangeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="presetter", password="pw12345!")
        data = presets.normalize({"blocks": [block("Style", "Write vivid, grounded prose."),
                                             block("Basics", "Write in the third person, past tense."),
                                             block("Roleplay", "Play {{char}}. Never write for {{user}}.")]})
        self.preset = Preset.objects.create(user=self.user, name="Mine", data=data, is_active=True)
        self.session = SimpleNamespace(user=self.user, messages=[], proposals=[])

    def norm(self):
        self.preset.refresh_from_db()
        return presets.normalize(self.preset.data)

    def check(self, edits, **kw):
        return doctor.check_edit(self.session, self.norm(), edits, **kw)

    def test_read_before_rewriting(self):
        edit = [{"action": "append", "block": "Style", "content": "Keep the room in the background."}]
        self.assertIn("Read “Style”", self.check(edit))
        self.session.messages.append(read_call("Style"))
        self.assertEqual(self.check(edit), "")

    def test_the_presets_language(self):
        self.assertIn("English", self.check([{"action": "remind", "content": "Менше деталей, більше почуттів."}]))

    def test_settings_first(self):
        msg = self.check([{"action": "remind", "content": "Keep replies to three paragraphs."}])
        self.assertIn("reply length", msg)
        msg = self.check([{"action": "add", "block": "Fix", "content": "Don't decide for {{user}}."}])
        self.assertIn("who writes their character", msg)
        self.assertEqual(self.check([{"action": "remind", "content": "Keep replies to three paragraphs."}],
                                    settings_checked="the length setting is per preset and they want only this one"), "")

    def apply(self, edits, title="A change"):
        p = {"kind": "preset_edit", "title": title, "summary": [title], "payload": {"preset_id": self.preset.id, "edits": edits}}
        doctor.apply(self.session, p)
        return p

    def test_one_block_of_bulbas_at_a_time(self):
        self.apply([{"action": "add", "block": "Penafora's fix", "content": "Show what {{char}} feels through what he does."}])
        self.assertIn("rewrite that", self.check([{"action": "add", "block": "Another", "content": "More warmth."}]))

    def test_the_original_is_kept_and_changes_come_out(self):
        self.apply([{"action": "append", "block": "Style", "content": "Leave the room in the background."}], "First")
        self.apply([{"action": "add", "block": "Penafora's fix", "content": "Let {{char}}'s feelings slip through."}], "Second")
        data = self.norm()
        self.assertEqual([c["title"] for c in doctor.bulba_changes(data)["changes"]], ["First", "Second"])
        self.assertTrue(doctor.bulba_changes(data)["original"])
        # their settings change after Penafora's edits: they must survive a rebuild
        data["blocks"][1]["content"] = "Write in the first person, present tense."
        new, kept, skipped = doctor.rebuild(data, {0})
        style = next(b for b in new["blocks"] if b["name"] == "Style")["content"]
        self.assertNotIn("Leave the room", style)  # the first change is out
        self.assertTrue(any(b["name"] == "Penafora's fix" for b in new["blocks"]))  # the second stays
        self.assertIn("first person", next(b for b in new["blocks"] if b["name"] == "Basics")["content"])
        self.assertEqual([e["title"] for e in kept], ["Second"])
        new, kept, _ = doctor.rebuild(data, "all")
        self.assertFalse(any(b["name"] == "Penafora's fix" for b in new["blocks"]))
        self.assertEqual(kept, [])

    def test_no_original_says_so(self):
        with self.assertRaises(ValueError):
            doctor.rebuild(self.norm(), "all")

    def test_the_presets_page_removes_one(self):
        self.apply([{"action": "add", "block": "Penafora's fix", "content": "Let {{char}}'s feelings slip through."}], "Only")
        self.client.force_login(self.user)
        page = self.client.get(reverse("presets")).content.decode()
        self.assertIn("Penafora's changes", page)
        resp = self.client.post(reverse("presets"), json.dumps({"action": "bulba_remove", "id": self.preset.id, "index": 0}),
                                content_type="application/json").json()
        self.assertEqual(resp["bulba_changes"]["changes"], [])
        self.assertFalse(any(b["name"] == "Penafora's fix" for b in self.norm()["blocks"]))
