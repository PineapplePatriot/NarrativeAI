import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import messenger, subtext
from mainapp.models import Character


class SubtextBase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="poster", persona_name="Rowan")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="st-mira", description="Archivist.")
        self.ivo = Character.objects.create(author=self.user, name="Ivo", slug="st-ivo", description="Courier.")
        self.kade = Character.objects.create(author=self.user, name="Kade", slug="st-kade", description="Smuggler.")
        self.client.force_login(self.user)

    def api(self, **body):
        return self.client.post(reverse("subtext_api"), data=json.dumps(body), content_type="application/json")

    def wave(self, answer, **body):
        with patch.object(messenger, "ask_json", return_value=answer) as model:
            r = self.api(action="generate_wave", **body)
        return r, model


class SubtextTests(SubtextBase):
    def test_a_burner_is_seen_only_by_its_followers_and_who_knows(self):
        self.api(action="set_followers", owner=self.mira.slug, followers=[self.ivo.slug, "nobody"])
        answer = {"posts": [{"author": self.mira.slug, "account": "burner", "text": "Mira: Some people never return keys.",
                             "replies": [{"author": self.ivo.slug, "text": "Ouch."},
                                         {"author": self.kade.slug, "text": "Who?"}]}]}  # Kade can't see it
        r, model = self.wave(answer, character_slugs=[self.mira.slug, self.ivo.slug, self.kade.slug])
        post = r.json()["subtext"]["posts"][0]
        self.assertEqual(post["text"], "Some people never return keys.")  # no "Mira:" label
        self.assertEqual([c["author"] for c in post["comments"]], [self.ivo.slug])
        self.assertEqual(sorted(post["seen_by"]), sorted([self.mira.slug, self.ivo.slug]))
        self.assertFalse(post["you_see"])
        self.assertIn("start each beat on the action itself", model.call_args.args[1])  # the writing steer
        block = subtext.seen_block(self.user, [self.kade])
        self.assertEqual(block, "")  # Kade has seen nothing
        r = self.api(action="set_knows", post_id=post["id"], key=self.kade.slug, how="Ivo showed him")
        self.assertIn(self.kade.slug, r.json()["subtext"]["posts"][0]["seen_by"])
        self.assertIn("Some people never return keys", subtext.seen_block(self.user, [self.kade]))

    def test_an_aita_author_is_anonymous_until_someone_knows(self):
        answer = {"posts": [{"author": self.ivo.slug, "account": "aita", "title": "AITA for keeping the parcel?",
                             "text": "It was addressed to nobody.", "replies": [{"author": self.mira.slug, "verdict": "yta", "text": "Yes."}]}]}
        r, _ = self.wave(answer, character_slugs=[self.ivo.slug, self.mira.slug])
        post = r.json()["subtext"]["posts"][0]
        self.assertGreaterEqual(post["votes"]["yta"], 1)  # (strangers vote too)
        self.assertNotIn("only Mira know", subtext.seen_block(self.user, [self.mira, self.ivo]))
        self.api(action="set_knows", post_id=post["id"], key=self.mira.slug)
        self.assertIn("only Mira, Ivo know that", subtext.seen_block(self.user, [self.mira, self.ivo]))

    def test_you_post_reply_react_vote_and_cant_reply_to_what_you_cant_see(self):
        with patch.object(messenger, "ask_json", return_value={"replies": [{"author": self.mira.slug, "text": "Bold."}]}):
            r = self.api(action="create_post", text="Back at the archive.", account="main")
        post = r.json()["subtext"]["posts"][0]
        self.assertEqual([c["text"] for c in post["comments"]], ["Bold."])
        r = self.api(action="react_post", post_id=post["id"], emoji="🔥")
        self.assertEqual(r.json()["subtext"]["posts"][0]["reactions"], {"🔥": ["user"]})
        state = subtext.load(self.user)
        state["posts"].insert(0, subtext._new_post(self.mira.slug, "burner", "", "Locked thoughts."))
        subtext.save(self.user, state)
        locked = subtext.load(self.user)["posts"][0]["id"]
        self.assertEqual(self.api(action="add_comment", post_id=locked, text="Hi").status_code, 400)
        self.api(action="set_followers", owner=self.mira.slug, followers=["user"])
        self.assertEqual(self.api(action="add_comment", post_id=locked, text="Hi", ask_replies=False).status_code, 200)

    def test_sending_a_post_to_a_dm_lets_them_know(self):
        state = subtext.load(self.user)
        state["posts"].insert(0, subtext._new_post(self.mira.slug, "burner", "", "Locked thoughts."))
        subtext.save(self.user, state)
        pid = state["posts"][0]["id"]
        with patch.object(messenger, "generate_turn", return_value={"bubbles": []}) as turn:
            r = self.api(action="forward_to_telechat", post_id=pid, char_slug=self.ivo.slug, comment="Look.")
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.ivo.slug, r.json()["subtext"]["posts"][0]["seen_by"])
        self.assertIn("You hadn't seen it before", turn.call_args.kwargs["extra_instruction"])

    def test_old_posts_still_read(self):
        from mainapp.models import ChatSettings
        obj, _ = ChatSettings.objects.get_or_create(author=self.user)
        obj.appearance = {"subtext": {"posts": [{"id": "st_old", "author_slug": self.mira.slug, "visibility": "public",
                                                 "text": "Old.", "aita_votes": {"nta": 1}, "comments": [
                                                     {"author_slug": self.ivo.slug, "is_burner": True, "text": "x"}]}]}}
        obj.save()
        post = self.client.get(reverse("subtext_api")).json()["subtext"]["posts"][0]
        self.assertEqual((post["author"], post["account"], post["votes"]["nta"]), (self.mira.slug, "main", 1))
        self.assertEqual(post["comments"][0]["account"], "burner")

    def test_statuses_show_in_the_feed(self):
        messenger.save_char_profile(self.mira, {"stories": [{"id": "s1", "text": "Closed early.", "ts": 1}]})
        data = self.client.get(reverse("subtext_api")).json()["subtext"]
        self.assertEqual(data["statuses"][0]["text"], "Closed early.")


