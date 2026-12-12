import json
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import messenger, moments
from mainapp.models import Character


class MomentsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="snapper", persona_name="Rowan")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="mm-mira", description="Archivist.")
        self.ivo = Character.objects.create(author=self.user, name="Ivo", slug="mm-ivo", description="Baker.")
        self.vex = Character.objects.create(author=self.user, name="Vex", slug="mm-vex", description="Elsewhere.")
        self.group = messenger.create_thread(self.user, [self.mira, self.ivo])
        self.other = messenger.create_thread(self.user, [self.vex])
        self.client.force_login(self.user)

    def api(self, **body):
        return self.client.post(reverse("screen_moments_api"), data=json.dumps(body), content_type="application/json")

    def test_a_chat_posts_and_only_its_people_comment(self):
        answer = {"posts": [{"author": self.mira.slug, "caption": "dust & daylight", "photo": "the archive window at noon",
                             "location": "City Archive", "tags_user": True,
                             "comments": [{"author": self.ivo.slug, "text": "obsessed"}, {"author": self.vex.slug, "text": "who?"},
                                          {"author": self.mira.slug, "text": "self-reply"}],
                             "strangers": [{"handle": "dust_fan", "text": "the light!!"}]}]}
        with patch.object(messenger, "ask_json", return_value=answer):
            out = self.api(action="generate", thread_id=self.group.id).json()
        post = out["posts"][0]
        self.assertEqual((post["author"], post["chat"], post["photo"]["url"]), (self.mira.slug, self.group.id, ""))
        self.assertEqual([c["author"] for c in post["comments"]], [self.ivo.slug, "crowd"])  # not someone from another world
        self.assertIn(self.ivo.slug, post["liked_by"])
        self.assertEqual(post["chat_titles"], [self.group.title])
        self.assertEqual(out["unread"], 1)  # she tagged you
        # the chat knows; the other chat doesn't
        self.assertIn("dust & daylight", moments.seen_block(self.user, self.group))
        self.assertEqual(moments.seen_block(self.user, self.other), "")

    def test_your_post_goes_to_the_chats_you_pick_and_they_answer(self):
        reply = {"comments": [{"author": self.vex.slug, "text": "cute"}, {"author": self.mira.slug, "text": "can't see it"}],
                 "likes": [self.vex.slug, self.mira.slug], "strangers": []}
        with patch.object(messenger, "ask_json", return_value=reply) as model:
            out = self.api(action="post", photo_url="/media/x.png", caption="new hair", chats=[self.other.id]).json()
        self.assertIn("Vex", model.call_args[0][1])
        self.assertNotIn("Mira (slug", model.call_args[0][1])
        post = out["posts"][0]
        self.assertEqual([c["author"] for c in post["comments"]], [self.vex.slug])
        self.assertEqual(post["liked_by"], [self.vex.slug])
        self.assertEqual({n["kind"] for n in out["notes"]}, {"comment", "like"})
        self.assertIn("new hair", moments.seen_block(self.user, self.other))
        self.assertEqual(moments.seen_block(self.user, self.group), "")
        self.assertEqual(self.api(action="post", photo_url="javascript:alert(1)").status_code, 400)

    def test_like_comment_draw_and_delete(self):
        state = moments.load(self.user)
        state["posts"].insert(0, {"id": "mp_1", "author": self.mira.slug, "chat": self.group.id, "ts": time.time(), "caption": "hi",
                                  "photo": {"prompt": "a cat", "url": ""}, "likes": 10, "liked_by": [], "comments": []})
        moments.save(self.user, state)
        self.assertEqual(self.api(action="like", id="mp_1").json()["posts"][0]["likes"], 11)
        self.assertEqual(self.api(action="like", id="mp_1").json()["posts"][0]["likes"], 10)
        with patch.object(messenger, "ask_json", return_value={"comments": [{"author": self.mira.slug, "text": "thank u"}]}):
            post = self.api(action="comment", id="mp_1", text="love it").json()["posts"][0]
        self.assertEqual([c["author"] for c in post["comments"]], ["user", self.mira.slug])
        with patch.object(messenger, "generate_messenger_photo", return_value=("/media/cat.png", {})) as draw:
            post = self.api(action="draw", id="mp_1").json()["posts"][0]
            self.api(action="draw", id="mp_1")
        self.assertEqual(post["photo"]["url"], "/media/cat.png")
        self.assertEqual(draw.call_count, 1)  # drawn once
        self.assertEqual(self.api(action="delete", id="mp_1").status_code, 400)  # theirs, not confirmed
        self.assertEqual(self.api(action="delete", id="mp_1", confirm_theirs=True).json()["posts"], [])

    def test_posts_on_their_own_after_a_busy_quiet_chat_within_the_cap(self):
        data = messenger.thread_data(self.group)
        old = time.time() - 3600
        data["messages"] = [{"id": f"m{i}", "role": "user", "text": "hey", "ts": old} for i in range(10)]
        messenger.save_thread_data(self.group, data)
        answer = {"posts": [{"author": self.ivo.slug, "caption": "fresh", "photo": "bread on a counter"}]}
        with patch.object(messenger, "ask_json", return_value=answer) as model:
            self.assertIsNotNone(moments.live_tick(self.user, [self.group, self.other]))
        self.assertEqual(model.call_count, 1)
        self.group.refresh_from_db()
        self.assertEqual(self.group.data["moments_mark"], 10)
        from django.core.cache import cache
        cache.clear()
        with patch.object(messenger, "ask_json", return_value=answer) as model:
            self.assertIsNone(moments.live_tick(self.user, [self.group]))  # nothing new since
        self.assertEqual(model.call_count, 0)
        self.api(action="settings", pace="never")
        self.assertEqual(moments.load(self.user)["pace"], "never")

    def test_statuses_are_stories_and_older_ones_highlights(self):
        prof = messenger.char_profile(self.mira)
        now = time.time()
        messenger.save_char_profile(self.mira, {"stories": [{"id": "s1", "text": "today", "ts": now - 60},
                                                            {"id": "s0", "text": "last week", "ts": now - 7 * 86400}]})
        out = self.client.get(reverse("screen_moments_api")).json()
        st = out["stories"][self.mira.slug]
        self.assertEqual(([s["id"] for s in st["live"]], [s["id"] for s in st["highlights"]]), (["s1"], ["s0"]))
        self.assertTrue(prof is not None and out["people"][self.mira.slug]["followers"])


