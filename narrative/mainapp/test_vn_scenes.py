import json
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from mainapp import ai_client, episode_looks, messenger, vn_scenes, vn_support
from mainapp.models import Character, EpisodeLook


class EpisodeTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        storage = override_settings(MEDIA_ROOT=media.name)
        storage.enable()
        self.addCleanup(storage.disable)
        self.user = get_user_model().objects.create_user(username="director", password="test-password")
        self.char = Character.objects.create(author=self.user, name="Mira", slug="mira",
                                             description="Keeps a secret map of the old city.", personality="Dry and reserved.")
        self.thread = messenger.create_thread(self.user, [self.char])
        data = messenger.thread_data(self.thread)
        data.update(persona={"name": "Rowan", "description": "A visiting historian."},
                    memory="Mira promised to return the brass key.", clock_offset=-86400)
        messenger.save_thread_data(self.thread, data)
        self.client.force_login(self.user)

    def reply(self, text="You brought the map.", **extra):
        return {"title": "The map", "handoff": "user_turn",
                "beats": [{"speaker_slug": self.char.slug, "emotion": "neutral", "text": text}], **extra}

    def start(self, **kwargs):
        with patch.object(vn_scenes, "_call_vn_json", return_value=self.reply()):
            return vn_scenes.start_scene(self.user, thread=self.thread, **kwargs)

    def test_template_mounts_episode_and_audio_without_losing_phone_controls(self):
        response = self.client.get(reverse("screen_hub"))
        for expected in ('id="app-scenes"', 'id="vnScenesRoot"', 'id="vnAudioPlayer"', 'TG.openChats()'):
            self.assertContains(response, expected)

    def test_thread_identity_memory_clock_card_and_directions_reach_scene(self):
        with patch.object(vn_scenes, "_call_vn_json", return_value=self.reply()) as generate:
            scene = vn_scenes.start_scene(self.user, thread=self.thread, direction="Long descriptions with asides.")
        prompt = generate.call_args.args[1]
        for expected in ("Rowan", "visiting historian", "brass key", "secret map", "Long descriptions with asides"):
            self.assertIn(expected, prompt)
        self.assertNotIn("STRICT PHONE", prompt)
        self.assertNotIn("3 to 5", prompt)
        self.assertEqual(scene["context"]["clock"], vn_support.scene_context(self.user, self.thread)["clock"])

    def test_roleplay_camera_uses_cast_and_director_can_show_player(self):
        block = {"speaker_slug": "narrator", "character_slug": "user", "text": "The door opens."}
        rp = vn_scenes._enrich_beats(self.user, [self.char], [block])
        self.assertEqual(rp[0]["character_slug"], self.char.slug)
        director = vn_scenes._enrich_beats(self.user, [self.char], [block], authoring_mode="director")
        self.assertEqual(director[0]["character_slug"], "user")

    def test_generated_background_reaches_opening_and_survives_provider_failure(self):
        with patch.object(messenger, "make_picture", return_value=(b"image", None)):
            scene = self.start(generate_background=True)
        self.assertIn("vn_backgrounds", scene["beats"][0]["stage"]["background"]["url"])
        self.assertEqual(scene["initial_stage"]["background"], scene["beats"][0]["stage"]["background"])
        vn_scenes.save_vn_state(self.user, {"active_scene": None})
        with patch.object(messenger, "make_picture", side_effect=ai_client.AIError("Unavailable")):
            scene = self.start(generate_background=True)
        self.assertTrue(scene["beats"])
        self.assertIn("Unavailable", scene["background_error"])

    def test_splitting_preserves_long_prose_and_more_than_six_blocks(self):
        prose = ("The map had changed since winter; she checked its streets carefully. " * 40) + "\n\nA new paragraph."
        blocks = [{"speaker_slug": "narrator", "text": prose}] * 7
        boxes = vn_scenes._enrich_beats(self.user, [self.char], blocks)
        self.assertEqual(" ".join(" ".join(b["text"] for b in boxes).split()), " ".join(" ".join([prose] * 7).split()))
        self.assertGreater(len(boxes), 7)
        self.assertTrue(all(len(b["text"]) <= 420 for b in boxes))

    def test_showing_a_listeners_reaction_does_not_change_who_speaks(self):
        other = Character.objects.create(author=self.user, name="Ivo", slug="ivo")
        blocks = [{"speaker_slug": self.char.slug, "character_slug": other.slug,
                   "emotion": "surprised", "text": "I found your map."}]
        boxes = vn_scenes._enrich_beats(self.user, [self.char, other], blocks)
        self.assertEqual(boxes[0]["speaker_slug"], self.char.slug)
        self.assertEqual(boxes[0]["character_slug"], other.slug)

    def test_speaker_slug_accepts_code_fences_and_rejects_names_outside_the_cast(self):
        boxes = vn_scenes._enrich_beats(self.user, [self.char], [
            {"speaker_slug": "`MIRA`", "text": "I found the map."},
        ])
        self.assertEqual(boxes[0]["speaker_slug"], self.char.slug)
        boxes = vn_scenes._enrich_beats(self.user, [self.char], [
            {"speaker_slug": "barista", "text": "Your coffee."},
            {"speaker_slug": "Mira", "text": "Thank you."},
            {"speaker_slug": "Rowan", "text": "I agree."},
            {"speaker_slug": "Mira", "text": "This must wait."},
        ], user_participant={"name": "Rowan", "sprites": {}, "avatar_url": ""})
        self.assertEqual(len(boxes), 2)
        self.assertTrue(boxes[0]["hide_sprite"])
        self.assertIn("barista", boxes[0]["text"])

    def test_looks_never_touch_the_chat_sprites_or_the_phone_pictures(self):
        self.char.photo_neutral.name = "photos/canon.png"
        self.char.save()
        before = dict(self.char.messenger_profile or {})
        with patch.object(messenger, "_read_storage_image", return_value=(b"canon", "image/png")), \
             patch.object(messenger, "make_picture", return_value=(b"image", 0)) as image:
            look, _, _ = episode_looks.create(self.user, self.char, "canon", "Day", "green coat", moods=["happy"])
        self.assertEqual(image.call_args_list[0].kwargs["references"][0], (b"canon", "image/png"))
        self.char.refresh_from_db()
        self.assertEqual(self.char.photo_neutral.name, "photos/canon.png")
        self.assertFalse(self.char.photo_happy)
        self.assertEqual(self.char.messenger_profile or {}, before)
        self.assertTrue(all(e["raw"].startswith("episode_looks/") for e in look.moods.values()))

    def test_cut_off_json_keeps_complete_beats(self):
        with patch.object(ai_client, "resolve", return_value=(None, "test/model")), \
             patch.object(ai_client, "complete", return_value='{"beats":[{"speaker_slug":"mira","text":"Hello."},{"text":"Unfinished'):
            parsed = vn_scenes._call_vn_json(self.user, "scene")
        self.assertEqual(parsed["beats"][0]["text"], "Hello.")
        self.assertEqual(len(parsed["beats"]), 1)

    def test_long_history_is_preserved_and_continuity_reaches_next_turn(self):
        scene = self.start()
        seed = scene["beats"][0]
        scene["beats"] = [{**seed, "id": f"line-{i}", "text": f"Line {i}."} for i in range(90)]
        scene["continuity"] = {"summary": "They exchanged the brass key at the beginning.",
                               "outfits": {self.char.slug: "green coat"}}
        vn_scenes.save_vn_state(self.user, {"active_scene": scene})
        with patch.object(vn_scenes, "_call_vn_json", return_value=self.reply(continuity={"location": "The archive"})) as generate:
            updated, _ = vn_scenes.step_scene(self.user, "I unlock it.")
        self.assertEqual(len(updated["beats"]), 92)
        self.assertIn("exchanged the brass key", generate.call_args.args[1])
        self.assertEqual(updated["continuity"]["outfits"][self.char.slug], "green coat")
        with patch.object(vn_scenes, "_call_vn_json", side_effect=ai_client.AIError("unavailable")), \
             patch.object(messenger, "make_picture") as image:
            entry, cost = vn_scenes.finish_scene_with_cg(self.user, capture_image=False)
        image.assert_not_called()
        self.assertEqual(len(entry["transcript"]), 92)
        self.assertIn("exchanged the brass key", entry["summary"])
        self.assertEqual(cost, 0)
        self.thread.refresh_from_db()
        notice = messenger.thread_data(self.thread)["messages"][-1]
        self.assertEqual(notice["role"], "system")
        self.assertIn("brass key", notice["text"])

    def test_provider_failure_saves_episode_and_memory_without_broken_photo(self):
        self.start()
        with patch.object(vn_scenes, "_call_vn_json", return_value={"summary": "They opened the archive."}), \
             patch.object(messenger, "make_picture", side_effect=ai_client.AIError("Provider unavailable")):
            entry, _ = vn_scenes.finish_scene_with_cg(self.user)
        self.assertEqual(entry["image_error"], "Provider unavailable")
        self.assertIsNone(vn_scenes.get_vn_state(self.user)["active_scene"])
        self.thread.refresh_from_db()
        messages = messenger.thread_data(self.thread)["messages"]
        self.assertIn("opened the archive", messages[-1]["text"])
        self.assertFalse(any(m.get("photo") for m in messages))

    def test_stale_result_cannot_overwrite_newer_scene(self):
        scene = self.start()
        old = (scene["id"], scene["revision"])
        vn_scenes.save_vn_state(self.user, {"active_scene": {**scene, "location": "Updated"}})
        with self.assertRaises(ai_client.AIError):
            vn_scenes.save_vn_state(self.user, {"active_scene": scene}, expected=old)
        self.assertEqual(vn_scenes.get_vn_state(self.user)["active_scene"]["location"], "Updated")

    def test_new_episode_does_not_silently_replace_open_one(self):
        scene = self.start()
        with self.assertRaises(ai_client.AIError), patch.object(vn_scenes, "_call_vn_json") as generate:
            vn_scenes.start_scene(self.user, thread=self.thread)
        generate.assert_not_called()
        self.assertEqual(vn_scenes.get_vn_state(self.user)["active_scene"]["id"], scene["id"])

    def test_a_look_for_a_default_character_belongs_to_the_user_and_leaves_the_card_alone(self):
        other = get_user_model().objects.create_user(username="curator")
        self.char.author = other
        self.char.is_default = True
        self.char.save(update_fields=["author", "is_default"])
        with patch.object(episode_looks, "references", return_value=[(b"ref", "image/png")]), \
             patch.object(messenger, "make_picture", return_value=(b"image", .02)):
            look, _, errors = episode_looks.create(self.user, self.char, "canon", "Work", "green coat", moods=["neutral", "curious"])
        self.assertEqual(errors, [])
        self.assertEqual(look.author, self.user)
        self.char.refresh_from_db()
        self.assertFalse(self.char.extra_sprites)
        self.assertFalse(self.char.messenger_profile.get("vn_sprites"))

    def test_finale_uses_each_participants_look_and_scene_outfits(self):
        second = Character.objects.create(author=self.user, name="Ivo", slug="ivo")
        self.thread.characters.add(second)
        for c in (self.char, second):
            path = default_storage.save(f"episode_looks/{c.slug}.png", ContentFile(c.slug.encode()))
            EpisodeLook.objects.create(author=self.user, character=c, setting="canon", name="Day",
                                       moods={"neutral": {"raw": path, "cut": ""}})
        self.start()
        scene = vn_scenes.get_vn_state(self.user)["active_scene"]
        scene["continuity"] = {"outfits": {self.char.slug: "green coat", second.slug: "blue shirt"}}
        vn_scenes.save_vn_state(self.user, {"active_scene": scene})
        with patch.object(vn_scenes, "_call_vn_json", return_value={"summary": "They met."}), \
             patch.object(episode_looks, "references", return_value=[]), \
             patch.object(messenger, "make_picture", return_value=(b"image", 0)) as image:
            vn_scenes.finish_scene_with_cg(self.user)
        self.assertEqual([r[0] for r in image.call_args.kwargs["references"][:2]],
                         [slug.encode() for slug in scene["character_slugs"]])
        for text in ("Mira", "Ivo", "green coat", "blue shirt"):
            self.assertIn(text, image.call_args.args[1])

    def test_empty_turn_retains_saved_history(self):
        scene = self.start()
        with patch.object(vn_scenes, "_call_vn_json", return_value={"beats": []}), self.assertRaises(ai_client.AIError):
            vn_scenes.step_scene(self.user, "I answer.")
        self.assertEqual(vn_scenes.get_vn_state(self.user)["active_scene"]["beats"], scene["beats"])

    def test_outfit_change_is_a_new_look_edited_from_the_old_one(self):
        with patch.object(episode_looks, "references", return_value=[(b"ref", "image/png")]), \
             patch.object(messenger, "make_picture", side_effect=[(b"base", 0), (b"happy", 0)]):
            look, _, _ = episode_looks.create(self.user, self.char, "canon", "Day", "green coat", moods=["happy"])
        with patch.object(messenger, "make_picture", side_effect=[(b"rain", 0), (b"rain-happy", 0)]) as image:
            wet, _, errors = episode_looks.restyle(self.user, look, "Soaked", "green coat, soaked through")
        self.assertEqual(errors, [])
        self.assertEqual(image.call_args_list[0].kwargs["references"], [(b"base", "image/png")])
        self.assertIn("Change only the clothes", image.call_args_list[0].args[1])
        self.assertEqual(wet.parent, look)
        self.assertEqual(sorted(wet.moods), ["happy", "neutral"])
        look.refresh_from_db()
        self.assertEqual(look.outfit, "green coat")
        self.char.refresh_from_db()
        self.assertFalse(self.char.photo_happy)

    def test_api_can_complete_without_requesting_a_picture(self):
        self.start()
        with patch.object(vn_scenes, "_call_vn_json", return_value={"summary": "They met."}), \
             patch.object(messenger, "make_picture") as image:
            response = self.client.post(reverse("vn_scenes_api"),
                data=json.dumps({"action": "finish_scene", "capture_image": False}), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["vn_scenes"]["active_scene"])
        image.assert_not_called()

    def test_polish_preserves_metadata_and_original_before_splitting(self):
        blocks = self.reply("Her jaw clenches.")["beats"]
        with patch("mainapp.bulba.polish.approved", return_value=["pet_phrase"]), \
             patch.object(ai_client, "complete", return_value=json.dumps({"fixes": [
                 {"find": "Her jaw clenches.", "replace": "She sets the map down."}]})):
            updated, error = vn_support.polish_blocks(self.user, blocks, "They are in the archive.", True)
        self.assertFalse(error)
        self.assertEqual(updated[0]["text"], "She sets the map down.")
        self.assertEqual(updated[0]["original_text"], "Her jaw clenches.")
        self.assertEqual(updated[0]["speaker_slug"], self.char.slug)


