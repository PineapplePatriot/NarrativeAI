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

    def known(self, a="Mara", b="Ana"):
        """A pair past its first replies (first impressions move faster; see FirstImpressionTests)."""
        pair = R.ensure_pair(self.s, a, b)
        pair["since"], pair["settled"] = -100, True
        return pair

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
        R.apply_events(self.s, [ev("kept_promise", "Bo"), ev("showed_up", "Bo"), ev("sacrifice", "Bo"), ev("chose_them", "Bo")])
        self.assertLessEqual(self.v("Bo")["Pr"], 3 + R.UP_CAP + 1)  # three while they're new
        self.known()
        R.apply_events(self.s, [ev("kept_promise"), ev("showed_up"), ev("sacrifice"), ev("chose_them")])
        self.assertLessEqual(self.v()["Pr"], 3 + R.UP_CAP)

    def test_closer_than_the_stage_counts_half_but_harm_counts_in_full(self):
        self.known()
        R.apply_events(self.s, [ev("first_kiss")])   # level close, strangers: half
        R.apply_events(self.s, [ev("betrayal")])     # harm: full
        v = self.v()
        self.assertEqual(v["E"], 4)                  # +2 halved = +1
        self.assertEqual(v["Ec"], 5)                 # +2

    def test_routine_builds_slowly(self):
        for _ in range(4):
            R.apply_events(self.s, [ev("routine_together")])
            R.apply_events(self.s, [ev("shared_meal", "Bo", "Ana")])
        self.assertEqual(self.v()["Sg"], 5)            # half a step a reply (a little more while they're new)
        self.assertEqual(self.v("Bo", "Ana")["Sg"], 8)  # a full step a reply (more while they're new)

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


class FirstImpressionTests(SimpleTestCase):
    def setUp(self):
        self.s = R.empty()

    def v(self, a="Mara", b="Ana"):
        return R.values(self.s["pairs"][R.key(a, b)])

    def test_early_replies_count_more_then_the_first_impression_sticks(self):
        R.apply_events(self.s, [ev("argument")])
        R.apply_events(self.s, [ev("argument")])
        early = self.v()["Er"]
        for _ in range(R.FIRST_TURNS):
            R.apply_events(self.s, [])
        pair = self.s["pairs"][R.key("Mara", "Ana")]
        self.assertTrue(pair["settled"])
        self.assertGreater(pair["base"]["Er"], 3)  # drift now pulls back to the first impression, not to the start
        late = R.empty()
        late["turn"] = 50
        R.ensure_pair(late, "Mara", "Ana")["settled"] = True
        late["pairs"][R.key("Mara", "Ana")]["since"] = 0
        R.apply_events(late, [ev("argument")])
        R.apply_events(late, [ev("argument")])
        self.assertGreater(early, R.values(late["pairs"][R.key("Mara", "Ana")])["Er"])  # the same rows count more early

    def test_a_deep_feeling_takes_more_to_undo(self):
        pair = R.ensure_pair(self.s, "Mara", "Ana")
        pair["axes"]["Ph"]["v"] = 14
        pair["base"]["Ph"] = 14
        self.s["turn"] = 20
        R.apply_events(self.s, [ev("betrayal")])
        R.apply_events(self.s, [ev("betrayal")])
        self.assertGreaterEqual(self.v()["Ph"], 14 - 3)  # half of what it would take from a shallow one

    def test_impressions_need_a_quote_and_change_slowly(self):
        text = "Mara: You came back. Ana: I always pay my debts."
        raw = {"impressions": [{"who": "Mara", "of": "Ana", "text": "keeps her word", "quote": "I always pay my debts"},
                               {"who": "Mara", "of": "Ana", "text": "made up", "quote": "not in the text"}]}
        found = R.check_impressions(raw, ["Mara", "Ana"], text)
        self.assertEqual(len(found), 1)
        R.apply_events(self.s, [])
        changed = R.apply_impressions(self.s, found)
        self.assertEqual(changed[0]["impression"], ["", "keeps her word"])
        self.assertIn("sees Ana as: keeps her word", R.pair_words(self.s, "Mara", "Ana"))
        self.assertEqual(self.s["last"]["changes"][0]["impression"], ["", "keeps her word"])
        R.apply_events(self.s, [])
        later = [{"who": "Mara", "of": "Ana", "text": "a liar", "quote": "x"}]
        self.assertEqual(R.apply_impressions(self.s, later), [])  # too soon to change her mind
        self.s["turn"] += R.IMPRESSION_GAP
        self.assertEqual(len(R.apply_impressions(self.s, later)), 1)

    def test_an_impression_set_by_hand_holds(self):
        R.set_impression(self.s, R.key("Mara", "Ana"), "secretly kind")
        self.s["turn"] += 50
        R.apply_impressions(self.s, [{"who": "Mara", "of": "Ana", "text": "cruel", "quote": "x"}])
        imp = self.s["pairs"][R.key("Mara", "Ana")]["impression"]
        self.assertEqual((imp["text"], imp["hand"]), ("secretly kind", True))
        R.set_impression(self.s, R.key("Mara", "Ana"), "")  # back to the story
        self.assertFalse(self.s["pairs"][R.key("Mara", "Ana")]["impression"]["hand"])
        again = R.normalize(self.s)
        self.assertEqual(again["pairs"][R.key("Mara", "Ana")]["impression"]["text"], "secretly kind")

    def test_hidden_pairs_hide_the_impression_and_names_are_plain(self):
        R.set_impression(self.s, R.key("Mara", "Ana"), "secretly kind")
        page = R.public(self.s, "player", "Ana")
        self.assertIsNone(page["pairs"][0]["impression"])
        self.assertEqual(page["axes"]["E"]["plain"], "Desire")
        self.assertEqual(R.public(self.s, "director", "Ana")["pairs"][0]["impression"]["text"], "secretly kind")


