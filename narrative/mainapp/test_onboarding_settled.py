"""Onboarding fixes (2026-11-29): the setup form's answers stay settled in Bulba's prompt, the first setup makes
only a normal character card, and a promised Apply button that never came gets made."""
from django.urls import reverse

from mainapp import tests as base
from mainapp.bulba import agent
from mainapp.models import BulbaSession


class SettledTests(base.BulbaTests):
    def _session(self):
        self.client.get(reverse("bulba"))
        return BulbaSession.objects.get(user=self.user, mode="setup")

    def test_the_form_answers_are_settled_in_the_prompt(self):
        session = self._session()
        agent.apply_basics(session, {"genres": ["slice_of_life"],
                                     "pacing": "slow", "mature": "off", "language": "English", "panels": "on"})
        section = agent.settled_section(session)
        self.assertIn("What the setup form settled", section)
        for part in ("genres", "pacing", "adult scenes", "story language", "in-story panels"):
            self.assertIn(part, section)
        self.assertIn("Never ask about them again", section)
        self.assertIn(section, agent.system_prompt(session))

    def test_no_form_no_section(self):
        self.assertEqual(agent.settled_section(self._session()), "")

    def test_the_latest_answer_wins(self):
        session = self._session()
        agent.apply_basics(session, {"panels": "on"})
        agent.apply_basics(session, {"panels": "off"})
        section = agent.settled_section(session)
        self.assertIn("No in-story panels", section)
        self.assertNotIn("drawn by the app", section)

    def test_onboarding_makes_only_a_normal_character(self):
        session = self._session()
        session.stage = "character"
        result, events = agent.tool_propose_character(session, {"name": "The Crew", "sections": {
            "kind": "ensemble", "people": [{"name": "A", "appearance": "tall"}, {"name": "B", "appearance": "short"}]}})
        self.assertIn("one normal character", result.get("error", ""))
        self.assertEqual(events, [])

    def test_a_promised_apply_without_a_card(self):
        session = self._session()
        session.events, session.proposals = [], []
        self.assertTrue(agent.promised_apply(session, "Press **Apply** on the card to save her.", []))
        self.assertFalse(agent.promised_apply(session, "This will apply to every chat.", []))
        self.assertFalse(agent.promised_apply(session, "Press Apply.", [{"type": "proposal", "id": "x"}]))
        session.events = [{"type": "proposal", "id": "p1"}]
        session.proposals = [{"id": "p1", "status": "pending"}]
        self.assertFalse(agent.promised_apply(session, "Press Apply on the card above.", []))
        session.proposals[0]["status"] = "expired"  # its card is grey: nothing to press
        self.assertTrue(agent.promised_apply(session, "Press Apply on the card above.", []))

    def test_the_turn_makes_the_missing_card(self):
        self._session()
        self.script = [("Here she is. Press **Apply** to save her.", []),
                       ("", [self.call("offer_choices", question="Which?", choices=[{"label": "A"}, {"label": "B"}])])]
        self.api(action="say", text="make her")
        self.assertEqual(len(self.bulba_calls), 2)  # one more round after the promise
        self.assertIn("no card with an Apply button", str(self.bulba_calls[1]["messages"][-1]))


# Only the tests above: BulbaTests' own run in mainapp.tests
for _name in [n for n in vars(base.BulbaTests) if n.startswith("test_")]:
    setattr(SettledTests, _name, None)