class PacingTests(EpisodeTests):
    """📖 Visual-novel pages: whole sentences, establishing shots, places drawn when the story goes somewhere new."""

    def test_pages_keep_sentences_whole_and_no_word_stands_alone(self):
        text = ("On the desk in the dark of -2B the laptop screen shows the switchboard log in flat grey rows, and "
                "Zandik's gloved finger rests on the trackpad without moving. The incubator hums behind him. When the "
                "log refreshes a new line appears, and he reads the extension number once, then reaches for the printed "
                "requisition sheet and turns it over to the blank side, where he writes the extension in small figures "
                "and underlines it.")
        pages = vn_support.split_display_text(text)
        self.assertEqual(" ".join(pages), text)  # every word kept
        self.assertTrue(all(p.rstrip('"”').endswith((".", "!", "?", "…")) for p in pages))
        self.assertTrue(all(len(p) > 60 for p in pages))
        self.assertEqual(len(vn_support.split_display_text("First.\n\nSecond.")), 2)  # a paragraph is a new page
        long_one = "and then " * 80
        self.assertTrue(all(len(p) > 100 for p in vn_support.split_display_text(long_one)))

    def test_an_establishing_shot_shows_nobody(self):
        boxes = vn_scenes._enrich_beats(self.user, [self.char], [
            {"speaker_slug": "narrator", "character_slug": "none", "text": "Rain on the arcade roof."},
            {"speaker_slug": "narrator", "text": "She waits by the claw machine."}])
        self.assertTrue(boxes[0]["empty_stage"] and boxes[0]["hide_sprite"])
        self.assertFalse(boxes[1].get("empty_stage"))

    def test_a_new_place_is_drawn_once_and_kept(self):
        from mainapp import vn_casting
        from mainapp.models import EpisodePlace
        blocks = [{"speaker_slug": "narrator", "character_slug": "none", "text": "A night market.",
                   "stage": {"background": "new", "new_place": {"name": "Night market", "light": "lanterns"}}},
                  {"speaker_slug": "narrator", "text": "She buys skewers."}]

        def draw(user, place, setting="canon"):
            return EpisodePlace.objects.create(author=user, name=place["name"], card="x", image="episode_places/x.png"), 0.04
        boxes = vn_scenes._enrich_beats(self.user, [self.char], blocks)
        with patch.object(vn_casting, "draw_place", side_effect=draw) as drawn:
            self.assertEqual(vn_scenes.draw_wanted_places(self.user, boxes, [self.char]), [])
        self.assertEqual(drawn.call_count, 1)
        self.assertEqual([b["stage"]["background"]["name"] for b in boxes], ["Night market", "Night market"])
        again = vn_scenes._enrich_beats(self.user, [self.char], blocks)
        with patch.object(vn_casting, "draw_place") as drawn:
            vn_scenes.draw_wanted_places(self.user, again, [self.char])
        drawn.assert_not_called()  # the same place is reused, in this story and later ones
        self.assertEqual(again[0]["stage"]["background"]["name"], "Night market")