class StartingPointTests(SimpleTestCase):
    def test_an_established_couple_starts_as_lovers(self):
        s = R.empty()
        text = "Card: Mara. Mara and Ana have been together for three years and share a flat."
        raw = {"pairs": [{"feeler": "Mara", "other": "Ana", "kind": "lovers", "quote": "together for three years"},
                         {"feeler": "Ana", "other": "Mara", "kind": "committed", "quote": "made up"}]}
        kinds = R.check_seeds(raw, [("Mara", "Ana"), ("Ana", "Mara")], text)
        self.assertEqual(kinds, {("Mara", "Ana"): "lovers"})  # no quote, no claim
        pair = R.seed_pair(s, "Mara", "Ana", kinds[("Mara", "Ana")])
        self.assertEqual(R.mode(pair, turn=s["turn"]), "lovers")
        self.assertEqual(pair["dam"]["L"], "open")
        self.assertTrue(pair["settled"])
        R.seed_pair(s, "Ana", "Mara", None, {"route": "enemies"})  # unknown: the card's route, as before
        self.assertEqual(R.values(s["pairs"]["Ana→Mara"])["Ec"], 9)
        self.assertEqual(R.public(s, "director", "Ana")["pairs"][0]["start"], "established lovers")

    def test_the_cards_own_feelings_still_win(self):
        s = R.empty()
        pair = R.seed_pair(s, "Mara", "Ana", "friends", {"matrix": {"Pt": 12}})
        self.assertEqual(R.values(pair)["Pt"], 12)
        self.assertEqual(R.values(pair)["Ph"], 11)

    def test_missing_pairs_by_scope(self):
        s = R.empty()
        R.ensure_pair(s, "Mara", "Ana")
        self.assertEqual(R.missing_pairs(s, ["Mara", "Ilya", "Ana"], "Ana", "mine"), [("Ilya", "Ana"), ("Ana", "Mara"), ("Ana", "Ilya")])
        self.assertEqual(len(R.missing_pairs(s, ["Mara", "Ilya", "Ana"], "Ana", "all")), 5)


