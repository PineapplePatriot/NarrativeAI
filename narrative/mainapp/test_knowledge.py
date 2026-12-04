"""🔐 Who knows what (mainapp/knowledge.py, wired into story_memory): secrets reach the prompt only as the
knowledge of someone here; the user's own secrets stay out; witnesses must have been there; lies are beliefs;
presence; deletes rewind; corrections in plain words (the panel and in-chat Bulba)."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import chats, knowledge as K, story_memory as M
from mainapp.models import Character


def fact(text, holders, **kw):
    return K.clean_fact({"text": text, "holders": holders, **kw})


class KnowledgeTests(TestCase):
    def test_older_facts_are_read_as_holders(self):
        f = K.clean_fact({"text": "The ledger is forged.", "known_by": ["Vex"], "hidden_from": ["Mara"],
                          "believed_by": [{"who": "Mara", "belief": "The ledger is genuine."}]})
        self.assertEqual([(h["who"], h["state"]) for h in f["holders"]], [("Vex", "knows"), ("Mara", "believes")])
        self.assertEqual(f["hidden_from"], ["Mara"])

    def test_only_what_people_here_hold_and_never_the_users_own(self):
        facts = [
            fact("Ana stole the key.", [{"who": "Ana", "state": "hiding", "hiding_from": ["Mara"]}]),  # the user's secret
            fact("Vex forged the ledger.", [{"who": "Vex", "state": "hiding", "hiding_from": ["Mara"]},
                                            {"who": "Mara", "state": "believes", "belief": "The ledger is genuine."}]),
            fact("Ilya is the heir.", [{"who": "Ilya", "state": "knows"}]),  # Ilya is away
            fact("The bridge is out.", [{"who": "Mara", "state": "knows"}, {"who": "Vex", "state": "knows"}]),
            fact("The war ended in spring.", [], common=True),
        ]
        common, lines = K.for_prompt(facts, ["Ana", "Mara", "Vex"], "Ana")
        text = "\n".join(lines)
        self.assertNotIn("key", text)                      # only the user holds it
        self.assertNotIn("heir", text)                     # only someone away holds it
        self.assertIn("Vex knows: Vex forged the ledger; keeps it from Mara", text)
        self.assertIn("Mara believes: The ledger is genuine.", text)
        self.assertNotIn("Mara knows: Vex forged", text)   # Mara's line is her belief, never the truth
        self.assertIn("Everyone here knows: The bridge is out.", text)
        self.assertEqual(common, ["The war ended in spring."])
        self.assertNotIn("NOT known", text)

    def test_witnesses_must_have_been_there(self):
        f = K.from_answer({"fact": "Vex burned the letter.", "holders": [
            {"who": "Vex", "state": "hiding"}, {"who": "Mara", "state": "knows", "how": "saw"},
            {"who": "Ilya", "state": "knows", "how": "told"}]}, "m1", ["Vex", "Ilya"])
        self.assertEqual([h["who"] for h in f["holders"]], ["Vex", "Ilya"])

    def test_updates_and_rewind(self):
        facts = [fact("Vex forged the ledger.", [{"who": "Vex", "state": "hiding", "hiding_from": ["Mara"]},
                                                 {"who": "Mara", "state": "believes", "belief": "It's genuine."}],
                      hidden_from=["Mara"], reveal="when Mara reads the seal")]
        fid = facts[0]["id"]
        said = K.apply_update(facts, {"id": fid, "who": "Mara", "state": "knows", "how": "evidence", "revealed": True}, "m2")
        self.assertIn("Mara knows", said)
        self.assertTrue(facts[0]["revealed"])
        self.assertEqual(facts[0]["hidden_from"], [])
        K.rewind(facts, {"m2"})
        mara = next(h for h in facts[0]["holders"] if h["who"] == "Mara")
        self.assertEqual(mara["state"], "believes")
        self.assertFalse(facts[0]["revealed"])
        self.assertEqual(facts[0]["hidden_from"], ["Mara"])

    def test_fold_new_facts_and_updates_then_the_prompt(self):
        mem = M.clean({})
        mem["user_name"] = "Ana"
        mem = M.fold(mem, {"continues": False, "title": "Shop", "who": ["Ana", "Mara", "Vex"], "summary": "They talk.",
                           "facts": [{"fact": "Vex forged the ledger.", "holders": [
                               {"who": "Vex", "state": "hiding", "hiding_from": ["Mara"]},
                               {"who": "Mara", "state": "believes", "belief": "It's genuine."}]}]}, 0, 4)
        fid = mem["facts"][0]["id"]
        text = M.prompt_text(mem)
        self.assertIn("Vex knows: Vex forged the ledger; keeps it from Mara", text)
        self.assertIn("[" + fid + "]", M.known_text(mem))  # the memory model sees ids, to update them later
        mem = M.fold(mem, {"continues": False, "title": "Later", "who": ["Ana", "Mara"], "summary": "Vex left.",
                           "fact_updates": [{"id": fid, "who": "Mara", "state": "suspects", "how": "worked_out"}]}, 4, 8)
        text = M.prompt_text(mem)
        self.assertIn("Mara suspects (not sure): Vex forged the ledger.", text)
        self.assertNotIn("Vex knows", text)  # Vex is away now
        # a delete of those messages takes Mara's suspicion back
        mem = M.trim_to(mem, 4)
        self.assertNotIn("suspects", json.dumps(mem["facts"]))

    def test_presence_by_hand_until_the_next_scene(self):
        mem = M.fold(M.clean({}), {"continues": False, "title": "A", "who": ["Mara", "Vex"], "summary": "x"}, 0, 2)
        self.assertEqual(K.here(mem), (["Mara", "Vex"], "auto"))
        mem = M.edit(mem, {"kind": "presence", "here": ["Mara"]})
        self.assertEqual(K.here(mem), (["Mara"], "hand"))
        mem = M.fold(mem, {"continues": False, "title": "B", "who": ["Ilya"], "summary": "y"}, 2, 4)
        self.assertEqual(K.here(mem), (["Ilya"], "auto"))  # a new scene: back to automatic


class KnowledgeChatTests(TestCase):
    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="ana", password="pw12345!")
        self.user.persona_name = "Ana"
        self.user.save()
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="sk-or-x", model="anthropic/claude-opus-5.5")
        self.client.force_login(self.user)
        self.c = Character.objects.create(author=self.user, name="Mara", slug="mara-know", description="A pawnbroker.",
                                          initial_message="The shop is closed.")
        self.chat = chats.current(self.c)
        data = chats.read(self.chat)
        mem = M.fold(M.clean({}), {"continues": False, "title": "Shop", "who": ["Ana", "Mara"], "summary": "Talk.",
                                   "facts": [{"fact": "Ilya sent the letter.", "holders": [{"who": "Ilya", "state": "hiding"}]}]}, 0, 1)
        mem["user_name"] = "Ana"
        data["memory"], data["summary_mode"] = mem, "memory"
        chats.write(self.chat, data)
        self.fid = mem["facts"][0]["id"]
        self.url = reverse("chat", args=[self.c.slug]) + f"?chat={self.chat.id}"

    def post(self, **body):
        return self.client.post(self.url, json.dumps(body), content_type="application/json").json()

    def test_a_correction_previews_then_applies(self):
        answer = json.dumps({"updates": [{"id": self.fid, "who": "Mara", "state": "suspects", "how": "worked_out"}]})
        with mock.patch("mainapp.ai_client.complete", return_value=answer):
            d = self.post(action="memory_fix", text="Mara only suspects Ilya sent the letter.")
        self.assertTrue(d["success"])
        self.assertIn("Mara suspects", d["fix"]["lines"][0])
        self.assertEqual(len(M.clean(chats.read(self.chat)["memory"])["facts"][0]["holders"]), 1)  # nothing saved yet
        d = self.post(action="memory_fix_apply", fix=d["fix"])
        holders = M.clean(chats.read(self.chat)["memory"])["facts"][0]["holders"]
        self.assertEqual([(h["who"], h["state"]) for h in holders], [("Ilya", "hiding"), ("Mara", "suspects")])
        self.assertEqual(d["here"], ["Ana", "Mara"])

    def test_bulba_proposes_the_same_with_undo(self):
        from mainapp.bulba import memory as bm
        from mainapp.models import BulbaSession
        session = BulbaSession.objects.create(user=self.user, mode="chat", chat=self.chat)
        answer = json.dumps({"updates": [{"id": self.fid, "who": "Mara", "state": "knows", "how": "told"}]})
        with mock.patch("mainapp.ai_client.complete", return_value=answer), \
                mock.patch("mainapp.bulba.agent._proposal", side_effect=lambda s, k, t, summary, payload: {"id": "p1", "kind": k, "payload": payload}):
            result, _ = bm.tool_propose_memory_edit(session, {"knowledge": "Ilya told Mara.", "why": "she knows now"})
        self.assertEqual(result["proposal"], "p1")
        p = {"kind": "memory_edit", "payload": _captured(session, answer, self.fid)}
        bm.apply(session, p)
        self.assertIn("Mara", json.dumps(M.clean(chats.read(self.chat)["memory"])["facts"]))
        bm.undo(session, p)
        self.assertNotIn("Mara", json.dumps(M.clean(chats.read(self.chat)["memory"])["facts"][0]["holders"]))


def _captured(session, answer, fid):
    from mainapp import knowledge
    memory = M.clean(chats.read(session.chat)["memory"])
    return {"what": "knowledge", "fix": knowledge.preview(memory["facts"], json.loads(answer)),
            "before": memory["facts"], "text": ""}
