import json
import time
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from mainapp import ai_client, messenger, music
from mainapp.models import Character, ScreenEntry
from users.models import ApiConfig, ConnectionProfile


def http(payload, status=200):
    r = MagicMock(status_code=status, ok=status < 400)
    r.json.return_value = payload
    r.raise_for_status = MagicMock()
    return r


ITUNES = {"results": [{"trackName": "Motion Sickness", "artistName": "Phoebe Bridgers", "previewUrl": "https://audio.example/p.m4a",
                       "artworkUrl100": "https://art.example/100x100bb.jpg", "trackViewUrl": "https://music.apple.com/x"}]}
YT = {"items": [{"id": {"videoId": "abcdefghijk"}, "snippet": {"title": "Phoebe Bridgers - Motion Sickness (Official Video)",
                                                               "channelTitle": "Phoebe Bridgers", "thumbnails": {"high": {"url": "https://i.ytimg.com/x.jpg"}}}}]}


class MusicTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username="listener", persona_name="Rowan")
        ConnectionProfile.objects.create(user=self.user, name="Main OR", provider=ConnectionProfile.PROVIDER_OPENROUTER,
                                         api_key="sk-or-test-key", model="openai/gpt-4o-mini")
        self.mira = Character.objects.create(author=self.user, name="Mira", slug="wv-mira", description="Archivist, 29, quiet.")
        self.thread = messenger.create_thread(self.user, [self.mira])
        data = messenger.thread_data(self.thread)
        data["messages"] = [{"id": "a1", "role": "assistant", "text": "hey", "ts": time.time() - 60}]
        messenger.save_thread_data(self.thread, data)
        self.client.force_login(self.user)

    def api(self, **body):
        return self.client.post(reverse("screen_wave_api"), data=json.dumps(body), content_type="application/json")

    def test_links_search_and_your_playlist(self):
        self.assertEqual(music.youtube_id("https://youtu.be/abcdefghijk?t=3"), "abcdefghijk")
        self.assertEqual(music.youtube_id("https://www.youtube.com/watch?list=x&v=abcdefghijk"), "abcdefghijk")
        with patch("requests.get", return_value=http({"title": "Phoebe Bridgers - Motion Sickness (Official Video)", "author_name": "x"})):
            out = self.api(action="add", url="https://youtu.be/abcdefghijk", why="for the drive").json()
        t = out["mine"][0]
        self.assertEqual((t["artist"], t["title"], t["yt"], t["why"]), ("Phoebe Bridgers", "Motion Sickness", "abcdefghijk", "for the drive"))
        with patch("requests.get", return_value=http(ITUNES)) as get:  # no key: iTunes previews
            res = self.api(action="search", q="motion sickness").json()["results"]
            self.api(action="search", q="motion sickness")  # (cached)
        self.assertEqual(get.call_count, 1)
        self.assertIn("itunes.apple.com", get.call_args.args[0])
        self.assertEqual(res[0]["preview"], "https://audio.example/p.m4a")
        self.assertEqual(res[0]["art"], "https://art.example/300x300bb.jpg")
        self.api(action="key", key="yt-key")
        self.assertEqual(ApiConfig.objects.get(user=self.user).youtube_key, "yt-key")
        with patch("requests.get", return_value=http(YT)) as get:  # with a key: YouTube
            res = self.api(action="search", q="motion sickness").json()["results"]
        self.assertEqual(get.call_args.kwargs["params"]["key"], "yt-key")
        self.assertEqual((res[0]["yt"], res[0]["title"]), ("abcdefghijk", "Motion Sickness"))
        self.assertEqual(self.api(action="add", track={"title": "x", "preview": "javascript:alert(1)"}).json()["mine"][0]["preview"], "")
        out = self.api(action="remove", id=out["mine"][0]["id"]).json()
        self.assertEqual([x["title"] for x in out["mine"]], ["x"])

    def test_their_playlist_is_theirs_and_looked_up_when_played(self):
        answer = {"taste": "sad indie, secretly ABBA", "tracks": [{"artist": "ABBA", "title": "The Winner Takes It All", "why": "don't tell anyone"},
                                                                {"artist": "", "title": ""}]}
        with patch.object(messenger, "ask_json", return_value=answer) as ask, patch("requests.get") as get:
            out = self.api(action="playlist", slug=self.mira.slug).json()
        self.assertIn("Archivist, 29, quiet.", ask.call_args.args[1])
        get.assert_not_called()  # (no lookups until played)
        mira = next(p for p in out["people"] if p["slug"] == self.mira.slug)
        self.assertEqual(mira["taste"], "sad indie, secretly ABBA")
        self.assertEqual([t["title"] for t in mira["tracks"]], ["The Winner Takes It All"])
        with patch.object(messenger, "ask_json") as ask:
            self.api(action="playlist", slug=self.mira.slug)  # kept: no second call
        ask.assert_not_called()
        with patch("requests.get", return_value=http(ITUNES)):
            t = self.api(action="resolve", owner=self.mira.slug, id=mira["tracks"][0]["id"]).json()["track"]
        self.assertEqual(t["preview"], "https://audio.example/p.m4a")
        with patch("requests.get", return_value=http({})):
            t = self.api(action="link", owner=self.mira.slug, id=t["id"], url="https://youtu.be/zyxwvutsrqp").json()["track"]
        self.assertEqual((t["yt"], t["preview"]), ("zyxwvutsrqp", ""))
        self.assertEqual(self.api(action="playlist", slug="someone-else").status_code, 404)

    def test_songs_in_the_chat_both_ways(self):
        song = {"title": "Motion Sickness", "artist": "Phoebe Bridgers", "yt": "abcdefghijk"}
        self.client.post(reverse("messenger_api"), data=json.dumps({"action": "send_user_message", "thread_id": self.thread.id,
                                                                     "text": "this is us lol", "song": song}), content_type="application/json")
        with patch("requests.get", return_value=http(ITUNES)), \
             patch.object(ai_client, "complete", return_value="ok you win [SONG: ABBA - The Winner Takes It All | it's the only answer]") as model:
            turn = messenger.generate_turn(self.user, self.thread)
        prompt = json.dumps(model.call_args.args[2])
        self.assertIn('Shared a song: Phoebe Bridgers - \\"Motion Sickness\\"', prompt)
        self.assertIn("this is us lol", prompt)
        sent = turn["bubbles"][-1]
        self.assertEqual(sent["text"], "ok you win")
        self.assertEqual((sent["song"]["artist"], sent["song"]["title"]), ("ABBA", "The Winner Takes It All"))
        self.assertEqual(sent["song"]["preview"], "https://audio.example/p.m4a")
        theirs = music.load(self.user)["chars"][self.mira.slug]["tracks"]
        self.assertEqual(theirs[0]["why"], "it's the only answer")  # 🎵 on their playlist now

    def test_listening_together(self):
        answer = json.dumps({"comments": [{"at": 0.8, "text": "the bridge!!"}, {"at": 0.1, "text": "oh no, this one"}], "after": "again?"})
        track = {"title": "Motion Sickness", "artist": "Phoebe Bridgers", "yt": "abcdefghijk"}
        with patch.object(ai_client, "complete", return_value=answer) as model:
            s = self.api(action="listen", slug=self.mira.slug, track=track, comment="remember this?").json()["session"]
        self.assertIn("LISTENING TOGETHER", json.dumps(model.call_args.args[2]))
        self.assertIn("remember this?", json.dumps(model.call_args.args[2]))
        self.assertEqual([c["text"] for c in s["comments"]], ["oh no, this one", "the bridge!!"])  # in song order
        with patch.object(ai_client, "complete", return_value=json.dumps({"say": "you always skip this part"})):
            out = self.api(action="say", id=s["id"], text="skip?", at=0.5).json()
        self.assertEqual(out["say"], "you always skip this part")
        self.api(action="end", id=s["id"], heard=1)
        self.thread.refresh_from_db()
        log = messenger.thread_data(self.thread)["messages"][-1]
        self.assertIn("You listened to “Motion Sickness”", log["text"])
        block = music.chat_block(self.thread)
        self.assertIn("the bridge!!", block)
        self.assertIn("you always skip this part", block)
        self.assertIn("again?", block)
        self.assertEqual(self.api(action="say", id=s["id"], text="hey").status_code, 400)  # over
        self.assertEqual(ScreenEntry.objects.get(pk=s["id"]).data["status"], "ended")