class FollowUserTests(SimpleTestCase):
    """A renamed persona keeps its relationships (the friend whose matrix 'moved to another character')."""

    def bonded(self, a, b, events=3):
        pair = R.new_pair(start_values={"Pr": 15})
        pair["history"] = [{"turn": i, "events": []} for i in range(events)]
        return pair

    def test_an_old_chat_moves_the_one_name_left_over(self):
        s = R.empty()
        s["pairs"][R.key("Shinso", "Luo")] = self.bonded("Shinso", "Luo")
        s["pairs"][R.key("Luo", "Shinso")] = self.bonded("Luo", "Shinso")
        s["pairs"][R.key("Shinso", "Mura")] = R.new_pair()  # seeded as strangers after the rename
        s["last"] = {"turn": 3, "changes": [{"pair": "Shinso→Luo"}]}
        self.assertTrue(R.follow_user(s, "Mura", ["Shinso"]))
        self.assertEqual(sorted(s["pairs"]), ["Mura→Shinso", "Shinso→Mura"])
        self.assertEqual(R.values(s["pairs"]["Shinso→Mura"])["Pr"], 15)
        self.assertEqual(s["last"]["changes"][0]["pair"], "Shinso→Mura")
        self.assertEqual(s["user"], "Mura")
        self.assertFalse(R.follow_user(s, "Mura", ["Shinso"]))  # nothing left to move

    def test_a_bond_the_new_name_has_is_never_overwritten(self):
        s = R.empty()
        s["user"] = "Ana"
        s["pairs"][R.key("Mara", "Ana")] = self.bonded("Mara", "Ana", events=5)
        s["pairs"][R.key("Mara", "Bea")] = self.bonded("Mara", "Bea", events=1)
        self.assertFalse(R.follow_user(s, "Bea", ["Mara"]))
        self.assertEqual(len(s["pairs"]["Mara→Bea"]["history"]), 1)  # Bea's own stays
        self.assertIn("Mara→Ana", s["pairs"])  # and the old one isn't thrown away
        self.assertEqual(R.normalize(s)["user"], "Bea")  # remembered when saved

    def test_a_seeded_bond_without_history_still_counts(self):
        # what went wrong on the live site: a pair seeded as "committed" (no history yet) was replaced by a
        # strangers pair with a wish, moving in from the old name
        s = R.empty()
        s["pairs"][R.key("Luo", "Shinso")] = R.seed_pair(s, "Luo", "Shinso", "committed")
        moving = R.new_pair()
        moving["dam"]["intent"] = "that he stays away"
        s["pairs"][R.key("Mura", "Shinso")] = moving
        R.follow_user(s, "Luo", ["Shinso"])
        self.assertEqual(s["pairs"]["Luo→Shinso"]["start"], "committed")
        self.assertIn("Mura→Shinso", s["pairs"])

    def test_card_people_never_move(self):
        s = R.empty()
        s["pairs"][R.key("Mara", "Ana")] = self.bonded("Mara", "Ana")
        self.assertFalse(R.follow_user(s, "Bea", ["Mara", "Ana"]))  # Ana is on the card: someone else now
        self.assertIn("Mara→Ana", s["pairs"])
        two = R.empty()  # two names left over: can't tell which was the user, so nothing moves
        two["pairs"][R.key("Mara", "Ana")] = self.bonded("Mara", "Ana")
        two["pairs"][R.key("Mara", "Cid")] = self.bonded("Mara", "Cid")
        self.assertFalse(R.follow_user(two, "Bea", ["Mara"]))

    def test_the_overwrite_from_the_first_version_is_undone(self):
        import json as _json
        before = R.empty()  # a checkpoint from before relationships followed the persona (no "user")
        R.seed_pair(before, "Luo", "Shinso", "committed")
        R.seed_pair(before, "Shinso", "Luo", "committed")
        mura = R.new_pair()
        mura["dam"]["intent"] = "that he stays away from her fog"
        before["pairs"][R.key("Mura", "Shinso")] = mura
        history = [{"at": 10, "state": _json.loads(_json.dumps(before))}]
        now = R.normalize(_json.loads(_json.dumps(before)))  # what the first version left: Mura's pair on Luo's
        now["pairs"][R.key("Luo", "Shinso")] = now["pairs"].pop(R.key("Mura", "Shinso"))
        now["user"] = "Luo"
        self.assertTrue(R.repair_overwrites(now, history, ["Shinso"]))
        self.assertEqual(now["pairs"]["Luo→Shinso"]["start"], "committed")
        self.assertEqual(now["pairs"]["Mura→Shinso"]["dam"]["intent"], "that he stays away from her fog")
        self.assertFalse(R.repair_overwrites(now, history, ["Shinso"]))  # only once

    def test_the_repair_leaves_a_pair_that_changed_since(self):
        import json as _json
        before = R.empty()
        R.seed_pair(before, "Luo", "Shinso", "committed")
        before["pairs"][R.key("Mura", "Shinso")] = R.new_pair()
        before["pairs"][R.key("Mura", "Shinso")]["dam"]["intent"] = "x"
        history = [{"at": 10, "state": _json.loads(_json.dumps(before))}]
        now = R.normalize(_json.loads(_json.dumps(before)))
        now["pairs"][R.key("Luo", "Shinso")] = now["pairs"].pop(R.key("Mura", "Shinso"))
        now["pairs"]["Luo→Shinso"]["history"].append({"turn": 11, "events": []})  # the story went on
        now["user"] = "Luo"
        self.assertFalse(R.repair_overwrites(now, history, ["Shinso"]))
        self.assertNotIn("Mura→Shinso", now["pairs"])