class GalleryPeopleTests(TestCase):
    def test_everyones_pictures(self):
        from mainapp.models import EpisodeLook
        user = get_user_model().objects.create_user(username="shelf", persona_name="Rowan")
        mira = Character.objects.create(author=user, name="Mira", slug="gl-mira", description="Archivist.")
        messenger.save_char_profile(mira, {"avatar_url": "/media/a.png", "neutral_url": "/media/a.png", "extra_refs": ["/media/b.png"]})
        EpisodeLook.objects.create(author=user, character=mira, name="Work", moods={"neutral": {"raw": "looks/n.png", "cut": "looks/n-cut.png"}, "happy": {"raw": "looks/h.png", "cut": ""}})
        EpisodeLook.objects.create(author=user, character=mira, name="Trial", trial=True, moods={"neutral": {"raw": "looks/t.png"}})
        self.client.force_login(user)
        out = self.client.post(reverse("messenger_api"), data=json.dumps({"action": "gallery_people"}), content_type="application/json").json()
        shelf = next(p for p in out["people"] if p["key"] == mira.slug)
        self.assertEqual([g["title"] for g in shelf["groups"]], ["Profile", "Episode look · Work"])
        self.assertEqual(len(shelf["groups"][0]["items"]), 2)  # the same picture once
        self.assertEqual([i["label"] for i in shelf["groups"][1]["items"]], ["neutral", "happy"])
        self.assertTrue(shelf["groups"][1]["items"][0]["url"].endswith("n-cut.png"))