class SubtextMoreTests(SubtextBase):
    """Follows, habits, quotes, mentions, deletions, notes, and who knows on its own."""
    def put(self, author, account, text="Hi.", **extra):
        state = subtext.load(self.user)
        post = {**subtext._new_post(author, account, "", text), **extra}
        state["posts"].insert(0, post)
        subtext.save(self.user, state)
        return post["id"]

    def seen(self, pid):
        state = subtext.load(self.user)
        return {k for k in ("user", self.mira.slug, self.ivo.slug, self.kade.slug) if subtext.can_see(state, subtext.find(state, pid), k)}

    def test_main_followers_quotes_and_deletions(self):
        self.api(action="set_main_followers", owner=self.mira.slug, everyone=False, followers=[self.ivo.slug])
        pid = self.put(self.mira.slug, "main")
        self.assertEqual(self.seen(pid), {self.mira.slug, self.ivo.slug})
        locked = self.put(self.mira.slug, "burner", "Secret.")
        self.api(action="set_followers", owner=self.mira.slug, followers=[self.ivo.slug])
        quote = self.put(self.ivo.slug, "main", "lol look", quote=locked)  # Ivo quotes it on his main
        self.assertIn(self.kade.slug, self.seen(locked))  # whoever sees the quote sees what it quotes
        self.api(action="delete_in_story", post_id=quote)
        self.api(action="delete_post", post_id=pid)
        self.api(action="set_main_followers", owner=self.ivo.slug, everyone=False, followers=[])
        self.assertIn(self.kade.slug, self.seen(quote))  # saw it before it was deleted: still remembers
        self.assertIn("later deleted", subtext.seen_block(self.user, [self.kade]))

    def test_habits_shape_who_posts_and_how(self):
        self.api(action="set_profile", owner=self.kade.slug, pace="never")
        self.api(action="set_profile", owner=self.mira.slug, burner=False, how="Only posts photos of books")
        answer = {"posts": [{"author": self.mira.slug, "account": "burner", "text": "A good book."}]}
        with patch.object(messenger, "ask_json", return_value=answer) as model:
            made = subtext.generate_wave(self.user, [self.mira, self.kade], on_its_own=True)
        self.assertEqual(made[0]["account"], "main")  # she has no locked account
        prompt = model.call_args.args[1]
        self.assertIn("Only posts photos of books", prompt)
        self.assertNotIn("st-kade", prompt)  # never posts: not asked

    def test_mentions_reach_people_and_notify_you(self):
        handle = subtext.people(self.user, [self.ivo])[self.ivo.slug]["handle"]
        me = subtext.people(self.user, [])["user"]["handle"]
        answer = {"posts": [{"author": self.mira.slug, "account": "burner", "text": f"{handle} you'd agree, right",
                             "replies": [{"author": self.mira.slug, "text": f"{me} not you though"}]}]}
        r, _ = self.wave(answer, character_slugs=[self.mira.slug])
        data = r.json()["subtext"]
        self.assertIn(self.ivo.slug, data["posts"][0]["seen_by"])  # @mentioned: it reached him
        self.assertEqual(data["posts"][0]["knows_auto"][self.ivo.slug], "a mention")
        self.assertEqual(data["unread"], 1)
        self.assertEqual(data["notes"][0]["kind"], "mention")
        self.assertEqual(self.api(action="notes_seen").json()["subtext"]["unread"], 0)

    def test_a_chat_tells_bulba_who_found_out_and_your_ticks_win(self):
        thread = messenger.create_thread(self.user, [self.kade])
        pid = self.put(self.mira.slug, "burner", "Secret.")
        learned = {"subtext_learned": [{"post": pid, "who": [self.kade.slug], "how": "Ivo showed him the screenshot"}]}
        with patch.object(messenger, "ask_json", return_value=learned) as check:
            self.assertEqual(subtext.check_chat(self.user, thread, [self.kade], [{"role": "user", "text": "nice weather"}]), 0)
            check.assert_not_called()  # nothing hinted at a post: no call at all
            self.assertEqual(subtext.check_chat(self.user, thread, [self.kade], [{"role": "user", "text": "did you see Mira's post?"}]), 1)
        post = subtext.find(subtext.load(self.user), pid)
        self.assertEqual(post["knows"][self.kade.slug], "Ivo showed him the screenshot")
        self.assertIn(thread.title, post["knows_auto"][self.kade.slug])
        self.api(action="set_knows", post_id=pid, key=self.kade.slug, knows=False)
        with patch.object(messenger, "ask_json", return_value=learned):
            self.assertEqual(subtext.check_chat(self.user, thread, [self.kade], [{"role": "user", "text": "did you see Mira's post?"}]), 0)

    def test_an_episode_says_who_found_out(self):
        from mainapp import vn_scenes
        thread = messenger.create_thread(self.user, [self.kade])
        pid = self.put(self.mira.slug, "burner", "Secret.")
        reply = {"title": "Bar", "beats": [{"speaker_slug": self.kade.slug, "text": "Show me."}]}
        with patch.object(vn_scenes, "_call_vn_json", return_value=reply):
            vn_scenes.start_scene(self.user, thread)
        meta = {"visual_prompt": "x", "chat_summary": "They met.",
                "subtext_learned": [{"post": pid, "who": [self.kade.slug], "how": "Rowan showed him on her phone"}]}
        with patch.object(vn_scenes, "_call_vn_json", return_value=meta) as finale:
            vn_scenes.finish_scene_with_cg(self.user, capture_image=False)
        self.assertIn("subtext_learned", finale.call_args.args[1])
        self.assertIn(self.kade.slug, self.seen(pid))

    def test_on_its_own_only_where_the_chat_said_yes_and_within_the_cap(self):
        import time as t
        thread = messenger.create_thread(self.user, [self.mira])
        data = messenger.thread_data(thread)
        data["messages"] = [{"id": str(i), "role": "user" if i % 2 else "assistant", "text": "hey", "ts": t.time() - 3600}
                            for i in range(8)]
        messenger.save_thread_data(thread, data)
        answer = {"posts": [{"author": self.mira.slug, "account": "main", "text": "Long day."}]}
        with patch.object(messenger, "ask_json", return_value=answer):
            self.assertIsNone(subtext.live_tick(self.user, [thread]))  # not asked for in this chat
        r = self.client.post(reverse("messenger_api"), data=json.dumps({"action": "thread_settings", "thread_id": thread.id,
                                                                        "subtext_live": True}), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        thread.refresh_from_db()
        thread.data = {**thread.data, "subtext_mark": 0}
        thread.save()
        with patch.object(messenger, "ask_json", return_value=answer):
            post = subtext.live_tick(self.user, [thread])
        self.assertEqual(post["text"], "Long day.")
        state = subtext.load(self.user)
        self.assertEqual((subtext._today_count(state), state["notes"][0]["kind"]), (1, "post"))
        self.api(action="set_cap", cap=1)
        from django.core.cache import cache
        cache.clear()
        thread.refresh_from_db()
        thread.data = {**thread.data, "subtext_mark": 0}
        thread.save()
        with patch.object(messenger, "ask_json", return_value=answer) as model:
            self.assertIsNone(subtext.live_tick(self.user, [thread]))  # today's cap is used up
        model.assert_not_called()

    def test_they_text_about_a_post_they_saw(self):
        import time as t
        thread = messenger.create_thread(self.user, [self.ivo])
        thread.data = {**(thread.data or {}), "subtext_talk": True,
                       "messages": [{"id": "1", "role": "user", "text": "hey", "ts": t.time() - 7200}]}
        thread.save()
        self.put(self.mira.slug, "main", "Closing early.")
        with patch.object(messenger, "generate_turn", return_value={"bubbles": []}) as turn:
            subtext.talk_tick(self.user, [thread])
        self.assertIn("Closing early.", turn.call_args.kwargs["extra_instruction"])
        from django.core.cache import cache
        cache.clear()
        with patch.object(messenger, "generate_turn") as turn:
            subtext.talk_tick(self.user, [thread])
        turn.assert_not_called()  # once per post per chat


class SubtextCrowdTests(SubtextBase):
    def test_posts_have_kinds_and_strangers_scale_with_how_known_they_are(self):
        self.api(action="set_profile", owner=self.mira.slug, reach="famous")
        self.api(action="set_profile", owner=self.ivo.slug, reach="tiny")
        answer = {"posts": [
            {"author": self.mira.slug, "kind": "hot take", "account": "main", "text": "Libraries should be open at night.",
             "replies": [], "strangers": [{"handle": "@night_owl", "text": "finally someone said it"},
                                          {"handle": "@x", "text": "no"}, {"handle": "@y", "text": "lol"},
                                          {"handle": "@z", "text": "who asked"}, {"handle": "@w", "text": "fifth"}]},
            {"author": self.ivo.slug, "kind": "vent", "account": "main", "text": "Three flights of stairs, no lift.",
             "strangers": [{"handle": "@a", "text": "rough"}, {"handle": "@b", "text": "oof"}]}]}
        r, model = self.wave(answer, character_slugs=[self.mira.slug, self.ivo.slug])
        prompt = model.call_args.args[1]
        self.assertIn("Kinds of post this time", prompt)
        self.assertIn("strangers per post: 4", prompt)
        posts = {p["author"]: p for p in r.json()["subtext"]["posts"]}
        mira, ivo = posts[self.mira.slug], posts[self.ivo.slug]
        self.assertEqual(mira["kind"], "hot take")
        self.assertEqual(len(mira["comments"]), 4)  # famous: up to 4 written out
        self.assertEqual(mira["comments"][0]["handle"], "@night_owl")
        self.assertGreaterEqual(mira["crowd_more"], 250)
        self.assertLessEqual(len(ivo["comments"]), 1)  # tiny: at most 1
        self.assertLess(ivo["likes"], mira["likes"])
        self.assertEqual(r.json()["subtext"]["profiles"][self.mira.slug]["reach"], "famous")
        self.assertNotIn("night_owl", json.dumps(r.json()["subtext"]["notes"]))  # strangers don't ping you
        self.assertIn("strangers:", subtext.seen_block(self.user, [self.mira]))

    def test_no_strangers_on_a_locked_post(self):
        answer = {"posts": [{"author": self.mira.slug, "account": "burner", "text": "Locked.",
                             "strangers": [{"handle": "@a", "text": "hi"}]}]}
        r, _ = self.wave(answer, character_slugs=[self.mira.slug])
        post = r.json()["subtext"]["posts"][0]
        self.assertEqual(post["comments"], [])
        self.assertFalse(post.get("likes"))

    def test_kinds_rotate(self):
        state = subtext.load(self.user)
        state["posts"] = [{"kind": "about the chats"}, {"kind": "hot take"}, {"kind": "vent"}]
        for _ in range(20):
            picked = subtext.pick_kinds(state)
            self.assertEqual(len(set(picked)), 2)
            self.assertFalse({"about the chats", "hot take", "vent"} & set(picked))

    def test_a_famous_card_is_guessed_known(self):
        star = Character.objects.create(author=self.user, name="Lux", slug="st-lux", description="A famous pop star.")
        self.assertEqual(subtext.guess_reach(star), "known")


class SubtextWorldsTests(SubtextBase):
    """🌍 Two chats with the same character are two worlds: a post that grew out of one doesn't leak into the other."""

    def setUp(self):
        super().setUp()
        self.a = messenger.create_thread(self.user, [self.mira])
        self.b = messenger.new_chat_like(self.user, self.a)
        for t, said in ((self.a, "landed in Paris!"), (self.b, "home alone tonight")):
            data = messenger.thread_data(t)
            data["messages"] = [{"id": "m" + str(t.id), "role": "assistant", "text": said, "ts": 1}]
            messenger.save_thread_data(t, data)

    def test_a_wave_reads_one_chat_and_its_post_belongs_to_it(self):
        self.a.save()  # 🌍 the chat most recently active is the one their posts follow
        answer = {"posts": [{"author": self.mira.slug, "kind": "about the chats", "account": "main", "text": "Croissants."},
                            {"author": self.mira.slug, "kind": "hot take", "account": "main", "text": "Tea > coffee."}]}
        r, model = self.wave(answer, character_slugs=[self.mira.slug])
        prompt = model.call_args.args[1]
        self.assertIn("landed in Paris", prompt)
        self.assertNotIn("home alone tonight", prompt)  # the other chat is another world
        posts = {p["text"]: p for p in r.json()["subtext"]["posts"]}
        self.assertEqual(posts["Croissants."]["chat"], self.a.id)
        self.assertNotIn("chat", posts["Tea > coffee."])  # a hot take fits every world
        self.assertEqual(r.json()["subtext"]["homes"][self.mira.slug], self.a.id)
        in_b = subtext.seen_block(self.user, [self.mira], thread=self.b)
        self.assertNotIn("Croissants", in_b)
        self.assertIn("Tea > coffee", in_b)
        self.assertIn("Croissants", subtext.seen_block(self.user, [self.mira], thread=self.a))
        self.b.save()  # now the other chat is the latest: Subtext follows it
        _, model = self.wave({"posts": [{"author": self.mira.slug, "kind": "about the chats", "text": "Quiet night."}]},
                             character_slugs=[self.mira.slug])
        self.assertIn("home alone tonight", model.call_args.args[1])
        self.assertNotIn("landed in Paris", model.call_args.args[1])
        self.assertNotIn("Croissants", model.call_args.args[1])  # the other world's post isn't among its recent ones

    def test_a_status_from_one_chat_isnt_shown_to_the_other(self):
        prof = messenger.char_profile(self.mira)
        messenger.save_char_profile(self.mira, {"stories": [{"id": "s1", "text": "Eiffel tower at night", "ts": 1, "thread_id": self.a.id}, *prof.get("stories", [])]})
        with patch.object(messenger, "ask_json", return_value={"text": "quiet night in", "emoji": "🌙"}) as model:
            messenger.post_own_status(self.user, self.mira, thread=self.b)
        self.assertNotIn("Eiffel", model.call_args.args[1])
        r = self.client.get(reverse("subtext_api"))
        chats = {s["text"]: s.get("chat") for s in r.json()["subtext"]["statuses"]}
        self.assertEqual(chats["Eiffel tower at night"], self.a.id)
