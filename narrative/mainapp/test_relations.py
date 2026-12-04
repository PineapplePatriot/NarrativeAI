"""💞 The relationship matrix: events, code arithmetic and its brakes, labels, dam, wall, words (mainapp/relations.py)."""
from django.test import SimpleTestCase

from mainapp import relations as R


def ev(event, feeler="Mara", other="Ana", quote="x"):
    return {"feeler": feeler, "other": other, "event": event, "quote": quote}


class EngineTests(SimpleTestCase):
    def setUp(self):
        self.s = R.empty()

    def v(self, a="Mara", b="Ana"):
        return R.values(self.s["pairs"][R.key(a, b)])

    def test_every_event_in_the_list_is_valid(self):
        cat = R.catalog()
        self.assertGreaterEqual(len(cat["events"]), 60)
        for e in cat["events"].values():
            self.assertIn(e["family"], cat["families"], e["id"])
            self.assertIn(e["level"], (0, 1, 2, 3), e["id"])
            self.assertTrue(all(a in R.AXES for a in e["effects"]), e["id"])

    def test_starts_above_the_floor_and_routes_seed_it(self):
        R.ensure_pair(self.s, "Mara", "Ana", {"route": "enemies"})
        v = self.v()
        self.assertTrue(all(x >= 3 for x in v.values()))
        self.assertEqual(v["Ec"], 9)

    def test_one_reply_moves_at_most_two_up(self):
        R.apply_events(self.s, [ev("kept_promise"), ev("showed_up"), ev("sacrifice"), ev("chose_them")])
        self.assertLessEqual(self.v()["Pr"], 3 + R.UP_CAP)

    def test_closer_than_the_stage_counts_half_but_harm_counts_in_full(self):
        R.apply_events(self.s, [ev("first_kiss")])   # level close, strangers: half
        R.apply_events(self.s, [ev("betrayal")])     # harm: full
        v = self.v()
        self.assertEqual(v["E"], 4)                  # +2 halved = +1
        self.assertEqual(v["Ec"], 5)                 # +2

    def test_routine_builds_slowly(self):
        for _ in range(4):
            R.apply_events(self.s, [ev("routine_together")])
            R.apply_events(self.s, [ev("shared_meal", "Bo", "Ana")])
        self.assertEqual(self.v()["Sg"], 5)            # half a step a reply
        self.assertEqual(self.v("Bo", "Ana")["Sg"], 7)  # a full step a reply

    def test_drift_back_when_left_alone(self):
        for _ in range(3):
            R.apply_events(self.s, [ev("argument")])
        high = self.v()["Er"]
        for _ in range(9):
            R.apply_events(self.s, [])
        self.assertLess(self.v()["Er"], high)

    def test_mutual_events_move_both(self):
        R.apply_events(self.s, [ev("shared_laugh")])
        self.assertEqual(self.v("Ana", "Mara")["Ph"], 4)

    def test_lovers_take_time_and_an_open_door(self):
        pair = R.ensure_pair(self.s, "Mara", "Ana")
        for a in ("E", "Pr", "Ag"):
            pair["axes"][a]["v"] = 14
        self.s["turn"] = 10
        self.assertNotEqual(R.mode(pair, turn=10), "lovers")
        pair["dam"]["gate"] = 4
        self.assertNotEqual(R.mode(pair, turn=10), "lovers")  # too soon
        self.assertEqual(R.mode(pair, turn=60), "lovers")

    def test_the_door_moves_one_step_a_reply_forward_only(self):
        R.apply_events(self.s, [ev("shared_vulnerability"), ev("confided_secret")])
        self.assertEqual(self.s["pairs"][R.key("Mara", "Ana")]["dam"]["gate"], 1)

    def test_debt_on_and_paid(self):
        R.apply_events(self.s, [ev("broke_promise")])
        self.assertTrue(self.s["pairs"][R.key("Mara", "Ana")]["dam"]["debt"])
        R.apply_events(self.s, [ev("made_amends")])
        self.assertFalse(self.s["pairs"][R.key("Mara", "Ana")]["dam"]["debt"])

    def test_the_wall_and_the_words(self):
        pair = R.ensure_pair(self.s, "Mara", "Ana")
        pair["axes"]["E"]["v"] = 14
        pair["axes"]["M"]["v"] = 13
        self.assertEqual(R.wall(pair), [("E", "M")])
        words = R.pair_words(self.s, "Mara", "Ana")
        self.assertIn("provocation", words)
        self.assertNotRegex(words, r"\d")  # no numbers for the chat model

    def test_the_prompt_never_carries_the_users_own_feelings(self):
        R.apply_events(self.s, [ev("shared_laugh")])
        text = R.for_prompt(self.s, ["Mara"], ["Ana"])
        self.assertIn("Mara → Ana", text)
        self.assertNotIn("Ana → Mara", text)

    def test_checking_the_models_answer(self):
        exchange = 'Ana: "I promised, didn\'t I?" She set the key on the table.'
        raw = {"events": [{"feeler": "Mara", "other": "Ana", "event": "kept_promise", "quote": "I promised, didn't I?"},
                          {"feeler": "Mara", "other": "Ana", "event": "betrayal", "quote": "she stabbed him"},
                          {"feeler": "Mara", "other": "Nobody", "event": "gift", "quote": "the key"},
                          {"feeler": "Mara", "other": "Ana", "event": "made_up_event", "quote": "the key"}]}
        kept = R.check_events(raw, ["Mara", "Ana"], exchange)
        self.assertEqual([e["event"] for e in kept], ["kept_promise"])

    def test_player_view_hides_sealed_feelings(self):
        R.apply_events(self.s, [ev("noticed_attraction")])
        view = R.public(self.s, "player", user_name="Ana")
        mara = next(p for p in view["pairs"] if p["pair"] == "Mara→Ana")
        self.assertTrue(mara["hidden"])
        self.assertIsNone(mara["axes"])
        director = next(p for p in R.public(self.s, "director", "Ana")["pairs"] if p["pair"] == "Mara→Ana")
        self.assertIsNotNone(director["axes"])

    def test_hand_set_values_hold(self):
        R.apply_events(self.s, [ev("shared_laugh")])
        R.set_hand(self.s, "Mara→Ana", "Ph", 15)
        R.apply_events(self.s, [ev("insult")])
        self.assertEqual(self.v()["Ph"], 15)
