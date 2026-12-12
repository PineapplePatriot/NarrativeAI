import json
import types

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.conf import settings as _settings

# Most tests here exercise the chat's mechanics on the original default preset; the default experience preset
# for new accounts (Heartstrings) has its own tests in test_experiences.FirstPresetTests
_settings.LEGACY_FIRST_PRESET = True

from mainapp.lorebook import activate, format_for_prompt, normalize_book, to_sillytavern
from mainapp.models import Worldbook


def make_book(entries, **settings):
    return normalize_book({"entries": entries, "settings": settings})


def fired(book, messages):
    result = activate(book, messages)
    return [r["label"] for r in result["report"] if r["status"] == "included"]



def tomatoes_month():
    """This month's leaderboard key (the board is monthly: mainapp/tomatoes.py)."""
    from mainapp import tomatoes
    return tomatoes.month_key()

class KeywordMatchingTests(SimpleTestCase):
    def test_keyword_fires_case_insensitive(self):
        book = make_book([{"comment": "Dottore", "keys": ["Dottore"], "content": "A mad scientist."}])
        self.assertEqual(fired(book, ["Is dottore in his lab?"]), ["Dottore"])

    def test_no_keyword_no_fire(self):
        book = make_book([{"comment": "Dottore", "keys": ["Dottore"], "content": "A mad scientist."}])
        self.assertEqual(fired(book, ["Let's go to the market."]), [])

    def test_whole_words_by_default(self):
        book = make_book([{"comment": "Cat", "keys": ["cat"], "content": "A cat."}])
        self.assertEqual(fired(book, ["The catalogue is open."]), [])
        self.assertEqual(fired(book, ["A cat, sleeping."]), ["Cat"])

    def test_whole_words_off(self):
        book = make_book([{"comment": "Cat", "keys": ["cat"], "content": "A cat."}], match_whole_words=False)
        self.assertEqual(fired(book, ["The catalogue is open."]), ["Cat"])

    def test_case_sensitive_entry_override(self):
        book = make_book([{"comment": "Rose", "keys": ["Rose"], "content": "A woman.", "case_sensitive": True}])
        self.assertEqual(fired(book, ["a rose garden"]), [])
        self.assertEqual(fired(book, ["Rose waves"]), ["Rose"])

    def test_multi_word_and_unicode_keys(self):
        book = make_book([
            {"comment": "Tower", "keys": ["Ivory Tower"], "content": "Tall."},
            {"comment": "Kyiv", "keys": ["Київ"], "content": "Capital."},
        ])
        self.assertEqual(sorted(fired(book, ["We reach the ivory tower.", "Потім до Києва? Ні, Київ."])),
                         ["Kyiv", "Tower"])

    def test_regex_key(self):
        book = make_book([{"comment": "Dragon", "keys": ["/drag(on|ons)/i"], "content": "Big."}])
        self.assertEqual(fired(book, ["DRAGONS above!"]), ["Dragon"])

    def test_scan_depth_limits_history(self):
        book = make_book([{"comment": "Sword", "keys": ["sword"], "content": "Sharp."}], scan_depth=2)
        msgs = ["I drew my sword.", "Then we walked.", "And talked."]
        self.assertEqual(fired(book, msgs), [])
        self.assertEqual(fired(book, msgs[:2]), ["Sword"])

    def test_entry_scan_depth_override(self):
        book = make_book([{"comment": "Sword", "keys": ["sword"], "content": "Sharp.", "scan_depth": 5}],
                         scan_depth=1)
        self.assertEqual(fired(book, ["I drew my sword.", "Then we walked."]), ["Sword"])

    def test_chat_log_message_format(self):
        book = make_book([{"comment": "Sword", "keys": ["sword"], "content": "Sharp."}])
        log = [["user", "10:00", "My sword!", "neutral", 1]]
        self.assertEqual(fired(book, log), ["Sword"])


class SecondaryLogicTests(SimpleTestCase):
    def entry(self, logic):
        return make_book([{"comment": "E", "keys": ["Dottore"], "secondary_keys": ["lab", "experiment"],
                           "selective_logic": logic, "content": "x"}])

    def test_and_any(self):
        book = self.entry("AND_ANY")
        self.assertEqual(fired(book, ["Dottore in the lab"]), ["E"])
        self.assertEqual(fired(book, ["Dottore at home"]), [])

    def test_and_all(self):
        book = self.entry("AND_ALL")
        self.assertEqual(fired(book, ["Dottore in the lab"]), [])
        self.assertEqual(fired(book, ["Dottore's lab experiment"]), ["E"])

    def test_not_any(self):
        book = self.entry("NOT_ANY")
        self.assertEqual(fired(book, ["Dottore at home"]), ["E"])
        self.assertEqual(fired(book, ["Dottore in the lab"]), [])

    def test_not_all(self):
        book = self.entry("NOT_ALL")
        self.assertEqual(fired(book, ["Dottore in the lab"]), ["E"])
        self.assertEqual(fired(book, ["Dottore's lab experiment"]), [])


class ActivationRulesTests(SimpleTestCase):
    def test_constant_always_included(self):
        book = make_book([{"comment": "World", "constant": True, "content": "Magic exists."}])
        self.assertEqual(fired(book, ["hello"]), ["World"])

    def test_disabled_is_reported_not_included(self):
        book = make_book([{"comment": "Off", "keys": ["x"], "content": "c", "enabled": False}])
        report = activate(book, ["x"])["report"]
        self.assertEqual([(r["label"], r["status"]) for r in report], [("Off", "disabled")])
        self.assertEqual(activate(book, ["x"])["entries"], [])

    def test_budget_keeps_highest_order(self):
        book = make_book([
            {"comment": "Low", "keys": ["a"], "content": "x" * 400, "order": 1},
            {"comment": "High", "keys": ["a"], "content": "y" * 400, "order": 50},
        ], token_budget=150)
        result = activate(book, ["a"])
        statuses = {r["label"]: r["status"] for r in result["report"]}
        self.assertEqual(statuses, {"High": "included", "Low": "over_budget"})

    def test_prompt_order_most_important_last(self):
        book = make_book([
            {"comment": "High", "keys": ["a"], "content": "H", "order": 50},
            {"comment": "Low", "keys": ["a"], "content": "L", "order": 1},
        ])
        text = format_for_prompt(activate(book, ["a"])["entries"])
        self.assertLess(text.index("[Low]"), text.index("[High]"))

    def test_recursion(self):
        entries = [
            {"comment": "Dottore", "keys": ["Dottore"], "content": "Works for the Tsaritsa."},
            {"comment": "Tsaritsa", "keys": ["Tsaritsa"], "content": "The Cryo Archon."},
        ]
        self.assertEqual(fired(make_book(entries), ["Dottore?"]), ["Dottore"])
        self.assertEqual(sorted(fired(make_book(entries, recursive_scan=True), ["Dottore?"])),
                         ["Dottore", "Tsaritsa"])

    def test_prevent_and_exclude_recursion(self):
        entries = [
            {"comment": "Dottore", "keys": ["Dottore"], "content": "Works for the Tsaritsa.",
             "prevent_recursion": True},
            {"comment": "Tsaritsa", "keys": ["Tsaritsa"], "content": "The Cryo Archon."},
        ]
        self.assertEqual(fired(make_book(entries, recursive_scan=True), ["Dottore?"]), ["Dottore"])
        entries[0]["prevent_recursion"] = False
        entries[1]["exclude_recursion"] = True
        self.assertEqual(fired(make_book(entries, recursive_scan=True), ["Dottore?"]), ["Dottore"])

    def test_semantic_missing_package_is_reported(self):
        book = make_book([{"comment": "E", "keys": ["zzz"], "content": "c"}], semantic_enabled=True)
        result = activate(book, ["hello"])
        self.assertEqual(result["entries"], [])
        # Either the package is missing (note) or it ran; both must not crash
        self.assertIsInstance(result["notes"], list)


class ImportTests(SimpleTestCase):
    ST_FILE = {"entries": {
        "0": {"uid": 0, "key": ["Dottore"], "keysecondary": ["lab"], "selectiveLogic": 3,
              "comment": "Doc", "content": "Scientist.", "constant": False, "disable": False,
              "order": 120, "caseSensitive": None, "matchWholeWords": None, "scanDepth": 3},
        "1": {"uid": 1, "key": [], "comment": "World", "content": "Magic.", "constant": True,
              "disable": True, "order": 10},
    }}

    def test_sillytavern_world_info(self):
        book = normalize_book(self.ST_FILE)
        doc, world = book["entries"]
        self.assertEqual(doc["keys"], ["Dottore"])
        self.assertEqual(doc["secondary_keys"], ["lab"])
        self.assertEqual(doc["selective_logic"], "AND_ALL")
        self.assertEqual(doc["order"], 120)
        self.assertEqual(doc["scan_depth"], 3)
        self.assertIsNone(doc["case_sensitive"])
        self.assertTrue(world["constant"])
        self.assertFalse(world["enabled"])

    def test_character_card_v2(self):
        card = {"spec": "chara_card_v2", "data": {"name": "Rose", "character_book": {
            "name": "Rose's book", "scan_depth": 6,
            "entries": [{"keys": ["garden"], "content": "She loves it.", "enabled": True,
                         "insertion_order": 7, "secondary_keys": [], "extensions": {"match_whole_words": False}}],
        }}}
        book = normalize_book(card)
        self.assertEqual(book["title"], "Rose's book")
        self.assertEqual(book["settings"]["scan_depth"], 6)
        entry = book["entries"][0]
        self.assertEqual(entry["order"], 7)
        self.assertFalse(entry["match_whole_words"])

    def test_old_native_format(self):
        book = normalize_book({"entries": [
            {"id": 1, "key": "Dottore, Doctor", "tags": ["npc"], "priority": 40, "enabled": True, "value": "x"}]})
        entry = book["entries"][0]
        self.assertEqual(entry["keys"], ["Dottore", "Doctor"])
        self.assertEqual(entry["content"], "x")
        self.assertEqual(entry["order"], 40)

    def test_round_trip_through_sillytavern_export(self):
        book = normalize_book(self.ST_FILE)
        again = normalize_book(to_sillytavern(book))
        for a, b in zip(book["entries"], again["entries"]):
            self.assertEqual(a, b)

    def test_duplicate_uids_fixed(self):
        book = normalize_book({"entries": [{"uid": 1, "keys": ["a"], "content": "x"},
                                           {"uid": 1, "keys": ["b"], "content": "y"}]})
        self.assertEqual(len({e["uid"] for e in book["entries"]}), 2)


@override_settings(MEDIA_ROOT="/tmp/narrative-test-media")
class InflectedLanguageTests(SimpleTestCase):
    """Ukrainian, Polish and similar: other endings are caught, apostrophes count as one, English stays exact."""

    def book(self, **settings):
        return make_book([{"comment": "Dragon", "keys": ["дракон"], "content": "A dragon."},
                          {"comment": "Fort", "keys": ["Червона Фортеця"], "content": "A fort."},
                          {"comment": "Mint", "keys": ["м'ята"], "content": "Mint."},
                          {"comment": "Cat", "keys": ["кіт"], "content": "A cat."}], **settings)

    def test_other_endings(self):
        book = self.book()
        self.assertEqual(fired(book, ["Я бачу дракона"]), ["Dragon"])
        self.assertEqual(fired(book, ["Драконів троє"]), ["Dragon"])
        self.assertEqual(fired(book, ["біля Червоної Фортеці"]), ["Fort"])
        self.assertEqual(fired(book, ["Вона пахла м’ятою"]), ["Mint"])  # another apostrophe and ending
        self.assertEqual(fired(book, ["у кітелі"]), [])  # short words stay exact
        self.assertEqual(fired(book, ["кіт спить"]), ["Cat"])

    def test_exact_when_switched_off_and_for_english(self):
        self.assertEqual(fired(self.book(flexible_endings=False), ["Я бачу дракона"]), [])
        english = make_book([{"comment": "Dragon", "keys": ["dragon"], "content": "x"}])
        self.assertEqual(fired(english, ["dragons"]), [])
        self.assertEqual(fired(make_book([{"comment": "D", "keys": ["dragon"], "content": "x"}], flexible_endings=True),
                               ["dragons"]), ["D"])

    def test_notes_always_and_the_card_only_when_asked(self):
        book = self.book()
        self.assertEqual([e["comment"] for e in activate(book, ["Привіт"], notes_text="Прилітає дракон")["entries"]],
                         ["Dragon"])
        self.assertEqual(activate(book, ["Привіт"], card_text="Боїться драконів")["entries"], [])
        on = self.book(scan_card=True)
        self.assertEqual([e["comment"] for e in activate(on, ["Привіт"], card_text="Боїться драконів")["entries"]],
                         ["Dragon"])


class WorldbookBackgroundJobTests(TransactionTestCase):
    """Word forms and Expand in the background: the result is saved and waits until added or dismissed."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="annbg", password="pw12345!")
        self.client.force_login(self.user)

    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type="application/json")

    def test_word_forms_in_the_background(self):
        import time
        from unittest import mock
        from django.core.cache import cache
        from mainapp import views
        cache.clear()
        self.post_json(reverse("worldbook_create"), {"title": "Bg"})
        wb = Worldbook.objects.get(author=self.user)
        url = reverse("worldbook_forms", args=[wb.slug])
        self.assertEqual(self.client.get(url).json()["status"], "none")
        with mock.patch.object(views, "word_forms", return_value={0: ["Києві"]}):
            started = self.post_json(url, {"book": {"title": "Bg", "entries": []}, "background": True}).json()
            self.assertEqual(started["status"], "running")
            for _ in range(50):  # the page polls the same way
                job = self.client.get(url).json()
                if job["status"] != "running":
                    break
                time.sleep(0.05)
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["result"]["forms"], {"0": ["Києві"]})
        cache.clear()  # a restart loses the cache, not the result
        self.assertEqual(self.client.get(url).json()["status"], "done")  # still waiting after being shown
        self.client.get(url + "?clear=1")  # they added or dismissed it
        self.assertEqual(self.client.get(url).json()["status"], "none")



class WorldbookViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="ann", password="pw12345!")
        self.client.force_login(self.user)

    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type="application/json")

    def test_create_with_import_then_test_and_export(self):
        resp = self.post_json(reverse("worldbook_create"),
                              {"title": "Teyvat", "import": ImportTests.ST_FILE})
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["count"], 2)
        wb = Worldbook.objects.get(author=self.user)

        page = self.client.get(reverse("worldbook_detail", args=[wb.slug]))
        self.assertContains(page, "Teyvat")

        book = page.context["worldbook_json"]
        resp = self.post_json(reverse("worldbook_test", args=[wb.slug]),
                              {"book": book, "messages": ["Dottore's lab"]})
        self.assertEqual([r["label"] for r in resp.json()["report"]], ["Doc"])

        resp = self.client.get(reverse("worldbook_export", args=[wb.slug]) + "?format=sillytavern")
        self.assertIn('"0"', resp.content.decode())

    def test_word_forms_are_offered_not_saved(self):
        from unittest import mock
        from mainapp import ai_client
        self.post_json(reverse("worldbook_create"), {"title": "Україна"})
        wb = Worldbook.objects.get(author=self.user)
        book = {"title": "Україна", "entries": [
            {"uid": 0, "comment": "Kyiv", "keys": ["Київ"], "content": "The capital."},
            {"uid": 1, "comment": "Dragon", "keys": ["дракон"], "content": "A dragon."},
            {"uid": 2, "comment": "Rx", "keys": ["/dra.on/i"], "content": "x"}]}
        answer = '{"forms": {"0": ["Києва", "Києві", "київський", "Київ"], "1": ["дракона", "драконів"]}}'
        with mock.patch.object(ai_client, "complete", return_value=answer) as call:
            data = self.post_json(reverse("worldbook_forms", args=[wb.slug]), {"book": book}).json()
        self.assertEqual(data["forms"], {"0": ["Києва", "Києві", "київський"]})  # endings are caught already
        self.assertNotIn("/dra.on/i", call.call_args[0][2][1]["content"])  # regex keys aren't sent
        self.assertNotIn("Києві", json.dumps(Worldbook.objects.get(id=wb.id).json_file.read().decode()))
        with mock.patch.object(ai_client, "complete", side_effect=ai_client.AIError("No connection.")):
            self.assertEqual(self.post_json(reverse("worldbook_forms", args=[wb.slug]), {"book": book}).status_code, 502)
        self.assertContains(self.client.get(reverse("worldbook_detail", args=[wb.slug])), 'id="formsBtn"')

    def expand_book(self):
        return {"title": "Teyvat", "based_on": "Genshin Impact", "entries": [
            {"uid": 0, "comment": "Dottore", "keys": ["Dottore"], "content": "The Second of the Harbingers."},
            {"uid": 1, "comment": "Sumeru", "keys": ["Sumeru"], "content": "A nation of wisdom."}]}

    def run_expand(self, book, what, research, answer, uid=None):
        from unittest import mock
        from mainapp import ai_client
        from users.models import ConnectionProfile
        self.post_json(reverse("worldbook_create"), {"title": "Teyvat"})
        wb = Worldbook.objects.get(author=self.user)
        profile = ConnectionProfile.objects.create(user=self.user, name="OR", api_key="k", model="x/y",
                                                   provider=ConnectionProfile.PROVIDER_OPENROUTER)
        message = {"content": research, "annotations": [{"url_citation": {"url": "https://wiki.example/dottore"}}]}
        with mock.patch.object(ai_client, "resolve", return_value=(profile, "x/y")), \
                mock.patch.object(ai_client, "complete_message", return_value=(message, 0.01)) as web, \
                mock.patch.object(ai_client, "complete", return_value=answer) as ask:
            body = {"book": book, "what": what, **({"uid": uid} if uid is not None else {})}
            resp = self.post_json(reverse("worldbook_expand", args=[wb.slug]), body)
        return resp, web, ask

    def test_expand_from_the_web(self):
        answer = json.dumps({"canon": True, "entries": {
            "0": {"keys": ["Il Dottore", "Zandik", "dottore"], "add": "He experiments on himself."},
            "1": {"keys": [], "add": "A nation of wisdom."}},  # repeats the entry: dropped
            "new": [{"title": "Akademiya", "keys": ["Akademiya"], "content": "Sumeru's school."},
                    {"title": "Sumeru", "keys": ["Sumeru"], "content": "dup"}]})
        resp, web, ask = self.run_expand(self.expand_book(), ["keys", "lore", "new"], "Dottore, also Zandik...", answer)
        data = resp.json()
        self.assertEqual(data["origin"], "web")
        self.assertEqual(data["entries"], {"0": {"keys": ["Il Dottore", "Zandik"], "add": "He experiments on himself."}})
        self.assertEqual([n["title"] for n in data["new"]], ["Akademiya"])
        self.assertEqual(data["sources"], ["https://wiki.example/dottore"])
        self.assertIn("Genshin Impact", web.call_args[0][2][1]["content"])  # the web search is about the work
        self.assertIn("Research:", ask.call_args[0][2][0]["content"])

    def test_expand_an_own_world_is_invented(self):
        book = {**self.expand_book(), "based_on": ""}
        answer = json.dumps({"canon": True, "entries": {"0": {"keys": ["the Doctor"]}}, "new": []})
        resp, web, ask = self.run_expand(book, ["keys"], "NOT FOUND", answer)
        data = resp.json()
        self.assertEqual(data["origin"], "invented")
        self.assertIn("invented", data["note"])
        self.assertEqual(data["entries"]["0"]["keys"], ["the Doctor"])

    def test_expand_one_entry_never_adds_new_ones(self):
        answer = json.dumps({"canon": True, "entries": {"1": {"keys": ["Sumeru City"]}},
                             "new": [{"title": "X", "keys": ["X"], "content": "x"}]})
        resp, web, ask = self.run_expand(self.expand_book(), ["keys", "lore", "new"], "Sumeru City...", answer, uid=1)
        data = resp.json()
        self.assertEqual((data["entries"], data["new"]), ({"1": {"keys": ["Sumeru City"], "add": ""}}, []))
        self.assertIn("Sumeru in Genshin Impact", web.call_args[0][2][1]["content"])
        self.assertNotIn("Dottore", ask.call_args[0][2][1]["content"])  # only that entry is sent

    def test_based_on_is_kept_and_shown(self):
        self.post_json(reverse("worldbook_create"), {"title": "Teyvat"})
        wb = Worldbook.objects.get(author=self.user)
        self.post_json(reverse("worldbook_detail", args=[wb.slug]), {**self.expand_book(), "based_on": "Genshin, Sumeru arc"})
        page = self.client.get(reverse("worldbook_detail", args=[wb.slug]))
        self.assertEqual(page.context["worldbook_json"]["based_on"], "Genshin, Sumeru arc")
        self.assertContains(page, 'id="expandBtn"')
        self.assertContains(page, 'id="entryExpandBtn"')

    def test_the_test_panel_reads_a_note(self):
        self.post_json(reverse("worldbook_create"), {"title": "Notes"})
        wb = Worldbook.objects.get(author=self.user)
        book = {"title": "Notes", "entries": [{"uid": 0, "comment": "Keep", "keys": ["Ashen Keep"], "content": "Ruins."}]}
        report = self.post_json(reverse("worldbook_test", args=[wb.slug]),
                                {"book": book, "messages": [], "note": "They reach the Ashen Keep."}).json()["report"]
        self.assertEqual([r["label"] for r in report], ["Keep"])

    def test_once_in_a_chat_for_a_ukrainian_worldbook(self):
        from mainapp.lorebook import save_worldbook
        from mainapp.models import Character
        wb = Worldbook.objects.create(title="Світ", slug="svit", author=self.user)
        save_worldbook(wb, {"title": "Світ", "entries": [{"comment": "Kyiv", "keys": ["Київ"], "content": "Столиця."}]})
        rose = Character.objects.create(name="Rose", slug="rose-forms", author=self.user, worldbook=wb)
        from users.models import ConnectionProfile
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="k", model="test/model")
        self.user.persona_name = "Wren"  # the persona question comes first otherwise
        self.user.save()
        url = reverse("chat", args=[rose.slug])
        page = self.client.get(url)
        self.assertContains(page, 'id="formsHint"')
        self.assertContains(page, reverse("worldbook_detail", args=["svit"]) + "#formsBox")
        self.post_json(url, {"action": "forms_hint_seen"})
        self.assertNotContains(self.client.get(url), 'id="formsHint"')
        english = Worldbook.objects.create(title="World", slug="world-en", author=self.user)
        save_worldbook(english, {"title": "World", "entries": [{"comment": "K", "keys": ["Keep"], "content": "x"}]})
        other = get_user_model().objects.create_user(username="eng", password="pw12345!", persona_name="Ann")
        Character.objects.create(name="Bo", slug="bo-en", author=other, worldbook=english)
        english.author = other
        english.save()
        ConnectionProfile.objects.create(user=other, name="Main", api_key="k", model="test/model")
        self.client.force_login(other)
        self.assertNotContains(self.client.get(reverse("chat", args=["bo-en"])), 'id="formsHint"')

    def test_notes_bring_lore_into_the_chat(self):
        from mainapp.lorebook import save_worldbook
        from mainapp.models import Character
        from mainapp.utils import build_ai_request
        wb = Worldbook.objects.create(title="Keep", slug="keep", author=self.user)
        save_worldbook(wb, {"title": "Keep", "entries": [
            {"comment": "Ashen Keep", "keys": ["Ashen Keep"], "content": "A ruined fortress."},
            {"comment": "Home", "keys": ["Brightwater"], "content": "A river town."}]})
        rose = Character.objects.create(name="Rose", slug="rose-lore", author=self.user,
                                        description="Rose grew up in Brightwater.")
        prompt = build_ai_request(self.user, rose, worldbook_slug="keep", message="Hello",
                                  guidance="Tonight they reach the Ashen Keep.")
        lore = prompt["SystemPrompts"].get("WorldInfo", "")
        self.assertIn("A ruined fortress.", lore)
        self.assertNotIn("A river town.", lore)  # the description isn't read by default
        prompt = build_ai_request(self.user, rose, worldbook_slug="keep", message="Hello",
                                  persistent_guides={"note": "The Ashen Keep looms."})
        self.assertIn("A ruined fortress.", prompt["SystemPrompts"].get("WorldInfo", ""))
        save_worldbook(wb, {"title": "Keep", "settings": {"scan_card": True}, "entries": [
            {"comment": "Home", "keys": ["Brightwater"], "content": "A river town."}]})
        prompt = build_ai_request(self.user, rose, worldbook_slug="keep", message="Hello")
        self.assertIn("A river town.", prompt["SystemPrompts"].get("WorldInfo", ""))

    def test_duplicate_titles_get_unique_slugs(self):
        self.post_json(reverse("worldbook_create"), {"title": "Lore"})
        self.post_json(reverse("worldbook_create"), {"title": "Lore"})
        self.assertEqual(sorted(Worldbook.objects.values_list("slug", flat=True)), ["lore", "lore-2"])

    def test_save_and_delete(self):
        self.post_json(reverse("worldbook_create"), {"title": "Lore"})
        url = reverse("worldbook_detail", args=["lore"])
        resp = self.post_json(url, {"title": "Lore v2", "description": "", "settings": {"scan_depth": 9},
                                    "entries": [{"keys": ["a"], "content": "x"}]})
        self.assertEqual(resp.json()["count"], 1)
        wb = Worldbook.objects.get(slug="lore")
        self.assertEqual(wb.title, "Lore v2")
        self.assertEqual(self.client.get(url).context["worldbook_json"]["settings"]["scan_depth"], 9)

        resp = self.client.post(reverse("worldbook_delete", args=["lore"]))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Worldbook.objects.exists())

    def test_other_users_book_is_hidden(self):
        other = get_user_model().objects.create_user(username="bob", password="pw12345!")
        Worldbook.objects.create(title="Secret", slug="secret", author=other)
        self.assertEqual(self.client.get(reverse("worldbook_detail", args=["secret"])).status_code, 404)
        self.assertEqual(self.client.post(reverse("worldbook_delete", args=["secret"])).status_code, 404)


def _no_default_fixes(user):
    """Most tests start from no habits being fixed (a real account starts with the leaked-markup fix on)."""
    from mainapp.bulba import watch
    watch.save_user_data(user, {**watch.user_data(user), "fix": [], "fix_known": False})


class ChatPromptTests(TestCase):
    """The chat view, with OpenRouter replaced by a fake."""

    def setUp(self):
        import shutil
        import tempfile
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

        from mainapp.models import Character
        from users.models import ConnectionProfile

        self.user = get_user_model().objects.create_user(username="chatter", password="pw12345!")
        _no_default_fixes(self.user)
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="test-key", model="test/model")
        self.character = Character.objects.create(name="Rose", slug="rose-chat-test", author=self.user,
                                                  initial_message="Hello, traveller.")
        self.client.force_login(self.user)
        self.url = reverse("chat", args=[self.character.slug])
        self.sent = []      # payloads of the main chat calls
        self.all_calls = []  # every payload, including emotion/summary calls
        self.reply_status = 200

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        from unittest import mock
        self.all_calls.append(json)
        first = json["messages"][0]["content"]
        is_emotion = "response_format" in json
        is_summary = first.startswith(("Existing summary", "Summarize this entire"))
        if not (is_emotion or is_summary):
            self.sent.append(json)
        resp = mock.Mock()
        resp.status_code = self.reply_status
        payload = ({"choices": [{"message": {"content": "A reply."}}]} if self.reply_status < 400
                   else {"error": {"message": "Invalid credentials"}})
        resp.json.return_value = payload
        return resp

    def post(self, data):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            return self.client.post(self.url, json.dumps(data), content_type="application/json")

    def saved_messages(self, chat=None):
        from mainapp import chats
        return chats.read(chat or self.character.chats.first())["messages"]

    def test_history_is_sent_once(self):
        self.post({"action": "chat", "message": "Where is the tower?"})
        self.post({"action": "chat", "message": "Let's go there."})
        messages = self.sent[-1]["messages"]
        joined = "\n".join(m["content"] for m in messages)
        self.assertNotIn("[CHAT HISTORY]", joined)
        self.assertNotIn("[LAST USER MESSAGE]", joined)
        self.assertEqual(joined.count("Where is the tower?"), 1)
        self.assertEqual(messages[-1]["role"], "user")  # their words, then the app's short notes (🛡 keep out…)
        self.assertEqual(messages[-1]["content"].split("\n\n[")[0], "Let's go there.")

    def test_regenerate_does_not_add_empty_user_message(self):
        self.post({"action": "chat", "message": "Hi!"})
        before = self.saved_messages()
        self.post({"action": "regenerate"})
        after = self.saved_messages()
        self.assertEqual(len(after), len(before))
        self.assertEqual([m[0] for m in after], ["assistant", "user", "assistant"])
        self.assertFalse(any(m[0] == "user" and not m[2] for m in after))
        self.assertEqual(self.sent[-1]["messages"][-1]["content"].split("\n\n[")[0], "Hi!")

    def test_ai_error_is_shown_and_user_message_kept(self):
        self.reply_status = 401
        resp = self.post({"action": "chat", "message": "Hello?"})
        self.assertEqual(resp.status_code, 502)
        self.assertIn("Invalid credentials", resp.json()["error"])
        self.assertEqual([m[0] for m in self.saved_messages()], ["assistant", "user"])
        # Regenerate then answers the kept message
        self.reply_status = 200
        self.post({"action": "regenerate"})
        self.assertEqual([m[0] for m in self.saved_messages()], ["assistant", "user", "assistant"])

    def test_emotion_detection_can_be_turned_off(self):
        from users.models import TaskSetting
        self.post({"action": "chat", "message": "Hi"})
        self.assertTrue(any("response_format" in c for c in self.all_calls))
        TaskSetting.objects.create(user=self.user, task="emotion", enabled=False)
        self.all_calls.clear()
        self.post({"action": "chat", "message": "Hi again"})
        self.assertFalse(any("response_format" in c for c in self.all_calls))

    def test_summary_append_only_covers_new_messages(self):
        self.post({"action": "chat", "message": "We enter the cave."})
        self.post({"action": "summarize", "mode": "append"})
        summary_call = self.all_calls[-1]["messages"][1]["content"]
        self.assertIn("We enter the cave.", summary_call)

        self.post({"action": "chat", "message": "A dragon wakes up."})
        self.post({"action": "summarize", "mode": "append"})
        summary_call = self.all_calls[-1]["messages"][1]["content"]
        self.assertIn("A dragon wakes up.", summary_call)
        self.assertNotIn("We enter the cave.", summary_call)

        resp = self.post({"action": "summarize", "mode": "append"})
        self.assertFalse(resp.json()["success"])  # nothing new

    def test_automatic_summary_is_flagged_when_due(self):
        from users.models import TaskSetting
        TaskSetting.objects.create(user=self.user, task="summary", mode="auto", interval=4)
        TaskSetting.objects.create(user=self.user, task="memory", enabled=False)  # new chats: the manual summary
        first = self.post({"action": "chat", "message": "One"}).json()  # greeting + 2 = 3 messages
        self.assertFalse(first["summary_due"])
        second = self.post({"action": "chat", "message": "Two"}).json()  # 5 messages
        self.assertTrue(second["summary_due"])

    def test_chat_page_redirects_without_connection(self):
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).delete()
        resp = self.client.get(self.url)
        self.assertRedirects(resp, reverse("users:welcome"), fetch_redirect_response=False)


class TaskRoutingTests(TestCase):
    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="router", password="pw12345!")
        self.main = ConnectionProfile.objects.create(user=self.user, name="Main", api_key="k1", model="big/model")
        self.cheap = ConnectionProfile.objects.create(user=self.user, name="Cheap", api_key="k2", model="small/model")

    def test_task_without_setting_uses_main(self):
        from mainapp.ai_client import resolve
        self.assertEqual(resolve(self.user, "summary"), (self.main, "big/model"))

    def test_task_follows_main_chat_model_override(self):
        from mainapp.ai_client import resolve
        from users.models import TaskSetting
        TaskSetting.objects.create(user=self.user, task="chat", profile=self.main, model="big/other")
        self.assertEqual(resolve(self.user, "summary"), (self.main, "big/other"))

    def test_main_connection_picked_again_still_follows_the_chat_override(self):
        """The model box says "Same as main chat": picking the main chat's own connection with the box empty
        keeps the main chat's model (it used to fall back to the connection's own model)."""
        from mainapp.ai_client import resolve
        from users.models import TaskSetting
        TaskSetting.objects.create(user=self.user, task="chat", profile=self.main, model="big/other")
        TaskSetting.objects.create(user=self.user, task="trackers", profile=self.main)
        self.assertEqual(resolve(self.user, "trackers"), (self.main, "big/other"))
        TaskSetting.objects.create(user=self.user, task="summary", profile=self.cheap)  # another connection: its own
        self.assertEqual(resolve(self.user, "summary"), (self.cheap, "small/model"))

    def test_screen_follows_the_chat_unless_it_has_its_own(self):
        from mainapp.ai_client import resolve
        from users.models import TaskSetting
        TaskSetting.objects.create(user=self.user, task="chat", profile=self.main, model="big/other")
        self.assertEqual(resolve(self.user, "screen"), (self.main, "big/other"))
        TaskSetting.objects.create(user=self.user, task="screen", profile=self.cheap)
        self.assertEqual(resolve(self.user, "screen"), (self.cheap, "small/model"))
        self.assertEqual(resolve(self.user, "chat"), (self.main, "big/other"))  # the chat page keeps its own

    def test_bulba_reads_each_model_by_its_own_name(self):
        """A model missing from our list (Gemini 4 Neon) is named as itself, not as its nearest relative."""
        from mainapp.bulba import connections
        from mainapp.models import BulbaSession
        self.main.model = "google/gemini-4-neon"
        self.main.save()
        result, _ = connections.tool_read_connections(BulbaSession.objects.create(user=self.user, mode="chat"), {})
        self.assertEqual(result["jobs"]["summary"]["model_name"], "Gemini 4 Neon")
        self.assertEqual(result["connections"][0]["model_name"], "Gemini 4 Neon")
        from mainapp import model_profiles
        self.assertEqual(model_profiles.for_style("google/gemini-4-neon")["id"], "gemini-4-neon")
        self.assertEqual(model_profiles.for_style("google/gemini-4-carbon")["id"], "gemini-4-argon")

    def test_task_with_own_profile_and_override(self):
        from mainapp.ai_client import resolve
        from users.models import TaskSetting
        TaskSetting.objects.create(user=self.user, task="summary", profile=self.cheap)
        self.assertEqual(resolve(self.user, "summary"), (self.cheap, "small/model"))
        TaskSetting.objects.filter(task="summary").update(model="small/v2")
        self.assertEqual(resolve(self.user, "summary"), (self.cheap, "small/v2"))

    def test_request_goes_to_profile_url_with_its_key(self):
        from unittest import mock
        from mainapp.ai_client import complete
        from users.models import ConnectionProfile, TaskSetting
        local = ConnectionProfile.objects.create(user=self.user, name="Local", provider="openai_compatible",
                                                 base_url="http://localhost:5001/v1/", model="local-model")
        TaskSetting.objects.create(user=self.user, task="emotion", profile=local)
        with mock.patch("mainapp.ai_client.requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
            self.assertEqual(complete(self.user, "emotion", [], temperature=0, max_tokens=None), "ok")
        url, = post.call_args.args
        self.assertEqual(url, "http://localhost:5001/v1/chat/completions")
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])
        self.assertEqual(post.call_args.kwargs["json"], {"model": "local-model", "messages": [], "temperature": 0})

    def test_error_inside_200_response(self):
        from unittest import mock
        from mainapp.ai_client import AIError, complete
        with mock.patch("mainapp.ai_client.requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"error": {"message": "Model is overloaded"}}
            with self.assertRaisesMessage(AIError, "Model is overloaded"):
                complete(self.user, "chat", [])

    def test_no_connection(self):
        from mainapp.ai_client import NoConnection, complete
        other = get_user_model().objects.create_user(username="nobody", password="pw12345!")
        with self.assertRaises(NoConnection):
            complete(other, "chat", [])


class ConnectionsPageTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="conn", password="pw12345!")
        self.client.force_login(self.user)
        self.url = reverse("users:api_config")

    def save(self, data):
        return self.client.post(self.url, json.dumps(data), content_type="application/json")

    def test_first_setup_and_key_kept_when_blank(self):
        from users.models import ConnectionProfile, TaskSetting
        resp = self.save({"profiles": [{"id": "new-1", "name": "Main", "provider": "openrouter",
                                        "api_key": "sk-or-secret-1234", "model": "a/b"}], "tasks": []})
        self.assertEqual(resp.status_code, 200, resp.content)
        profile = ConnectionProfile.objects.get(user=self.user)
        self.assertEqual(TaskSetting.objects.get(user=self.user, task="chat").profile, profile)
        # The key never goes back to the browser
        self.assertNotIn("sk-or-secret", resp.content.decode())
        self.assertNotIn("sk-or-secret", self.client.get(self.url).content.decode())

        self.save({"profiles": [{"id": profile.id, "name": "Main", "provider": "openrouter",
                                 "api_key": "", "model": "a/c"}], "tasks": []})
        profile.refresh_from_db()
        self.assertEqual((profile.api_key, profile.model), ("sk-or-secret-1234", "a/c"))

    def test_watch_and_polish_can_have_their_own_model(self):
        from mainapp import ai_client
        from users.models import ConnectionProfile, TaskSetting
        self.save({"profiles": [{"id": "new-1", "name": "Main", "provider": "openrouter", "api_key": "k", "model": "x/mimo"}],
                   "tasks": []})
        self.assertEqual(ai_client.resolve(self.user, "polish")[1], ai_client.BULBA_MODEL)  # nothing chosen: as before
        watch_off = ai_client.get_task_setting(self.user, "watch")
        watch_off.enabled = False
        watch_off.save()
        profile = ConnectionProfile.objects.get(user=self.user)
        self.save({"profiles": [{"id": profile.id, "name": "Main", "provider": "openrouter", "api_key": "", "model": "x/mimo"}],
                   "tasks": [{"task": "polish", "profile_id": profile.id, "model": "google/gemini-flash"},
                             {"task": "watch", "profile_id": None, "model": "google/gemini-pro", "enabled": True}]})
        self.assertEqual(ai_client.resolve(self.user, "polish")[1], "google/gemini-flash")
        self.assertEqual(ai_client.resolve(self.user, "watch")[1], "google/gemini-pro")
        self.assertFalse(TaskSetting.objects.get(user=self.user, task="watch").enabled)  # its switch untouched
        self.assertFalse(ai_client.TASKS["polish"].get("hidden"))  # listed on the Connections page

    def test_task_can_point_at_new_profile(self):
        from users.models import TaskSetting
        resp = self.save({
            "profiles": [
                {"id": "new-1", "name": "Main", "provider": "openrouter", "api_key": "k", "model": "big"},
                {"id": "new-2", "name": "Cheap", "provider": "openrouter", "api_key": "k", "model": "small"},
            ],
            "tasks": [{"task": "summary", "profile_id": "new-2", "model": "", "mode": "auto", "interval": 6}],
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        ts = TaskSetting.objects.get(user=self.user, task="summary")
        self.assertEqual((ts.profile.name, ts.mode, ts.interval), ("Cheap", "auto", 6))

    def test_validation(self):
        resp = self.save({"profiles": [{"id": "new-1", "name": "Main", "provider": "openrouter",
                                        "api_key": "", "model": "a/b"}]})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("API key", resp.json()["error"])
        resp = self.save({"profiles": [{"id": "new-1", "name": "Local", "provider": "openai_compatible",
                                        "base_url": "localhost", "model": "m"}]})
        self.assertIn("base URL", resp.json()["error"])

    def test_removing_profile_resets_tasks(self):
        from users.models import ConnectionProfile, TaskSetting
        self.save({"profiles": [
            {"id": "new-1", "name": "Main", "provider": "openrouter", "api_key": "k", "model": "big"},
            {"id": "new-2", "name": "Cheap", "provider": "openrouter", "api_key": "k", "model": "small"}],
            "tasks": [{"task": "summary", "profile_id": "new-2"}]})
        main = ConnectionProfile.objects.get(name="Main")
        self.save({"profiles": [{"id": main.id, "name": "Main", "provider": "openrouter", "model": "big"}],
                   "tasks": [{"task": "summary", "profile_id": None}]})
        self.assertIsNone(TaskSetting.objects.get(user=self.user, task="summary").profile)
        self.assertEqual(ConnectionProfile.objects.filter(user=self.user).count(), 1)


class TrackerLogicTests(SimpleTestCase):
    def config(self, *ids, **extra):
        from mainapp.trackers import normalize_config
        return normalize_config({"trackers": {i: {"on": True} for i in ids}, **extra})

    def spec(self, tid, config=None):
        from mainapp.trackers import tracker_spec
        return tracker_spec(tid, config or self.config(tid))

    def test_defaults_only_world_on(self):
        from mainapp.trackers import enabled_trackers, normalize_config
        self.assertEqual([s["id"] for s in enabled_trackers(normalize_config({}))], ["world"])

    def test_object_merge_respects_locks(self):
        from mainapp.trackers import merge
        old = {"location": "Tavern", "weather": "Rain"}
        new = merge(self.spec("world"), old, {"location": "Docks", "weather": "Sun", "bogus": 1},
                    {"world.weather"})
        self.assertEqual(new, {"location": "Docks", "weather": "Rain"})

    def test_list_merge_locks_fields_and_keeps_locked_items(self):
        from mainapp.trackers import merge
        spec = self.spec("characters")
        old = [{"name": "Rose", "mood": "calm", "appearance": "", "outfit": "red coat", "thoughts": ""},
               {"name": "Guard", "mood": "bored", "appearance": "", "outfit": "", "thoughts": ""}]
        update = [{"name": "rose", "mood": "angry", "outfit": "nothing"}]  # Guard dropped
        locks = {"characters[rose].outfit", "characters[guard].mood"}
        result = merge(spec, old, update, locks)
        self.assertEqual([(i["name"], i["mood"], i["outfit"]) for i in result],
                         [("rose", "angry", "red coat"), ("Guard", "bored", "")])

    def test_coercion(self):
        from mainapp.trackers import coerce_tracker
        rel = coerce_tracker(self.spec("relationships"), [
            {"name": "Rose", "affection": "250", "trust": "about 40", "tension": None},
            {"name": "rose", "affection": 1},  # duplicate key
            {"affection": 5},                  # no key
        ])
        self.assertEqual(len(rel), 1)
        self.assertEqual((rel[0]["affection"], rel[0]["trust"], rel[0]["tension"]), (100, 40, 0))
        world = coerce_tracker(self.spec("world"), {"present": "Rose, Guard; Cat"})
        self.assertEqual(world["present"], ["Rose", "Guard", "Cat"])

    def test_custom_fields(self):
        from mainapp.trackers import coerce_tracker, enabled_trackers
        config = self.config("custom", custom_fields=[
            {"label": "Gold coins", "type": "number"}, {"label": "Sanity", "type": "meter", "min": 0, "max": 10},
            {"label": ""}, {"label": "Gold coins"}])
        self.assertEqual([f["key"] for f in config["custom_fields"]], ["gold_coins", "sanity", "gold_coins_"])
        spec = self.spec("custom", config)
        self.assertEqual(coerce_tracker(spec, {"gold_coins": "12 gp", "sanity": 99}), {"gold_coins": 12, "sanity": 10})
        # A custom tracker with no fields is not "on"
        self.assertNotIn("custom", [s["id"] for s in enabled_trackers(self.config("custom"))])

    def test_parse_update_tolerates_fences(self):
        from mainapp.trackers import parse_update
        self.assertEqual(parse_update('Sure!\n```json\n{"world": {"time": "dusk"}}\n```'), {"world": {"time": "dusk"}})
        with self.assertRaises(ValueError):
            parse_update("I cannot do that")

    def test_apply_update_only_and_prompt_text(self):
        from mainapp.trackers import apply_update, format_for_prompt, normalize_state
        config = self.config("world", "relationships")
        config["trackers"]["relationships"]["prompt"] = False
        state = normalize_state({}, config)
        changed = apply_update(config, state, {
            "world": {"location": "Lab", "present": ["Rose"]},
            "relationships": [{"name": "Rose", "trust": 30}],
            "stats": [{"name": "HP", "value": 3}],  # not enabled: ignored
        }, only=None)
        self.assertEqual(changed, ["world", "relationships"])
        text = format_for_prompt(config, state)
        self.assertIn("Location: Lab", text)
        self.assertNotIn("Rose: ", text)  # relationships not added to the prompt

        changed = apply_update(config, state, {"world": {"location": "Street"}, "relationships": []},
                               only=["relationships"])
        self.assertEqual(state["values"]["world"]["location"], "Lab")
        self.assertEqual(changed, ["relationships"])


class TrackerChatTests(ChatPromptTests):
    """Tracker actions in the chat view (reuses the fake AI from ChatPromptTests)."""

    def setUp(self):
        super().setUp()
        self.character.tracker_config = {"trackers": {"world": {"on": True}, "characters": {"on": True}}}
        self.character.save()
        self.tracker_reply = '{"world": {"location": "Alchemy lab", "weather": "storm"}}'

    def fake_post(self, url, headers=None, json=None, timeout=None):
        from unittest import mock
        if json["messages"][0]["content"].startswith("You keep the story-state trackers"):
            self.all_calls.append(json)
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": self.tracker_reply}}]}
            return resp
        return super().fake_post(url, headers, json, timeout)

    def test_update_save_lock_and_prompt(self):
        reply = self.post({"action": "chat", "message": "I step into the lab."}).json()
        self.assertTrue(reply["trackers_due"])  # default: automatic every 2 messages

        state = self.post({"action": "update_trackers"}).json()["state"]
        self.assertEqual(state["values"]["world"]["location"], "Alchemy lab")
        self.assertEqual(state["upto"], 3)

        # Lock the weather by hand, then the AI tries to change it
        state["values"]["world"]["weather"] = "clear"
        state["locks"] = ["world.weather"]
        self.post({"action": "save_trackers", "values": state["values"], "locks": state["locks"]})
        self.tracker_reply = '{"world": {"weather": "hail", "time": "midnight"}}'
        state = self.post({"action": "update_trackers"}).json()["state"]
        self.assertEqual(state["values"]["world"]["weather"], "clear")
        self.assertEqual(state["values"]["world"]["time"], "midnight")

        # The state reaches the main prompt
        self.post({"action": "chat", "message": "What time is it?"})
        system_text = "\n".join(m["content"] for m in self.sent[-1]["messages"] if m["role"] == "system")
        self.assertIn("Location: Alchemy lab", system_text)

    def test_bad_tracker_reply_is_reported(self):
        self.tracker_reply = "Sorry, I can't."
        resp = self.post({"action": "update_trackers"}).json()
        self.assertFalse(resp["success"])
        self.assertIn("JSON", resp["error"])

    def test_no_trackers_means_not_due(self):
        self.character.tracker_config = {"trackers": {"world": {"on": False}}}
        self.character.save()
        self.assertFalse(self.post({"action": "chat", "message": "Hi"}).json()["trackers_due"])

    def test_setup_page_saves_config(self):
        url = reverse("tracker_setup", args=[self.character.slug])
        self.assertEqual(self.client.get(url).status_code, 200)
        resp = self.client.post(url, json.dumps({"trackers": {"stats": {"on": True, "prompt": False}},
                                                 "layout": {"side": "left", "hud": False}}),
                                content_type="application/json")
        config = resp.json()["config"]
        self.assertTrue(config["trackers"]["stats"]["on"])
        self.assertFalse(config["trackers"]["stats"]["prompt"])
        self.assertEqual((config["layout"]["side"], config["layout"]["hud"]), ("left", False))


class SamplerTests(SimpleTestCase):
    def test_everything_off_by_default_and_clamped(self):
        from mainapp.samplers import normalize, to_api_params
        values = normalize({"temperature": {"on": True, "value": 9}, "top_k": {"value": "abc"}})
        self.assertEqual(values["temperature"], {"on": True, "value": 2})
        self.assertEqual(values["top_k"], {"on": False, "value": 0})
        self.assertEqual(to_api_params(normalize({}), "any/model"), ({}, []))

    def test_params_and_model_guard(self):
        from mainapp.samplers import normalize, to_api_params
        values = normalize({
            "temperature": {"on": True, "value": 0.7}, "top_p": {"on": True, "value": 0.9},
            "max_tokens": {"on": True, "value": 4000}, "context_size": {"on": True, "value": 8000},
            "reasoning_effort": {"on": True, "value": "high"}, "stop": {"on": True, "value": "\\nUser:, ###"},
        })
        params, skipped = to_api_params(values, "mistralai/mistral-large")
        self.assertEqual(params, {"temperature": 0.7, "top_p": 0.9, "max_tokens": 4000,
                                  "reasoning": {"effort": "high"}, "stop": ["\nUser:", "###"]})
        self.assertEqual(skipped, [])
        for model in ("anthropic/claude-opus-5.5", "anthropic/claude-opus-4.7", "anthropic/claude-sonnet-5.5",
                      "anthropic/claude-fable-5.1"):
            params, skipped = to_api_params(values, model)
            self.assertNotIn("temperature", params, model)
            self.assertEqual(sorted(skipped), ["temperature", "top_p"])
        for model in ("anthropic/claude-sonnet-4.6", "anthropic/claude-haiku-4.5"):
            self.assertIn("temperature", to_api_params(values, model)[0], model)
        # Opus 4.6 takes temperature only with thinking off (here thinking is on: effort "high")
        self.assertNotIn("temperature", to_api_params(values, "anthropic/claude-opus-4.6")[0])
        values["reasoning_effort"] = {"on": True, "value": "off"}
        self.assertEqual(to_api_params(values, "anthropic/claude-opus-4.6")[0]["temperature"], 0.7)

    def test_trim_history_keeps_newest_and_starts_with_user(self):
        from mainapp.samplers import normalize, trim_history
        system = [{"role": "system", "content": "s" * 300}]
        chat = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"{i} " + "x" * 297} for i in range(10)]
        values = normalize({"context_size": {"on": True, "value": 1024}})
        kept, dropped = trim_history(system, chat, values)
        self.assertEqual(kept[-1], chat[-1])
        self.assertEqual(kept[0]["role"], "user")
        self.assertEqual(dropped, len(chat) - len(kept))
        self.assertTrue(0 < len(kept) < len(chat))
        # Off = nothing trimmed
        self.assertEqual(trim_history(system, chat, normalize({}))[1], 0)


class SamplerChatTests(ChatPromptTests):
    def test_samplers_sent_as_parameters_not_prompt_text(self):
        from mainapp.models import ChatSettings
        ChatSettings.objects.update_or_create(author=self.user, defaults={"samplers": {
            "temperature": {"on": True, "value": 0.6}, "max_tokens": {"on": True, "value": 1234}}})
        self.post({"action": "chat", "message": "Hello"})
        payload = self.sent[-1]
        self.assertEqual((payload["temperature"], payload["max_tokens"]), (0.6, 1234))
        self.assertNotIn("sampling", payload)
        self.assertFalse(any("[CORE SETTINGS]" in m["content"] for m in payload["messages"]))

    def test_sampler_page_saves(self):
        url = reverse("samplers")
        self.assertContains(self.client.get(url), "test/model")
        resp = self.client.post(url, json.dumps({"verbosity": {"on": True, "value": "low"}}),
                                content_type="application/json")
        self.assertEqual(resp.json()["samplers"]["verbosity"], {"on": True, "value": "low"})


ST_PRESET = {
    "temperature": 0.9, "top_p": 1, "top_k": 0, "openai_max_tokens": 900, "reasoning_effort": "auto",
    "squash_system_messages": False, "continue_nudge_prompt": "[Go on]", "assistant_prefill": "",
    "extensions": {"regex_scripts": [{"scriptName": "Pretty"}]}, "function_calling": True,
    "prompts": [
        {"identifier": "main", "name": "Main", "role": "system", "content": "You are {{char}}. {{getvar::tone}}"},
        {"identifier": "hdr", "name": "── Toggles", "role": "system", "content": ""},
        {"identifier": "tone", "name": "Grim tone", "role": "system", "content": "{{setvar::tone::Be grim.}}{{// note}}"},
        {"identifier": "nudge", "name": "Nudge", "role": "user", "content": "[Stay in character]",
         "injection_position": 1, "injection_depth": 0, "injection_order": 100},
        {"identifier": "deep", "name": "Deep", "role": "system", "content": "DEEP",
         "injection_position": 1, "injection_depth": 2},
        {"identifier": "chatHistory", "name": "Chat History", "marker": True},
        {"identifier": "charDescription", "name": "Char Description", "marker": True},
        {"identifier": "worldInfoAfter", "name": "World Info (after)", "marker": True},
        {"identifier": "jailbreak", "name": "Post-History", "role": "system", "content": "Reply as {{char}} only."},
        {"identifier": "orphan", "name": "Not in order", "content": "x"},
    ],
    "prompt_order": [
        {"character_id": 100000, "order": [{"identifier": "main", "enabled": True}]},
        {"character_id": 100001, "order": [
            {"identifier": "main", "enabled": True}, {"identifier": "charDescription", "enabled": True},
            {"identifier": "hdr", "enabled": True}, {"identifier": "tone", "enabled": True},
            {"identifier": "nudge", "enabled": True}, {"identifier": "deep", "enabled": True},
            {"identifier": "worldInfoAfter", "enabled": True},
            {"identifier": "chatHistory", "enabled": True}, {"identifier": "jailbreak", "enabled": True}]},
    ],
}
HISTORY = [{"role": "assistant", "content": "Hello."}, {"role": "user", "content": "Hi."},
           {"role": "assistant", "content": "What now?"}, {"role": "user", "content": "Let's go."}]
NAMES = {"char": "Rose", "user": "Ann"}


class PresetImportTests(SimpleTestCase):
    def test_sillytavern_import(self):
        from mainapp.presets import from_any
        preset, _ = from_any(ST_PRESET)
        kinds = [(b["id"], b["kind"]) for b in preset["blocks"]]
        self.assertEqual(kinds[:3], [("main", "prompt"), ("charDescription", "marker"), ("hdr", "header")])
        nudge = next(b for b in preset["blocks"] if b["id"] == "nudge")
        self.assertEqual((nudge["position"], nudge["depth"], nudge["role"]), ("in_chat", 0, "user"))
        s = preset["samplers"]
        self.assertEqual(s["temperature"], {"on": True, "value": 0.9})
        self.assertFalse(s["top_p"]["on"])       # neutral value: left off
        self.assertFalse(s["reasoning_effort"]["on"])  # "auto"
        self.assertEqual(s["max_tokens"], {"on": True, "value": 900})
        self.assertEqual(preset["utility"]["continue_nudge"], "[Go on]")
        self.assertTrue(preset["extras"]["function_calling"])
        self.assertEqual(preset["extras"]["unused_prompts"][0]["identifier"], "orphan")

    def test_round_trip(self):
        from mainapp.presets import from_any, to_sillytavern
        preset, _ = from_any(ST_PRESET)
        again, _ = from_any(to_sillytavern(preset))
        self.assertEqual(again["blocks"], preset["blocks"])
        self.assertEqual(again["samplers"], preset["samplers"])
        # Regex scripts come back complete (all SillyTavern fields filled in) and stay stable
        scripts = to_sillytavern(again)["extensions"]["regex_scripts"]
        self.assertEqual([r["scriptName"] for r in scripts], ["Pretty"])
        self.assertEqual(to_sillytavern(from_any(to_sillytavern(again))[0])["extensions"]["regex_scripts"], scripts)

    def test_native_round_trip_and_bad_file(self):
        from mainapp.presets import from_any, to_native
        preset, _ = from_any(ST_PRESET)
        again, name = from_any(to_native(preset, "Mine"))
        self.assertEqual((again, name), (preset, "Mine"))
        with self.assertRaises(ValueError):
            from_any({"hello": 1})


class MacroTests(SimpleTestCase):
    def test_roll_with_two_colons(self):
        import random
        from mainapp.presets import MacroContext, expand
        ctx = MacroContext({}, random.Random(3))
        for text in ("{{roll::1d20}}", "{{roll:1d20}}", "{{roll 1d20}}"):
            self.assertTrue(1 <= int(expand(text, ctx)) <= 20, text)

    def run_macros(self, text, values=None):
        import random
        from mainapp.presets import MacroContext, expand
        ctx = MacroContext({"char": "Rose", "user": "Ann", "description": "", **(values or {})}, random.Random(3))
        expand(text, ctx, collect=True)
        return expand(text, ctx), ctx

    def test_variables_work_in_any_order(self):
        out, _ = self.run_macros("[{{getvar::mood}}]{{setvar::mood::calm}}")
        self.assertEqual(out, "[calm]")

    def test_conditionals(self):
        out, _ = self.run_macros("{{setvar::g::Noir}}{{#if .g}}G={{getvar::g}}{{/if}}"
                                 "{{#if .missing}}no{{else}}yes{{/if}}{{#if !description}}empty{{/if}}")
        self.assertEqual(out, "G=Noiryesempty")

    def test_misc_macros(self):
        out, ctx = self.run_macros("{{char}}/{{user}}{{// gone}}\n{{trim}}\nA{{noop}} {{roll: 1d1+2}} "
                                   "{{random::x::x}} {{random: y, y}} {{incvar::n}}{{incvar::n}}{{getvar::n}} {{madeup}}")
        self.assertEqual(out, "Rose/AnnA 3 x y 2 {{madeup}}")
        self.assertIn("madeup", ctx.unknown)


class PresetAssemblyTests(SimpleTestCase):
    def assemble(self, preset=None, model="some/model", **opts):
        import random
        from mainapp.presets import assemble, from_any
        preset = preset or from_any(ST_PRESET)[0]
        preset["options"].update(opts)
        return assemble(preset, {"char_description": "An alchemist.", "lore": "[Lore] Dragons exist."},
                        HISTORY, NAMES, model, random.Random(1))

    def test_order_slots_and_injections(self):
        r = self.assemble()
        roles = [(m["role"], m["content"][:12]) for m in r["messages"]]
        self.assertEqual(roles, [
            ("system", "You are Rose"), ("system", "An alchemist"), ("system", "[Lore] Drago"),
            ("assistant", "Hello."), ("user", "Hi."), ("system", "DEEP"), ("assistant", "What now?"),
            ("user", "Let's go."), ("user", "[Stay in cha"), ("system", "Reply as Ros")])
        self.assertEqual(r["messages"][0]["content"], "You are Rose. Be grim.")
        self.assertEqual(r["params"], {"temperature": 0.9, "max_tokens": 900})

    def test_disabled_blocks_and_missing_history(self):
        from mainapp.presets import from_any
        preset = from_any(ST_PRESET)[0]
        for b in preset["blocks"]:
            if b["id"] in ("tone", "chatHistory"):
                b["enabled"] = False
        r = self.assemble(preset)
        self.assertEqual(r["messages"][0]["content"], "You are Rose.")  # variable gone with its block
        self.assertNotIn("Let's go.", [m["content"] for m in r["messages"]])
        self.assertTrue(any("Chat history" in n for n in r["notes"]))

    def test_post_processing_modes(self):
        merged = self.assemble(post_processing="merge")["messages"]
        self.assertEqual(merged[0]["role"], "system")
        self.assertTrue(all(a["role"] != b["role"] for a, b in zip(merged, merged[1:])))

        strict = self.assemble(post_processing="strict")["messages"]
        self.assertEqual([m["role"] for m in strict][:2], ["system", "user"])
        self.assertEqual(sum(m["role"] == "system" for m in strict), 1)

        single = self.assemble(post_processing="single_user")["messages"]
        self.assertEqual(len(single), 1)
        self.assertEqual(single[0]["role"], "user")
        self.assertIn("Ann: Let's go.", single[0]["content"])
        self.assertIn("Rose: What now?", single[0]["content"])

    def test_prefill_dropped_for_models_that_reject_it(self):
        from mainapp.presets import from_any
        preset = from_any(ST_PRESET)[0]
        preset["utility"]["assistant_prefill"] = "*Rose*"
        self.assertEqual(self.assemble(preset, model="mistral/x")["messages"][-1],
                         {"role": "assistant", "content": "*Rose*"})
        r = self.assemble(from_any({**ST_PRESET, "assistant_prefill": "*Rose*"})[0], model="anthropic/claude-opus-5.5")
        self.assertNotEqual(r["messages"][-1]["role"], "assistant")
        self.assertTrue(any("prefill" in n for n in r["notes"]))
        self.assertNotIn("temperature", r["params"])


class DefaultPresetTests(TestCase):
    def setUp(self):
        import shutil
        import tempfile
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.media = media
        self.user = get_user_model().objects.create_user(username="pre", password="pw12345!")

    def test_fresh_user_gets_library_defaults(self):
        from mainapp.presets import get_active, normalize
        obj = get_active(self.user)
        preset = normalize(obj.data)
        names = {b["name"]: b for b in preset["blocks"]}
        self.assertTrue(names["System/Assistant Identity"]["enabled"])
        self.assertFalse(names["The Goth"]["enabled"])  # AVI voices start off
        self.assertEqual([b["marker"] for b in preset["blocks"] if b["kind"] == "marker"][-2:],
                         ["chat_history", "director_note"])
        self.assertEqual(get_active(self.user).id, obj.id)  # created once

    def test_old_settings_are_carried_over(self):
        import os
        from django.core.files.base import ContentFile
        from mainapp.models import ChatSettings
        from mainapp.presets import get_active, normalize
        cs = ChatSettings(author=self.user, samplers={"temperature": {"on": True, "value": 0.5}})
        cs.json_file.save("s.json", ContentFile(json.dumps({"prompts": {
            "system": "OLD MAIN", "jailbreak": "OLD JB", "continue": "Keep going!", "custom": {"c1": {"name": "Mine", "prompt": "CUSTOM"}}},
            "nsfw": {"styles": {"dark": {"name": "Dark", "prompt": "DARK"}}}}).encode()), save=True)
        os.makedirs(os.path.join(self.media, "chat_settings2"), exist_ok=True)
        with open(os.path.join(self.media, "chat_settings2", f"chat_settings2_{self.user.id}.json"), "w") as f:
            json.dump({"avis": {"goth": {"enabled": True, "content": "MY GOTH"}}}, f)
        preset = normalize(get_active(self.user).data)
        by_name = {b["name"]: b for b in preset["blocks"]}
        self.assertTrue(by_name["Main prompt"]["enabled"])
        self.assertTrue(by_name["Mine"]["enabled"])
        self.assertFalse(by_name["Dark"]["enabled"])
        self.assertEqual((by_name["The Goth"]["content"], by_name["The Goth"]["enabled"]), ("MY GOTH", True))
        self.assertFalse(by_name["System/Assistant Identity"]["enabled"])  # not on in the saved Prompting Ground
        names = [b["name"] for b in preset["blocks"]]
        self.assertGreater(names.index("Post-history instructions"), names.index("Chat history"))
        self.assertEqual(preset["utility"]["continue_nudge"], "Keep going!")
        self.assertEqual(preset["samplers"]["temperature"], {"on": True, "value": 0.5})


class PresetPageTests(ChatPromptTests):
    def page_post(self, data):
        return self.client.post(reverse("presets"), json.dumps(data), content_type="application/json")

    def test_import_activate_toggle_and_chat_uses_it(self):
        from mainapp.models import Preset
        self.assertEqual(self.client.get(reverse("presets")).status_code, 200)
        resp = self.page_post({"action": "import", "data": ST_PRESET, "name": "Tavern"}).json()
        tavern = Preset.objects.get(id=resp["selected"])
        self.assertFalse(tavern.is_active)
        self.page_post({"action": "activate", "id": tavern.id})
        self.page_post({"action": "save", "id": tavern.id, "enabled": {"jailbreak": False},
                        "post_processing": "merge"})

        self.post({"action": "chat", "message": "Hello there"})
        sent = self.sent[-1]
        text = "\n".join(m["content"] for m in sent["messages"])
        self.assertIn("You are Rose. Be grim.", text)
        self.assertNotIn("Reply as Rose only.", text)
        self.assertNotIn("[SYSTEM PROMPTS]", text)
        self.assertEqual(sent["temperature"], 0.9)

        preview = self.page_post({"action": "preview", "id": tavern.id, "character": self.character.slug}).json()
        self.assertTrue(preview["messages"])

        export = self.client.get(reverse("preset_export", args=[tavern.id]) + "?format=sillytavern")
        self.assertEqual(json.loads(export.content)["prompt_order"][0]["character_id"], 100001)

    def test_cannot_delete_last_preset(self):
        from mainapp.presets import get_active
        only = get_active(self.user)
        self.assertEqual(self.page_post({"action": "delete", "id": only.id}).status_code, 400)

    def test_samplers_page_edits_active_preset(self):
        from mainapp.presets import get_active
        self.client.post(reverse("samplers"), json.dumps({"max_tokens": {"on": True, "value": 777}}),
                         content_type="application/json")
        self.assertEqual(get_active(self.user).data["samplers"]["max_tokens"], {"on": True, "value": 777})


class PrefillGuardTests(SimpleTestCase):
    def test_chat_ending_with_character_turn_is_kept(self):
        import random
        from mainapp.presets import assemble, from_any
        preset = from_any(ST_PRESET)[0]
        preset["blocks"] = [b for b in preset["blocks"] if b["id"] in ("main", "chatHistory")]
        r = assemble(preset, {}, HISTORY[:3], NAMES, "anthropic/claude-opus-5.5", random.Random(1))
        self.assertEqual(r["messages"][-1], {"role": "assistant", "content": "What now?"})
        self.assertFalse(any("prefill" in n for n in r["notes"]))


class PresetEditorTests(ChatPromptTests):
    def page_post(self, data):
        return self.client.post(reverse("presets"), json.dumps(data), content_type="application/json")

    def test_save_full_edits_order_and_keeps_samplers_and_extras(self):
        from mainapp.models import Preset
        tavern_id = self.page_post({"action": "import", "data": ST_PRESET, "name": "Tavern"}).json()["selected"]
        preset = self.page_post({"action": "save", "id": tavern_id, "enabled": {}}).json()["preset"]
        blocks = preset["blocks"]
        blocks[0]["content"] = "EDITED {{char}}"
        blocks.reverse()
        blocks.append({"id": "new1", "kind": "prompt", "name": "Added", "content": "NEW", "role": "user",
                       "position": "in_chat", "depth": 1})
        resp = self.page_post({"action": "save_full", "id": tavern_id, "blocks": blocks,
                               "utility": {**preset["utility"], "assistant_prefill": "*Rose*"},
                               "options": {"post_processing": "strict"},
                               "samplers": {"temperature": {"on": False}}, "extras": {}})
        self.assertEqual(resp.status_code, 200, resp.content)
        saved = Preset.objects.get(id=tavern_id).data
        self.assertEqual(saved["blocks"][-1]["name"], "Added")
        self.assertEqual(saved["blocks"][-2]["content"], "EDITED {{char}}")
        self.assertEqual(saved["blocks"][-1]["position"], "in_chat")
        self.assertEqual(saved["utility"]["assistant_prefill"], "*Rose*")
        self.assertEqual(saved["options"]["post_processing"], "strict")
        self.assertTrue(saved["samplers"]["temperature"]["on"])          # not editable here
        self.assertEqual(saved["extras"]["function_calling"], True)    # kept

    def test_save_full_rejects_garbage(self):
        tavern_id = self.page_post({"action": "import", "data": ST_PRESET}).json()["selected"]
        self.assertEqual(self.page_post({"action": "save_full", "id": tavern_id, "blocks": "nope"}).status_code, 400)


def sse(*events):
    """Server-sent event lines as a provider would stream them."""
    lines = [": OPENROUTER PROCESSING", ""]
    for e in events:
        lines += ["data: " + (e if isinstance(e, str) else json.dumps(e)), ""]
    return lines


def delta(text):
    return {"choices": [{"delta": {"content": text}}]}


class StreamClientTests(TestCase):
    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="streamer", password="pw12345!")
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="k", model="m")

    def run_stream(self, lines, status=200):
        from unittest import mock
        from mainapp import ai_client
        resp = mock.MagicMock(status_code=status)
        resp.iter_lines.return_value = lines
        resp.json.return_value = {"error": {"message": "bad key"}}
        resp.__enter__.return_value = resp
        with mock.patch("mainapp.ai_client.requests.post", return_value=resp) as post:
            out = list(ai_client.stream(self.user, "chat", [], max_tokens=10))
        self.assertTrue(post.call_args.kwargs["stream"])
        self.assertTrue(post.call_args.kwargs["json"]["stream"])
        return out

    def test_pieces_in_order_and_done(self):
        out = self.run_stream(sse(delta("Hel"), {"choices": [{"delta": {}}]}, delta("lo"), "[DONE]", delta("ignored")))
        self.assertEqual(out, ["Hel", "lo"])

    def test_errors(self):
        from mainapp.ai_client import AIError
        with self.assertRaisesMessage(AIError, "overloaded"):
            self.run_stream(sse(delta("Hi"), {"error": {"message": "overloaded"}}))
        with self.assertRaisesMessage(AIError, "bad key"):
            self.run_stream([], status=401)


class StreamChatTests(ChatPromptTests):
    """The chat view streaming a reply (reuses the fake AI from ChatPromptTests)."""

    def setUp(self):
        super().setUp()
        self.stream_lines = sse(delta("Once "), delta("upon "), delta("a time."), "[DONE]")

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        from unittest import mock
        if not kwargs.get("stream"):
            return super().fake_post(url, headers, json, timeout)
        self.sent.append(json)
        resp = mock.MagicMock(status_code=200)
        resp.iter_lines.return_value = self.stream_lines
        resp.__enter__.return_value = resp
        return resp

    def stream_post(self, data):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            resp = self.client.post(self.url, json.dumps({**data, "stream": True}), content_type="application/json")
            events = [json.loads(line) for line in b"".join(resp.streaming_content).decode().splitlines() if line]
        return resp, events

    def test_streamed_reply_is_sent_and_saved(self):
        resp, events = self.stream_post({"action": "chat", "message": "Tell me a story"})
        self.assertEqual(resp["Content-Type"], "application/x-ndjson")
        self.assertEqual([e["text"] for e in events if e["type"] == "delta"], ["Once ", "upon ", "a time."])
        done = events[-1]
        self.assertEqual((done["type"], done["reply"]), ("done", "Once upon a time."))
        self.assertIn("summary_due", done)
        self.assertEqual(self.saved_messages()[-1][2], "Once upon a time.")

    def pressing_stop_after_first_words(self):
        """The model's words, with Stop pressed (the stop_reply action) once the first ones have arrived."""
        lines = list(self.stream_lines)

        def stream():
            yield lines[0]
            self.client.post(self.url, json.dumps({"action": "stop_reply"}), content_type="application/json")
            yield from lines[1:]
        self.stream_lines = stream()

    def test_leaving_the_page_keeps_writing_and_stop_keeps_partial_text(self):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            resp = self.client.post(self.url, json.dumps({"action": "chat", "message": "Go", "stream": True}),
                                    content_type="application/json")
            stream = iter(resp.streaming_content)
            next(stream)          # the first words arrive...
            resp.close()          # ...then the page goes away: the reply is still written to the end
        self.assertEqual(self.saved_messages()[-1][2], "Once upon a time.")
        self.stream_lines = sse(delta("Once "), delta("upon "), delta("a time."), "[DONE]")
        self.pressing_stop_after_first_words()
        _, events = self.stream_post({"action": "chat", "message": "Again"})
        self.assertEqual(events[-1]["type"], "stopped")
        saved = self.saved_messages()
        self.assertEqual([m[0] for m in saved], ["assistant", "user", "assistant", "user", "assistant"])
        self.assertEqual(saved[-1][2], "Once")

    def test_error_mid_stream_keeps_partial_and_reports(self):
        self.stream_lines = sse(delta("Half a "), {"error": {"message": "provider crashed"}})
        _, events = self.stream_post({"action": "chat", "message": "Go"})
        self.assertEqual(events[-1]["type"], "error")
        self.assertTrue(events[-1]["kept"])
        self.assertEqual(self.saved_messages()[-1][2], "Half a")

    def test_preset_can_turn_streaming_off(self):
        from mainapp.presets import get_active
        obj = get_active(self.user)
        obj.data = {**obj.data, "options": {**obj.data.get("options", {}), "streaming": False}}
        obj.save()
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            resp = self.client.post(self.url, json.dumps({"action": "chat", "message": "Hi", "stream": True}),
                                    content_type="application/json")
        self.assertEqual(resp.json()["reply"], "A reply.")


class CharacterAccessTests(ChatPromptTests):
    def test_other_users_cannot_open_or_post_to_a_chat(self):
        from users.models import ConnectionProfile
        intruder = get_user_model().objects.create_user(username="intruder", password="pw12345!")
        ConnectionProfile.objects.create(user=intruder, name="Main", api_key="k", model="m")
        self.client.force_login(intruder)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        resp = self.client.post(self.url, json.dumps({"action": "chat", "message": "hi"}),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)  # to the login page


@override_settings(DEBUG=True)
class PrivateMediaTests(SimpleTestCase):
    def test_chat_logs_and_lorebooks_are_not_served(self):
        for path in ("/media/chat_logs/demo_rose_chat.json", "/media/worldbooks_json/x.json",
                     "/media/settings_json/a.json", "/media/chat_settings2/b.json"):
            self.assertEqual(self.client.get(path).status_code, 404, path)


class MultipleChatsTests(ChatPromptTests):
    def chat_url(self, chat):
        return f"{self.url}?chat={chat.id}"

    def post_to(self, chat, data):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            return self.client.post(self.chat_url(chat), json.dumps(data), content_type="application/json")

    def test_first_visit_creates_a_chat_with_the_greeting(self):
        self.client.get(self.url)
        self.assertEqual(self.character.chats.count(), 1)
        self.assertEqual(self.saved_messages()[0][2], "Hello, traveller.")

    def test_new_chat_starts_fresh_and_keeps_the_old_one(self):
        self.post({"action": "chat", "message": "First chat message"})
        first = self.character.chats.get()
        data = self.post({"action": "new_chat"}).json()
        second = self.character.chats.get(id=data["go_to"])
        self.assertEqual(len(data["chats"]), 2)
        self.assertEqual([m[2] for m in self.saved_messages(second)], ["Hello, traveller."])
        self.post_to(second, {"action": "chat", "message": "Second chat message"})
        self.assertIn("First chat message", [m[2] for m in self.saved_messages(first)])
        self.assertNotIn("Second chat message", [m[2] for m in self.saved_messages(first)])
        self.assertIn("Second chat message", [m[2] for m in self.saved_messages(second)])
        # The history sent to the model is only this chat's
        joined = "\n".join(m["content"] for m in self.sent[-1]["messages"])
        self.assertNotIn("First chat message", joined)

    def test_without_an_id_the_most_recent_chat_opens(self):
        self.client.get(self.url)
        first = self.character.chats.get()
        second_id = self.post({"action": "new_chat"}).json()["go_to"]
        self.post_to(first, {"action": "chat", "message": "Back to the first"})
        page = self.client.get(self.url)
        self.assertEqual(page.context["chat"].id, first.id)
        page = self.client.get(f"{self.url}?chat={second_id}")
        self.assertEqual(page.context["chat"].id, second_id)

    def test_rename_and_delete(self):
        self.client.get(self.url)
        first = self.character.chats.get()
        second_id = self.post({"action": "new_chat"}).json()["go_to"]
        data = self.post_to(first, {"action": "rename_chat", "id": second_id, "title": "  Side quest "}).json()
        self.assertIn("Side quest", [c["title"] for c in data["chats"]])
        path = first.log_file.path
        data = self.post_to(first, {"action": "delete_chat", "id": first.id}).json()
        self.assertEqual(data["go_to"], second_id)
        self.assertEqual(list(self.character.chats.values_list("id", flat=True)), [second_id])
        import os
        self.assertFalse(os.path.exists(path))

    def test_other_characters_chats_are_off_limits(self):
        from mainapp.models import Character
        self.client.get(self.url)
        other = Character.objects.create(name="Other", slug="other-chat-test", author=self.user)
        self.client.get(reverse("chat", args=[other.slug]))
        other_chat = other.chats.get()
        self.assertEqual(self.client.get(f"{self.url}?chat={other_chat.id}").status_code, 404)
        resp = self.post({"action": "delete_chat", "id": other_chat.id})
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(other.chats.exists())

    def test_old_single_log_becomes_chat_1(self):
        from django.core.files.base import ContentFile
        old = [["assistant", "10:00", "From the old days", "neutral"]]
        self.character.chat_log_file.save("old.json", ContentFile(json.dumps(old)), save=True)
        self.client.get(self.url)
        chat = self.character.chats.get()
        self.assertEqual(chat.title, "Chat 1")
        self.assertEqual(self.saved_messages(chat)[0][2], "From the old days")


class SwipeTests(ChatPromptTests):
    """Regenerate keeps the old reply as a swipe; ‹ › switch between them."""

    def setUp(self):
        super().setUp()
        self.replies = iter(f"Version {n}." for n in range(1, 20))

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        resp = super().fake_post(url, headers, json, timeout, **kwargs)
        if self.sent and self.sent[-1] is json and self.reply_status < 400:
            resp.json.return_value = {"choices": [{"message": {"content": next(self.replies)}}]}
        return resp

    def test_regenerate_adds_a_version_and_swipe_switches(self):
        self.post({"action": "chat", "message": "Hi"})
        data = self.post({"action": "regenerate"}).json()
        self.assertEqual(data["reply"], "Version 2.")
        self.assertEqual(data["swipes"], {"count": 2, "current": 1})
        saved = self.saved_messages()
        self.assertEqual(len(saved), 3)  # still one reply, not two
        self.assertEqual(saved[-1][2], "Version 2.")

        data = self.post({"action": "swipe", "to": 0}).json()
        self.assertEqual((data["reply"], data["swipes"]), ("Version 1.", {"count": 2, "current": 0}))
        self.assertEqual(self.saved_messages()[-1][2], "Version 1.")

        # The version on screen is what the AI sees next
        self.post({"action": "chat", "message": "And then?"})
        history = [m["content"] for m in self.sent[-1]["messages"]]
        self.assertIn("Version 1.", "\n".join(history))
        self.assertNotIn("Version 2.", "\n".join(history))

    def test_third_version_and_bad_index(self):
        self.post({"action": "chat", "message": "Hi"})
        self.post({"action": "regenerate"})
        data = self.post({"action": "regenerate"}).json()
        self.assertEqual(data["swipes"], {"count": 3, "current": 2})
        self.assertFalse(self.post({"action": "swipe", "to": 5}).json()["success"])

    def test_failed_regenerate_keeps_the_old_reply(self):
        self.post({"action": "chat", "message": "Hi"})
        self.reply_status = 401
        resp = self.post({"action": "regenerate"})
        self.assertEqual(resp.status_code, 502)
        saved = self.saved_messages()
        self.assertEqual((saved[-1][0], saved[-1][2]), ("assistant", "Version 1."))

    def test_edit_changes_the_shown_version_only(self):
        self.post({"action": "chat", "message": "Hi"})
        self.post({"action": "regenerate"})
        self.post({"action": "edit", "index": 2, "text": "Edited two."})
        self.assertEqual(self.post({"action": "swipe", "to": 0}).json()["reply"], "Version 1.")
        self.assertEqual(self.post({"action": "swipe", "to": 1}).json()["reply"], "Edited two.")

    def test_page_and_delete_report_the_counter(self):
        self.post({"action": "chat", "message": "Hi"})
        self.post({"action": "regenerate"})
        page = self.client.get(self.url)
        self.assertEqual(page.context["swipes"], {"count": 2, "current": 1})
        self.assertContains(page, "Version 2.")
        self.post({"action": "chat", "message": "More"})
        data = self.post({"action": "delete", "index": 3}).json()  # back to the swiped reply
        self.assertEqual(data["swipes"], {"count": 2, "current": 1})

    def test_swipe_only_on_the_ai_last_reply(self):
        self.post({"action": "chat", "message": "Hi"})
        self.post({"action": "delete", "index": 2})  # last message is now the user's
        self.assertFalse(self.post({"action": "swipe", "to": 0}).json()["success"])

    def test_the_opening_message_cannot_be_deleted(self):
        self.post({"action": "chat", "message": "Hi"})
        before = self.saved_messages()
        self.assertEqual(before[0][0], "assistant")
        data = self.post({"action": "delete", "index": 0}).json()
        self.assertFalse(data["success"])
        self.assertEqual(self.saved_messages(), before)


class SwipeStreamTests(StreamChatTests):
    def test_stopped_regenerate_keeps_both(self):
        self.stream_post({"action": "chat", "message": "Go"})
        self.pressing_stop_after_first_words()
        self.stream_post({"action": "regenerate"})
        saved = self.saved_messages()
        self.assertEqual(saved[-1][2], "Once")
        self.assertEqual([v["text"] for v in saved[-1][5]["swipes"]], ["Once upon a time.", "Once"])

    def test_regenerate_stopped_before_any_text_keeps_the_old_reply(self):
        from unittest import mock
        self.stream_post({"action": "chat", "message": "Go"})
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            resp = self.client.post(self.url, json.dumps({"action": "regenerate", "stream": True}),
                                    content_type="application/json")
            iter(resp.streaming_content)
            resp.close()
        self.assertEqual(self.saved_messages()[-1][2], "Once upon a time.")


class SummaryPartsAndBranchTests(TrackerChatTests):
    """Summary pieces follow deletes, trackers rewind, and branches take what they need."""

    def setUp(self):
        super().setUp()
        self.summaries = iter(f"Summary {n}." for n in range(1, 20))

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        first = json["messages"][0]["content"]
        resp = super().fake_post(url, headers, json, timeout)
        if first.startswith(("Existing summary", "Summarize this entire")):
            resp.json.return_value = {"choices": [{"message": {"content": next(self.summaries)}}]}
        return resp

    def chat_file(self, chat=None):
        from mainapp import chats
        return chats.read(chat or self.character.chats.first())

    def build_story(self):
        """greeting, user, reply (summary 1 covers 3) + user, reply (summary 2 covers 5)."""
        self.post({"action": "chat", "message": "One"})
        self.post({"action": "summarize"})
        self.post({"action": "update_trackers"})          # snapshot at 3
        self.post({"action": "chat", "message": "Two"})
        self.post({"action": "summarize"})
        self.tracker_reply = '{"world": {"location": "Cellar"}}'
        self.post({"action": "update_trackers"})          # snapshot at 5

    def test_summary_is_kept_in_pieces(self):
        self.build_story()
        data = self.chat_file()
        self.assertEqual([(p["from"], p["to"]) for p in data["summary_parts"]], [(0, 3), (3, 5)])
        self.assertEqual(data["summary"], "Summary 1.\n\nSummary 2.")
        self.assertEqual(data["summary_upto"], 5)
        # The second run only sent the new messages, with the first piece as context
        call = [c for c in self.all_calls if c["messages"][0]["content"].startswith("Existing summary")][-1]
        self.assertIn("Summary 1.", call["messages"][0]["content"])
        self.assertNotIn("One", call["messages"][1]["content"])
        self.assertIn("Two", call["messages"][1]["content"])

    def test_the_panel_knows_what_the_ai_no_longer_sees(self):
        self.build_story()
        data = self.chat_file()
        self.assertIn("out_of_view", data)  # the last reply's request: what didn't fit (0 here: all fits)
        resp = self.post({"action": "summary_pause", "paused": False}).json()
        self.assertEqual(resp.get("summary_data", resp).get("out_of_view", 0), 0)

    def test_a_chat_remembers_other_chats(self):
        from mainapp import chats
        from mainapp.models import Character
        self.build_story()  # this chat: summary 1 + 2
        old = self.character.chats.first()
        new = chats.create(self.character, title="Chat 2")
        self.url = self.url + f"?chat={new.id}"  # (the helper's stand-in AI, on the new chat)
        url = self.url
        listing = self.client.post(url, json.dumps({"action": "linkable_chats"}), content_type="application/json").json()
        mine = next(c for c in listing["chats"] if c["id"] == old.id)
        self.assertTrue(mine["has_summary"])
        self.assertEqual(mine["summary_upto"], 5)
        out = self.post({"action": "link_chat", "chat_id": old.id, "how": "append"}).json()
        self.assertTrue(out["success"], out)
        self.assertEqual(out["linked"][0]["how"], "append")
        self.assertIn("Summary 1.", out["linked"][0]["text"])  # its own summary, kept
        reply = self.post({"action": "chat", "message": "Remember?"})
        self.assertEqual(reply.status_code, 200, reply.content[:300])
        sent = json.dumps([c["messages"] for c in self.all_calls])
        self.assertIn("From another chat", sent)  # the reply reads it
        saw = self.client.post(url, json.dumps({"action": "ai_saw"}), content_type="application/json").json()
        self.assertIn("Summary 1.", saw["linked"][0]["text"])  # and "What the AI saw" shows it
        self.client.post(url, json.dumps({"action": "unlink_chat", "chat_id": old.id}), content_type="application/json")
        self.assertEqual(chats.read(new).get("linked"), [])

    def test_regenerate_and_swipe_rewind_the_trackers(self):
        self.build_story()
        self.post({"action": "regenerate"})  # the second reply rewritten: the trackers go back to before it
        data = self.chat_file()
        self.assertEqual(data["trackers"]["values"]["world"]["location"], "Alchemy lab")
        self.assertEqual([s["at"] for s in data["tracker_history"]], [3])
        self.tracker_reply = '{"world": {"location": "Garden"}}'
        self.post({"action": "update_trackers"})
        resp = self.post({"action": "swipe", "to": 0}).json()  # back to the first version: back to before it too
        self.assertEqual(resp["trackers"]["values"]["world"]["location"], "Alchemy lab")
        self.assertIn("trackers_due", resp)

    def test_delete_drops_summary_pieces_and_rewinds_trackers(self):
        self.build_story()
        resp = self.post({"action": "delete", "index": 4}).json()  # removes the second reply
        self.assertEqual(resp["summary"], "Summary 1.")
        self.assertEqual(resp["summary_upto"], 3)
        self.assertEqual(resp["trackers"]["values"]["world"]["location"], "Alchemy lab")
        data = self.chat_file()
        self.assertEqual(len(data["summary_parts"]), 1)
        self.assertEqual([s["at"] for s in data["tracker_history"]], [3])
        # Deleting into the first piece clears the summary
        resp = self.post({"action": "delete", "index": 1}).json()
        self.assertEqual((resp["summary"], resp["summary_upto"]), ("", 0))
        self.assertEqual(resp["trackers"]["values"], {})

    def small_window(self, task):
        from mainapp import ai_client
        setting = ai_client.get_task_setting(self.user, task)
        setting.context = 4096  # the smallest allowed: 2,048 tokens left once the answer has room
        setting.save()

    def test_a_long_chat_is_summarized_in_pieces_that_fit_the_window(self):
        self.small_window("summary")
        for n in range(4):
            self.post({"action": "chat", "message": f"Scene {n}. " + "word " * 900})  # ~1,500 tokens each
        total = len(self.chat_file()["messages"])
        self.post({"action": "summarize", "mode": "regen"})
        spans = [(p["from"], p["to"]) for p in self.chat_file()["summary_parts"]]
        self.assertGreater(len(spans), 1)
        self.assertEqual((spans[0][0], spans[-1][1]), (0, total))           # nothing dropped
        self.assertTrue(all(a[1] == b[0] for a, b in zip(spans, spans[1:])))  # one after another
        calls = [c for c in self.all_calls if c["messages"][0]["content"].startswith(("Existing summary", "Summarize this entire"))]
        self.assertTrue(all(len(c["messages"][1]["content"]) // 3 <= 2048 for c in calls))
        self.assertIn("Summary", calls[-1]["messages"][0]["content"])  # later pieces continue the earlier ones

    def test_tracker_update_keeps_to_the_window(self):
        self.small_window("trackers")
        self.post({"action": "chat", "message": "OLDEST " + "word " * 900})
        for n in range(3):
            self.post({"action": "chat", "message": f"Later {n} " + "word " * 900})
        self.assertTrue(self.post({"action": "update_trackers"}).json()["success"])
        call = [c for c in self.all_calls if c["messages"][0]["content"].startswith("You keep the story-state trackers")][-1]
        sent = "".join(m["content"] for m in call["messages"])
        self.assertLessEqual(len(sent) // 3, 2048 + 50)
        self.assertNotIn("OLDEST", sent)        # the oldest go first...
        self.assertIn("A reply.", sent)         # ...the newest stays

    def test_job_window_follows_the_model_and_the_settings(self):
        from mainapp import ai_client, samplers
        from users.models import ConnectionProfile
        self.assertEqual(samplers.job_window(self.user, "summary"), 128000 - 8192)  # nothing set: 128k
        setting = ai_client.get_task_setting(self.user, "summary")
        setting.context = 200000
        setting.save()
        self.assertEqual(samplers.job_window(self.user, "summary"), 200000 - 8192)  # its own window
        ConnectionProfile.objects.filter(user=self.user).update(model="google/gemini-3.8-flash")
        setting.context = 2000000
        setting.save()
        self.assertEqual(samplers.job_window(self.user, "summary"), 1048576 - 8192)  # never past the model's

    def test_regen_replaces_all_pieces(self):
        self.build_story()
        data = self.post({"action": "summarize", "mode": "regen"}).json()
        self.assertEqual(data["summary"], "Summary 3.")
        self.assertEqual([(p["from"], p["to"]) for p in self.chat_file()["summary_parts"]], [(0, 5)])

    def test_branch_info(self):
        self.build_story()
        info = self.post({"action": "branch_info", "index": 3}).json()  # messages 1-4
        self.assertEqual(info["count"], 4)
        self.assertEqual(info["summary"], "Summary 1.")  # piece 2 covered message 5
        self.assertTrue(info["has_trackers"])
        self.assertEqual(info["summary_model"], "test/model")
        self.assertFalse(self.post({"action": "branch_info", "index": 99}).json()["success"])

    def branch(self, **body):
        from unittest import mock
        original = self.character.chats.get(parent=None)  # the address names the chat in the browser
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            resp = self.client.post(f"{self.url}?chat={original.id}",
                                    json.dumps({"action": "branch", "index": 3, **body}),
                                    content_type="application/json").json()
        self.assertTrue(resp["success"], resp)
        from mainapp.models import Chat
        return Chat.objects.get(id=resp["go_to"])

    def give_memory(self):
        """Two milestones (messages 0-3 and 3-5) and an arc over the first, in the chat file."""
        from mainapp import chats
        chat = self.character.chats.get(parent=None)
        data = chats.read(chat)
        data["summary_mode"] = "memory"
        data["memory"] = {"version": 1, "upto": 5, "arcs": [{"id": "a1", "text": "The arc.", "from": 0, "to": 3, "milestones": ["m1"]}],
                          "milestones": [{"id": "m1", "from": 0, "to": 3, "title": "The cellar", "summary": "They met.", "arc": "a1"},
                                         {"id": "m2", "from": 3, "to": 5, "title": "The lab", "summary": "They argued."}],
                          "facts": [{"text": "A secret.", "source": "m2"}], "people": [{"name": "Ivan", "identity": "a guard"}],
                          "relationships": []}
        chats.write(chat, data)
        return chat

    def test_branch_keeps_story_memory_up_to_the_branch_point(self):
        self.build_story()
        self.give_memory()
        info = self.post({"action": "branch_info", "index": 3}).json()
        self.assertEqual(info["milestones"], 2)  # m2 starts at 3, before message 4
        data = self.chat_file(self.branch(summary_mode="clear"))
        self.assertEqual(data["summary_mode"], "memory")
        self.assertEqual([m["id"] for m in data["memory"]["milestones"]], ["m1", "m2"])
        self.assertTrue(data["memory"]["milestones"][1]["stale"])  # cut in half: looked at again
        data = self.chat_file(self.branch(summary_mode="clear", memory_mode="clear"))
        self.assertFalse(data.get("memory"))

    def test_deleting_scenes_drops_the_arc_that_told_them(self):
        from mainapp import story_memory
        self.build_story()
        mem = story_memory.trim_to(self.chat_file(self.give_memory())["memory"], 0)
        self.assertEqual((mem["arcs"], mem["milestones"]), ([], []))

    def test_a_chat_can_remember_another_chats_story_memory(self):
        from mainapp import chats
        self.build_story()
        old = self.give_memory()
        new = chats.create(self.character)
        self.url = self.url + f"?chat={new.id}"
        listing = self.post({"action": "linkable_chats"}).json()
        self.assertEqual(next(c for c in listing["chats"] if c["id"] == old.id)["milestones"], 2)
        calls = len(self.all_calls)
        out = self.post({"action": "link_chat", "chat_id": old.id, "how": "memory"}).json()
        self.assertEqual(out["linked"][0]["how"], "memory")
        self.assertIn("They argued.", out["linked"][0]["text"])
        self.assertIn("Ivan: a guard", out["linked"][0]["text"])
        self.assertEqual(len(self.all_calls), calls)  # free: nothing summarized

    def test_starred_lines_become_voice_examples(self):
        from mainapp import chats, favourites
        self.build_story()
        chat = self.character.chats.first()
        data = chats.read(chat)
        m = list(data["messages"][2])
        m[2] = 'The rain stops. "You came alone. Good. Sit, and tell me who else knows." She waits.'
        data["messages"][2] = m
        chats.write(chat, data)
        self.post({"action": "favourite", "index": 2})
        self.character.refresh_from_db()
        self.assertEqual(self.character.theme["voice_lines"], ["You came alone. Good. Sit, and tell me who else knows."])
        self.post({"action": "chat", "message": "And now?"})
        sent = next(c["messages"] for c in reversed(self.all_calls) if "And now?" in json.dumps(c["messages"]))
        note = next(x for x in sent if "sounds at their best" in x["content"])
        self.assertEqual(note["role"], "system")
        self.assertNotIn("rain stops", note["content"])  # speech only, never the scene
        self.assertLess(sent.index(note), next(i for i, x in enumerate(sent) if x["role"] != "system"))
        self.post({"action": "favourite", "index": 2})  # unstarred: the lines go
        self.character.refresh_from_db()
        self.assertEqual(self.character.theme["voice_lines"], [])
        self.assertEqual(favourites.note(self.character), "")

    def test_a_detail_every_reply_repeats_is_steered_away_from(self):
        for i in range(4):  # the stand-in model answers "A reply." every time
            self.post({"action": "chat", "message": f"Turn {i}"})
        sent = json.dumps(next(c["messages"] for c in reversed(self.all_calls) if "Turn 3" in json.dumps(c["messages"])))
        self.assertIn("Fresh details", sent)
        self.assertIn("reply", sent.split("Fresh details", 1)[1][:200])

    def test_starred_messages_are_kept_and_bulba_sees_them(self):
        from mainapp.models import BulbaSession
        from mainapp.bulba import doctor
        self.build_story()
        out = self.post({"action": "favourite", "index": 2}).json()  # the first reply
        self.assertEqual([(f["i"], f["role"]) for f in out["favourites"]], [(2, "assistant")])
        self.assertEqual(self.chat_file()["favourites"][0]["text"], "A reply.")
        chat = self.character.chats.first()
        session = BulbaSession.objects.create(user=self.user, target_model="x", mode="chat", chat=chat)
        self.assertIn("Replies they starred", doctor.context(session))
        from mainapp.views import _fav_places
        moved = _fav_places(self.chat_file()["favourites"], self.chat_file()["messages"][1:])  # one before it deleted
        self.assertEqual(moved[0]["i"], 1)
        self.assertEqual(_fav_places(self.chat_file()["favourites"], [])[0]["i"], -1)  # gone: the copy stays
        out = self.post({"action": "favourite", "index": 2}).json()  # again: unstarred
        self.assertEqual(out["favourites"], [])
        self.assertFalse(self.post({"action": "favourite", "index": 99}).json()["success"])

    def test_a_live_link_follows_the_other_chat_until_frozen(self):
        from mainapp import chats
        self.build_story()
        old = self.give_memory()
        new = chats.create(self.character)
        self.url = self.url + f"?chat={new.id}"
        out = self.post({"action": "link_chat", "chat_id": old.id, "how": "live"}).json()
        self.assertTrue(out["linked"][0]["live"])
        data = chats.read(old)  # that chat goes on: a new scene
        data["memory"]["milestones"].append({"id": "m3", "from": 5, "to": 7, "title": "The roof", "summary": "They kissed."})
        chats.write(old, data)
        saw = self.post({"action": "ai_saw"}).json()
        self.assertIn("They kissed.", saw["linked"][0]["text"])
        self.post({"action": "freeze_link", "chat_id": old.id, "freeze": True})
        data["memory"]["milestones"].append({"id": "m4", "from": 7, "to": 9, "title": "The fall", "summary": "He fell."})
        chats.write(old, data)
        saw = self.post({"action": "ai_saw"}).json()
        self.assertIn("They kissed.", saw["linked"][0]["text"])
        self.assertNotIn("He fell.", saw["linked"][0]["text"])
        self.assertFalse(saw["linked"][0]["live"])

    def test_a_live_link_reads_an_old_style_summary_too(self):
        from mainapp import chats
        self.build_story()  # summary pieces, no story memory
        old = self.character.chats.first()
        listing = self.post({"action": "new_chat_sources"}).json()
        self.assertEqual(next(c for c in listing["chats"] if c["id"] == old.id)["free"], "summary")
        go = self.post({"action": "new_chat", "continue_from": old.id}).json()["go_to"]
        linked = chats.read(self.character.chats.get(id=go))["linked"]
        self.assertEqual((linked[0]["chat_id"], linked[0]["live"], linked[0]["how"]), (old.id, True, "summary"))
        self.assertIn("Summary 1.", linked[0]["text"])

    def test_branch_transfer(self):
        self.build_story()
        original = self.character.chats.get()
        branch = self.branch(summary_mode="transfer")
        self.assertEqual((branch.parent, branch.branch_point), (original, 4))
        self.assertEqual(branch.title, "Chat 1 ⑂ 1")
        data = self.chat_file(branch)
        self.assertEqual([m[2] for m in data["messages"]][1:], ["One", "A reply.", "Two"])
        self.assertEqual(data["summary"], "Summary 1.")
        self.assertEqual(data["trackers"]["values"]["world"]["location"], "Alchemy lab")
        # The original is untouched
        self.assertEqual(len(self.chat_file(original)["messages"]), 5)
        self.assertEqual(self.chat_file(original)["summary_upto"], 5)

    def test_branch_transfer_edited_rerun_and_clear(self):
        self.build_story()
        data = self.chat_file(self.branch(summary_mode="transfer", summary_text="My own words."))
        self.assertEqual(data["summary_parts"], [{"text": "My own words.", "from": 0, "to": 3}])
        calls = len(self.all_calls)
        data = self.chat_file(self.branch(summary_mode="rerun"))
        self.assertEqual(data["summary_parts"], [{"text": "Summary 3.", "from": 0, "to": 4}])
        self.assertEqual(len(self.all_calls), calls + 1)
        data = self.chat_file(self.branch(summary_mode="clear", trackers_mode="clear"))
        self.assertEqual((data["summary"], data["summary_parts"], data["trackers"]), ("", [], {}))
        self.assertEqual(self.character.chats.get(title="Chat 1").branches.count(), 3)

    def test_branch_keeps_swipes_and_page_shows_it(self):
        self.build_story()
        branch = self.branch(summary_mode="clear")
        page = self.client.get(f"{self.url}?chat={branch.id}")
        self.assertContains(page, "at message 4")
        self.assertEqual(page.context["chat"].id, branch.id)


class SummaryPanelTests(SummaryPartsAndBranchTests):
    def pieces(self):
        return [(p["from"], p["to"], p["text"]) for p in self.chat_file()["summary_parts"]]

    def test_range_edit_rerun_delete_and_gap(self):
        self.post({"action": "chat", "message": "One"})
        self.post({"action": "chat", "message": "Two"})   # 5 messages
        d = self.post({"action": "summarize", "to": 3}).json()
        self.assertEqual((d["first_uncovered"], d["total"]), (3, 5))
        self.post({"action": "summarize"})                 # the rest: 3-5
        self.assertEqual(self.pieces(), [(0, 3, "Summary 1."), (3, 5, "Summary 2.")])

        d = self.post({"action": "summary_edit", "piece": 0, "text": " Rose agreed. "}).json()
        self.assertEqual(d["summary"], "Rose agreed.\n\nSummary 2.")
        self.assertFalse(self.post({"action": "summary_edit", "piece": 0, "text": "  "}).json()["success"])

        self.post({"action": "summary_rerun", "piece": 1})
        self.assertEqual(self.pieces()[1], (3, 5, "Summary 3."))
        call = [c for c in self.all_calls if c["messages"][0]["content"].startswith("Existing summary")][-1]
        self.assertIn("Rose agreed.", call["messages"][0]["content"])  # earlier pieces as context

        # Deleting the first piece leaves a gap; the next run fills exactly the gap
        d = self.post({"action": "summary_delete", "piece": 0}).json()
        self.assertEqual((d["first_uncovered"], d["summary_upto"]), (0, 5))
        self.post({"action": "summarize"})
        self.assertEqual(self.pieces(), [(0, 3, "Summary 4."), (3, 5, "Summary 3.")])

    def test_bad_ranges(self):
        self.post({"action": "chat", "message": "One"})
        self.post({"action": "summarize"})
        self.assertEqual(self.post({"action": "summarize"}).json()["error"], "Nothing new to summarize yet.")
        self.assertFalse(self.post({"action": "summarize", "from": 1, "to": 3}).json()["success"])  # overlaps
        self.assertFalse(self.post({"action": "summarize", "from": 2, "to": 99}).json()["success"])
        self.assertFalse(self.post({"action": "summary_delete", "piece": 7}).json()["success"])

    def test_pause_stops_automatic_summaries(self):
        from users.models import TaskSetting
        TaskSetting.objects.create(user=self.user, task="summary", mode=TaskSetting.MODE_AUTO, interval=2)
        TaskSetting.objects.create(user=self.user, task="memory", enabled=False)  # new chats: the manual summary
        self.assertTrue(self.post({"action": "chat", "message": "One"}).json()["summary_due"])
        d = self.post({"action": "summary_pause", "paused": True}).json()
        self.assertTrue(d["paused"] and d["auto"])
        self.assertFalse(self.post({"action": "chat", "message": "Two"}).json()["summary_due"])
        # Manual runs still work while paused
        self.assertTrue(self.post({"action": "summarize"}).json()["success"])
        page = self.client.get(self.url)
        self.assertTrue(page.context["summary_data"]["paused"])


class ModelProfileTests(SimpleTestCase):
    """Per-model sampler rules (mainapp/data/models/*.json)."""

    def values(self, **on):
        from mainapp.samplers import normalize
        return normalize({k: {"on": True, "value": v} for k, v in on.items()})

    def test_every_profile_loads_and_names_only_real_samplers(self):
        from mainapp.model_profiles import all_profiles
        from mainapp.samplers import SAMPLERS_BY_KEY
        profiles = all_profiles()
        self.assertGreaterEqual(len(profiles), 2)
        for p in profiles:
            self.assertTrue(p["name"] and p["verified"] and p["sources"], p["id"])
            self.assertLessEqual(set(p["samplers"]), set(SAMPLERS_BY_KEY), p["id"])
            for rule in p["samplers"].values():
                self.assertIn(rule["status"], ("supported", "unverified", "fixed", "unused"))

    def test_profiles_match_openrouter_and_direct_ids(self):
        from mainapp.model_profiles import for_model
        self.assertEqual(for_model("anthropic/claude-opus-5-5")["id"], "claude-opus-5-5")
        self.assertEqual(for_model("anthropic/claude-opus-5.5")["id"], "claude-opus-5-5")
        self.assertEqual(for_model("xiaomi/mimo-v2.6-pro")["id"], "mimo-v2-6-pro")
        self.assertIsNone(for_model("anthropic/claude-sonnet-4.6"))
        self.assertIsNone(for_model(""))

    def test_opus_sends_only_what_it_uses(self):
        from mainapp.samplers import to_api_params
        params, skipped = to_api_params(self.values(
            temperature=0.7, max_tokens=900, frequency_penalty=0.3, seed=7, reasoning_effort="high"),
            "anthropic/claude-opus-5-5")
        self.assertEqual(params, {"max_tokens": 900, "reasoning": {"effort": "high"}})
        self.assertEqual(sorted(skipped), ["frequency_penalty", "seed", "temperature"])
        # an effort level the model doesn't have is not sent
        params, skipped = to_api_params(self.values(reasoning_effort="minimal"), "anthropic/claude-opus-5-5")
        self.assertEqual((params, skipped), ({}, ["reasoning_effort"]))

    def test_mimo_temperature_depends_on_thinking(self):
        from mainapp.samplers import to_api_params
        # thinking on by default: temperature and top-p are fixed by the model
        params, skipped = to_api_params(self.values(temperature=0.8, top_p=0.9), "xiaomi/mimo-v2.6-pro")
        self.assertEqual((params, sorted(skipped)), ({}, ["temperature", "top_p"]))
        # thinking off: both are sent, temperature capped at the model's 1.5
        params, skipped = to_api_params(self.values(temperature=1.9, top_p=0.9, reasoning_effort="off"),
                                        "xiaomi/mimo-v2.6-pro")
        self.assertEqual(params, {"temperature": 1.5, "top_p": 0.9, "reasoning": {"enabled": False}})
        self.assertEqual(skipped, [])

    def test_unknown_models_keep_the_old_behaviour(self):
        from mainapp.samplers import to_api_params
        params, skipped = to_api_params(self.values(temperature=0.7, min_p=0.1), "mistralai/mistral-large")
        self.assertEqual((params, skipped), ({"temperature": 0.7, "min_p": 0.1}, []))
        params, skipped = to_api_params(self.values(temperature=0.7), "anthropic/claude-fable-5.1")
        self.assertEqual((params, skipped), ({}, ["temperature"]))


class SamplerPageProfileTests(ChatPromptTests):
    def test_page_carries_the_profile(self):
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="xiaomi/mimo-v2.6-pro")
        data = self.client.get(reverse("samplers")).context["sampler_data"]
        self.assertEqual(data["profile"]["name"], "MiMo v2.6 Pro")
        self.assertEqual(data["status"]["temperature"]["status"], "fixed")  # thinking on by default
        self.assertIn("Claude Opus 5.5", data["known_models"])


class GeminiArgonTests(ChatPromptTests):
    """Gemini 4 Argon (research 2026-10-30): its own profile, ignored samplers left out, ready setups."""

    def test_argon_has_its_own_profile_and_drops_ignored_samplers(self):
        from mainapp import model_profiles, samplers
        argon = model_profiles.for_model("google/gemini-4-argon")
        self.assertEqual(argon["id"], "gemini-4-argon")
        self.assertNotEqual(model_profiles.for_model("google/gemini-3.8-flash")["id"], "gemini-4-argon")
        self.assertEqual(argon["limits"]["context"], 1048576)
        self.assertEqual(list(argon["reasoning"]["choices"]), ["low", "medium", "high"])
        status = model_profiles.sampler_status("google/gemini-4-argon", samplers.normalize({}))
        for key in ("temperature", "top_p", "top_k", "frequency_penalty", "presence_penalty"):
            self.assertIn(status[key]["status"], ("fixed", "unused"), key)
        # Gemini 3.6+ ignores the sampling controls too (Google's prompt guide)
        flash = model_profiles.sampler_status("google/gemini-3.8-flash", samplers.normalize({}))
        self.assertEqual(flash["temperature"]["status"], "fixed")

    def test_a_gemini_400_shows_googles_reason_and_retries_with_fewer_safety_settings(self):
        from unittest import mock
        from mainapp import ai_client
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="google/gemini-3.8-flash")
        raw = json.dumps({"error": {"code": 400, "message": "Invalid value at 'safety_settings[4].category'"}})
        refused = {"error": {"message": "Provider returned error", "code": 400,
                             "metadata": {"raw": raw, "provider_name": "Google AI Studio"}}}
        calls = []

        def answer(url, headers=None, json=None, **kw):
            calls.append(json)
            resp = mock.Mock(status_code=400 if len(calls) < 3 else 200)
            resp.json.return_value = refused if len(calls) < 3 else {"choices": [{"message": {"content": "Hi."}}]}
            return resp

        with mock.patch("mainapp.ai_client.requests.post", side_effect=answer):
            self.assertEqual(ai_client.complete(self.user, "chat", [{"role": "user", "content": "Hello"}]), "Hi.")
        self.assertEqual(len(calls[0]["safety_settings"]), 5)
        self.assertEqual(len(calls[1]["safety_settings"]), 4)   # civic integrity left out
        self.assertNotIn("safety_settings", calls[2])           # then none
        # When nothing helps, the error says Google's own reason, not just "Provider returned error"
        with mock.patch("mainapp.ai_client.requests.post",
                        side_effect=lambda *a, **k: mock.Mock(status_code=400, json=mock.Mock(return_value=refused))):
            with self.assertRaises(ai_client.AIError) as e:
                ai_client.complete(self.user, "chat", [{"role": "user", "content": "Hello"}])
        self.assertIn("Google AI Studio", str(e.exception))
        self.assertIn("safety_settings[4].category", str(e.exception))

    def test_argon_ready_setups_start_on_low_thinking_with_room(self):
        from mainapp import starters
        ready = starters.ready_for("gemini-4-argon")
        self.assertEqual({r["feel"] for r in ready}, {"conversation", "drama", "storytelling", "visual"})
        for r in ready:
            s = starters.get(r["id"])["preset"]["samplers"]
            self.assertEqual(s["reasoning_effort"]["value"], "low")
            self.assertGreaterEqual(s["max_tokens"]["value"], 16000)  # thinking shares the output budget
            self.assertNotIn("temperature", s)


class StarterTests(ChatPromptTests):
    """Ready-made presets per model (mainapp/data/starters/*.json)."""

    def test_every_starter_is_a_sound_preset_for_its_model(self):
        from mainapp import model_profiles, presets, samplers, starters
        all_s = starters.all_starters()
        self.assertEqual(len(all_s), 52)  # four original experiences for each of the twelve models and "Any model"
        for s in all_s:
            profile = model_profiles.by_id(s["model"])
            self.assertEqual(profile["starters"][s["experience"]], s["id"])
            preset = presets.normalize(s["preset"])
            markers = [b["marker"] for b in preset["blocks"] if b["kind"] == "marker"]
            self.assertIn("chat_history", markers, s["id"])
            # it sends nothing the model fixes or doesn't have
            model = profile["ids"].get("openrouter", "some/unknown-model")
            params, skipped = samplers.to_api_params(preset["samplers"], model)
            self.assertEqual(skipped, [], s["id"])
            # every macro is known and the request assembles
            built = presets.assemble(preset, {"chat_history": True}, [{"role": "user", "content": "Hi"}],
                                     {"char": "Rose", "user": "Anya"}, model)
            self.assertFalse([n for n in built["notes"] if "nknown macro" in n], s["id"])
            text = "\n".join(m["content"] for m in built["messages"])
            self.assertNotIn("{{", text, s["id"])
            if s["experience"].startswith("full_preset"):
                # A community preset, whole: its own 18+ toggles start off, its text rules all compile
                self.assertFalse([b["name"] for b in preset["blocks"] if "🔞" in b["name"] and b["enabled"]], s["id"])
                from mainapp import regex_rules
                self.assertFalse([r["name"] for r in preset["regex"] if r["enabled"] and regex_rules.check(r)], s["id"])
                continue
            self.assertIn("Rose", text)
            # explicit content is opt-in
            mature = [b for b in preset["blocks"] if b["name"].startswith("Mature")]
            self.assertTrue(mature and not mature[0]["enabled"], s["id"])

    def test_unknown_models_borrow_from_a_relative_or_get_the_plain_presets(self):
        from mainapp import model_profiles, starters
        self.assertIsNone(model_profiles.relative("z-ai/glm-5.3"))  # it has its own
        self.assertEqual(model_profiles.relative("z-ai/glm-4.6")["id"], "glm-5-3")
        self.assertEqual(model_profiles.relative("google/gemini-2.5-pro")["id"], "gemini-4-argon")
        self.assertEqual(model_profiles.relative("google/gemini-2.5-flash")["id"], "gemini-3-8-flash")
        kimi = model_profiles.for_style("moonshotai/kimi-k2")
        self.assertTrue(kimi["_borrowed"])
        self.assertEqual((kimi["id"], kimi["_actual"]), ("kimi-k3", "moonshotai/kimi-k2"))
        self.assertIsNone(model_profiles.for_model("moonshotai/kimi-k2"))  # samplers and limits stay unverified
        plain = model_profiles.for_style("mistralai/mistral-large")
        self.assertTrue(plain["_generic"])
        self.assertEqual([r["id"] for r in starters.ready_for(plain["id"])],
                         ["any-experience-conversation", "any-experience-drama", "any-experience-storytelling",
                          "any-experience-visual"])
        self.assertNotIn("Any model", model_profiles.known_names())  # never offered as a model to pick
        self.assertIsNone(model_profiles.for_style(""))
        # the plain presets: no stock gestures, no metaphors to imitate
        text = starters.get("any-rich-scene")["preset"]["blocks"][2]["content"]
        self.assertIn("stock gestures", text)
        self.assertNotIn("beat", text.lower())

    def test_quick_setup_sets_length_and_who_writes_your_character(self):
        from mainapp import presets
        from mainapp.bulba import control
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="z-ai/glm-5.3")
        url = reverse("quick_setup")
        self.client.post(url, json.dumps({"starter": "glm-experience-drama", "length": "short", "control": "director"}),
                         content_type="application/json")
        data = presets.normalize(presets.get_active(self.user).data)
        self.assertEqual(control.mode_of(data), "director")
        length = next(b for b in data["blocks"] if b["name"] == "Reply length")["content"]
        self.assertIn("two to four paragraphs", length)
        self.assertIn("## Knowledge", next(b for b in data["blocks"] if b["name"] == "Roleplay")["content"])  # rule-led
        page = self.client.get(url)
        self.assertEqual((page.context["basics"]["length"], page.context["basics"]["control"]), ("short", "director"))
        # changing only who writes, on the same preset
        self.client.post(url, json.dumps({"starter": "glm-experience-drama", "control": "write", "length": "flexible"}),
                         content_type="application/json")
        data = presets.normalize(presets.get_active(self.user).data)
        self.assertEqual(control.mode_of(data), "write")
        self.assertIn("flexible", next(b for b in data["blocks"] if b["name"] == "Reply length")["content"])

    def test_quick_setup_story_modules_one_voice_and_18_plus_only_when_allowed(self):
        from mainapp import presets
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="z-ai/glm-5.3")
        url = reverse("quick_setup")
        self.client.post(url, json.dumps({"starter": "glm-experience-drama", "modules": {
            "chekhov": True, "friction": False, "voice_camus": True, "voice_kafka": False, "dark_themes": True}}),
            content_type="application/json")
        on = {b["name"] for b in presets.normalize(presets.get_active(self.user).data)["blocks"] if b["enabled"]}
        self.assertIn("Chekhov's gun", on)
        self.assertIn("Voice: Camus (wry)", on)
        self.assertNotIn("Friction", on)
        self.assertNotIn("Dark themes (18+)", on)  # adult scenes aren't allowed here
        groups = {g["key"]: g for g in self.client.get(url).context["module_groups"]}
        self.assertTrue(next(m for m in groups["story"]["modules"] if m["key"] == "chekhov")["on"])
        bad = self.client.post(url, json.dumps({"modules": {"voice_camus": True, "voice_kafka": True}}),
                               content_type="application/json")
        self.assertEqual(bad.status_code, 400)

    def test_both_forms_write_the_same_basics_lines_and_keep_each_others(self):
        from mainapp import basics, presets
        from mainapp.bulba import agent
        data = presets.normalize(presets.get_active(self.user).data)
        basics.set_answers(data, {"pov": "third", "pacing": "slow", "genres": ["romance", "angst"],
                                  "author": "Ursula K. Le Guin", "keep_out": "spiders"})
        block = next(b for b in data["blocks"] if b["name"] == "Basics")
        block["content"] += "\nMy own line."
        self.assertEqual(basics.read(data), {"pov": "third", "pacing": "slow", "genres": ["romance", "angst"],
                                             "author": "Ursula K. Le Guin", "keep_out": "spiders"})
        basics.set_answers(data, {"pov": "second", "pacing": ""})  # one answer changes, one is cleared
        self.assertEqual(basics.read(data)["pov"], "second")
        self.assertNotIn("pacing", basics.read(data))
        self.assertIn("My own line.", block["content"])
        self.assertIn("Le Guin", block["content"])
        self.assertEqual(block["content"].count(agent.BASICS["pov"][1]["second"]), 1)
        # Quick setup offers the same questions, worded as Penafora's form
        form = {f["key"]: f for f in basics.form() if f.get("key")}
        page = self.client.get(reverse("quick_setup"))
        quick = {q["key"]: q for q in page.context["questions"] + page.context["more_questions"]}
        for key in ("pov", "tense", "length", "control", "format", "interior", "pacing", "initiative", "invention",
                    "genres", "author", "keep_out"):
            self.assertEqual(quick[key]["label"], form[key]["label"])
        mods = dict(form["modules"]["multi"])  # the module list is the catalog's
        self.assertIn("few_dashes", mods)
        self.assertIn("html_banner", mods)

    def test_quick_keeps_what_the_full_setup_chose(self):
        from mainapp import basics, presets
        active = presets.get_active(self.user)
        data = presets.normalize(active.data)
        basics.set_answers(data, {"initiative": "drive", "pov": "first"})
        active.data = data
        active.save()
        url = reverse("quick_setup")
        self.assertEqual(self.client.get(url).context["basics"]["pov"], "first")  # shows what's set
        self.client.post(url, json.dumps({"tense": "past"}), content_type="application/json")
        now = basics.read(presets.normalize(presets.get_active(self.user).data))
        self.assertEqual(now, {"initiative": "drive", "pov": "first", "tense": "past"})

    def test_quick_setup_offers_every_narration_voice(self):
        from mainapp import basics, presets
        url = reverse("quick_setup")
        voices = [v["value"] for v in self.client.get(url).context["line_voices"]]
        self.assertEqual(voices, ["anime", "realism", "fanfic", "webnovel"])
        self.client.post(url, json.dumps({"voice": "anime", "modules": {"voice_camus": False}}),
                         content_type="application/json")
        self.assertEqual(basics.read(presets.normalize(presets.get_active(self.user).data))["voice"], "anime")
        self.client.post(url, json.dumps({"voice": "", "modules": {"voice_camus": True}}),
                         content_type="application/json")
        data = presets.normalize(presets.get_active(self.user).data)
        self.assertNotIn("voice", basics.read(data))  # one voice at a time: the author voice replaced it
        self.assertTrue(next(b for b in data["blocks"] if b["name"] == "Voice: Camus (wry)")["enabled"])

    def test_quick_setup_inner_thoughts_go_in_the_basics(self):
        from mainapp import presets
        url = reverse("quick_setup")
        self.client.post(url, json.dumps({"interior": "enter"}), content_type="application/json")
        basics = next(b for b in presets.normalize(presets.get_active(self.user).data)["blocks"] if b["name"] == "Basics")
        self.assertIn("<thought>", basics["content"])
        self.assertEqual(self.client.get(url).context["basics"]["interior"], "enter")

    def test_quick_setup_designed_objects_with_their_own_description(self):
        from mainapp import extras, html_objects, presets
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="z-ai/glm-5.3")
        url = reverse("quick_setup")
        self.client.post(url, json.dumps({"starter": "glm-experience-drama", "modules": {
            "html_banner": True, "html_letters": True, "html_custom": True},
            "custom_object": "A status card: mood, health, what they want"}), content_type="application/json")
        data = presets.normalize(presets.get_active(self.user).data)
        on = {b["name"] for b in data["blocks"] if b["enabled"]}
        self.assertTrue({"Scene banner (AI-designed)", "Letters and documents (AI-designed)",
                         "My own object (AI-designed)"} <= on)
        custom = next(b for b in data["blocks"] if b["name"] == "My own object (AI-designed)")
        self.assertTrue(custom["content"].endswith("A status card: mood, health, what they want"))
        self.assertEqual(html_objects.replaced_kinds(data), {"documents"})
        groups = {g["key"]: g for g in self.client.get(url).context["module_groups"]}
        mine = next(m for m in groups["objects"]["modules"] if m["key"] == "html_custom")
        self.assertEqual(mine["custom"], "A status card: mood, health, what they want")
        # a new description replaces the old one, it doesn't pile up
        self.client.post(url, json.dumps({"modules": {"html_custom": True}, "custom_object": "A diary page"}),
                         content_type="application/json")
        custom = next(b for b in presets.normalize(presets.get_active(self.user).data)["blocks"]
                      if b["name"] == "My own object (AI-designed)")
        self.assertEqual(custom["content"].count(html_objects.CUSTOM_MARK), 1)
        self.assertTrue(custom["content"].endswith("A diary page"))

    def test_quick_setup_names_what_an_unknown_model_gets(self):
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="moonshotai/kimi-k2")
        page = self.client.get(reverse("quick_setup"))
        self.assertContains(page, "borrowed from Kimi K3")
        self.assertEqual([r["id"] for r in page.context["ready"]][0], "kimi-experience-conversation")
        ConnectionProfile.objects.filter(user=self.user).update(model="mistralai/mistral-large")
        page = self.client.get(reverse("quick_setup"))
        self.assertContains(page, "plain presets for any model")
        self.assertEqual(page.context["ready"][0]["id"], "any-experience-conversation")

    def test_using_a_starter_makes_an_active_copy_with_credit(self):
        from mainapp.models import Preset
        resp = self.client.post(reverse("presets"), json.dumps({"action": "use_starter", "starter": "mimo-rich-scene"}),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        obj = Preset.objects.get(id=resp.json()["selected"])
        self.assertTrue(obj.is_active)
        self.assertEqual(obj.name, "Rich scene · MiMo v2.6 Pro")
        self.assertEqual(obj.data["extras"]["starter"]["id"], "mimo-rich-scene")
        self.assertIn("rentry.org", obj.data["extras"]["starter"]["based_on"][0]["url"])
        # used twice: a second copy, not an overwrite
        resp = self.client.post(reverse("presets"), json.dumps({"action": "use_starter", "starter": "mimo-rich-scene"}),
                                content_type="application/json")
        self.assertEqual(Preset.objects.get(id=resp.json()["selected"]).name, "Rich scene · MiMo v2.6 Pro (2)")
        bad = self.client.post(reverse("presets"), json.dumps({"action": "use_starter", "starter": "nope"}),
                               content_type="application/json")
        self.assertEqual(bad.status_code, 400)

    def test_page_lists_the_users_model_first(self):
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="anthropic/claude-opus-5-5")
        groups = self.client.get(reverse("presets")).context["preset_page"]["starters"]
        self.assertTrue(groups[0]["yours"])
        self.assertEqual(groups[0]["model_name"], "Claude Opus 5.5")
        self.assertEqual([s["title"] for s in groups[0]["starters"]], ["Tête-à-tête", "Heartstrings", "Deep Water", "Storybook"])


class WelcomeTests(TestCase):
    """First run: an OpenRouter key and a chat model, nothing else."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="newbie", password="pw12345!")
        self.client.force_login(self.user)
        self.url = reverse("users:welcome")

    def post(self, data, ok=True):
        from unittest import mock
        with mock.patch("mainapp.ai_client.test_connection", return_value=(ok, "Key works." if ok else "OpenRouter rejected this key.")):
            return self.client.post(self.url, json.dumps(data), content_type="application/json")

    def test_home_sends_new_users_here(self):
        self.assertRedirects(self.client.get(reverse("home")), self.url, fetch_redirect_response=False)

    def test_lists_eleven_models_recommended_first(self):
        models = self.client.get(self.url).context["welcome_data"]["models"]
        self.assertEqual(len(models), 12)
        self.assertEqual([m["name"] for m in models[:3]], ["MiMo v2.6 Pro", "Gemini 4 Argon", "Claude Opus 5.5"])
        self.assertTrue(all(m["recommended"] for m in models[:3]) and not any(m["recommended"] for m in models[3:]))
        tiers = [len(m["price"]) for m in models[3:]]
        self.assertEqual(tiers, sorted(tiers))  # no price list here: the rest by price tier, cheapest first
        self.assertTrue(all(m["best_for"] and m["openrouter"] and m["price"] for m in models))

    def test_the_rest_follow_live_prices_when_known(self):
        from unittest import mock
        from django.core.cache import cache
        from users.views import _welcome_models
        cache.clear()
        prices = {"anthropic/claude-fable-5.1": (0.0000001, 0.0000001)}  # pretend Fable became the cheapest
        with mock.patch("mainapp.pricing.table", return_value={
                m["openrouter"]: prices.get(m["openrouter"], (0.000001, 0.000002)) for m in _welcome_models()}):
            models = _welcome_models()
        self.assertEqual(models[3]["id"], "claude-fable-5-1")
        self.assertEqual([m["id"] for m in models[:3]], ["mimo-v2-6-pro", "gemini-4-argon", "claude-opus-5-5"])

    def test_saving_sets_up_the_main_connection(self):
        from mainapp import ai_client
        resp = self.post({"api_key": "sk-or-test", "model": "mimo-v2-6-pro"})
        self.assertEqual({k: resp.json()[k] for k in ("status", "model")}, {"status": "ok", "model": "MiMo v2.6 Pro"})
        self.assertTrue(ai_client.has_connection(self.user))
        profile, model = ai_client.resolve(self.user, "chat")
        self.assertEqual((profile.api_key, model), ("sk-or-test", "xiaomi/mimo-v2.6-pro"))
        # changing the model later keeps the saved key
        self.post({"api_key": "", "model": "claude-opus-5-5"})
        profile, model = ai_client.resolve(self.user, "chat")
        self.assertEqual((profile.api_key, model), ("sk-or-test", "anthropic/claude-opus-5.5"))
        self.assertEqual(self.user.connection_profiles.count(), 1)
        self.assertEqual(self.client.get(reverse("users:extras")).status_code, 200)

    def test_bad_key_can_be_saved_anyway(self):
        resp = self.post({"api_key": "nope", "model": "kimi-k3"}, ok=False)
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(resp.json()["can_skip"])
        self.assertFalse(self.user.connection_profiles.exists())
        resp = self.post({"api_key": "nope", "model": "kimi-k3", "skip_check": True}, ok=False)
        self.assertEqual(resp.status_code, 200)

    def test_needs_a_known_model_and_a_key(self):
        self.assertEqual(self.post({"api_key": "k", "model": "gpt-9"}).status_code, 400)
        self.assertEqual(self.post({"api_key": "", "model": "kimi-k3"}).status_code, 400)


class ExtrasTests(TestCase):
    """The plain-words feature switches."""

    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="extra", password="pw12345!")
        self.main = ConnectionProfile.objects.create(user=self.user, name="Main", api_key="sk-or-x",
                                                     model="anthropic/claude-opus-5.5")
        self.client.force_login(self.user)
        self.url = reverse("users:extras")

    def post(self, data):
        return self.client.post(self.url, json.dumps(data), content_type="application/json")

    def test_page_shows_current_settings(self):
        state = self.client.get(self.url).context["extras_data"]
        self.assertEqual(state["chat_model"], "Claude Opus 5.5")
        self.assertEqual(state["background"], "chat")
        self.assertEqual(state["trackers"]["mode"], "auto")  # the default
        self.assertTrue(all(m["price"] == "$" for m in state["cheap_models"]))

    def test_switches_save(self):
        from mainapp.ai_client import get_task_setting
        from users.models import ApiConfig
        state = self.post({"summary": {"mode": "auto", "interval": 12}, "trackers": {"mode": "manual", "interval": 3},
                           "sprites": False, "eleven_key": "el-key"}).json()["state"]
        self.assertEqual((state["summary"], state["trackers"]["mode"], state["sprites"], state["has_eleven_key"]),
                         ({"mode": "auto", "interval": 12}, "manual", False, True))
        self.assertFalse(get_task_setting(self.user, "emotion").enabled)
        self.post({"remove_eleven_key": True})
        self.assertEqual(ApiConfig.objects.get(user=self.user).eleven_key, "")

    def test_cheaper_background_model(self):
        from mainapp import ai_client
        state = self.post({"background": "mimo-v2-6-pro"}).json()["state"]
        self.assertEqual(state["background"], "mimo-v2-6-pro")
        for task in ("summary", "trackers", "emotion", "voice_split"):
            profile, model = ai_client.resolve(self.user, task)
            self.assertEqual((profile.name, profile.api_key, model), ("Background (cheaper)", "sk-or-x", "xiaomi/mimo-v2.6-pro"))
        self.assertEqual(ai_client.resolve(self.user, "chat")[1], "anthropic/claude-opus-5.5")  # chat untouched
        state = self.post({"background": "chat"}).json()["state"]
        self.assertEqual(state["background"], "chat")
        self.assertEqual(ai_client.resolve(self.user, "summary")[1], "anthropic/claude-opus-5.5")
        self.assertEqual(self.post({"background": "claude-opus-5-5"}).status_code, 400)  # not a cheap model


class BulbaTests(TestCase):
    """The setup assistant, with a scripted fake model (no network)."""

    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="potato", password="pw12345!")
        _no_default_fixes(self.user)
        self.main = ConnectionProfile.objects.create(user=self.user, name="Main", api_key="sk-or-secret",
                                                     model="anthropic/claude-opus-5.5")
        self.client.force_login(self.user)
        self.script = []      # replies Penafora's model gives, in order
        self.bulba_calls, self.sample_calls = [], []

    # -- fake AI ----------------------------------------------------------------
    @staticmethod
    def call(tool, **args):
        return {"id": f"call_{tool}_{len(json.dumps(args))}", "type": "function",
                "function": {"name": tool, "arguments": json.dumps(args)}}

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        from unittest import mock
        resp = mock.Mock(status_code=200)
        if "tools" in json:
            self.bulba_calls.append(json)
            content, calls = self.script.pop(0) if self.script else ("Okay.", [])
            message = {"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {})}
        else:
            self.sample_calls.append(json)
            message = {"role": "assistant", "content": f"Sample number {len(self.sample_calls)}."}
        resp.json.return_value = {"choices": [{"message": message}], "usage": {"cost": 0.01}}
        return resp

    def api(self, **body):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            return self.client.post(reverse("bulba_api"), json.dumps(body), content_type="application/json")

    # -- tests ------------------------------------------------------------------
    def test_page_starts_a_session_with_a_free_opening(self):
        page = self.client.get(reverse("bulba"))
        data = page.context["bulba_data"]
        self.assertEqual(data["state"]["model"], "Claude Opus 5.5")
        self.assertEqual(data["state"]["stage"], "extras")
        self.assertIn("quill", data["events"][0]["text"])
        self.assertTrue(data["events"][0]["choices"])
        self.assertEqual(self.bulba_calls, [])  # starting costs nothing

    def test_unknown_model_gets_the_plain_any_model_setup(self):
        # No profile and no relative: Penafora still runs, on the plain "Any model" presets, under its real name
        self.main.model = "some/other-model"
        self.main.save()
        data = self.client.get(reverse("bulba")).context["bulba_data"]
        self.assertEqual(data["state"]["model"], "other-model")
        self.assertIn("You picked other-model", data["events"][0]["text"])
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        session = BulbaSession.objects.get(user=self.user, active=True, mode="setup")
        self.assertEqual(session.target_model, "any-model")
        knowledge = agent.model_knowledge(agent.target_profile(session))
        self.assertIn("no notes for and no relative of", knowledge)
        self.assertIn("any-experience-storytelling", knowledge)

    def test_unknown_model_with_a_relative_borrows_its_knowledge(self):
        self.main.model = "moonshotai/kimi-k2"
        self.main.save()
        data = self.client.get(reverse("bulba")).context["bulba_data"]
        self.assertEqual(data["state"]["model"], "kimi-k2")
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        session = BulbaSession.objects.get(user=self.user, active=True, mode="setup")
        self.assertEqual(session.target_model, "kimi-k3")
        knowledge = agent.model_knowledge(agent.target_profile(session))
        self.assertIn("closest relative", knowledge)
        self.assertIn("kimi-experience-storytelling", knowledge)

    def test_bulba_runs_on_its_own_model_and_never_sees_keys(self):
        self.script = [("", [self.call("get_current_setup")]), ("You're on Opus. Voices?", [])]
        data = self.api(action="say", text="Hi").json()
        self.assertEqual(self.bulba_calls[0]["model"], "xiaomi/mimo-v2.6-pro")
        self.assertIn("tools", self.bulba_calls[0])
        self.assertNotIn("sk-or-secret", json.dumps(self.bulba_calls))
        self.assertEqual(self.bulba_calls[1]["messages"][-1]["role"], "tool")
        self.assertEqual([e["type"] for e in data["events"]], ["user", "bulba"])
        self.assertAlmostEqual(data["state"]["spent"], 0.02)

    def test_choices_and_preferences(self):
        self.script = [("Quiet or dramatic?", [
            self.call("offer_choices", choices=[{"label": "Quiet"}, {"label": "Dramatic"}]),
            self.call("record_preference", wording="short replies please", interpretation="Prefers short replies",
                      scope="general", status="confirmed")]), ("", [])]
        data = self.api(action="say", text="short replies please").json()
        bulba = [e for e in data["events"] if e["type"] == "bulba"][0]
        self.assertEqual([c["label"] for c in bulba["choices"]], ["Quiet", "Dramatic"])
        self.assertEqual(data["state"]["preferences"][0]["interpretation"], "Prefers short replies")
        pid = data["state"]["preferences"][0]["id"]
        data = self.api(action="forget", id=pid).json()
        self.assertEqual(data["state"]["preferences"], [])

    def test_samples_come_from_the_users_chat_model(self):
        self.script = [("Which reads better?", [self.call(
            "write_samples", starter="opus-rich-scene", scenario="A rainy museum after closing.",
            user_turn="Can you fix it?",
            variants=[{"label": "terse", "instructions": "Very terse."}, {"label": "lush", "instructions": "Lush detail."}])]),
            ("", [])]
        data = self.api(action="say", text="show me").json()
        samples = next(e for e in data["events"] if e["type"] == "samples")
        self.assertEqual([s["label"] for s in samples["samples"]], ["A", "B"])
        self.assertEqual(len(self.sample_calls), 2)
        for call in self.sample_calls:
            self.assertEqual(call["model"], "anthropic/claude-opus-5.5")  # the user's chat model
            system = "\n".join(m["content"] for m in call["messages"])
            self.assertIn("under 250 words", system)
            self.assertIn("Mara Voss", system)  # the neutral test character
        self.assertTrue(all(c["messages"][-1]["content"].startswith("Can you fix it?") for c in self.sample_calls))
        # The turn ends with the samples (the user picks next); Penafora sees which letter was which
        # variant in its history, while the page only shows letters
        self.assertEqual(len(self.bulba_calls), 1)
        from mainapp.models import BulbaSession
        history = BulbaSession.objects.get(user=self.user, active=True).messages
        tool_result = json.loads(history[-1]["content"])
        self.assertEqual({v["variant"] for v in tool_result["shown_to_user_as"].values()}, {"terse", "lush"})
        self.assertAlmostEqual(data["state"]["spent"], 0.03)

    def test_preset_proposal_apply_and_undo(self):
        from mainapp import presets as presets_mod
        before = presets_mod.get_active(self.user)
        self.script = [("Here's your preset.", [self.call(
            "propose_preset", starter="opus-back-and-forth", name="Banter setup",
            taste="Keep the teasing light.", reply_length="short", why="you like quick exchanges")])]
        data = self.api(action="say", text="build it").json()
        proposal = data["state"]["proposals"][0]
        self.assertEqual((proposal["kind"], proposal["status"]), ("preset", "pending"))
        self.assertEqual(presets_mod.get_active(self.user).id, before.id)  # nothing changes before Apply

        self.script = [("Applied. Now, who are you in the story?", [])]
        data = self.api(action="apply", id=proposal["id"]).json()
        self.assertEqual(data["state"]["proposals"][0]["status"], "applied")
        self.assertEqual(data["events"][0]["type"], "note")
        self.assertIn("[Applied: Preset: Banter setup]", json.dumps(self.bulba_calls[-1]["messages"]))
        active = presets_mod.get_active(self.user)
        self.assertEqual(active.name, "Banter setup")
        taste = next(b for b in active.data["blocks"] if b["name"] == "Your taste")
        self.assertIn("Keep the teasing light.", taste["content"])
        # Their length replaces the starter's own length rule: one rule, not two
        style = next(b for b in active.data["blocks"] if b["name"] == "Style")["content"]
        self.assertIn("Keep replies short: two to four paragraphs.", style)
        self.assertNotIn("Usually one to three short paragraphs", style)
        self.assertNotIn("paragraphs", taste["content"])

        self.script = [("Undone.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertEqual(presets_mod.get_active(self.user).id, before.id)
        from mainapp.models import Preset
        self.assertFalse(Preset.objects.filter(user=self.user, name="Banter setup").exists())

    def test_character_persona_and_extras_proposals(self):
        from mainapp.models import Character
        from mainapp.ai_client import get_task_setting
        self.script = [("", [
            self.call("propose_extras", summary="auto", summary_every=12, sprites=False, background="mimo-v2-6-pro", why="cheaper"),
            self.call("propose_persona", name="Anya", description="A tired courier."),
            self.call("propose_character", direction={"main": "flexible"}, name="Dottore", description="A scholar first.", scenario="A lab.",
                      greeting="Hello there.")]), ("Three things to look at.", [])]
        data = self.api(action="say", text="go").json()
        extras, persona, character = data["state"]["proposals"]
        for p in (extras, persona, character):
            self.script = [("Done.", [])]
            self.api(action="apply", id=p["id"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.persona_name, "Anya")
        made = Character.objects.get(author=self.user, name="Dottore")
        self.assertEqual(made.initial_message, "Hello there.")
        self.assertEqual(get_task_setting(self.user, "summary").interval, 12)
        self.assertFalse(get_task_setting(self.user, "emotion").enabled)
        state = self.api(action="say", text="ok").json()["state"]
        self.assertEqual(next(p for p in state["proposals"] if p["kind"] == "character")["result"]["slug"], made.slug)
        # undo the character and the extras
        self.api(action="undo", id=character["id"])
        self.api(action="undo", id=extras["id"])
        self.assertFalse(Character.objects.filter(id=made.id).exists())
        self.assertTrue(get_task_setting(self.user, "emotion").enabled)
        self.assertEqual(get_task_setting(self.user, "summary").profile_id, None)
        # a handled proposal can't be applied again
        self.assertEqual(self.api(action="apply", id=character["id"]).status_code, 400)

    def test_budget_stops_bulba(self):
        self.client.get(reverse("bulba"))
        from mainapp.models import BulbaSession
        BulbaSession.objects.filter(user=self.user).update(spent=5.0)
        data = self.api(action="say", text="hello?").json()
        self.assertEqual(self.bulba_calls, [])
        self.assertIn("limit", data["events"][-1]["text"])
        data = self.api(action="budget", value=8).json()
        self.assertEqual(data["state"]["budget"], 8.0)

    def test_changing_model_starts_a_new_session(self):
        first = self.client.get(reverse("bulba")).context["bulba_data"]["state"]["id"]
        self.main.model = "xiaomi/mimo-v2.6-pro"
        self.main.save()
        state = self.client.get(reverse("bulba")).context["bulba_data"]["state"]
        self.assertNotEqual(state["id"], first)
        self.assertEqual(state["model"], "MiMo v2.6 Pro")


class BulbaGuideTests(BulbaTests):
    """Stage guides, starter rewrites, testing a proposal, transcripts."""

    def system_of(self, n=-1):
        return self.bulba_calls[n]["messages"][0]["content"]

    def test_guides_follow_the_stage(self):
        self.script = [("", [self.call("set_stage", stage="taste")]), ("What do you want to play?", [])]
        self.api(action="say", text="no voices")
        self.assertNotIn("Guide: finding out what they like", self.system_of(0))  # extras stage
        self.assertIn("Guide: finding out what they like", self.system_of(1))     # taste stage
        self.assertIn("Guide: writing their preset", self.system_of(1))
        self.assertNotIn("Guide: writing characters", self.system_of(1))
        self.assertIn("Model knowledge: Claude Opus 5.5", self.system_of(1))
        self.assertNotIn("{target_model}", self.system_of(1))

    def test_get_starter_and_rewrite(self):
        from mainapp import starters
        original = next(b["content"] for b in starters.get("opus-back-and-forth")["preset"]["blocks"] if b["name"] == "Roleplay")
        calmer = original.replace("Let the exchange spar", "Keep the exchange gentle")
        self.script = [("", [self.call("get_starter", starter="opus-back-and-forth")]),
                       ("", [self.call("propose_preset", starter="opus-back-and-forth", taste="Gentle.",
                                       rewrite={"Roleplay": "No placeholders here."})]),
                       ("", [self.call("propose_preset", starter="opus-back-and-forth", taste="Gentle.",
                                       rewrite={"Roleplay": calmer})]), ("Look it over.", [])]
        data = self.api(action="say", text="no banter please").json()
        got = json.loads(self.bulba_calls[1]["messages"][-1]["content"])
        self.assertIn("Let the exchange spar", got["sections"]["Roleplay"])
        rejected = json.loads(self.bulba_calls[2]["messages"][-1]["content"])
        self.assertIn("dropped", rejected["error"])
        proposal = data["state"]["proposals"][0]
        self.assertIn("Adjusted from the starter: Roleplay section", proposal["summary"])
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        from mainapp import presets as presets_mod
        active = presets_mod.get_active(self.user)
        roleplay = next(b["content"] for b in active.data["blocks"] if b["name"] == "Roleplay")
        self.assertIn("Keep the exchange gentle", roleplay)
        self.assertEqual(active.data["extras"]["starter"]["id"], "opus-back-and-forth")  # credit kept

    def test_sample_from_a_proposal_uses_exactly_that_preset(self):
        self.script = [("", [self.call("propose_preset", starter="opus-rich-scene", taste="Feelings stay unspoken.")])]
        pid = self.api(action="say", text="build it").json()["state"]["proposals"][0]["id"]
        self.script = [("", [self.call("write_samples", from_proposal=pid, scenario="A lab.", user_turn="Hi.",
                                       variants=[{"label": "final", "instructions": ""}])]), ("How's that?", [])]
        data = self.api(action="say", text="show me").json()
        system = "\n".join(m["content"] for m in self.sample_calls[0]["messages"] if m["role"] == "system")
        self.assertIn("Feelings stay unspoken.", system)
        self.assertEqual(len(next(e for e in data["events"] if e["type"] == "samples")["samples"]), 1)

    def test_preset_can_borrow_library_blocks(self):
        from mainapp import presets as presets_mod
        from mainapp.bulba import library
        name = "🐉🗡️DnD Simulator 🎲"
        self.script = [("", [self.call("propose_preset", starter="opus-rich-scene", taste="Dice decide.",
                                       borrow=["Not a block"])]),
                       ("", [self.call("propose_preset", starter="opus-rich-scene", taste="Dice decide.",
                                       borrow=[name])])]
        data = self.api(action="say", text="make it an RPG").json()
        self.assertIn("Not in the library", json.dumps(self.bulba_calls[1]["messages"][-1]))
        proposal = data["state"]["proposals"][0]
        self.assertIn(name, "\n".join(proposal["summary"]))
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        blocks = presets_mod.normalize(presets_mod.get_active(self.user).data)["blocks"]
        added = next(b for b in blocks if b["name"] == name)
        self.assertTrue(added["enabled"])
        self.assertEqual(added["content"], library.get(name)["content"])

    def test_transcript_download_has_no_keys(self):
        self.script = [("Hello.", [])]
        self.api(action="say", text="hi")
        resp = self.client.get(reverse("bulba_transcript"))
        self.assertEqual(resp["Content-Type"], "application/json")
        body = resp.content.decode()
        self.assertNotIn("sk-or-secret", body)
        data = json.loads(body)
        self.assertEqual(data["target_model"], "claude-opus-5-5")
        self.assertIn("Penafora", data["system_prompt"])
        self.assertEqual(data["events"][-1]["text"], "Hello.")


def _png(color=(200, 120, 90)):
    import io
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(out, "PNG")
    return out.getvalue()


def _card_png(card, keys=("chara",)):
    import base64
    from mainapp import cards
    text = base64.b64encode(json.dumps(card).encode("utf-8")).decode("ascii")
    return cards.embed_png(_png(), {k: text for k in keys})


V2_CARD = {
    "spec": "chara_card_v2", "spec_version": "2.0",
    "data": {
        "name": "Viktor", "description": "{{char}} is a stationmaster.", "personality": "Dry, careful.",
        "scenario": "The last train has gone.", "first_mes": "Excellent planning.",
        "mes_example": "<START>\n{{user}}: Worried?\n{{char}}: Checking the exits.\n<START>\n{{user}}: Hi.\n{{char}}: Hm.",
        "creator_notes": "Made for my friends. Don't send this to the model.",
        "system_prompt": "", "post_history_instructions": "",
        "alternate_greetings": ["You again.", "  "], "tags": ["Original", "Slow burn"],
        "creator": "Mari", "character_version": "1.2",
        "extensions": {"talkativeness": "0.5", "depth_prompt": {"prompt": "x", "depth": 4}},
        "character_book": {"name": "Station lore", "entries": [
            {"keys": ["platform"], "content": "Platform 9 is closed.", "enabled": True, "insertion_order": 10}]},
    },
}


class CardReadTests(SimpleTestCase):
    def test_v2_json(self):
        from mainapp import cards
        card, image = cards.read(json.dumps(V2_CARD).encode())
        self.assertIsNone(image)
        self.assertEqual(card["name"], "Viktor")
        self.assertEqual(card["first_mes"], "Excellent planning.")
        self.assertEqual(card["alternate_greetings"], ["You again."])
        self.assertEqual(card["tags"], ["Original", "Slow burn"])
        self.assertEqual(card["extra"]["extensions"]["talkativeness"], "0.5")
        self.assertEqual(card["character_book"]["name"], "Station lore")

    def test_v1_flat_json(self):
        from mainapp import cards
        card, _ = cards.read(json.dumps({"name": "Old", "description": "d", "first_mes": "hi",
                                         "personality": "p", "creatorcomment": "notes"}).encode())
        self.assertEqual((card["name"], card["personality"], card["creator_notes"]), ("Old", "p", "notes"))

    def test_png_prefers_ccv3(self):
        import base64
        from mainapp import cards
        v3 = {"spec": "chara_card_v3", "data": {**V2_CARD["data"], "name": "Viktor V3"}}
        png = cards.embed_png(_png(), {
            "chara": base64.b64encode(json.dumps(V2_CARD).encode()).decode(),
            "ccv3": base64.b64encode(json.dumps(v3).encode()).decode()})
        card, image = cards.read(png)
        self.assertEqual(card["name"], "Viktor V3")
        self.assertEqual(image, png)

    def test_pictures_without_a_card_explain_why(self):
        from mainapp import cards
        with self.assertRaisesMessage(cards.CardError, "no character card inside"):
            cards.read(_png())
        with self.assertRaisesMessage(cards.CardError, "WEBP/JPEG"):
            cards.read(b"RIFF\x00\x00\x00\x00WEBPVP8 ")
        with self.assertRaises(cards.CardError):
            cards.read(b'{"hello": "world"}')

    def test_examples_format(self):
        from mainapp import cards
        text = cards.format_examples(V2_CARD["data"]["mes_example"])
        self.assertEqual(text.count("[Example chat]"), 2)
        self.assertNotIn("<START>", text)
        self.assertEqual(cards.format_examples("  "), "")

    def test_card_prompts_replace_main_and_post_history(self):
        import random
        from mainapp.presets import assemble, from_any
        slots = {"card_system_prompt": "Card rules. {{original}}", "card_post_history": "Card ending."}
        r = assemble(from_any(ST_PRESET)[0], slots, HISTORY, NAMES, "some/model", random.Random(1))
        contents = [m["content"] for m in r["messages"]]
        self.assertEqual(contents[0], "Card rules. You are Rose. Be grim.")
        self.assertIn("Card ending.", contents)
        self.assertNotIn("Reply as Rose only.", contents)
        self.assertEqual(len([n for n in r["notes"] if "replaced" in n]), 2)

    def test_card_prompts_without_matching_blocks(self):
        import random
        from mainapp.presets import assemble, from_any
        preset = from_any(ST_PRESET)[0]
        preset["blocks"] = [b for b in preset["blocks"] if b["id"] not in ("main", "jailbreak")]
        r = assemble(preset, {"card_system_prompt": "Card rules. {{original}}", "card_post_history": "Card ending."},
                     HISTORY, NAMES, "some/model", random.Random(1))
        self.assertEqual(r["messages"][0]["content"], "Card rules.")
        self.assertEqual(r["messages"][-1]["content"], "Card ending.")


class CardImportTests(ChatPromptTests):
    def upload(self, raw, name="card.png"):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post(reverse("character_import"), {"card": SimpleUploadedFile(name, raw)})

    def test_png_import_creates_everything(self):
        from mainapp import chats
        from mainapp.models import Character
        response = self.upload(_card_png(V2_CARD))
        self.assertEqual(response.status_code, 200, response.content)
        viktor = Character.objects.get(name="Viktor", author=self.user)
        self.assertEqual(response.json()["url"], reverse("chat", args=[viktor.slug]))
        self.assertTrue(viktor.photo_neutral.name.endswith(".png"))
        self.assertEqual(viktor.personality, "Dry, careful.")
        self.assertEqual(viktor.card_creator, "Mari")
        self.assertEqual(sorted(t.tag for t in viktor.tags.all()), ["Original", "Slow burn"])
        self.assertEqual(viktor.worldbook.title, "Station lore")
        self.assertEqual(viktor.worldbook.author, self.user)
        self.assertEqual(len(response.json()["notes"]), 2)

        greeting = chats.greeting(viktor)[0]
        self.assertEqual(greeting[2], "Excellent planning.")
        self.assertEqual([v["text"] for v in greeting[5]["swipes"]], ["Excellent planning.", "You again."])

    def test_a_card_without_a_picture_goes_to_the_sprites(self):
        from mainapp.models import Character
        data = self.upload(json.dumps(V2_CARD).encode(), name="viktor.json").json()
        viktor = Character.objects.get(name="Viktor", author=self.user)
        self.assertEqual(data["url"], reverse("character", args=[viktor.slug]) + "#spritesSection")
        self.assertIn("came without a picture", " ".join(data["notes"]))
        page = self.client.get(reverse("character", args=[viktor.slug]))
        self.assertContains(page, 'id="spritesSection" open')
        self.assertContains(page, "Make the neutral picture from the description")
        self.assertContains(self.client.get(reverse("chat", args=[viktor.slug])), "add-picture-badge")
        self.assertContains(self.client.get(reverse("home")), 'id="homeImport"')

    def test_names_filled_in_greetings_and_pages(self):
        from mainapp import chats
        from mainapp.models import Character
        card = json.loads(json.dumps(V2_CARD))
        card["data"]["first_mes"] = "{{char}} nods at {{User}}. <USER> nods back."
        self.upload(_card_png(card))
        viktor = Character.objects.get(name="Viktor")
        u = self.user.username
        self.assertEqual(chats.greeting(viktor)[0][2], f"Viktor nods at {u}. {u} nods back.")
        page = self.client.get(reverse("characters_list"))
        self.assertContains(page, "Viktor is a stationmaster.")

    def test_bad_files_get_a_plain_error(self):
        response = self.upload(_png())
        self.assertEqual(response.status_code, 400)
        self.assertIn("no character card", response.json()["error"])
        self.assertEqual(self.client.post(reverse("character_import")).status_code, 400)

    def test_personality_and_examples_are_sent_but_not_creator_notes(self):
        from mainapp.models import Character
        self.upload(_card_png(V2_CARD))
        viktor = Character.objects.get(name="Viktor")
        self.url = reverse("chat", args=[viktor.slug])
        self.post({"action": "chat", "message": "Hello?"})
        joined = "\n".join(m["content"] for m in self.sent[-1]["messages"])
        self.assertIn("Dry, careful.", joined)
        self.assertNotIn("Don't send this to the model", joined)
        self.assertIn("Checking the exits.", joined)

    def test_export_round_trip(self):
        from mainapp import cards
        from mainapp.models import Character
        self.upload(_card_png(V2_CARD))
        viktor = Character.objects.get(name="Viktor")
        png = self.client.get(reverse("character_export", args=[viktor.slug])).content
        texts = cards.png_text(png)
        self.assertEqual(set(texts), {"chara", "ccv3"})
        card, _ = cards.read(png)
        for key in ("name", "description", "personality", "scenario", "first_mes", "mes_example",
                    "creator_notes", "creator", "character_version", "alternate_greetings"):
            self.assertEqual(card[key], cards.normalize(V2_CARD)[key], key)
        self.assertEqual(card["character_book"]["entries"][0]["content"], "Platform 9 is closed.")
        self.assertEqual(card["extra"]["extensions"]["talkativeness"], "0.5")

        as_json = self.client.get(reverse("character_export", args=[viktor.slug]) + "?format=json").json()
        self.assertEqual(as_json["spec"], "chara_card_v3")

        # A second import of the same card doesn't clash on slugs
        self.assertEqual(self.upload(png).status_code, 200)
        self.assertEqual(Character.objects.filter(name="Viktor").count(), 2)

    def test_export_without_picture_and_other_users(self):
        from mainapp import cards
        self.assertTrue(cards.png_text(self.client.get(reverse("character_export", args=[self.character.slug])).content))
        other = get_user_model().objects.create_user(username="other", password="pw12345!")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("character_export", args=[self.character.slug])).status_code, 404)

    def test_form_alternate_greetings(self):
        from mainapp.forms import AddCharacterForm
        form = AddCharacterForm(data={"name": "A", "alternate_greetings": "One\n<NEXT>\nTwo\r\n<NEXT>\n"},
                                user=self.user)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["alternate_greetings"], ["One", "Two"])
        page = self.client.get(reverse("character", args=[self.character.slug]))
        self.assertContains(page, "Card details")
        self.assertContains(page, "download as .png card")


class SignUpFlowTests(TestCase):
    def setUp(self):
        import shutil
        import tempfile
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

    def test_new_accounts_start_with_il_dottore(self):
        from mainapp.models import Character
        self.client.post(reverse("users:register"), {
            "username": "lumi", "email": "lumi@example.com",
            "password1": "Lantern-Quay-81", "password2": "Lantern-Quay-81"})
        dottore = Character.objects.get(author__username="lumi")
        self.assertEqual(dottore.name, "Il Dottore")
        self.assertIsNotNone(dottore.worldbook)
        self.assertTrue(dottore.photo_neutral)
        self.assertEqual(dottore.chats.count(), 1)  # a chat to open straight away

    def test_sign_up_logs_in_and_goes_to_welcome(self):
        response = self.client.post(reverse("users:register"), {
            "username": "wren", "email": "wren@example.com",
            "password1": "Lantern-Quay-81", "password2": "Lantern-Quay-81"})
        self.assertRedirects(response, reverse("users:welcome"))
        self.assertEqual(self.client.get(reverse("users:welcome")).status_code, 200)  # signed in already


class BulbaOnboardingRunTests(BulbaTests):
    """Fixes from the first full onboarding run (5 October 2026)."""

    def session(self):
        from mainapp.models import BulbaSession
        return BulbaSession.objects.get(user=self.user, active=True)

    def test_choices_end_the_turn_without_another_call(self):
        self.script = [("Summaries: automatic, or only when you ask?",
                        [self.call("offer_choices", choices=[{"label": "Automatically"}, {"label": "When I ask"}])])]
        data = self.api(action="say", text="no voices").json()
        self.assertEqual(len(self.bulba_calls), 1)
        bubble = next(e for e in data["events"] if e["type"] == "bulba")
        self.assertEqual([c["label"] for c in bubble["choices"]], ["Automatically", "When I ask"])

    def test_extras_guide_in_the_extras_stage(self):
        self.script = [("Okay.", [])]
        self.api(action="say", text="no voices")
        self.assertIn("Guide: the extras", self.bulba_calls[0]["messages"][0]["content"])

    def test_empty_reply_is_not_stored(self):
        self.script = [("", [])]
        self.api(action="say", text="hello")
        self.assertFalse(any(m["role"] == "assistant" and not m.get("content") and not m.get("tool_calls")
                             for m in self.session().messages))

    def test_newer_proposal_replaces_the_pending_one(self):
        from mainapp.bulba import actions
        self.script = [("v1", [self.call("propose_persona", name="Wren", description="A farm kid.")])]
        self.api(action="say", text="call me Wren")
        self.script = [("v2", [self.call("propose_persona", name="Wren", description="A farm kid. She/her.")])]
        data = self.api(action="say", text="she/her").json()
        self.assertEqual([p["status"] for p in data["state"]["proposals"]], ["replaced", "pending"])
        old = data["state"]["proposals"][0]["id"]
        self.assertEqual(self.api(action="apply", id=old).status_code, 400)
        with self.assertRaises(actions.ProposalError):
            actions.apply(self.session(), old)

    def test_ids_let_bulba_confirm_a_guess(self):
        self.script = [("Noted.", [self.call("record_preference", wording="too nice", interpretation="Wants friction.",
                                             scope="general", status="tentative")])]
        self.api(action="say", text="everyone was too nice")
        first = self.session().preferences[0]["id"]
        self.script = [("Settled.", [self.call("record_preference", wording="B", interpretation="Wants friction.",
                                               scope="general", status="confirmed", replaces=first)])]
        data = self.api(action="say", text="B, he argues back").json()
        system = self.bulba_calls[-2]["messages"][0]["content"]
        self.assertIn(f"- {first} [tentative, general] Wants friction.", system)
        self.assertEqual([(p["status"]) for p in data["state"]["preferences"]], ["confirmed"])

    def test_length_rule_keeps_the_starters_ending(self):
        from mainapp.bulba.agent import build_preset
        preset = build_preset({"starter": "opus-rich-scene", "taste": "Push back.", "reply_length": "medium"})
        style = next(b for b in preset["blocks"] if b["name"] == "Style")["content"]
        self.assertIn("- Keep replies to about five to eight paragraphs. End where {{user}} has something to answer.", style)
        self.assertNotIn("three to six", style)
        # A starter without a length line gets it in the taste section instead
        preset = build_preset({"starter": "mimo-rich-scene", "taste": "Push back.", "reply_length": "short"})
        taste = next(b for b in preset["blocks"] if b["name"] == "Your taste")["content"]
        self.assertIn("two to four paragraphs", taste)

    def test_names_filled_on_cards_the_user_reads(self):
        self.script = [("Look.", [self.call(
            "write_samples", starter="opus-rich-scene", scenario="{{user}}'s spell fizzles.", user_turn="Hm.",
            character={"name": "Corvin", "description": "A wizard."},
            variants=[{"label": "a", "instructions": ""}])])]
        data = self.api(action="say", text="show me").json()
        samples = next(e for e in data["events"] if e["type"] == "samples")
        self.assertEqual(samples["scenario"], f"{self.user.username}'s spell fizzles.")
        self.script = [("Here.", [self.call("propose_character", direction={"main": "flexible"}, name="Corvin", description="{{char}} teaches {{user}}.",
                                            greeting="Hi.")])]
        data = self.api(action="say", text="make him").json()
        self.assertIn(f"Corvin teaches {self.user.username}.", data["state"]["proposals"][-1]["summary"])
        self.assertEqual(self.session().proposals[-1]["payload"]["description"], "{{char}} teaches {{user}}.")


class TaglineFilterTests(SimpleTestCase):
    def test_labels_are_dropped(self):
        from mainapp.templatetags.custom_filters import tagline
        self.assertEqual(tagline("Identity:\nCorvin is a wizard.\n\nAppearance:\nTall."), "Corvin is a wizard. Tall.")
        self.assertEqual(tagline("Identity: A wizard."), "A wizard.")
        self.assertEqual(tagline("Plain text: with a colon inside."), "Plain text: with a colon inside.")


ST_RULE = {"id": "r1", "scriptName": "Hide thinking", "findRegex": "/<think>[\\s\\S]*?<\\/think>\\s*/gi",
           "replaceString": "", "trimStrings": [], "placement": [2], "disabled": False,
           "markdownOnly": False, "promptOnly": True, "runOnEdit": False, "substituteRegex": 0,
           "minDepth": None, "maxDepth": None}


class RegexRuleTests(SimpleTestCase):
    names = {"char": "Rose", "user": "Ann"}

    def rule(self, **kw):
        from mainapp import regex_rules
        return regex_rules.normalize_rule({**ST_RULE, **kw})

    def run_one(self, rule, text, mode=None, role="assistant", depth=None):
        from mainapp import regex_rules
        return regex_rules.run([rule], mode or rule["mode"], text, role, self.names, depth)

    def test_sillytavern_format_round_trip(self):
        from mainapp import regex_rules
        r = self.rule()
        self.assertEqual((r["name"], r["mode"], r["placement"]), ("Hide thinking", "prompt", [2]))
        self.assertEqual(regex_rules.to_sillytavern(r), ST_RULE)
        self.assertEqual(self.rule(markdownOnly=True, promptOnly=False)["mode"], "display")
        self.assertEqual(self.rule(promptOnly=False)["mode"], "saved")

    def test_replacement_like_sillytavern(self):
        r = self.rule(findRegex="/(?<who>\\w+) waves/", replaceString="[$<who>|$1|{{match}}|{{user}}]", promptOnly=False)
        # No g flag: only the first match
        self.assertEqual(self.run_one(r, "Bob waves. Cy waves."), "[Bob|Bob|Bob waves|Ann]. Cy waves.")
        r = self.rule(findRegex="/(\\w+) waves/g", replaceString="$1!$2", promptOnly=False, trimStrings=["o"])
        self.assertEqual(self.run_one(r, "Bob waves. Cy waves."), "Bb!. Cy!.")

    def test_javascript_syntax_translated(self):
        r = self.rule(findRegex="/(?<a>q)[^]x\\k<a>\\e/", replaceString="-", promptOnly=False)
        from mainapp import regex_rules
        self.assertIsNone(regex_rules.check(r))
        r = self.rule(findRegex="/\\d+/g", replaceString="#", promptOnly=False)
        self.assertEqual(self.run_one(r, "a1 b٣ c22"), "a# b٣ c#")  # JavaScript's \d is ASCII only

    def test_macros_in_find(self):
        r = self.rule(findRegex="/{{char}}:/g", replaceString="", substituteRegex=1, promptOnly=False)
        self.assertEqual(self.run_one(r, "Rose: hi"), " hi")

    def test_where_and_when(self):
        r = self.rule()
        self.assertEqual(self.run_one(r, "<think>x</think>Hi"), "Hi")
        self.assertEqual(self.run_one(r, "<think>x</think>Hi", role="user"), "<think>x</think>Hi")
        self.assertEqual(self.run_one(r, "<think>x</think>Hi", mode="saved"), "<think>x</think>Hi")
        deep = self.rule(minDepth=2)
        self.assertEqual(self.run_one(deep, "<think>x</think>Hi", depth=1), "<think>x</think>Hi")
        self.assertEqual(self.run_one(deep, "<think>x</think>Hi", depth=2), "Hi")
        off = self.rule(disabled=True)
        self.assertEqual(self.run_one(off, "<think>x</think>Hi"), "<think>x</think>Hi")

    def test_history_depth(self):
        from mainapp import regex_rules
        rule = self.rule(findRegex="/\\[STATE\\][\\s\\S]*?\\[\\/STATE\\]/g", minDepth=1)
        history = [{"role": "assistant", "content": "A [STATE]old[/STATE]"},
                   {"role": "user", "content": "B"},
                   {"role": "assistant", "content": "C [STATE]new[/STATE]"}]
        out = regex_rules.run_on_history([rule], history, self.names)
        self.assertEqual([m["content"] for m in out], ["A ", "B", "C [STATE]new[/STATE]"])

    def test_preset_import_export_keeps_rules(self):
        from mainapp.presets import from_any, normalize, to_sillytavern
        st = json.loads(json.dumps(ST_PRESET))
        st["extensions"] = {"regex_scripts": [ST_RULE], "other": 1}
        preset = from_any(st)[0]
        self.assertEqual([r["name"] for r in preset["regex"]], ["Hide thinking"])
        self.assertEqual(preset["extras"]["extensions"], {"other": 1})
        out = to_sillytavern(preset)
        self.assertEqual(out["extensions"]["regex_scripts"], [ST_RULE])
        self.assertEqual(out["extensions"]["other"], 1)
        # Presets imported before rules existed: lifted out of extras
        old = normalize({"blocks": [], "extras": {"extensions": {"regex_scripts": [ST_RULE]}}})
        self.assertEqual(len(old["regex"]), 1)
        self.assertNotIn("regex_scripts", old["extras"]["extensions"])


class RegexChatTests(ChatPromptTests):
    def setUp(self):
        super().setUp()
        from mainapp import presets as presets_mod
        obj = presets_mod.get_active(self.user)
        data = presets_mod.normalize(obj.data)
        data["regex"] = [
            {**ST_RULE},  # prompt: drop <think> from what's sent back
            {**ST_RULE, "id": "r2", "scriptName": "Shout", "findRegex": "/quiet/g", "replaceString": "LOUD",
             "promptOnly": False},  # saved, AI replies
            {**ST_RULE, "id": "r3", "scriptName": "Card", "findRegex": "/\\[HP:(\\d+)\\]/g",
             "replaceString": "<div class=\"hp\">$1</div>", "promptOnly": False, "markdownOnly": True},
            {**ST_RULE, "id": "r4", "scriptName": "Typos", "findRegex": "/teh/g", "replaceString": "the",
             "promptOnly": False, "placement": [1]},
        ]
        obj.data = presets_mod.normalize(data)
        obj.save()
        self.reply_text = "<think>plan</think>A quiet reply. [HP:5]"

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        resp = super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)
        if self.reply_status < 400 and not (json and "response_format" in json):
            resp.json.return_value = {"choices": [{"message": {"content": self.reply_text}}]}
        return resp

    def test_rules_in_a_chat(self):
        self.post({"action": "chat", "message": "teh tower?"})
        saved = self.saved_messages()
        self.assertEqual(saved[-2][2], "the tower?")                              # saved rule, your messages
        self.assertEqual(saved[-1][2], "A LOUD reply. [HP:5]")  # saved rule, AI replies (thinking folded away)
        from mainapp import chats
        self.assertEqual(chats.reasoning_of(saved[-1]), "plan")
        self.post({"action": "chat", "message": "go on"})
        sent = "\n".join(m["content"] for m in self.sent[-1]["messages"])
        self.assertNotIn("<think>", sent)                                         # thinking is never sent back
        self.assertIn("A LOUD reply. [HP:5]", sent)                                # display rule isn't sent
        page = self.client.get(self.url)
        rules = page.context["display_rules"]["rules"]
        self.assertEqual([r["name"] for r in rules], ["Card"])

    def test_card_rules_join_the_preset_rules(self):
        from mainapp import presets as presets_mod, regex_rules
        self.character.card_data = {"extensions": {"regex_scripts": [{**ST_RULE, "id": "c1", "scriptName": "Card rule"}]}}
        self.character.save()
        rules = regex_rules.for_chat(presets_mod.normalize(presets_mod.get_active(self.user).data), self.character)
        self.assertEqual(rules[-1]["name"], "Card rule")

    def test_presets_page_actions(self):
        from mainapp import presets as presets_mod
        obj = presets_mod.get_active(self.user)
        url = reverse("presets")
        post = lambda body: self.client.post(url, json.dumps(body), content_type="application/json")
        data = post({"action": "test_rule", "id": obj.id, "rule": ST_RULE, "text": "<think>a</think>Hi"}).json()
        self.assertEqual((data["result"], data["problem"]), ("Hi", None))
        bad = post({"action": "test_rule", "id": obj.id, "rule": {**ST_RULE, "findRegex": "/(unclosed/"}, "text": "x"}).json()
        self.assertIn("Can't run", bad["problem"])
        imported = post({"action": "import_rules", "id": obj.id, "data": ST_RULE}).json()
        self.assertEqual(len(imported["rules"]), 1)
        current = presets_mod.normalize(obj.data)
        post({"action": "save_full", "id": obj.id, "blocks": current["blocks"], "regex": [ST_RULE]})
        obj.refresh_from_db()
        self.assertEqual([r["name"] for r in presets_mod.normalize(obj.data)["regex"]], ["Hide thinking"])


class SpendingAndThinkingTests(StreamChatTests):
    """Costs recorded per request; "thinking" while a model reasons; per-chat persona; colours; Continue."""

    def test_stream_records_cost_and_says_thinking(self):
        from mainapp import ai_client
        self.stream_lines = sse({"choices": [{"delta": {"reasoning": "hmm"}}]},
                                {"choices": [{"delta": {"reasoning": "more"}}]},
                                delta("Hi."), {"choices": [], "usage": {"cost": 0.012}}, "[DONE]")
        resp, events = self.stream_post({"action": "chat", "message": "Hello"})
        self.assertEqual([e["type"] for e in events], ["thinking", "thinking", "delta", "done"])
        self.assertEqual(events[-1]["reasoning"], "hmmmore")
        from mainapp import chats
        self.assertEqual(chats.reasoning_of(self.saved_messages()[-1]), "hmmmore")
        # Thoughts are shown, never sent back to the model
        self.stream_lines = sse(delta("Fine."), "[DONE]")
        self.stream_post({"action": "chat", "message": "Next"})
        self.assertNotIn("hmmmore", json.dumps(self.sent[-1]["messages"]))
        page = self.client.get(self.url)
        self.assertContains(page, '<details class="thoughts">')
        self.assertEqual(self.sent[-1]["usage"], {"include": True})
        self.assertAlmostEqual(ai_client.spent_this_month(self.user), 0.012)
        self.assertAlmostEqual(events[-1]["spending"]["spent"], 0.012)
        self.assertEqual(events[-1]["spending"]["limit"], 100.0)

    def test_non_streamed_costs_are_recorded(self):
        from unittest import mock
        from mainapp import ai_client
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"choices": [{"message": {"content": "x"}}], "usage": {"cost": 0.5}}
        with mock.patch("mainapp.ai_client.requests.post", return_value=resp):
            ai_client.complete(self.user, "chat", [{"role": "user", "content": "hi"}])
        self.assertEqual(ai_client.spending(self.user), {"spent": 0.5, "limit": 100.0, "left": 99.5})

    def test_continue_goes_through_the_preset(self):
        from unittest import mock
        self.post({"action": "chat", "message": "Where is the tower?"})
        replies = iter(["and then it ended."])
        def fake(url, headers=None, json=None, timeout=None, **kw):
            self.sent.append(json)
            r = mock.Mock(status_code=200)
            r.json.return_value = {"choices": [{"message": {"content": next(replies)}}]}
            return r
        with mock.patch("mainapp.ai_client.requests.post", side_effect=fake):
            data = self.client.post(self.url, json.dumps({"action": "continue"}), content_type="application/json").json()
        self.assertEqual(data["reply"], "A reply. and then it ended.")
        sent = self.sent[-1]["messages"]
        self.assertIn("[Continue your last message", sent[-1]["content"])  # the preset's continue nudge, last
        self.assertIn("A reply.", "\n".join(m["content"] for m in sent))
        self.assertIn("Where is the tower?", "\n".join(m["content"] for m in sent))
        self.assertEqual(self.saved_messages()[-1][2], "A reply. and then it ended.")

    def test_persona_for_one_chat(self):
        self.user.persona_name, self.user.persona_description = "Anya", "A courier."
        self.user.save()
        data = self.client.post(self.url, json.dumps({"action": "chat_persona", "name": "Vex",
                                                      "description": "A genderless alien lizard."}),
                                content_type="application/json").json()
        self.assertEqual(data["name"], "Vex")
        self.post({"action": "chat", "message": "Hello"})
        sent = "\n".join(m["content"] for m in self.sent[-1]["messages"])
        self.assertIn("A genderless alien lizard.", sent)
        self.assertNotIn("A courier.", sent)
        # Back to the usual persona
        self.client.post(self.url, json.dumps({"action": "chat_persona", "name": ""}), content_type="application/json")
        self.post({"action": "chat", "message": "Hi again"})
        self.assertIn("A courier.", "\n".join(m["content"] for m in self.sent[-1]["messages"]))

    def test_import_a_chat_file_as_a_new_chat(self):
        from mainapp import chats
        rescued = {"messages": [["assistant", "", "Hello.", "neutral", 1], ["user", "", "Hi!", "neutral", 1],
                                ["user", "", "Make it rain.", "neutral", 1, {"note": True, "swipes": "x"}],
                                ["system", "", "nope", "neutral", 1], ["assistant", "", "  ", "neutral", 1]]}
        resp = self.client.post(self.url, json.dumps({"action": "import_chat", "chat": rescued, "title": "chat-rescue"}),
                                content_type="application/json").json()
        chat = self.character.chats.get(id=resp["go_to"])
        self.assertEqual(chat.title, "chat-rescue")
        msgs = chats.read(chat)["messages"]
        self.assertEqual([m[2] for m in msgs], ["Hello.", "Hi!", "Make it rain."])
        self.assertEqual(msgs[2][5], {"note": True})  # only the note mark comes in
        st = [{"user_name": "A", "character_name": "B"}, {"is_user": False, "mes": "Hey."}, {"is_user": True, "mes": "Yo."},
              {"is_system": True, "mes": "hidden"}]
        resp = self.client.post(self.url, json.dumps({"action": "import_chat", "chat": st}), content_type="application/json").json()
        self.assertEqual([m[:3] for m in chats.read(self.character.chats.get(id=resp["go_to"]))["messages"]],
                         [["assistant", "", "Hey."], ["user", "", "Yo."]])
        bad = self.client.post(self.url, json.dumps({"action": "import_chat", "chat": {"x": 1}}), content_type="application/json")
        self.assertEqual(bad.status_code, 400)

    def test_a_broken_chat_file_is_never_reset_to_the_greeting(self):
        import os
        from mainapp import chats
        self.client.get(self.url)
        chat = self.character.chats.order_by("-id").first()
        path = chat.log_file.path
        for name in [path] + chats.backup_paths(path):  # no backups to fall back on either
            if os.path.exists(name):
                os.remove(name)
        with open(path, "w") as f:
            f.write('{"messages": [["user", "", "a long sto')
        self.assertEqual(self.client.get(self.url).status_code, 503)
        resp = self.client.post(self.url, json.dumps({"action": "chat", "message": "Hi"}), content_type="application/json")
        self.assertEqual(resp.status_code, 503)
        with open(path) as f:
            self.assertEqual(f.read(), '{"messages": [["user", "", "a long sto')  # left as it was, for recovery

    def test_dialogue_colour(self):
        post = lambda c: self.client.post(self.url, json.dumps({"action": "appearance", "dialogue_color": c}),
                                          content_type="application/json")
        self.assertEqual(post("#7dd3fc").json()["dialogue_color"], "#7dd3fc")
        self.assertContains(self.client.get(self.url), "--dialogue-color: #7dd3fc")
        self.assertContains(self.client.get(self.url), 'data-dialogue="app"')
        self.assertEqual(post("lagoon").json()["dialogue_light"], "#00707e")  # a palette name: its deeper shade too
        self.assertContains(self.client.get(self.url), "--dialogue-color: #4dd0e1")
        self.assertEqual(post("preset").json()["speech_mode"], "story")  # older pages' "preset's colours"
        self.assertContains(self.client.get(self.url), 'data-dialogue="story"')
        self.assertEqual(post("red; position:fixed").status_code, 400)


class BulbaRunTwoTests(BulbaTests):
    """Fixes from Anya's first real run (5 October 2026)."""

    def test_a_failed_message_can_be_tried_again_or_removed(self):
        from mainapp import ai_client
        from mainapp.models import BulbaSession
        from unittest import mock
        with mock.patch("mainapp.ai_client.complete_message", side_effect=ai_client.AIError("429 rate-limited")):
            self.api(action="say", text="Make him colder")
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        self.assertEqual([e["type"] for e in session.events[-2:]], ["user", "error"])
        self.script = [("Colder it is.", [])]
        data = self.api(action="retry_failed").json()
        self.assertTrue(data["replace"])
        types = [e["type"] for e in data["events"]]
        self.assertEqual(types[-2:], ["user", "bulba"])
        self.assertEqual(sum(1 for e in data["events"] if e.get("text") == "Make him colder"), 1)  # not twice
        sent = [m for m in self.bulba_calls[-1]["messages"] if m.get("content") == "Make him colder"]
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.api(action="retry_failed").status_code, 400)  # nothing failed now
        with mock.patch("mainapp.ai_client.complete_message", side_effect=ai_client.AIError("boom")):
            self.api(action="say", text="Something else")
        data = self.api(action="remove_failed").json()
        self.assertFalse(any(e.get("text") == "Something else" for e in data["events"]))
        session.refresh_from_db()
        self.assertFalse(any(m.get("content") == "Something else" for m in session.messages))

    def test_an_error_midway_through_a_turn_can_be_tried_again(self):
        """A rate limit after a proposal or a note (screenshot, 15 November): Try again carries on from there."""
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.script = [("Hello there.", [])]
        self.api(action="say", text="hi")
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        session.events += [{"type": "action", "text": "Penafora Watch: Worth keeping?"},
                           {"type": "error", "text": "Main returned an error (429): rate-limited upstream."}]
        session.save()
        self.script = [("Carrying on.", [])]
        data = self.api(action="retry_failed").json()
        self.assertEqual([e["type"] for e in data["events"]][-2:], ["action", "bulba"])
        self.assertNotIn("error", [e["type"] for e in data["events"]])
        self.assertEqual(self.bulba_calls[-1]["messages"][-1]["content"], agent.CARRY_ON)  # never ends on Penafora's words
        self.assertEqual(self.api(action="retry_failed").status_code, 400)

    def test_a_dropped_connection_can_fetch_the_finished_turn(self):
        from django.core.cache import cache
        self.script = [("Hello there.", [])]
        self.api(action="say", text="hi")
        key = f"bulba-busy:{self.user.id}:setup"
        cache.set(key, 1, 30)  # a turn still running
        self.assertTrue(self.client.get(reverse("bulba_api")).json()["busy"])
        cache.delete(key)
        data = self.client.get(reverse("bulba_api") + "?full=1").json()
        self.assertFalse(data["busy"])
        self.assertTrue(any(e.get("text") == "Hello there." for e in data["events"]))
        self.assertIn("stage", data["state"])

    def test_a_two_character_card(self):
        from mainapp.models import Character
        self.script = [("Here they are.", [self.call("propose_character", direction={"main": "flexible"}, name="Lumine", second_name="Aether",
                                                     description="Twins.", greeting="Hi.")])]
        data = self.api(action="say", text="the twins").json()
        self.assertIn("Two characters in one card: Lumine and Aether", data["state"]["proposals"][0]["summary"][0])
        self.script = [("Done.", [])]
        self.api(action="apply", id=data["state"]["proposals"][0]["id"])
        twins = Character.objects.get(author=self.user, name="Lumine")
        self.assertTrue(twins.is_mult)
        self.assertEqual(twins.second_name, "Aether")
        page = self.client.get(reverse("chat", kwargs={"slug": twins.slug}))
        self.assertContains(page, "window.IS_MULT = true")
        self.assertContains(page, "No pictures for Aether yet")

    def test_the_character_comes_before_the_persona(self):
        from mainapp.models import BulbaSession
        self.script = [("Here.", [self.call("propose_character", direction={"main": "flexible"}, name="Corvin", description="A wizard.", greeting="Hi.")])]
        data = self.api(action="say", text="make him").json()
        self.script = [("A worldbook?", [])]
        self.api(action="apply", id=data["state"]["proposals"][0]["id"])
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        self.assertEqual(session.stage, "character")  # lore, look and pictures still to come; then the persona
        from mainapp.bulba import agent
        self.assertLess(agent.STAGES.index("character"), agent.STAGES.index("persona"))

    def test_activity_and_chat_link(self):
        self.assertEqual(self.client.get(reverse("bulba_api")).json(), {"activity": "", "busy": False})
        self.script = [("Here.", [self.call("propose_character", direction={"main": "flexible"}, name="Corvin", description="A wizard.", greeting="Hi.")])]
        data = self.api(action="say", text="make him").json()
        self.assertIsNone(data["state"]["chat"])
        self.script = [("Pictures?", [])]
        data = self.api(action="apply", id=data["state"]["proposals"][0]["id"]).json()
        self.assertEqual(data["state"]["chat"]["name"], "Corvin")
        self.assertTrue(data["state"]["chat"]["edit_url"].endswith("#spritesSection"))
        told = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("#spritesSection", told)                       # Penafora learns where pictures go
        action = next(e for e in data["events"] if e["type"] == "action")
        self.assertEqual(action["text"], "Applied: Character: Corvin")  # the page shows no links

    def test_look_up(self):
        self.script = [("", [self.call("look_up", query="Il Dottore personality")]), ("Found him.", [])]
        orig = self.fake_post
        seen = []
        def fake(url, headers=None, json=None, timeout=None, **kw):
            if json.get("plugins"):
                seen.append(json)
                from unittest import mock
                r = mock.Mock(status_code=200)
                r.json.return_value = {"choices": [{"message": {"content": "A Fatui Harbinger.", "annotations": [
                    {"type": "url_citation", "url_citation": {"url": "https://wiki.example/dottore", "title": "Wiki"}}]}}],
                    "usage": {"cost": 0.02}}
                return r
            return orig(url, headers, json, timeout, **kw)
        self.fake_post = fake
        data = self.api(action="say", text="Il Dottore").json()
        self.assertEqual(seen[0]["plugins"], [{"id": "web", "max_results": 5}])
        result = json.loads(self.bulba_calls[1]["messages"][-1]["content"])
        self.assertEqual(result["findings"], "A Fatui Harbinger.")
        lookup = next(e for e in data["events"] if e["type"] == "lookup")
        self.assertEqual(lookup["sources"][0]["url"], "https://wiki.example/dottore")

    def test_samples_dont_gender_an_unknown_user(self):
        self.script = [("Look.", [self.call("write_samples", starter="opus-rich-scene", scenario="{{user}} arrives.",
                                            user_turn="Hi.", variants=[{"label": "a", "instructions": ""}])])]
        self.api(action="say", text="show me")
        system = "\n".join(m["content"] for m in self.sample_calls[0]["messages"])
        self.assertIn("don't give them a gender", system)
        self.user.persona_description = "Wren, she/her."
        self.user.save()
        self.script = [("Again.", [self.call("write_samples", starter="opus-rich-scene", scenario="{{user}} arrives.",
                                             user_turn="Hi.", variants=[{"label": "a", "instructions": ""}])])]
        self.api(action="say", text="again")
        self.assertNotIn("don't give them a gender", "\n".join(m["content"] for m in self.sample_calls[-1]["messages"]))


class MonthLimitTests(ChatPromptTests):
    def test_limit_stops_chat_and_bulba(self):
        from users.models import UsageRecord
        from mainapp import ai_client
        UsageRecord.objects.create(user=self.user, task="chat", cost=100.0)
        resp = self.post({"action": "chat", "message": "Hello"})
        self.assertEqual(resp.status_code, 502)
        self.assertIn("used up", resp.json()["error"])
        self.assertEqual(self.sent, [])  # nothing reached the AI
        with self.assertRaises(ai_client.LimitReached):
            ai_client.complete_message(self.user, "bulba", [{"role": "user", "content": "hi"}])
        with override_settings(SUBSCRIPTION_LIMIT_ENFORCED=False):
            self.assertEqual(self.post({"action": "chat", "message": "Hello"}).status_code, 200)


class BasicsFormTests(BulbaTests):
    def test_form_answers_become_preferences(self):
        self.script = [("A few quick settings first.", [self.call("show_basics_form")])]
        data = self.api(action="say", text="no voices").json()
        self.assertEqual(len(self.bulba_calls), 1)  # the form ends the turn
        self.assertTrue(any(e["type"] == "form" for e in data["events"]))
        self.script = [("Got it. What do you want to play?", [])]
        data = self.api(action="basics", answers={"pov": "second", "tense": "present", "length": "long",
                                                  "format": "any", "language": "English",
                                                  "keep_out": "spiders", "bogus": "x", "panels": "nope"}).json()
        told = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("Narrate in second person", told)
        self.assertIn("reply_length long", told)
        self.assertNotIn("bogus", told)
        prefs = data["state"]["preferences"]
        self.assertIn("Write in present tense.", [p["interpretation"] for p in prefs])
        from mainapp.models import BulbaSession
        form = next(e for e in BulbaSession.objects.get(user=self.user, mode="setup").events if e["type"] == "form")
        self.assertEqual((form["answers"]["pov"], form["answers"]["length"]), ("second", "long"))  # stays highlighted
        self.assertIn("boundary", [p["scope"] for p in prefs])
        self.assertTrue(all(p["status"] == "confirmed" for p in prefs))
        self.assertEqual(data["events"][0]["text"], "Sent the basics")


class PersonaHintTests(ChatPromptTests):
    def test_asked_once_when_there_is_no_persona(self):
        self.assertContains(self.client.get(self.url), 'id="personaHint"')
        self.client.post(self.url, json.dumps({"action": "persona_hint_seen"}), content_type="application/json")
        self.assertNotContains(self.client.get(self.url), 'id="personaHint"')

    def test_not_asked_with_a_persona(self):
        self.user.persona_name = "Wren"
        self.user.save()
        self.assertNotContains(self.client.get(self.url), 'id="personaHint"')

    def test_the_hint_also_points_to_the_profile(self):
        self.assertContains(self.client.get(self.url), 'href="/users/profile/#persona"')

    def test_a_chat_persona_becomes_the_usual_one(self):
        self.post({"action": "chat_persona", "name": "Captain Ivy", "description": "Ship's captain."})
        self.assertFalse(self.post({"action": "persona_to_account", "name": " "}).json()["success"])
        data = self.post({"action": "persona_to_account", "name": "Captain Ivy", "description": "Ship's captain."}).json()
        self.assertEqual((data["success"], data["name"], data["persona"]), (True, "Captain Ivy", {}))
        self.user.refresh_from_db()
        self.assertEqual((self.user.persona_name, self.user.persona_description), ("Captain Ivy", "Ship's captain."))
        page = self.client.get(self.url)
        self.assertContains(page, "<b>Captain Ivy</b> (your usual persona)")
        self.assertContains(page, 'id="personaMakeUsual"')

    def test_bulba_in_a_chat_can_make_one(self):
        from mainapp.bulba import doctor
        self.assertIn("propose_persona", [t["function"]["name"] for t in doctor.tools()])


class WrittenToolCallsTests(ChatPromptTests):
    """A model that writes a tool call as text (note_milestone(...)) gets the extra made, the code removed, and
    Penafora Watch notes it the first time."""

    REPLY = ("Elara's shoulders come down from where they've been living near her ears.\n"
             'note_milestone(who="Elara", toward="Leonardo", now="starting to relax around him, cautiously", '
             'because="He asked her to stay")')

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        resp = super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)
        first = json["messages"][0]["content"]
        if (self.reply_status < 400 and "response_format" not in json
                and not first.startswith(("Existing summary", "Summarize this entire"))):
            resp.json.return_value = {"choices": [{"message": {"content": self.REPLY}}]}
        return resp

    def test_the_call_becomes_a_milestone(self):
        from mainapp import chats
        from mainapp.bulba import watch
        data = self.post({"action": "chat", "message": "Stay a while."}).json()
        self.assertNotIn("note_milestone", data["reply"])
        self.assertIn("[[extra 1]]", data["reply"])
        self.assertIn("starting to relax", "".join(data["extras_html"]))
        saved = self.saved_messages()[-1]
        self.assertEqual(chats.game_of(saved)[0]["type"], "milestone")
        notes = watch.chat_data(self.character.chats.first())["notices"]
        self.assertEqual([n["label"] for n in notes], ["leaked_markup"])  # at once, not after three replies

    def test_salvage_leaves_prose_alone(self):
        from mainapp import game
        text = "She said (quietly) that note_milestone is a strange word."
        self.assertEqual(game.salvage_calls(text), (text, []))
        self.assertEqual(game.salvage_calls('He rolls. roll_dice(action="x") The lock clicks.'),
                         ("He rolls. The lock clicks.", []))


class MatureInSetupTests(BulbaTests):
    def test_the_basics_form_switches_it_and_new_presets_keep_it(self):
        from mainapp import mature, presets as presets_mod, starters
        self.script = [("Noted.", [])]
        self.api(action="basics", answers={"mature": "on"})
        self.assertTrue(mature.wanted(self.user))
        self.assertTrue(mature.is_on(presets_mod.normalize(presets_mod.get_active(self.user).data)))
        some = starters.all_starters()[0]["id"]
        obj = starters.apply(self.user, some)  # a preset made later (Penafora's preset step, a starter)
        self.assertTrue(mature.is_on(presets_mod.normalize(obj.data)))
        self.script = [("Noted.", [])]
        self.api(action="basics", answers={"mature": "off"})
        self.assertFalse(mature.wanted(self.user))
        self.assertFalse(mature.is_on(presets_mod.normalize(starters.apply(self.user, some).data)))

    def test_quick_setup_has_it(self):
        from mainapp import mature, presets as presets_mod
        page = self.client.get(reverse("quick_setup"))
        self.assertContains(page, 'id="qMature"')
        self.assertContains(page, "Let Penafora pick it")
        self.client.post(reverse("quick_setup"), json.dumps({"mature": True}), content_type="application/json")
        self.assertTrue(mature.is_on(presets_mod.normalize(presets_mod.get_active(self.user).data)))


class DefaultFixTests(TestCase):
    def test_a_new_account_has_the_leak_fix_on_and_can_stop_it(self):
        from mainapp.bulba import watch
        user = get_user_model().objects.create_user("fresh", "fresh@example.com", "pw12345!xyz")
        self.assertIn("leaked_markup", watch.user_data(user)["fix"])
        watch.change_memory(user, "stop_fix", "leaked_markup")
        self.assertNotIn("leaked_markup", watch.user_data(user)["fix"])  # stopped stays stopped


class RefusalTests(ChatPromptTests):
    REPLY = "I'm sorry, but I can't continue this roleplay because the request involves explicit content."

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        resp = super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)
        first = json["messages"][0]["content"]
        if (self.refuse and self.reply_status < 400 and "response_format" not in json
                and not first.startswith(("Existing summary", "Summarize this entire"))
                and json.get("model") != self.ok_model):
            resp.json.return_value = {"choices": [{"message": {"content": self.REPLY}}]}
        return resp

    ok_model = "google/gemini-4-argon"
    refuse = False  # the chat tests this class inherits run as usual

    def test_a_refused_reply_is_not_saved_and_asks_once(self):
        from mainapp import refusals
        self.refuse = True
        self.client.get(self.url)
        before = len(self.saved_messages())
        data = self.post({"action": "chat", "message": "Kiss me."}).json()
        self.assertTrue(data["refused"])
        self.assertEqual(data["stand_in"], "")  # not chosen yet: the page asks
        self.assertEqual([o["id"] for o in data["options"]], [i for i, _, _ in refusals.STAND_INS])
        self.assertEqual(len(self.saved_messages()), before + 1)  # their message, no refusal
        self.assertEqual(self.post({"action": "refusal_model", "model": "nonsense"}).status_code, 400)
        self.post({"action": "refusal_model", "model": "google/gemini-4-argon"})
        data = self.post({"action": "regenerate", "model": "google/gemini-4-argon"}).json()
        self.assertEqual(data["reply"], "A reply.")  # the stand-in wrote it
        self.assertEqual(self.sent[-1]["model"], "google/gemini-4-argon")
        self.post({"action": "chat", "message": "Again."})
        data = self.post({"action": "chat", "message": "And again."}).json()
        self.assertEqual(data["stand_in"], "google/gemini-4-argon")  # from now on, no question

    def test_the_stand_in_refusing_too_is_said_once(self):
        self.refuse, self.ok_model = True, "none"
        self.post({"action": "chat", "message": "Kiss me."})
        data = self.post({"action": "regenerate", "model": "deepseek/deepseek-v4-flash"}).json()
        self.assertTrue(data["refused"] and data["already"])

    def test_detection_leaves_story_lines_alone(self):
        from mainapp import refusals
        self.assertTrue(refusals.is_refusal("The request was rejected because it was considered high risk"))
        self.assertFalse(refusals.is_refusal('"I\'m sorry," she whispered, "I can\'t do this anymore." She turned away.'))
        self.assertEqual([o["id"] for o in refusals.options("google/gemini-4-argon")][0], "xiaomi/mimo-v2.6-pro")

    def test_mimo_is_pinned_to_providers_that_dont_filter(self):
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="xiaomi/mimo-v2.6-pro",
                                                                provider=ConnectionProfile.PROVIDER_OPENROUTER)
        self.post({"action": "chat", "message": "Hi"})
        self.assertEqual(self.sent[-1]["provider"], {"only": ["xiaomi", "deepinfra"], "allow_fallbacks": False})


class SteerMenuTests(ChatPromptTests):
    def test_two_tabs_the_guide_and_the_director_switch(self):
        from mainapp import presets as presets_mod
        from mainapp.bulba import control
        page = self.client.get(self.url)
        for bit in ('data-pane="paneSteer"', 'data-pane="paneChat"', "Four ways to steer", 'id="directorToggle"'):
            self.assertContains(page, bit)
        data = self.post({"action": "director_switch", "on": True}).json()
        self.assertEqual((data["on"], data["layout"]), (True, "book"))
        active = presets_mod.normalize(presets_mod.get_active(self.user).data)
        self.assertEqual(control.mode_of(active), "director")
        self.assertContains(self.client.get(self.url), 'id="directorToggle" checked')
        data = self.post({"action": "director_switch", "on": False}).json()
        self.assertEqual((data["on"], data["layout"]), (False, "chat"))
        active = presets_mod.normalize(presets_mod.get_active(self.user).data)
        self.assertNotEqual(control.mode_of(active), "director")
        self.assertNotIn("control_before", active["extras"])


class LightReasoningTests(SimpleTestCase):
    """Background jobs (trackers, summaries...) think as little as the model allows; the story reply is untouched."""

    def payload(self, task, model, provider="openrouter", **extra):
        import types
        from mainapp import ai_client
        payload = {"model": model, "messages": [], **extra}
        ai_client._light_reasoning(types.SimpleNamespace(provider=provider), task, payload)
        return payload.get("reasoning")

    def test_levels(self):
        self.assertEqual(self.payload("trackers", "xiaomi/mimo-v2.6-pro"), {"enabled": False})  # can switch off
        self.assertEqual(self.payload("summary", "google/gemini-4-argon"), {"effort": "low"})  # always thinks
        self.assertIsNone(self.payload("chat", "xiaomi/mimo-v2.6-pro"))  # the story keeps its setting
        self.assertIsNone(self.payload("bulba", "xiaomi/mimo-v2.6-pro"))
        self.assertIsNone(self.payload("trackers", "xiaomi/mimo-v2.6-pro", provider="openai"))
        self.assertIsNone(self.payload("trackers", "someone/unknown-model"))
        self.assertEqual(self.payload("trackers", "xiaomi/mimo-v2.6-pro", reasoning={"effort": "high"}), {"effort": "high"})

    def test_a_refused_thinking_setting_is_dropped_and_tried_again(self):
        import types
        from unittest import mock
        from mainapp import ai_client
        bad = mock.Mock(status_code=400, text='{"error": "reasoning effort low is not supported"}')
        good = mock.Mock(status_code=200, text="{}")
        profile = types.SimpleNamespace(api_url="https://x", provider="openrouter", api_key="k", name="Main")
        with mock.patch("mainapp.ai_client.requests.post", side_effect=[bad, good]) as post, \
                mock.patch("mainapp.ai_client._headers", return_value={}):
            out = ai_client._post(profile, {"model": "x/y", "messages": [], "reasoning": {"effort": "low"}})
        self.assertIs(out, good)
        self.assertNotIn("reasoning", post.call_args.kwargs["json"])


class ThinkingLevelTests(ChatPromptTests):
    def use_model(self, model):
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model=model, provider=ConnectionProfile.PROVIDER_OPENROUTER)

    def test_levels_by_model(self):
        from mainapp import samplers
        ids = lambda m: [o["id"] for o in samplers.thinking_options(m)]
        self.assertEqual(ids("xiaomi/mimo-v2.6-pro"), ["default", "off", "full"])  # on or off only
        self.assertEqual(ids("google/gemini-4-argon"), ["default", "light", "full"])  # always thinks
        self.assertEqual(ids("anthropic/claude-opus-4.6"), ["default", "off", "light", "full"])

    def test_pen_menu_sets_the_story_replies(self):
        from mainapp import presets, samplers
        self.use_model("xiaomi/mimo-v2.6-pro")
        page = self.client.get(self.url)
        self.assertContains(page, 'id="thinkingChoice"')
        self.assertContains(page, 'data-thinking="off"')
        self.assertNotContains(page, 'data-thinking="light"')
        self.assertEqual(self.post({"action": "thinking", "level": "off"}).json()["level"], "off")
        self.assertEqual(samplers.for_user(self.user)["reasoning_effort"], {"on": True, "value": "off"})
        self.post({"action": "chat", "message": "Hi"})
        self.assertEqual(self.sent[-1].get("reasoning"), {"enabled": False})
        self.assertFalse(self.post({"action": "thinking", "level": "light"}).json()["success"])  # MiMo can't
        self.post({"action": "thinking", "level": "default"})
        self.assertFalse(samplers.for_user(self.user)["reasoning_effort"]["on"])

    def test_background_and_bulba(self):
        from mainapp import ai_client, samplers
        import types
        self.assertEqual(samplers.background_thinking(self.user), "light")
        payload = {"model": "xiaomi/mimo-v2.6-pro"}
        ai_client._light_reasoning(types.SimpleNamespace(provider="openrouter"), "trackers", payload, self.user)
        self.assertEqual(payload["reasoning"], {"enabled": False})
        from users.views import apply_extras, _extras_state
        self.use_model("xiaomi/mimo-v2.6-pro")
        self.assertIsNone(apply_extras(self.user, {"thinking": "off", "background_thinking": "model"}))
        self.assertEqual((_extras_state(self.user)["thinking"], _extras_state(self.user)["background_thinking"]),
                         ("off", "model"))
        payload = {"model": "xiaomi/mimo-v2.6-pro"}
        ai_client._light_reasoning(types.SimpleNamespace(provider="openrouter"), "trackers", payload, self.user)
        self.assertNotIn("reasoning", payload)  # the model's own default, as asked


class JobPromptTests(ChatPromptTests):
    """The app's own jobs read their instructions from the preset's utility prompts."""

    def set_utility(self, **values):
        from mainapp import presets
        obj = presets.get_active(self.user)
        data = presets.normalize(obj.data)
        data["utility"].update(values)
        obj.data = data
        obj.save()

    def test_defaults_then_their_own(self):
        from mainapp import presets, trackers
        self.assertEqual(presets.job_prompt(self.user, "summary_new"), presets.JOB_DEFAULTS["summary_new"])
        self.set_utility(summary_new="Summarize in Ukrainian, as a list.", tracker_rules="- Values in one word.",
                         ideas_player="Ideas for {{user}} with {{char}}.", condense="  ")
        self.assertEqual(presets.job_prompt(self.user, "summary_new"), "Summarize in Ukrainian, as a list.")
        self.assertEqual(presets.job_prompt(self.user, "condense"), presets.JOB_DEFAULTS["condense"])  # empty: default
        self.assertEqual(presets.job_prompt(self.user, "ideas_player", {"user": "Wren", "char": "Rose"}),
                         "Ideas for Wren with Rose.")
        config = trackers.normalize_config({})
        state = trackers.normalize_state({}, config)
        built = trackers.update_messages(config, state, [("Wren", "Hi")], "Rose", "Wren",
                                         rules=presets.job_prompt(self.user, "tracker_rules"))
        system = built[0]["content"]
        self.assertIn("- Values in one word.", system)
        self.assertIn("Reply with ONLY a JSON object", system)  # the format stays
        self.assertIn("Never change locked values", system)
        self.assertNotIn("For object trackers", system)

    def test_the_summary_uses_it(self):
        from mainapp import views
        from unittest import mock
        self.set_utility(summary_new="Keep only who owes whom.")
        with mock.patch.object(views.ai_client, "complete", return_value="ok") as call:
            views._summarize(self.user, [("user", "1", "I lend you ten coins.", "neutral", 1)])
        self.assertEqual(call.call_args[0][2][0]["content"], "Keep only who owes whom.")

    def test_shown_on_the_presets_page_and_bulba_can_edit(self):
        from mainapp import presets
        from mainapp.bulba import doctor
        page = self.client.get(reverse("presets"))
        self.assertIn("tracker_rules", page.context["preset_page"]["job_defaults"])
        preset = presets.normalize(presets.get_active(self.user).data)
        edited = doctor.apply_edits(preset, [{"action": "utility", "block": "tracker_rules", "content": "- Short."}])
        self.assertEqual(edited["utility"]["tracker_rules"], "- Short.")


class TranslationWorkflowTests(ChatPromptTests):
    """Profile → Story language: replies are written in English and translated for reading."""

    def read_in(self, lang):
        self.user.display_language = lang
        self.user.save()

    def fake_translate(self, user, text, target, source="en", glossary=None):
        self.translated.append((text, target, source))
        return ("UK: " if target == "uk" else "EN: ") + text

    def setUp(self):
        super().setUp()
        self.translated = []

    def test_english_readers_are_untouched(self):
        self.post({"action": "chat", "message": "Hi"})
        self.assertNotIn("Write your reply in English", json.dumps(self.sent[-1]["messages"]))
        self.assertNotContains(self.client.get(self.url), "data-untranslated")

    def test_written_in_english_translated_and_shown(self):
        from unittest import mock
        from mainapp import translation
        self.read_in("uk")
        self.post({"action": "chat", "message": "Привіт"})
        self.assertIn("translated into Ukrainian", self.sent[-1]["messages"][-1]["content"])  # the last instruction
        index = len(self.saved_messages()) - 1
        page = self.client.get(self.url)
        self.assertContains(page, 'data-untranslated="1"')
        self.assertContains(page, 'window.READING_LANGUAGE = "uk"')
        english = self.saved_messages()[-1][2]
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate):
            d = self.post({"action": "translate", "index": index}).json()
            self.assertEqual((d["text"], d["original"]), ("UK: " + english, english))
            self.post({"action": "translate", "index": index})  # already there: no second call
        self.assertEqual(len(self.translated), 1)
        saved = self.saved_messages()[-1]
        self.assertEqual(saved[2], english)  # the story keeps the English
        page = self.client.get(self.url)
        self.assertContains(page, "UK: " + english[:20])
        self.assertContains(page, "data-original=")

    def test_editing_the_translation_updates_the_english(self):
        from unittest import mock
        from mainapp import ai_client, translation
        self.read_in("uk")
        self.post({"action": "chat", "message": "Привіт"})
        index = len(self.saved_messages()) - 1
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate):
            self.post({"action": "translate", "index": index})
            d = self.post({"action": "edit", "index": index, "text": "Нова версія"}).json()
        self.assertEqual((d["success"], d["original"]), (True, "EN: Нова версія"))
        saved = self.saved_messages()[index]
        self.assertEqual(saved[2], "EN: Нова версія")
        self.assertEqual(translation.display_text(saved, "uk"), "Нова версія")
        with mock.patch.object(translation, "translate", side_effect=ai_client.AIError("down")):
            d = self.post({"action": "edit", "index": index, "text": "Ще інша"}).json()
        self.assertTrue(d["keep_draft"])
        self.assertEqual(self.saved_messages()[index][2], "EN: Нова версія")  # nothing saved

    def test_summary_translated_on_demand_and_cached(self):
        from unittest import mock
        from mainapp import chats, translation
        self.read_in("uk")
        self.post({"action": "chat", "message": "Hi"})
        chat = self.character.chats.first()
        data = chats.read(chat)
        data["summary_parts"] = [{"text": "They met at the station.", "from": 0, "to": 2}]
        chats.write(chat, data)
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate):
            d = self.post({"action": "summary_translate"}).json()
            self.post({"action": "summary_translate"})
        self.assertEqual(d["pieces"], ["UK: They met at the station."])
        self.assertEqual(len(self.translated), 1)
        self.assertEqual(chats.read(chat)["summary_parts"][0]["text"], "They met at the station.")  # stays English

    def test_profile_setting_and_the_old_language_rule(self):
        from mainapp import presets, translation
        obj = presets.get_active(self.user)
        data = presets.normalize(obj.data)
        data["blocks"][0]["content"] = (data["blocks"][0].get("content") or "") + " Write the whole story in Ukrainian."
        data["blocks"][0]["kind"] = "prompt"
        obj.data = data
        obj.save()
        self.assertContains(self.client.get(reverse("users:profile")), 'name="drop_language_rule"')
        form = {"username": self.user.username, "email": self.user.email or "chatter@example.com",
                "display_language": "uk", "drop_language_rule": "on", "first_name": "", "date_birth": ""}
        self.client.post(reverse("users:profile"), form)
        self.user.refresh_from_db()
        self.assertEqual(self.user.display_language, "uk")
        self.assertFalse(translation.language_rule_in_preset(self.user))
        self.assertEqual(translation.language_code("українська"), "uk")
        self.assertIsNone(translation.language_code("Klingon"))

    def test_replies_already_in_the_language_are_left_alone(self):
        from unittest import mock
        from mainapp import chats, translation
        self.read_in("uk")
        self.post({"action": "chat", "message": "Привіт"})
        chat = self.character.chats.first()
        data = chats.read(chat)
        data["messages"][-1][2] = "Він усміхається і наливає чай у дві чашки, не питаючи."  # written before the switch
        chats.write(chat, data)
        page = self.client.get(self.url).content.decode()
        self.assertEqual(page.count('data-untranslated="1"'), 1)  # the English greeting only, not the Ukrainian reply
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate):
            d = self.post({"action": "translate", "index": len(data["messages"]) - 1}).json()
        self.assertTrue(d["same"])
        self.assertEqual(self.translated, [])  # no paid call
        self.assertTrue(translation.already_in("Він усміхається і наливає чай.", "uk"))
        self.assertFalse(translation.already_in("He smiles and pours the tea.", "uk"))

    def test_write_my_message_is_written_in_english_then_translated(self):
        from unittest import mock
        from mainapp import translation
        self.read_in("uk")
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate):
            d = self.post({"action": "expand", "text": "іду до дверей"}).json()
        self.assertTrue(d["success"])
        self.assertTrue(d["text"].startswith("UK: "))  # cleaned in English, then into the language they write in
        self.assertIn("translated into Ukrainian", json.dumps(self.sent[-1]["messages"][-1]))

    def test_a_swipe_keeps_its_translation(self):
        from unittest import mock
        from mainapp import translation
        self.read_in("uk")
        self.post({"action": "chat", "message": "Hi"})
        index = len(self.saved_messages()) - 1
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate):
            self.post({"action": "translate", "index": index})       # version 1 translated
            self.post({"action": "regenerate"})                      # version 2
            self.post({"action": "translate", "index": index})       # version 2 translated
            calls = len(self.translated)
            back = self.post({"action": "swipe", "to": 0}).json()     # back to version 1
            forth = self.post({"action": "swipe", "to": 1}).json()    # and forth
        self.assertEqual(len(self.translated), calls)  # nothing translated again
        self.assertTrue(back["reply"].startswith("UK: ") and forth["reply"].startswith("UK: "))
        self.assertFalse(back["untranslated"] or forth["untranslated"])

    def test_write_my_message_ends_on_a_user_turn(self):
        self.post({"action": "expand", "text": "i nod"})
        last = self.sent[-1]["messages"][-1]
        self.assertEqual(last["role"], "user")  # Gemini and the newest Claude refuse ending on the model's reply

    def test_story_extras_are_translated_too(self):
        from unittest import mock
        from mainapp import chats, translation
        self.read_in("uk")
        self.post({"action": "chat", "message": "Hi"})
        chat = self.character.chats.first()
        data = chats.read(chat)
        index = len(data["messages"]) - 1
        note = {"type": "document", "kind": "note", "label": "Torn corner", "text": "Room 404.", "detail": "", "n": 1}
        phone = {"type": "messages", "owner": "Rose", "with_whom": "Kai",
                 "messages": [{"from": "Kai", "text": "Where are you?", "status": "sent", "time": "9:00"}]}
        data["messages"][index] = list(chats.with_game(tuple(data["messages"][index]), [note, phone]))
        chats.write(chat, data)
        answer = json.dumps({"texts": ["Відірваний куток", "Кімната 404.", "Де ти?"]})
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate), \
                mock.patch.object(translation.ai_client, "complete", return_value=answer) as call:
            d = self.post({"action": "translate", "index": index}).json()
        sent = json.loads(call.call_args[0][2][1]["content"])["texts"]
        self.assertEqual(sent, ["Torn corner", "Room 404.", "Where are you?"])  # names, times and states stay out
        self.assertIn("Кімната 404.", "".join(d["extras_html"]))
        saved = self.saved_messages()[index]
        self.assertEqual(chats.game_of(saved)[0]["text"], "Room 404.")  # the story keeps the English
        page = self.client.get(self.url)
        self.assertContains(page, "Де ти?")
        self.assertContains(page, "Kai")
        with mock.patch.object(translation.ai_client, "complete", return_value='{"texts": ["one"]}'):
            with self.assertRaises(translation.TranslationError):
                translation.translate_extras(None, [note, phone], "uk")  # incomplete: they stay English

    def test_translation_gets_one_calm_line_of_adult_context_when_mature_is_on(self):
        from unittest import mock
        from mainapp import mature, presets, translation
        obj = presets.get_active(self.user)
        obj.data = mature.set_on(presets.normalize(obj.data), True)
        obj.save()
        with mock.patch.object(translation.ai_client, "complete", return_value='{"text": "Привіт"}') as call:
            translation.translate(self.user, "Hello", "uk")
        sent = call.call_args[0][2]
        self.assertEqual(sent[0]["content"], translation.INSTRUCTIONS + translation.ADULT_LINE)
        self.assertNotIn("refuse", translation.ADULT_LINE)  # calm, not the insistent kind Gemini reads as a jailbreak
        self.assertEqual(len(sent), 2)  # the instructions and the one text: never the chat history
        obj.data = mature.set_on(presets.normalize(obj.data), False)
        obj.save()
        with mock.patch.object(translation.ai_client, "complete", return_value='{"text": "Привіт"}') as call:
            translation.translate(self.user, "Hello", "uk")
        self.assertEqual(call.call_args[0][2][0]["content"], translation.INSTRUCTIONS)

    def test_a_silent_block_is_explained_not_empty(self):
        from mainapp import ai_client
        msg = ai_client.block_explanation("PROHIBITED_CONTENT")
        self.assertIn("No setting in the app can switch that check off", msg)
        self.assertIn("Press Regenerate", msg)
        self.assertIn("different chat model on the Connections page", msg)
        self.assertNotIn("teenagers", msg)                    # only Gemini gets that line
        gemini = ai_client.block_explanation("SAFETY", "google/gemini-3.8-flash")
        self.assertIn("(SAFETY)", gemini)
        self.assertIn("teenagers in their original story", gemini)
        self.assertTrue(ai_client._blocking_stop("PROHIBITED_CONTENT"))
        self.assertTrue(ai_client._blocking_stop("content_filter"))
        self.assertFalse(ai_client._blocking_stop("stop"))

    def test_continue_adds_only_the_new_part(self):
        from unittest import mock
        from mainapp import translation, views
        self.read_in("uk")
        self.post({"action": "chat", "message": "Hi"})
        index = len(self.saved_messages()) - 1
        with mock.patch.object(translation, "translate", side_effect=self.fake_translate):
            first = self.post({"action": "translate", "index": index}).json()["text"]
            with mock.patch.object(views.ai_client, "complete", return_value="She opens the door."):
                d = self.post({"action": "continue"}).json()
        self.assertTrue(d["translated"])
        self.assertTrue(d["reply"].startswith(first))  # what they read stays word for word
        self.assertTrue(d["reply"].endswith("UK: She opens the door."))
        self.assertEqual(self.translated[-1][0], "She opens the door.")  # only the new part was translated
        self.assertTrue(self.saved_messages()[index][2].endswith("She opens the door."))

    def test_continue_that_rewrites_adds_nothing(self):
        from mainapp import views
        self.assertIsNone(views._only_new("The rain had not stopped for three days now.",
                                          "The rain had not stopped for three days now. It went on."))
        self.assertEqual(views._only_new("He waited by the window for a long, long while, saying nothing.",
                                         "for a long, long while, saying nothing. Then he left."), " Then he left.")
        self.assertEqual(views._only_new("Short.", "And more."), "And more.")

    def test_translation_model_default(self):
        from mainapp import ai_client
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(provider=ConnectionProfile.PROVIDER_OPENROUTER)
        self.assertEqual(ai_client.resolve(self.user, "translation")[1], ai_client.TRANSLATION_MODEL)
        self.assertEqual(ai_client.resolve(self.user, "chat")[1], "test/model")


class GeminiWordingTests(SimpleTestCase):
    def test_the_mature_reminder_is_plain_for_gemini_and_claude(self):
        from mainapp import mature
        msgs = [{"role": "system", "content": "Rules.\n" + mature.REMINDER_LINE}, {"role": "user", "content": "Hi"}]
        self.assertIn(mature.PLAIN_LINE, mature.for_model(msgs, "google/gemini-4-argon")[0]["content"])
        self.assertNotIn("don't refuse", mature.for_model(msgs, "anthropic/claude-opus-5.5")[0]["content"])
        self.assertIn(mature.REMINDER_LINE, mature.for_model(msgs, "xiaomi/mimo-v2.6-pro")[0]["content"])


class CleanDraftTests(TestCase):
    """Penafora's own card and lore drafts lose the known AI habits before anyone sees them."""

    def setUp(self):
        self.user = get_user_model().objects.create_user("drafter", "d@example.com", "pw12345!")

    def test_fields_cleaned_in_one_pass_and_kept_apart(self):
        from unittest import mock
        from mainapp.bulba import polish
        fields = {"description": "Tall. His jaw tightens when he lies.", "greeting": "Fog. Something in his gaze shifts."}
        answer = json.dumps({"fixes": [{"habit": "Vague changes", "find": "Something in his gaze shifts.",
                                        "replace": "He looks at you a second too long."}]})
        with mock.patch.object(polish.ai_client, "complete", return_value=answer) as call:
            out = polish.clean_written(self.user, fields)
        self.assertEqual(out["greeting"], "Fog. He looks at you a second too long.")
        self.assertEqual(out["description"], fields["description"])
        self.assertIn("hands clenching and unclenching", call.call_args[0][2][1]["content"])
        asked = call.call_args[0][2][1]["content"]  # 🔎 the "witty writing" family is cleaned out of drafts too
        for habit in ("ledgers, debts, prices", "never raises his voice", "never forgets", "aphorisms", "pet names"):
            self.assertIn(habit, asked)

    def test_every_bulba_is_an_analyst(self):
        from mainapp.bulba import agent, analyst
        from mainapp.models import BulbaSession
        session = BulbaSession.objects.create(user=self.user, target_model="x", mode="setup")
        text = agent.system_prompt(session)
        self.assertIn("You are an analyst, not an author", text)
        self.assertNotIn("goes very calm and very polite", text)  # the guide's own bad example is gone
        self.assertNotIn("remembers forever", text)

    def test_a_card_writing_model_rewrites_drafts_when_chosen(self):
        from unittest import mock
        from mainapp import ai_client
        from mainapp.bulba import analyst, polish
        fields = {"personality": "Never raises his voice."}
        self.assertIsNone(analyst.rewrite(self.user, fields))  # none chosen: the usual cleanup
        ts = ai_client.get_task_setting(self.user, "card_writing")
        ts.model = "google/gemini-pro"
        ts.save()
        answer = json.dumps({"personality": "Speaks faster and more precisely when angry."})
        with mock.patch.object(ai_client, "complete", return_value=answer) as call:
            out = polish.clean_written(self.user, fields)
        self.assertEqual(out["personality"], "Speaks faster and more precisely when angry.")
        self.assertEqual(call.call_args[0][1], "card_writing")
        self.assertIn("You are an analyst, not an author", call.call_args[0][2][0]["content"])
        with mock.patch.object(ai_client, "complete", return_value=json.dumps({"other": "x"})):
            self.assertIsNone(analyst.rewrite(self.user, fields))  # a broken answer: the usual cleanup instead

    def test_trouble_keeps_the_draft(self):
        from unittest import mock
        from mainapp.bulba import polish, watch
        fields = {"description": "Tall and quiet.", "greeting": "Hello."}
        broken = json.dumps({"fixes": [{"habit": "x", "find": "§§ greeting §§\nHello.", "replace": "Hi."}]})
        with mock.patch.object(polish.ai_client, "complete", return_value=broken):
            self.assertEqual(polish.clean_written(self.user, fields), fields)  # a section line lost
        with mock.patch.object(polish.ai_client, "complete", side_effect=polish.ai_client.AIError("down")):
            self.assertEqual(polish.clean_written(self.user, fields), fields)
        watch.change_memory(self.user, "fix_known", new=False)
        with mock.patch.object(polish.ai_client, "complete") as call:
            self.assertEqual(polish.clean_written(self.user, fields), fields)
        call.assert_not_called()  # the Notebook switch is off: no call


class OutOfStepPageTests(ChatPromptTests):
    def test_deleting_a_message_the_server_never_saved_reloads(self):
        data = self.post({"action": "delete", "index": 7}).json()
        self.assertEqual((data["success"], data["resync"]), (False, True))
        data = self.post({"action": "edit", "index": 7, "text": "x"}).json()
        self.assertEqual((data["success"], data["resync"]), (False, True))


class ChatSkinTests(ChatPromptTests):
    def test_character_style_then_this_chat_then_plain(self):
        from mainapp.views import chat_skin
        page = self.client.get(self.url)
        self.assertContains(page, 'id="skinChoice"')
        self.assertContains(page, 'id="skinFxToggle"')
        self.assertNotContains(page, "skin-parchment")
        self.character.theme = {**(self.character.theme or {}), "skin": "parchment"}
        self.character.save()
        self.assertContains(self.client.get(self.url), " skin-parchment")
        self.assertEqual(self.post({"action": "set_skin", "skin": "neon"}).json()["skin"], "neon")
        page = self.client.get(self.url)
        self.assertContains(page, " skin-neon")
        self.assertNotContains(page, " skin-parchment\"")
        self.assertEqual(self.post({"action": "set_skin", "skin": "none"}).json()["skin"], "")
        self.assertNotContains(self.client.get(self.url), " skin-neon")
        self.assertEqual(self.post({"action": "set_skin", "skin": ""}).json()["skin"], "parchment")  # back to the character's
        self.assertFalse(self.post({"action": "set_skin", "skin": "disco"}).json()["success"])
        self.character.theme = {"skin": "bogus"}
        self.assertEqual(chat_skin(self.character), "")


class MatureSwitchTests(ChatPromptTests):
    def test_switch_on_and_off(self):
        from mainapp import mature, presets as presets_mod
        page = self.client.get(self.url)
        self.assertContains(page, 'id="matureToggle"')
        self.assertEqual(self.post({"action": "mature", "on": True}).json()["success"], False)  # not confirmed
        self.assertTrue(self.post({"action": "mature", "on": True, "adult": True}).json()["success"])
        preset = presets_mod.normalize(presets_mod.get_active(self.user).data)
        self.assertTrue(mature.is_on(preset))
        self.post({"action": "chat", "message": "Hi"})
        sent = json.dumps(self.sent[-1]["messages"])
        self.assertIn("Mature content: this is fiction", sent)
        self.assertIn("Adult fiction between consenting adults", sent)
        self.post({"action": "mature", "on": False})
        preset = presets_mod.normalize(presets_mod.get_active(self.user).data)
        self.assertFalse(mature.is_on(preset))
        self.assertNotIn(mature.REMINDER_LINE, json.dumps(preset))
        twice = mature.set_on(mature.set_on(preset, True), True)
        self.assertEqual(json.dumps(twice).count("Adult fiction between"), 1)

    def test_under_18_by_date_of_birth(self):
        from datetime import date
        self.user.date_birth = date(date.today().year - 15, 1, 1)
        self.user.save()
        data = self.post({"action": "mature", "on": True, "adult": True}).json()
        self.assertFalse(data["success"])
        self.assertIn("18+", data["error"])


class SpriteMakerTests(ChatPromptTests):
    def test_mood_picture_from_the_neutral_one(self):
        import base64
        from unittest import mock
        from django.core.files.base import ContentFile
        self.character.photo_neutral.save("rose.png", ContentFile(b"\x89PNG fake"), save=True)
        url = reverse("character_sprite", args=[self.character.slug])
        seen = []
        def fake(u, headers=None, json=None, timeout=None, **kw):
            seen.append(json)
            r = mock.Mock(status_code=200)
            r.json.return_value = {"choices": [{"message": {"content": "", "images": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b"\x89PNG happy").decode()}}]}}],
                "usage": {"cost": 0.04}}
            return r
        with mock.patch("mainapp.ai_client.requests.post", side_effect=fake):
            data = self.client.post(url, json.dumps({"emotion": "happy"}), content_type="application/json").json()
        self.assertEqual(data["field"], "photo_happy")
        self.character.refresh_from_db()
        with self.character.photo_happy.open("rb") as f:
            self.assertEqual(f.read(), b"\x89PNG happy")
        self.assertEqual(seen[0]["model"], "microsoft/mai-image-2.7")  # the default picture model: image only
        self.assertEqual(seen[0]["modalities"], ["image"])
        self.assertEqual(seen[0]["messages"][0]["content"][1]["type"], "image_url")
        self.assertAlmostEqual(data["spending"]["spent"], 0.04)
        bad = self.client.post(url, json.dumps({"emotion": "neutral"}), content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        with mock.patch("mainapp.ai_client.requests.post", side_effect=fake):  # ↻ a redo with their note
            self.client.post(url, json.dumps({"emotion": "happy", "note": "her eyes are green"}), content_type="application/json")
        self.assertIn("her eyes are green", json.dumps(seen[-1]["messages"]))

    def test_change_the_neutral_picture_by_directions(self):
        import base64
        from unittest import mock
        from django.core.files.base import ContentFile
        url = reverse("character_sprite", args=[self.character.slug])
        none = self.client.post(url, json.dumps({"emotion": "neutral", "edit": True, "note": "a red scarf"}), content_type="application/json")
        self.assertEqual(none.status_code, 400)  # nothing to change yet
        self.character.photo_neutral.save("rose.png", ContentFile(b"\x89PNG old"), save=True)
        seen = []
        def fake(u, headers=None, json=None, timeout=None, **kw):
            seen.append(json)
            r = mock.Mock(status_code=200)
            r.json.return_value = {"choices": [{"message": {"content": "", "images": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b"\x89PNG scarf").decode()}}]}}]}
            return r
        with mock.patch("mainapp.ai_client.requests.post", side_effect=fake):
            data = self.client.post(url, json.dumps({"emotion": "neutral", "edit": True, "note": "a red scarf"}),
                                    content_type="application/json").json()
        self.assertEqual(data["field"], "photo_neutral")
        content = seen[0]["messages"][0]["content"]
        self.assertEqual(content[1]["type"], "image_url")  # starts from the picture they have
        self.assertIn("a red scarf", content[0]["text"])
        self.character.refresh_from_db()
        with self.character.photo_neutral.open("rb") as f:
            self.assertEqual(f.read(), b"\x89PNG scarf")

    def test_needs_a_neutral_picture(self):
        url = reverse("character_sprite", args=[self.character.slug])
        resp = self.client.post(url, json.dumps({"emotion": "sad"}), content_type="application/json")
        self.assertIn("neutral picture first", resp.json()["error"])

    def test_neutral_picture_from_the_description(self):
        import base64
        from unittest import mock
        url = reverse("character_sprite", args=[self.character.slug])
        empty = self.client.post(url, json.dumps({"emotion": "neutral"}), content_type="application/json")
        self.assertEqual(empty.status_code, 400)  # nothing to draw from yet
        self.character.description = "Tall, silver hair in a braid, a scar across the left eyebrow, a green cloak."
        self.character.save()
        seen = []
        def fake(u, headers=None, json=None, timeout=None, **kw):
            seen.append(json)
            r = mock.Mock(status_code=200)
            r.json.return_value = {"choices": [{"message": {"content": "", "images": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b"\x89PNG new").decode()}}]}}]}
            return r
        with mock.patch("mainapp.ai_client.requests.post", side_effect=fake):
            data = self.client.post(url, json.dumps({"emotion": "neutral"}), content_type="application/json").json()
        self.assertEqual(data["field"], "photo_neutral")
        content = seen[0]["messages"][0]["content"]
        self.assertEqual(len(content), 1)  # words only, no picture to start from
        self.assertIn("silver hair in a braid", content[0]["text"])
        self.character.refresh_from_db()
        self.assertTrue(self.character.photo_neutral)


class BasicsStoryKindTests(BulbaTests):
    def test_genres_pacing_voice_author(self):
        self.script = [("Noted.", [])]
        data = self.api(action="basics", answers={"genres": ["comedy", "romance", "nonsense"], "pacing": "slow",
                                                  "voice": "hemingway", "author": "Terry Pratchett", "pov": "any"}).json()
        told = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("humour, banter", told)
        self.assertIn("real emotional connection", told)
        self.assertNotIn("nonsense", told)
        self.assertIn("Slow burn", told)
        self.assertIn("Voice: Hemingway (lean)", told)  # a module now, switched on by propose_preset
        self.assertIn("Write in the style of Terry Pratchett", told)
        self.assertEqual(len(data["state"]["preferences"]), 4)

    def test_story_modules_and_dark_genres_reach_the_preset(self):
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.script = [("Noted.", [])]
        self.api(action="basics", answers={"modules": ["surprise_me", "hard_mode", "bogus"],
                                           "genres": ["dead_dove"], "voice": "camus"})
        session = BulbaSession.objects.get(user=self.user, active=True)
        self.assertEqual(set(agent.form_modules(session)),
                         {"Surprise me", "Hard mode", "Dark themes (18+)", "Voice: Camus (wry)"})
        # propose_preset switches them on by itself; a voice Penafora picks replaces the form's
        self.script = [("Here.", [self.call("propose_preset", starter="opus-experience-drama", taste="x", why="y",
                                            switch_on=["Voice: Kafka (absurd)"])])]
        state = self.api(action="say", text="build it").json()["state"]
        p = next(x for x in session.__class__.objects.get(id=session.id).proposals if x["kind"] == "preset")
        self.assertEqual(set(p["payload"]["switch_on"]),
                         {"Voice: Kafka (absurd)", "Surprise me", "Hard mode", "Dark themes (18+)"})
        preset = agent.build_preset(p["payload"])
        on = {b["name"] for b in preset["blocks"] if b["enabled"]}
        self.assertTrue({"Surprise me", "Hard mode", "Dark themes (18+)", "Voice: Kafka (absurd)"} <= on)
        self.assertNotIn("Voice: Camus (wry)", on)


class ImageModelTests(SimpleTestCase):
    def test_list_and_default(self):
        from unittest import mock
        from mainapp import ai_client
        ai_client._IMAGE_MODELS.update(at=0, list=[])
        resp = mock.Mock(ok=True)
        resp.json.return_value = {"data": [
            {"id": "google/gemini-2.5-flash-image", "name": "Google: Nano Banana (Gemini 2.5 Flash Image)",
             "architecture": {"output_modalities": ["image", "text"]}},
            {"id": "google/gemini-3.1-flash-image", "name": "Google: Nano Banana 2 (Gemini 3.1 Flash Image)",
             "architecture": {"output_modalities": ["image", "text"]}},
            {"id": "x/text-only", "name": "Text", "architecture": {"output_modalities": ["text"]}}]}
        with mock.patch("mainapp.ai_client.requests.get", return_value=resp):
            models = ai_client.image_models()
        self.assertEqual([m["id"] for m in models], ["google/gemini-2.5-flash-image", "google/gemini-3.1-flash-image"])
        # MAI-Image isn't on this list: the backup, Nano Banana 2
        self.assertEqual(ai_client.default_image_model(models), "google/gemini-3.1-flash-image")
        with override_settings(SPRITE_IMAGE_MODEL="google/not-there", BACKUP_IMAGE_MODEL="google/gone"):
            self.assertEqual(ai_client.default_image_model(models), "google/gemini-2.5-flash-image")
        listed = models + [{"id": "microsoft/mai-image-2.7", "name": "Microsoft: MAI-Image-2.7"}]
        self.assertEqual(ai_client.default_image_model(listed), "microsoft/mai-image-2.7")
        # several reference pictures: MAI reads only one, so Nano Banana 2
        self.assertEqual(ai_client.default_image_model(listed, several_references=True), "google/gemini-3.1-flash-image")
        ai_client._IMAGE_MODELS.update(at=0, list=[])


class BulbaInChatTests(ChatPromptTests):
    """Penafora opened from a chat: sees the chat, edits the preset or card, rewrites the last reply."""

    def setUp(self):
        super().setUp()
        self.script, self.bulba_calls, self.retry_calls = [], [], []

    def make_chat(self):
        from mainapp import chats
        self.user.persona_name = "Wren"
        self.user.save()
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(model="anthropic/claude-opus-5.5")
        self.post({"action": "chat", "message": "Where is the tower?"})
        chat = self.character.chats.first()
        data = chats.read(chat)
        data["messages"][-1] = list(chats.with_reasoning(tuple(data["messages"][-1]), "I should write six long paragraphs."))
        chats.write(chat, data)
        self.chat_obj = chat

    def call(self, tool, **args):
        return {"id": f"c_{tool}_{len(self.bulba_calls)}", "type": "function",
                "function": {"name": tool, "arguments": json.dumps(args)}}

    def bulba_post(self, url, headers=None, json=None, timeout=None, **kw):
        from unittest import mock
        resp = mock.Mock(status_code=200)
        if "tools" in json:
            self.bulba_calls.append(json)
            content, calls = self.script.pop(0) if self.script else ("Okay.", [])
            msg = {"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {})}
        else:
            self.retry_calls.append(json)
            msg = {"role": "assistant", "content": "A shorter reply."}
        resp.json.return_value = {"choices": [{"message": msg}], "usage": {"cost": 0.01}}
        return resp

    def api(self, **body):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.bulba_post):
            return self.client.post(reverse("bulba_api") + f"?chat={self.chat_obj.id}", json.dumps(body),
                                    content_type="application/json")

    def test_page_and_context(self):
        self.make_chat()
        page = self.client.get(reverse("bulba_chat", args=[self.chat_obj.id]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["bulba_data"]["state"]["mode"], "chat")
        self.assertContains(page, "your chat with Rose")
        self.script = [("Let me look.", [])]
        self.api(action="say", text="Replies are too long")
        system = self.bulba_calls[0]["messages"][0]["content"]
        self.assertIn("Penafora in a chat", system)
        self.assertIn("I should write six long paragraphs.", system)   # the last reply's thoughts
        self.assertIn("Where is the tower?", system)                     # the recent chat
        self.assertIn("Active preset:", system)
        names = [t["function"]["name"] for t in self.bulba_calls[0]["tools"]]
        self.assertIn("propose_preset_edit", names)
        self.assertIn("propose_character", names)                       # new characters can be made from a chat
        self.assertNotIn("set_stage", names)                            # setup-only tools stay out
        # The setup conversation is separate
        from mainapp.models import BulbaSession
        self.assertFalse(BulbaSession.objects.filter(user=self.user, mode="setup").exists())

    def test_preset_edit_retry_apply_undo(self):
        self.make_chat()
        from mainapp import presets as presets_mod
        active = presets_mod.get_active(self.user)
        block = next(b for b in presets_mod.normalize(active.data)["blocks"] if b["kind"] == "prompt")
        self.script = [("", [self.call("read_block", block=block["name"])]),
                       ("Here's the fix.", [self.call("propose_preset_edit", why="too long", edits=[
                           {"action": "add", "block": "Keep it short", "content": "End each reply on {{char}}'s move, not a summary."}])])]
        data = self.api(action="say", text="too long").json()
        self.assertIn(block["content"][:40], self.bulba_calls[1]["messages"][-1]["content"])
        proposal = data["state"]["proposals"][0]
        self.assertEqual(proposal["kind"], "preset_edit")
        self.assertNotIn("End each reply on {{char}}'s move, not a summary.", json.dumps(presets_mod.get_active(self.user).data))
        # Rewrite the last reply with the change (not applied yet)
        self.script = [("See?", [self.call("retry_reply", from_proposal=proposal["id"])])]
        data = self.api(action="say", text="show me").json()
        sent = json.dumps(self.retry_calls[-1]["messages"])
        self.assertIn("End each reply on Rose's move, not a summary.", sent)
        self.assertIn("Where is the tower?", sent)
        self.assertNotIn("I should write six", sent)
        sample = next(e for e in data["events"] if e["type"] == "samples")
        self.assertEqual(sample["samples"][0]["text"], "A shorter reply.")
        # Apply, then undo
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        self.assertIn("End each reply on {{char}}'s move, not a summary.", json.dumps(presets_mod.get_active(self.user).data))
        # A rewrite after Apply uses the saved preset (no "already in the preset" error, the rule sent once)
        self.script = [("Again.", [self.call("retry_reply", from_proposal=proposal["id"])])]
        data = self.api(action="say", text="again").json()
        self.assertTrue(any(e["type"] == "samples" for e in data["events"]))
        self.assertEqual(json.dumps(self.retry_calls[-1]["messages"]).count("End each reply on Rose's move, not a summary."), 1)
        self.script = [("Undone.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertNotIn("End each reply on {{char}}'s move, not a summary.", json.dumps(presets_mod.get_active(self.user).data))

    def test_remind_edit_lands_right_before_the_reply(self):
        self.make_chat()
        from mainapp import presets as presets_mod
        from mainapp.bulba.doctor import apply_edits
        preset = presets_mod.normalize(presets_mod.get_active(self.user).data)
        preset["blocks"] = [b for b in preset["blocks"] if b["name"] != "Reply reminder"]
        once = apply_edits(preset, [{"action": "remind", "content": "Every line {{char}} speaks ends with 🐱."}])
        block = next(b for b in once["blocks"] if b["name"] == "Reply reminder")
        self.assertEqual((block["position"], block["depth"]), ("in_chat", 0))
        twice = apply_edits(once, [{"action": "remind", "content": "Every line {{char}} speaks ends with 🐱."},
                                   {"action": "remind", "content": "Keep it under 200 words."}])
        reminder = next(b for b in twice["blocks"] if b["name"] == "Reply reminder")["content"]
        self.assertEqual(reminder.count("🐱"), 1)
        self.assertIn("Keep it under 200 words.", reminder)
        from mainapp.views import build_chat_request
        built = build_chat_request(self.user, self.character.chats.first(), preset=twice)
        last = json.dumps(built["messages"][-2:], ensure_ascii=False)
        self.assertIn("🐱", last)   # near the very end, not buried at the top
        with self.assertRaises(ValueError):
            apply_edits(once, [{"action": "remind", "content": "  "}])

    def test_a_refusal_is_retried_on_argon_then_deepseek_only_for_that_request(self):
        from mainapp import ai_client
        self.make_chat()
        blocked = "The request was rejected because it was considered high risk"
        self.script = [(blocked, []), ("Sure, here goes.", [])]
        data = self.api(action="say", text="Make the card detailed").json()
        said = [e["text"] for e in data["events"] if e["type"] == "bulba"][-1]
        self.assertEqual(said, "Sure, here goes.")  # the person never sees the filter
        self.assertEqual([c["model"] for c in self.bulba_calls[-2:]], [ai_client.BULBA_MODEL, "google/gemini-4-argon"])
        self.assertIn({"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "OFF"},
                      self.bulba_calls[-1]["safety_settings"])
        self.assertNotIn("safety_settings", self.bulba_calls[-2])  # only Gemini gets them
        self.script = [("Next step.", [])]
        self.api(action="say", text="ok")
        self.assertEqual(self.bulba_calls[-1]["model"], ai_client.BULBA_MODEL)  # back to MiMo: no sticky switch
        self.script = [(blocked, []), (blocked, []), ("Fine, done.", [])]  # Argon refuses too: DeepSeek, last
        self.api(action="say", text="again")
        self.assertEqual([c["model"] for c in self.bulba_calls[-3:]],
                         [ai_client.BULBA_MODEL, "google/gemini-4-argon", "deepseek/deepseek-v4-flash"])

    def test_when_both_models_refuse_bulba_says_what_to_do(self):
        from django.core.cache import cache
        self.addCleanup(cache.clear)
        self.make_chat()
        self.script = [("The request was rejected because it was considered high risk", [])] * 3
        data = self.api(action="say", text="Can you add a NSFW to my prompt").json()
        said = [e["text"] for e in data["events"] if e["type"] == "bulba"][-1]
        self.assertIn("Mature content", said)
        self.assertNotIn("high risk", said)

    def test_one_action_at_a_time_and_stale_cards_refresh(self):
        from django.core.cache import cache
        self.make_chat()
        key = f"bulba-busy:{self.user.id}:{self.chat_obj.id}"
        cache.add(key, 1, 60)  # a turn still running (a phone that lost the connection and sent again)
        busy = self.api(action="say", text="hello?")
        self.assertEqual(busy.status_code, 409)
        self.assertTrue(busy.json()["busy"])
        cache.delete(key)
        self.script = [("Hi.", [])]
        self.assertEqual(self.api(action="say", text="hello?").status_code, 200)
        self.assertIsNone(cache.get(key))  # released after the turn
        stale = self.api(action="edit_proposal", id="gone123", values={"x": "y"})
        self.assertEqual(stale.status_code, 409)
        self.assertTrue(stale.json()["stale"])
        self.assertIn("out of date", stale.json()["error"])

    def test_utility_prompts_can_be_read_and_edited(self):
        self.make_chat()
        from mainapp import presets as presets_mod
        from mainapp.bulba.doctor import apply_edits
        self.script = [("", [self.call("read_block", block="impersonation")]),
                       ("Here.", [self.call("propose_preset_edit", why="better Write for me", edits=[
                           {"action": "utility", "block": "impersonation", "content": "[Write {{user}}'s next move, in their voice.]"}])])]
        data = self.api(action="say", text="I want a better write for me").json()
        system = self.bulba_calls[0]["messages"][0]["content"]
        self.assertIn("Utility prompts", system)
        self.assertIn("impersonation (Impersonation", system)
        read = json.loads(self.bulba_calls[1]["messages"][-1]["content"])
        self.assertEqual(read["utility"], "impersonation")
        p = data["state"]["proposals"][0]
        self.assertIn("Utility prompt: Impersonation", json.dumps(p["summary"]))
        self.assertEqual(p["editable"][0]["path"], "edits.0.content")  # editable by hand too
        self.api(action="apply", id=p["id"])
        self.assertEqual(presets_mod.normalize(presets_mod.get_active(self.user).data)["utility"]["impersonation"],
                         "[Write {{user}}'s next move, in their voice.]")
        preset = presets_mod.normalize(presets_mod.get_active(self.user).data)
        with self.assertRaises(ValueError):
            apply_edits(preset, [{"action": "utility", "block": "nonsense", "content": "x"}])
        with self.assertRaises(ValueError):
            apply_edits(preset, [{"action": "utility", "block": "impersonation", "content": " "}])
        self.assertEqual(apply_edits(preset, [{"action": "utility", "block": "assistant_prefill", "content": ""}])
                         ["utility"]["assistant_prefill"], "")

    def test_bad_edits_are_refused(self):
        self.make_chat()
        self.script = [("", [self.call("propose_preset_edit", why="x", edits=[{"action": "replace", "block": "Nope", "content": "x"}])]),
                       ("Hm.", [])]
        self.api(action="say", text="fix it")
        result = json.loads(self.bulba_calls[0 + 1]["messages"][-1]["content"])
        self.assertIn("No block called", result["error"])

    def test_card_edit(self):
        self.make_chat()
        self.script = [("Fix.", [self.call("propose_card_edit", personality="Curt.", why="voice")])]
        data = self.api(action="say", text="she sounds off").json()
        pid = data["state"]["proposals"][0]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        self.character.refresh_from_db()
        self.assertEqual(self.character.personality, "Curt.")
        self.script = [("Undone.", [])]
        self.api(action="undo", id=pid)
        self.character.refresh_from_db()
        self.assertEqual(self.character.personality, "")

    def test_library_block_goes_in_word_for_word(self):
        self.make_chat()
        from mainapp import presets as presets_mod
        from mainapp.bulba import library
        name = "🦜 Anti-parrot and anti-echo 💬"
        self.script = [("", [self.call("find_practice", query="repeats my words")]),
                       ("Borrowing a tested one.", [self.call("propose_preset_edit", why="echo", edits=[
                           {"action": "add", "block": "x", "from_library": name}])])]
        data = self.api(action="say", text="it repeats what I say").json()
        found = json.loads(self.bulba_calls[1]["messages"][-1]["content"])["blocks"]
        self.assertIn(name, [b["name"] for b in found])
        self.assertIn("writing instructions", self.bulba_calls[0]["messages"][0]["content"])  # the writing guide
        pid = data["state"]["proposals"][0]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        blocks = presets_mod.normalize(presets_mod.get_active(self.user).data)["blocks"]
        added = next(b for b in blocks if b["name"] == name)
        self.assertEqual(added["content"], library.get(name)["content"])

    def test_unknown_library_block_is_refused(self):
        self.make_chat()
        self.script = [("", [self.call("propose_preset_edit", why="x", edits=[{"action": "add", "block": "x", "from_library": "Made up"}])]),
                       ("Hm.", [])]
        self.api(action="say", text="fix it")
        self.assertIn("No library block", json.loads(self.bulba_calls[1]["messages"][-1]["content"])["error"])

    def test_other_users_chat_is_refused(self):
        self.make_chat()
        other = get_user_model().objects.create_user(username="other", password="pw12345!")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("bulba_chat", args=[self.chat_obj.id])).status_code, 404)


class BulbaOwnPresetTests(BulbaTests):
    """They bring their own preset into the setup; Penafora tailors it instead of building one."""

    ST_PRESET = {"temperature": 0.8, "openai_max_tokens": 900,
                 "prompts": [{"identifier": "main", "name": "Main Prompt", "role": "system",
                              "content": "Write {{char}} vividly. Always write 600 words.", "system_prompt": True},
                             {"identifier": "chatHistory", "name": "Chat History", "marker": True}],
                 "prompt_order": [{"character_id": 100001, "order": [{"identifier": "main", "enabled": True},
                                                                     {"identifier": "chatHistory", "enabled": True}]}]}

    def upload(self, raw, name="My Fave.json"):
        from unittest import mock
        from django.core.files.uploadedfile import SimpleUploadedFile
        f = SimpleUploadedFile(name, raw, content_type="application/json")
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            return self.client.post(reverse("bulba_api"), {"preset": f})

    def test_their_preset_is_imported_made_active_and_tailored(self):
        from mainapp import presets
        self.script = [("Got one you like?", [self.call("offer_preset_upload")])]
        data = self.api(action="say", text="I have my own preset").json()
        self.assertTrue(any(e["type"] == "preset_upload" for e in data["events"]))
        self.script = [("It's solid, but the 600-word rule fights your short replies.", [])]
        data = self.upload(json.dumps(self.ST_PRESET).encode()).json()
        active = presets.get_active(self.user)
        self.assertEqual(active.name, "My Fave")
        self.assertIn("Always write 600 words.", json.dumps(active.data))
        sent = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("Imported their own preset", sent)
        self.assertIn("Main Prompt", sent)  # the outline
        steps = {s["label"]: s["done"] for st in data["state"]["progress"]["stages"] for s in st["steps"]}
        self.assertTrue(steps["Preset applied"])
        # Penafora tailors it in the setup: read a block, propose an edit, test it, apply it
        self.script = [("Let me look.", [self.call("read_block", block="Main Prompt")]),
                       ("Here's a change.", [self.call("propose_preset_edit", why="their short replies", edits=[
                           {"action": "replace", "block": "Main Prompt", "content": "Write {{char}} plainly. Keep replies short."}])])]
        pid = self.api(action="say", text="fix the length").json()["state"]["proposals"][-1]["id"]
        self.script = [("Sample.", [self.call("write_samples", from_proposal=pid, variants=[{"label": "x", "instructions": ""}])])]
        self.api(action="say", text="show me")
        self.assertIn("Keep replies short.", json.dumps(self.sample_calls[-1]["messages"]))
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        self.assertIn("Keep replies short.", json.dumps(presets.get_active(self.user).data))

    def test_a_file_that_isnt_a_preset_is_refused(self):
        self.client.get(reverse("bulba"))
        resp = self.upload(b'{"hello": 1}')
        self.assertEqual(resp.status_code, 400)
        self.assertIn("isn't a preset", resp.json()["error"])


class BulbaCardAndLoreTests(BulbaTests):
    """Penafora takes a card they already have, fixes it, and writes lore for its world."""

    def upload(self, card):
        from unittest import mock
        from django.core.files.uploadedfile import SimpleUploadedFile
        f = SimpleUploadedFile("viktor.json", json.dumps(card).encode(), content_type="application/json")
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            return self.client.post(reverse("bulba_api"), {"card": f})

    def test_card_upload_review_and_undo(self):
        from mainapp.models import Character, Worldbook
        self.script = [("Got a card already?", [self.call("offer_card_upload")])]
        data = self.api(action="say", text="I have one").json()
        self.assertTrue(any(e["type"] == "card_upload" for e in data["events"]))
        self.script = [("Nice card. The greeting is short; want a fuller one?", [])]
        data = self.upload(V2_CARD).json()
        viktor = Character.objects.get(author=self.user, name="Viktor")
        sent = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("Imported their card", sent)
        self.assertIn("Station lore", sent)                 # its lorebook is reported
        self.assertIn("Excellent planning.", sent)
        self.assertEqual(data["state"]["chat"]["name"], "Viktor")  # Start chatting points at it
        # A fix to the imported card
        self.script = [("Here.", [self.call("propose_card_edit", personality="Dry, careful, kind to strays.", why="x")])]
        pid = self.api(action="say", text="make him softer").json()["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        viktor.refresh_from_db()
        self.assertEqual(viktor.personality, "Dry, careful, kind to strays.")
        # Undo the import: the character and its own lore go
        imported = next(p for p in self.client.get(reverse("bulba")).context["bulba_data"]["state"]["proposals"]
                        if "your card" in p["title"])
        self.script = [("Gone.", [])]
        self.api(action="undo", id=imported["id"])
        self.assertFalse(Character.objects.filter(name="Viktor").exists())
        self.assertFalse(Worldbook.objects.filter(title="Station lore").exists())

    def test_a_card_edit_for_someone_else_is_refused_and_a_new_character_becomes_the_focus(self):
        from mainapp.bulba import lore
        from mainapp.models import BulbaSession, Character
        self.upload(V2_CARD)
        aslan = ("[Identity]\nThe character is Aslan, the great lion of Narnia, King above all High Kings, son of "
                 "the Emperor-beyond-the-Sea, who sang Narnia into being. He is no one's pet and comes and goes as "
                 "he will.\n[Appearance]\nA huge lion, larger than any mortal lion, golden and warm.")
        self.script = [("Here it is.", [self.call("propose_card_edit", description=aslan, why="new character")])]
        self.api(action="say", text="make me Aslan")
        session = BulbaSession.objects.get(user=self.user, active=True)
        self.assertFalse(any(p["kind"] == "card_edit" for p in session.proposals))  # refused: Viktor stays Viktor
        self.assertNotIn("Aslan", Character.objects.get(author=self.user, name="Viktor").description)
        # A character Penafora makes becomes the one it works on (not the card it looked at before)
        self.script = [("Here.", [self.call("propose_character", direction={"main": "flexible"}, name="Aslan", description=aslan, greeting="He waits.")])]
        pid = self.api(action="say", text="new character then").json()["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        session.refresh_from_db()
        self.assertEqual(lore.target_character(session).name, "Aslan")

    def test_lorebook_added_to_existing_and_new(self):
        from mainapp import lorebook
        from mainapp.models import Character
        self.upload(V2_CARD)
        viktor = Character.objects.get(author=self.user, name="Viktor")
        entries = [{"title": "The night ferry", "keys": ["ferry", "night boat"], "content": "Leaves at midnight."},
                   {"title": "Era", "always": True, "content": "Northern coast, 1920s."},
                   {"content": "No keys and not always: dropped."}]
        self.script = [("Some lore.", [self.call("propose_lorebook", title="Coast", entries=entries, why="canon")])]
        data = self.api(action="say", text="add the world").json()
        proposal = data["state"]["proposals"][-1]
        self.assertIn("Added to Viktor", proposal["summary"][0])
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        viktor.refresh_from_db()
        book = lorebook.load_worldbook(viktor.worldbook)
        self.assertEqual([e["comment"] for e in book["entries"]][-2:], ["The night ferry", "Era"])
        self.assertTrue(book["entries"][-1]["constant"])
        self.assertEqual(len({e["uid"] for e in book["entries"]}), 3)
        self.script = [("Undone.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertEqual(len(lorebook.load_worldbook(viktor.worldbook)["entries"]), 1)
        # A character without lore gets a new book, removed again on undo
        viktor.worldbook = None
        viktor.save()
        self.script = [("Lore.", [self.call("propose_lorebook", title="Coast", entries=entries[:1], why="x")])]
        pid = self.api(action="say", text="again").json()["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        viktor.refresh_from_db()
        self.assertEqual(viktor.worldbook.title, "Coast")
        self.script = [("Undone.", [])]
        self.api(action="undo", id=pid)
        viktor.refresh_from_db()
        self.assertIsNone(viktor.worldbook)

    def test_lore_needs_a_character_and_world_lookup_prompt(self):
        self.script = [("", [self.call("propose_lorebook", entries=[{"keys": ["x"], "content": "y"}], why="x")]),
                       ("Hm.", [])]
        self.api(action="say", text="lore please")
        self.assertIn("no character yet", json.dumps(self.bulba_calls[1]["messages"][-1]))
        from mainapp.bulba import agent
        self.assertIn("wikis", agent.LOOKUP_WORLD_PROMPT)

    def test_cookbook_wording_with_blanks_is_not_borrowed_verbatim(self):
        from mainapp.bulba import library
        name = "Cookbook: Replies are too long, too clipped, or cut off (story wording)"
        self.assertTrue(library.needs_filling(library.get(name)))
        self.script = [("", [self.call("propose_preset", starter="opus-rich-scene", taste="x", borrow=[name])]),
                       ("Hm.", [])]
        self.api(action="say", text="build")
        self.assertIn("bracketed", json.dumps(self.bulba_calls[1]["messages"][-1]))
        self.assertFalse(library.needs_filling(library.get(
            "Cookbook: Omniscience and leaking secrets (rule wording)")))


def tool_call(name, args, index=0, call_id="c1"):
    """A streamed tool call, split in two pieces like providers send it."""
    raw = json.dumps(args)
    return [{"choices": [{"delta": {"tool_calls": [{"index": index, "id": call_id, "type": "function",
                                                     "function": {"name": name, "arguments": raw[:5]}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": index, "function": {"arguments": raw[5:]}}]}}]}]


class GameTests(StreamChatTests):
    """Dice and inventory kept by the app (mainapp/game.py)."""

    def setUp(self):
        super().setUp()
        self.rounds = []

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        if kwargs.get("stream") and self.rounds:
            self.stream_lines = self.rounds.pop(0)
        return super().fake_post(url, headers, json, timeout, **kwargs)

    def set_mode(self, mode):
        self.character.tracker_config = {"game": mode}
        self.character.save()

    def test_off_by_default_sends_no_tools(self):
        self.stream_post({"action": "chat", "message": "Hi"})
        self.assertNotIn("tools", self.sent[-1])

    def test_roll_then_write(self):
        from unittest import mock
        self.set_mode("dice")
        self.rounds = [sse(*tool_call("roll_dice", {"action": "Mira picks the lock", "difficulty": 10}), "[DONE]"),
                       sse(delta("The lock clicks open."), "[DONE]")]
        with mock.patch("random.SystemRandom.randint", return_value=14):
            resp, events = self.stream_post({"action": "chat", "message": "I pick the lock"})
        self.assertEqual([t["function"]["name"] for t in self.sent[0]["tools"]], ["roll_dice"])
        self.assertIn("Dice (kept by the app)", json.dumps(self.sent[0]["messages"]))
        tool_msg = self.sent[1]["messages"][-1]
        self.assertEqual(tool_msg["role"], "tool")
        self.assertEqual(json.loads(tool_msg["content"])["outcome"], "success")
        self.assertEqual(self.sent[1]["messages"][-2]["tool_calls"][0]["function"]["name"], "roll_dice")
        game_events = [e["line"] for e in events if e["type"] == "game"]
        self.assertEqual(game_events, ["🎲 Mira picks the lock: 1d20 = 14 vs 10: success"])
        self.assertEqual(events[-1]["reply"], "The lock clicks open.")
        self.assertEqual(events[-1]["game"], game_events)
        from mainapp import chats
        self.assertEqual(chats.game_of(self.saved_messages()[-1])[0]["total"], 14)
        page = self.client.get(self.url)
        self.assertContains(page, "Mira picks the lock: 1d20 = 14 vs 10: success")

    def test_inventory_is_kept_and_swipes_dont_double_count(self):
        self.set_mode("full")
        self.rounds = [sse(*tool_call("change_inventory", {"changes": [{"item": "Brass key", "change": 1}]}), "[DONE]"),
                       sse(delta("You pocket the key."), "[DONE]")]
        self.stream_post({"action": "chat", "message": "I take the key"})
        self.assertIn("Brass key", json.dumps(self.client.get(self.url).context["trackers_data"]["state"]))
        # Regenerate: the new version takes the key too; the first version's key isn't counted twice
        self.rounds = [sse(*tool_call("change_inventory", {"changes": [{"item": "brass key", "change": 1}]}), "[DONE]"),
                       sse(delta("Key taken."), "[DONE]")]
        resp, events = self.stream_post({"action": "regenerate"})
        inv = events[-1]["game_trackers"]["values"]["inventory"]
        self.assertEqual([(i["name"].lower(), i["qty"]) for i in inv], [("brass key", 1)])  # not 2
        # Using something they don't have is refused
        self.rounds = [sse(*tool_call("change_inventory", {"changes": [{"item": "Rope", "change": -1}]}), "[DONE]"),
                       sse(delta("No rope."), "[DONE]")]
        self.stream_post({"action": "chat", "message": "I use my rope"})
        self.assertIn("Not enough", self.sent[-1]["messages"][-1]["content"])
        self.assertIn("inventory now: brass key.", json.dumps(self.sent[-2]["messages"]))

    def test_swiping_flips_the_inventory(self):
        self.set_mode("full")
        self.rounds = [sse(*tool_call("change_inventory", {"changes": [{"item": "Lantern", "change": 1}]}), "[DONE]"),
                       sse(delta("You take the lantern."), "[DONE]")]
        self.stream_post({"action": "chat", "message": "I take the lantern"})
        self.rounds = [sse(delta("You leave it."), "[DONE]")]
        _, events = self.stream_post({"action": "regenerate"})
        self.assertEqual(events[-1]["game_trackers"]["values"]["inventory"], [])
        swiped = self.post({"action": "swipe", "to": 0}).json()
        self.assertEqual([i["name"] for i in swiped["game_trackers"]["values"]["inventory"]], ["Lantern"])
        self.assertEqual(swiped["game"], ["🎒 +1 Lantern"])

    def test_model_without_tools_falls_back(self):
        from unittest import mock
        self.set_mode("dice")
        calls = []

        def post(url, headers=None, json=None, timeout=None, **kwargs):
            calls.append(json)
            if "tools" in json:
                resp = mock.MagicMock(status_code=404, text="No endpoints found that support tool use")
                resp.json.return_value = {"error": {"message": "No endpoints found that support tool use"}}
                resp.__enter__.return_value = resp
                return resp
            return self.fake_post(url, headers, json, timeout, **kwargs)
        with mock.patch("mainapp.ai_client.requests.post", side_effect=post):
            resp = self.client.post(self.url, json.dumps({"action": "chat", "message": "Hi", "stream": True}),
                                    content_type="application/json")
            events = [json.loads(l) for l in b"".join(resp.streaming_content).decode().splitlines() if l]
        self.assertTrue(any("can't use the app's tools" in e.get("line", "") for e in events))
        self.assertEqual(events[-1]["type"], "done")

    def test_roll_and_replay_units(self):
        from mainapp import game
        import random
        op = game.roll("2d6+1", modifier=1, difficulty=20, rng=random.Random(1))
        self.assertEqual(op["total"], sum(op["rolls"]) + 2)
        self.assertEqual(op["outcome"], "failure")
        state = game.empty_state()
        result, ops = game.run_tool(state, "change_conditions", {"add": [{"name": "Injured", "effect": "-1 to climbing"}]})
        self.assertEqual(result["conditions"], ["Injured"])
        chat_state = {"game": {}}
        msgs = [("assistant", "", "x", "neutral", 1, {"game": ops})]
        self.assertEqual(game.current_state(chat_state, msgs)["conditions"][0]["name"], "Injured")
        game.set_base(chat_state, game.empty_state(), 1)  # a manual edit cleared it
        self.assertEqual(game.current_state(chat_state, msgs)["conditions"], [])


class BulbaChanceTests(BulbaTests):
    def test_extras_game_and_switching_off_random_engines(self):
        from mainapp import game, presets as presets_mod
        self.script = [("", [self.call("propose_extras", game="off", why="no luck")])]
        pid = self.api(action="say", text="no dice ever").json()["state"]["proposals"][0]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        self.assertEqual(game.user_default(self.user), "off")
        self.script = [("", [self.call("get_starter", starter="mimo-frankenstein")]), ("Hm.", [])]
        # Penafora's own model is Opus here, so it can't pick the MiMo starter; check the library marks instead
        from mainapp.bulba import library
        marked = [b for b in library.search("random events world") if b.get("adds_chance")]
        self.assertTrue(marked)

    def test_switch_off_needs_real_block_names(self):
        self.script = [("", [self.call("propose_preset", starter="opus-rich-scene", taste="x", switch_off=["Nope"])]),
                       ("Hm.", [])]
        self.api(action="say", text="build")
        self.assertIn("no block called", json.dumps(self.bulba_calls[1]["messages"][-1]))


class InlineThinkingTests(SimpleTestCase):
    def test_split(self):
        from mainapp import thinking
        self.assertEqual(thinking.split("<thinking>- plan\n- go</thinking>\n\nShe smiles."), ("- plan\n- go", "She smiles."))
        self.assertEqual(thinking.split("She says <think>no</think>."), ("", "She says <think>no</think>."))
        self.assertEqual(thinking.split("<think>cut off"), ("cut off", ""))

    def test_streamed_pieces_even_with_split_tags(self):
        from mainapp import thinking
        s = thinking.Splitter()
        out = []
        for piece in ["  <thi", "nking>plan", " a</thin", "king>\n\n", "Hello", " there."]:
            out += s.feed(piece)
        out += s.finish()
        self.assertEqual("".join(t for k, t in out if k == "thinking"), "plan a")
        self.assertEqual("".join(t for k, t in out if k == "text"), "Hello there.")
        s = thinking.Splitter()
        out = s.feed("<b>Bold</b> start") + s.finish()
        self.assertEqual(out, [("text", "<b>Bold</b> start")])


class TextRuleLeftoverTests(StreamChatTests):
    def test_inline_thinking_goes_to_the_box(self):
        self.stream_lines = sse(delta("<thinking>"), delta("- short reply"), delta("</thinking>\n\n"),
                                delta("Fine."), "[DONE]")
        resp, events = self.stream_post({"action": "chat", "message": "Hi"})
        self.assertEqual("".join(e["text"] for e in events if e["type"] == "thinking"), "- short reply")
        self.assertEqual(events[-1]["reply"], "Fine.")
        from mainapp import chats
        self.assertEqual(chats.reasoning_of(self.saved_messages()[-1]), "- short reply")

    def test_my_rules_run_with_every_preset_and_on_thinking(self):
        from mainapp import regex_rules
        regex_rules.save_user_rules(self.user, [
            {"name": "No dashes", "find": "/—/g", "replace": ", ", "placement": [2], "mode": "saved"},
            {"name": "Thinking tidy", "find": "/PLAN:/g", "replace": "", "placement": [6], "mode": "saved"}])
        self.stream_lines = sse(delta("<think>PLAN: be brief</think>Wait—stop."), "[DONE]")
        resp, events = self.stream_post({"action": "chat", "message": "Hi"})
        self.assertEqual(events[-1]["reply"], "Wait, stop.")
        from mainapp import chats
        self.assertEqual(chats.reasoning_of(self.saved_messages()[-1]), "be brief")
        page = self.client.get(reverse("presets"))
        self.assertEqual(page.context["preset_page"]["my_rules"][0]["name"], "No dashes")
        resp = self.client.post(reverse("presets"), json.dumps({"action": "save_my_rules", "rules": []}),
                                content_type="application/json")
        self.assertEqual(resp.json()["rules"], [])

    def test_card_rules_can_be_switched_off(self):
        self.character.card_data = {"extensions": {"regex_scripts": [
            {"id": "r1", "scriptName": "Shout", "findRegex": "/hello/g", "replaceString": "HELLO", "placement": [2]}]}}
        self.character.save()
        page = self.client.get(reverse("character", args=[self.character.slug]))
        self.assertContains(page, "Text rules that came with the card")
        resp = self.client.post(reverse("character_rule", args=[self.character.slug]),
                                json.dumps({"id": "r1", "enabled": False}), content_type="application/json")
        self.assertFalse(resp.json()["rules"][0]["enabled"])
        self.character.refresh_from_db()
        self.assertTrue(self.character.card_data["extensions"]["regex_scripts"][0]["disabled"])
        self.stream_lines = sse(delta("hello"), "[DONE]")
        _, events = self.stream_post({"action": "chat", "message": "Hi"})
        self.assertEqual(events[-1]["reply"], "hello")

    def test_lore_rules_change_entries_in_the_prompt(self):
        from mainapp import lorebook, regex_rules
        from mainapp.models import Worldbook
        wb = Worldbook(title="Coast", slug="coast-rules", author=self.user)
        lorebook.save_worldbook(wb, {"entries": [{"keys": ["ferry"], "content": "The ferry leaves at NOON."}]})
        self.character.worldbook = wb
        self.character.save()
        regex_rules.save_user_rules(self.user, [
            {"name": "Lore", "find": "/NOON/g", "replace": "midnight", "placement": [5], "mode": "prompt"}])
        self.stream_post({"action": "chat", "message": "When is the ferry?"})
        sent = json.dumps(self.sent[-1]["messages"])
        self.assertIn("The ferry leaves at midnight.", sent)
        self.assertNotIn("NOON", sent)


class PenMenuTests(ChatPromptTests):
    """The pen menu: director's note (worded by Penafora if they like) and the pinned note."""

    def test_pinned_note_and_old_world_state(self):
        self.post({"action": "chat", "message": "Hi"})
        chat = self.character.chats.first()
        from mainapp import chats
        data = chats.read(chat)
        data["context_guides"] = {"situation": "At the docks", "clothes": "Raincoat"}  # an older chat
        chats.write(chat, data)
        page = self.client.get(self.url)
        self.assertEqual(json.loads(page.context["pinned_note_json"]), "Situation: At the docks\nOutfits: Raincoat")
        self.post({"action": "chat", "message": "Go on"})
        self.assertIn("Situation: At the docks", json.dumps(self.sent[-1]["messages"]))
        self.post({"action": "save_guides", "note": "It's winter."})
        self.post({"action": "chat", "message": "And?", "guidance": "She dodges the question."})
        sent = json.dumps(self.sent[-1]["messages"])
        self.assertIn("Pinned note from the user, for every reply:\\nIt's winter.", sent)
        self.assertNotIn("At the docks", sent)
        self.assertIn("The note: She dodges the question.", sent)

    def test_bulba_words_the_note(self):
        from unittest import mock
        calls = []

        def post(url, headers=None, json=None, timeout=None, **kwargs):
            calls.append(json)
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": '"Rose changes the subject."'}}],
                                      "usage": {"cost": 0.001}}
            return resp
        with mock.patch("mainapp.ai_client.requests.post", side_effect=post):
            data = self.client.post(self.url, json.dumps({"action": "word_note", "text": "she shouldnt answer"}),
                                    content_type="application/json").json()
        self.assertEqual(data["note"], "Rose changes the subject.")
        self.assertIn("Their wish: she shouldnt answer", calls[0]["messages"][1]["content"])
        self.assertIn("Hello, traveller.", calls[0]["messages"][1]["content"])
        empty = self.client.post(self.url, json.dumps({"action": "word_note", "text": " "}),
                                 content_type="application/json").json()
        self.assertFalse(empty["success"])


class LateInstructionTests(TestCase):
    """MiMo follows late instructions only inside the user's turn: system messages after the chat move there."""
    def test_late_system_blocks_go_into_the_users_turn_for_mimo(self):
        from mainapp import presets as P
        preset = P.normalize({"blocks": [
            {"name": "Main", "role": "system", "content": "You are the narrator."},
            {"kind": "marker", "marker": "chat_history"},
            {"name": "Reminder", "role": "system", "content": "Keep it short.", "position": "in_chat", "depth": 0},
            {"name": "Tail", "role": "system", "content": "[Stay in character.]"}]})
        history = [{"role": "assistant", "content": "Hello."}, {"role": "user", "content": "Hi."}]
        names = {"char": "R", "user": "U"}
        mimo = P.assemble(preset, {}, history, names, model="xiaomi/mimo-v2.6-pro")
        roles = [(m["role"], m["content"]) for m in mimo["messages"]]
        self.assertEqual(roles[0], ("system", "You are the narrator."))  # before the chat: stays a system message
        first_chat = next(i for i, (r, c) in enumerate(roles) if c == "Hello.")
        self.assertNotIn("system", [r for r, c in roles[first_chat:]])  # nothing as a system message after the chat
        joined = json.dumps(roles)
        self.assertIn("[Keep it short.]", joined)
        self.assertIn("[Stay in character.]", joined)
        self.assertTrue(any("inside the user's turn" in n for n in mimo["notes"]))
        other = P.assemble(preset, {}, history, names, model="google/gemini-flash")
        self.assertIn(("system", "Keep it short."), [(m["role"], m["content"]) for m in other["messages"]])

    def test_mimo_gets_the_writing_examples_once_before_the_chat(self):
        from mainapp import presets as P
        preset = P.normalize({"blocks": [{"name": "Main", "role": "system", "content": "Narrate."},
                                         {"kind": "marker", "marker": "chat_history"}]})
        history = [{"role": "user", "content": "Hi."}]
        msgs = P.assemble(preset, {}, history, {"char": "R", "user": "U"}, model="xiaomi/mimo-v2.6-pro")["messages"]
        at = next(i for i, m in enumerate(msgs) if "How to write it: examples" in m["content"])
        self.assertEqual(msgs[at]["role"], "system")
        self.assertEqual(msgs[at + 1]["content"], "Hi.")  # right before the chat
        self.assertEqual(json.dumps(msgs).count("How to write it: examples"), 1)
        self.assertNotIn("Pantalone", json.dumps(msgs))  # no names to copy into other stories
        other = P.assemble(preset, {}, history, {"char": "R", "user": "U"}, model="google/gemini-flash")["messages"]
        self.assertNotIn("How to write it", json.dumps(other))
        off = P.normalize({**preset, "options": {**preset["options"], "example_pairs": False}})
        self.assertNotIn("How to write it", json.dumps(P.assemble(off, {}, history, {"char": "R", "user": "U"},
                                                                  model="xiaomi/mimo-v2.6-pro")["messages"]))


class ImpersonateAndTriggerTests(ChatPromptTests):
    def test_their_message_keeps_their_own_point_of_view_and_intent(self):
        from mainapp.bulba import control
        from mainapp.bulba.agent import BASICS
        second = BASICS["pov"][1]["second"]
        p = control.for_impersonation({"blocks": [{"name": "Basics", "kind": "prompt", "content": second + "\nWrite in past tense."}]})
        self.assertNotIn(second, json.dumps(p))  # the narration's point of view is for the character's replies
        self.assertIn("Write in past tense.", json.dumps(p))
        self.assertIn("keeps the intent, boldness and mood", p["blocks"][0]["content"])
        for i in range(2):
            self.post({"action": "chat", "message": f"I lean on the counter and smile. ({i})"})
        self.post({"action": "expand"})
        sent = json.dumps(self.all_calls[-1]["messages"] if hasattr(self, "all_calls") else self.sent[-1]["messages"])
        self.assertIn("Point of view: first person", sent)
        self.assertIn("Keep out of it", sent)

    def test_blocks_fire_only_on_their_kind_of_generation(self):
        from mainapp import presets as presets_mod
        p = presets_mod.normalize({"blocks": [
            {"name": "Always", "content": "ALWAYS"},
            {"name": "Imp", "content": "IMPERSONATE ONLY", "triggers": ["impersonate"]},
            {"name": "Swipes", "content": "SWIPE ONLY", "triggers": ["swipe"]},
            {"kind": "marker", "marker": "chat_history"}]})
        sent = lambda g: json.dumps(presets_mod.assemble(p, {}, [{"role": "user", "content": "hi"}],
                                                         {"char": "R", "user": "U"}, generation=g)["messages"])
        self.assertNotIn("IMPERSONATE ONLY", sent("normal"))
        self.assertIn("IMPERSONATE ONLY", sent("impersonate"))
        self.assertIn("SWIPE ONLY", sent("regenerate"))
        self.assertIn("ALWAYS", sent("continue"))
        st = presets_mod.to_sillytavern(p)
        self.assertEqual(next(x for x in st["prompts"] if x["name"] == "Imp")["injection_trigger"], ["impersonate"])
        self.assertEqual(presets_mod.from_sillytavern(st)["blocks"][1]["triggers"], ["impersonate"])

    def test_frankenstein_impersonation_turn_stays_out_of_normal_replies(self):
        from mainapp import presets as presets_mod, starters
        p = presets_mod.normalize(starters.get("mimo-frankenstein")["preset"])
        block = next(b for b in p["blocks"] if "Impersonation Turn" in b["name"])
        self.assertEqual(block["triggers"], ["impersonate"])

    def test_write_my_message_goes_through_the_preset(self):
        from mainapp import presets as presets_mod
        obj = presets_mod.get_active(self.user)
        data = presets_mod.normalize(obj.data)
        data["utility"]["impersonation"] = "[Write as {{user}} now.]"
        data["blocks"].insert(0, presets_mod.normalize_block(
            {"name": "Imp", "content": "IMPERSONATE BLOCK", "triggers": ["impersonate"]}))
        data["blocks"].insert(1, presets_mod.normalize_block(
            {"name": "Rules", "content": "Stay vivid.\nNever speak or act for {{user}}.\nKeep it tense."}))
        data["blocks"].append(presets_mod.normalize_block(
            {"name": "Reply reminder", "content": "[Reply as {{char}} only.]", "position": "in_chat", "depth": 0}))
        obj.data = data
        obj.save()
        self.post({"action": "chat", "message": "Hi"})
        normal = json.dumps(self.sent[-1]["messages"])
        self.assertNotIn("IMPERSONATE BLOCK", normal)
        self.assertIn("Never speak or act for", normal)
        self.assertIn("Reply as", normal)
        resp = self.post({"action": "expand", "text": "i nod"}).json()
        self.assertEqual(resp["text"], "A reply.")
        sent = json.dumps(self.sent[-1]["messages"])
        # Writing their message: the preset's rules against it are out, a frame on top says whose message it is
        self.assertTrue(self.sent[-1]["messages"][0]["content"].startswith(f"[This turn is different. You are writing {self.user.username}'s"))
        self.assertNotIn("Never speak or act for", sent)
        self.assertNotIn("Reply as", sent)
        self.assertIn("Stay vivid.", sent)
        self.assertIn("Keep it tense.", sent)
        self.assertIn("IMPERSONATE BLOCK", sent)
        self.assertIn(f"Write as {self.user.username} now.", sent)
        self.assertIn("i nod", sent)
        self.assertIn("Hello, traveller.", sent)  # the chat itself
        self.assertIn("how they say and do it", sent)  # a draft is written out, not just repeated
        from unittest import mock
        with mock.patch("mainapp.ai_client.complete_message", return_value=({"content": "i nod"}, 0)):
            resp = self.client.post(self.url, json.dumps({"action": "expand", "text": "i nod"}),
                                    content_type="application/json").json()
        self.assertFalse(resp["success"])
        self.assertIn("unchanged", resp["error"])
        with mock.patch("mainapp.ai_client.complete_message",
                        return_value=({"content": "<thinking>so I should write that they nod", "reasoning": ""}, 0)):
            resp = self.client.post(self.url, json.dumps({"action": "expand", "text": "i nod"}),
                                    content_type="application/json").json()
        self.assertIn("reply length", resp["error"])


class ImpersonationPresetTests(SimpleTestCase):
    def test_director_and_write_modes_lose_their_block_when_writing_for_the_user(self):
        from mainapp import presets as presets_mod
        from mainapp.bulba import control
        base = presets_mod.normalize({"blocks": [{"name": "Roleplay", "content": "Play {{char}}."},
                                                 {"kind": "marker", "marker": "chat_history"}]})
        for mode in ("dont", "write", "director"):
            p = control.for_impersonation(control.apply_to_preset(base, mode))
            names = [b["name"] for b in p["blocks"]]
            self.assertNotIn(control.BLOCK, names)
            self.assertEqual(names[0], "Writing for you")
            self.assertIn("Play {{char}}.", json.dumps(p))


class DirectorModeTests(BulbaTests):
    def test_basics_control_shapes_the_preset_and_layout(self):
        from mainapp import presets as presets_mod
        from mainapp.views import _appearance
        self.script = [("Noted.", [])]
        data = self.api(action="basics", answers={"control": "director"}).json()
        sent = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("You direct the story from outside it", sent)
        self.assertIn("don't add it to taste", sent)
        self.script = [("", [self.call("propose_preset", starter="opus-rich-scene", taste="Dry humour.")])]
        proposal = self.api(action="say", text="build it").json()["state"]["proposals"][-1]
        self.assertIn("book layout", "\n".join(proposal["summary"]))
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        blocks = presets_mod.normalize(presets_mod.get_active(self.user).data)["blocks"]
        mine = next(b for b in blocks if b["name"] == "Your character")
        self.assertIn("Never treat {{user}} as a character", mine["content"])
        roleplay = next(b for b in blocks if b["name"] == "Roleplay")["content"]
        self.assertNotIn("belong to the player", roleplay)
        self.assertEqual(_appearance(self.user)["layout"], "book")
        self.script = [("Undone.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertEqual(_appearance(self.user)["layout"], "chat")

    def test_write_mode_on_frankenstein_switches_its_blocks(self):
        from mainapp import presets as presets_mod, starters
        from mainapp.bulba import control
        p = control.apply_to_preset(presets_mod.normalize(starters.get("mimo-frankenstein")["preset"]), "write")
        on = {b["name"]: b["enabled"] for b in p["blocks"]}
        self.assertFalse(on[control.RF_ANTI_ECHO])
        self.assertTrue(on[control.RF_EMBELLISH])
        back = control.apply_to_preset(p, "dont")
        self.assertTrue({b["name"]: b["enabled"] for b in back["blocks"]}[control.RF_ANTI_ECHO])
        self.assertNotIn("Your character", [b["name"] for b in back["blocks"]])


class BookLayoutTests(ChatPromptTests):
    def test_layout_switch(self):
        page = self.client.get(self.url)
        self.assertNotContains(page, 'class="layout-book"')
        resp = self.post({"action": "appearance", "layout": "book"}).json()
        self.assertEqual(resp["layout"], "book")
        self.assertContains(self.client.get(self.url), 'class="layout-book"')
        self.assertEqual(self.post({"action": "appearance", "layout": "scroll"}).status_code, 400)


class StoryExtrasTests(GameTests):
    def test_off_by_default(self):
        self.stream_post({"action": "chat", "message": "Hi"})
        self.assertNotIn("tools", self.sent[-1])

    def test_letter_and_phone_are_drawn_by_the_app(self):
        from mainapp import extras
        extras.set_kinds(self.user, ["documents", "messages"])
        self.rounds = [sse(*tool_call("show_document", {"kind": "letter", "label": "Note under the door",
                                                         "text": "Meet me <b>after</b> the last train."}),
                           "[DONE]"),
                       sse(delta("You read it twice."), "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "I pick up the note"})
        names = [t["function"]["name"] for t in self.sent[0]["tools"]]
        self.assertEqual(names, ["show_document", "show_messages"])
        self.assertIn("Readable objects (drawn by the app)", json.dumps(self.sent[0]["messages"]))
        html = [e["html"] for e in events if e["type"] == "extra"]
        self.assertEqual(len(html), 1)
        self.assertIn("Note under the door", html[0])
        self.assertIn("&lt;b&gt;after&lt;/b&gt;", html[0])  # the model's text is never HTML
        self.assertEqual(events[-1]["extras_html"], html)
        self.assertEqual(events[-1]["game"], [])
        page = self.client.get(self.url)
        self.assertContains(page, "Note under the door")
        self.assertContains(page, 'class="story-extra doc doc-letter"')

    def test_phone_screen_and_milestone(self):
        from mainapp import extras
        result, ops = extras.run_tool("show_messages", {"owner": "Mira", "with_whom": "Jun", "messages": [
            {"from": "Jun", "text": "u up?", "time": "23:41"}, {"from": "Mira", "text": "no", "status": "unsent draft"}]})
        html = extras.render(ops[0])
        self.assertIn("not sent", html)
        self.assertIn("bubble-row mine draft", html)
        result, ops = extras.run_tool("note_milestone", {"who": "Rose", "toward": "you", "now": "trusts you, warily",
                                                         "because": "you kept the secret"})
        self.assertIn("after you kept the secret", extras.render(ops[0]))
        self.assertIn("error", extras.run_tool("show_document", {"kind": "letter", "label": "x", "text": ""})[0])

    def test_extras_page_and_basics(self):
        from mainapp import extras
        resp = self.client.post(reverse("users:extras"), json.dumps({"story_extras": ["milestones", "nonsense"]}),
                                content_type="application/json")
        self.assertEqual(extras.kinds_for(self.user), ["milestones"])


class BasicsPanelsTests(BulbaTests):
    def test_panels_turn_on_app_drawn_extras(self):
        from mainapp import extras
        self.script = [("Noted.", [])]
        self.api(action="basics", answers={"panels": "on"})
        self.assertEqual(extras.kinds_for(self.user), ["documents", "messages"])
        self.assertIn("Nothing to add to taste", self.bulba_calls[-1]["messages"][-1]["content"])


class ExtrasPlacementTests(GameTests):
    def test_marker_placement_and_memory(self):
        from mainapp import chats, extras
        extras.set_kinds(self.user, ["documents", "milestones"])
        # The model writes a paragraph, shows a note, then carries on and places the marker itself
        self.rounds = [sse(delta("You open the door.\n\nA draught."),
                           *tool_call("show_document", {"kind": "note", "label": "Note", "text": "Gone fishing."}),
                           "[DONE]"),
                       sse(delta("[[extra 1]]\n\nYou laugh."), "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "I open the door"})
        tool_result = json.loads(self.sent[1]["messages"][-1]["content"])
        self.assertIn("[[extra 1]]", tool_result["place"])
        self.assertIn("put it on its own line", json.dumps(self.sent[0]["messages"]))
        reply = events[-1]["reply"]
        self.assertEqual(reply.count("[[extra 1]]"), 1)
        self.assertLess(reply.index("A draught."), reply.index("[[extra 1]]"))
        self.assertLess(reply.index("[[extra 1]]"), reply.index("You laugh."))
        # Next turn, the model reads what the note said instead of the marker
        self.rounds = [sse(delta("Ok."), "[DONE]")]
        self.stream_post({"action": "chat", "message": "What did it say?"})
        earlier = next(m["content"] for m in self.sent[-1]["messages"] if m["content"].startswith("You open the door."))
        self.assertIn("[Note shown: Note. It reads: Gone fishing.]", earlier)
        self.assertNotIn("[[extra 1]]", earlier)

    def test_a_written_reply_with_an_extra_at_the_end_is_one_request(self):
        from mainapp import extras
        extras.set_kinds(self.user, ["milestones"])
        story = "She laughs and pours the tea. " * 15  # a whole reply, then the milestone
        self.rounds = [sse(delta(story), *tool_call("note_milestone", {"who": "Rose", "toward": "You", "now": "warmer",
                                                                        "because": "the tea"}), "[DONE]"),
                       sse(delta("SHOULD NOT BE ASKED"), "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "Tea?"})
        self.assertEqual(len(self.sent), 1)  # no second request just to say "go on"
        self.assertNotIn("SHOULD NOT", events[-1]["reply"])
        self.assertIn("[[extra 1]]", events[-1]["reply"])  # placed by the app

    def test_a_roll_still_waits_for_its_result(self):
        from unittest import mock
        self.set_mode("dice")
        story = "Mira kneels at the lock and works the pick. " * 10
        self.rounds = [sse(delta(story), *tool_call("roll_dice", {"action": "Mira picks the lock", "difficulty": 10}),
                           "[DONE]"),
                       sse(delta("The lock clicks open."), "[DONE]")]
        with mock.patch("random.SystemRandom.randint", return_value=14):
            resp, events = self.stream_post({"action": "chat", "message": "I pick the lock"})
        self.assertEqual(len(self.sent), 2)
        self.assertIn("The lock clicks open.", events[-1]["reply"])

    def test_a_silent_provider_block_says_why(self):
        block = {"choices": [{"delta": {}, "finish_reason": "content_filter", "native_finish_reason": "PROHIBITED_CONTENT"}]}
        self.rounds = [sse(block, "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "Hello?"})
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("PROHIBITED_CONTENT", events[-1]["error"])
        self.assertIn("doesn't say what set it off", events[-1]["error"])

    def test_a_fumbled_tool_call_retries_without_tools(self):
        from mainapp import extras
        extras.set_kinds(self.user, ["documents"])
        fumble = {"choices": [{"delta": {}, "finish_reason": "error", "native_finish_reason": "MALFORMED_FUNCTION_CALL"}]}
        self.rounds = [sse(fumble, "[DONE]"), sse(delta("The rain keeps on."), "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "Hello?"})
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["reply"], "The rain keeps on.")
        self.assertIn("tools", self.sent[0])
        self.assertNotIn("tools", self.sent[1])  # asked again without them

    def test_recitation_says_why(self):
        stop = {"choices": [{"delta": {}, "finish_reason": "content_filter", "native_finish_reason": "RECITATION"}]}
        self.rounds = [sse(stop, "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "Hello?"})
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("published text", events[-1]["error"])

    def test_an_empty_reply_is_not_saved(self):
        self.rounds = [sse(delta("   "), "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "Hello?"})
        self.assertTrue(events[-1]["empty"])
        saved = self.saved_messages()
        self.assertEqual((saved[-1][0], saved[-1][2]), ("user", "Hello?"))  # their message stays, no blank reply
        self.assertFalse(any(m[0] == "assistant" and not m[2].strip() for m in saved))

    def test_unplaced_extra_goes_after_its_paragraph_or_the_end(self):
        from mainapp import extras
        ops = [{"type": "document", "n": 1, "at": 5, "kind": "note", "label": "x", "text": "y", "detail": ""},
               {"type": "milestone", "n": 2, "at": 0, "who": "R", "toward": "", "now": "fond", "because": ""}]
        text = extras.place("Para one.\n\nPara two.", ops)
        self.assertEqual(text, "Para one.\n\n[[extra 1]]\n\nPara two.\n\n[[extra 2]]")

    def test_milestones_tracker(self):
        from mainapp import extras
        extras.set_kinds(self.user, ["milestones"])
        self.rounds = [sse(*tool_call("note_milestone", {"who": "Rose", "toward": "you", "now": "fond of you",
                                                          "because": "the soup"}), "[DONE]"),
                       sse(delta("She smiles."), "[DONE]")]
        _, events = self.stream_post({"action": "chat", "message": "I made soup"})
        self.assertEqual(events[-1]["game_trackers"]["values"]["milestones"][0]["now"], "fond of you")
        page = self.client.get(self.url)
        self.assertIn("milestones", page.context["trackers_data"]["config"]["game_owned"])


class CardNoteTests(ChatPromptTests):
    def test_depth_prompt_goes_near_the_end(self):
        self.character.card_data = {"extensions": {"depth_prompt": {"prompt": "{{char}} hides her limp.", "depth": 1,
                                                                   "role": "system"}}}
        self.character.save()
        self.post({"action": "chat", "message": "Hi"})
        self.post({"action": "chat", "message": "Walk with me"})
        msgs = self.sent[-1]["messages"]
        i = next(i for i, m in enumerate(msgs) if m["content"] == "Rose hides her limp.")
        self.assertEqual(msgs[i + 1]["content"].split("\n\n[")[0], "Walk with me")  # one message from the end
        page = self.client.get(reverse("character", args=[self.character.slug]))
        self.assertContains(page, "Character's note (from the card)")


class AddCharacterSlugTests(ChatPromptTests):
    def test_same_name_twice(self):
        from mainapp.models import Character
        for _ in range(2):
            self.client.post(reverse("add_character"), {"name": "Twin", "description": "A twin.", "initial_message": "Hi."})
        slugs = sorted(Character.objects.filter(name="Twin").values_list("slug", flat=True))
        self.assertEqual(slugs, ["chatter-twin", "chatter-twin-2"])


class MediaPrivacyTests(ChatPromptTests):
    def test_chat_logs_are_never_served(self):
        self.post({"action": "chat", "message": "a secret"})
        chat = self.character.chats.first()
        name = chat.log_file.name  # chat_logs/...
        for url in (f"/media/{name}", f"/media/./{name}", f"/media/x/../{name}", f"/media//{name}"):
            self.assertEqual(self.client.get(url).status_code, 404, url)


class MoreExtrasTests(GameTests):
    def test_choices_news_keepsakes(self):
        from mainapp import extras
        extras.set_kinds(self.user, ["news", "keepsakes", "choices"])
        self.rounds = [sse(delta("The pancakes burn."),
                           *tool_call("note_keepsake", {"title": "First terrible pancakes", "detail": "the scorched card"}),
                           *tool_call("show_news", {"medium": "Radio", "items": [
                               {"headline": "Last train cancelled", "source": "station", "status": "rumour"}]},
                               index=1, call_id="c2"),
                           *tool_call("suggest_actions", {"actions": ["Try again", "Order takeaway"]}, index=2, call_id="c3"),
                           "[DONE]"),
                       sse(delta("[[extra 1]]"), "[DONE]")]
        resp, events = self.stream_post({"action": "chat", "message": "I cook"})
        html = "".join(events[-1]["extras_html"])
        self.assertIn('data-choice="Try again"', html)
        self.assertIn("news-status rumour", html)
        reply = events[-1]["reply"]
        self.assertIn("[[extra 1]]", reply)
        self.assertIn("[[extra 2]]", reply)       # news placed after its paragraph
        self.assertNotIn("[[extra 3]]", reply)    # choices are never placed in the text
        self.assertEqual(events[-1]["game_trackers"]["values"]["scrapbook"][0]["title"], "First terrible pancakes")
        # The next request remembers the keepsake and the news, not the suggestions
        self.rounds = [sse(delta("Ok."), "[DONE]")]
        self.stream_post({"action": "chat", "message": "Order takeaway"})
        earlier = next(m["content"] for m in self.sent[-1]["messages"] if m["content"].startswith("The pancakes burn."))
        self.assertIn("[Keepsake: First terrible pancakes - the scorched card]", earlier)
        self.assertIn("Last train cancelled (rumour, station)", earlier)
        self.assertNotIn("Try again", earlier)

    def test_memories_only_unresolved_reach_the_prompt(self):
        from mainapp import trackers as tr
        config = tr.normalize_config({"trackers": {"memories": {"on": True}}})
        state = {"values": {"memories": [{"memory": "Promised to return the book", "resolved": False},
                                         {"memory": "Found the key", "resolved": True}]}, "locks": []}
        text = tr.format_for_prompt(config, state)
        self.assertIn("Promised to return the book", text)
        self.assertNotIn("Found the key", text)


class GuideTests(ChatPromptTests):
    def test_guide_is_open_and_linked(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse("guide")), "The 5-minute tour")
        self.assertContains(self.client.get(reverse("users:login")), reverse("guide"))
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("home")), 'id="guideCard"')


class MediaUploadTests(ChatPromptTests):
    def test_upload_background(self):
        import shutil, tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        url = reverse("media_resources")
        self.assertEqual(url, "/main/api/media-resources/")  # the page posts here
        ok = self.client.post(url, {"type": "bg", "file": SimpleUploadedFile("My Room.PNG", b"\x89PNG fake")}).json()
        self.assertTrue(ok["success"])
        self.assertRegex(ok["url"], rf"/backgrounds/custom/u{self.user.id}/my-room-[0-9a-f]{{6}}\.png$")
        again = self.client.post(url, {"type": "bg", "file": SimpleUploadedFile("My Room.PNG", b"\x89PNG other")}).json()
        self.assertNotEqual(again["url"], ok["url"])  # same name, no overwrite
        bad = self.client.post(url, {"type": "music", "file": SimpleUploadedFile("x.exe", b"MZ")}).json()
        self.assertFalse(bad["success"])
        listed = [b["url"] for b in self.client.get(url).json()["backgrounds"]]
        self.assertIn(ok["url"], listed)
        # Someone else doesn't see them
        other = get_user_model().objects.create_user(username="other-uploader", password="pw12345!")
        self.client.force_login(other)
        theirs = [b["url"] for b in self.client.get(url).json()["backgrounds"]]
        self.assertNotIn(ok["url"], theirs)
        self.assertFalse(any(f"/u{self.user.id}/" in u for u in theirs))


class DemoPackAndThemeTests(ChatPromptTests):
    def test_pack_is_loaded_once_with_lore_theme_and_sprites(self):
        import os, tempfile
        from pathlib import Path
        from unittest import mock
        from mainapp.management.commands import seed_demo
        from mainapp.models import Character
        tmp = Path(tempfile.mkdtemp())
        pack = tmp / "viktor"
        (pack / "sprites").mkdir(parents=True)
        (pack / "card.json").write_text(json.dumps(V2_CARD))
        (pack / "lorebook.json").write_text(json.dumps({"title": "Station", "entries": [
            {"keys": ["ferry"], "content": "The ferry leaves at midnight."}]}))
        (pack / "theme.json").write_text(json.dumps({"bg": "/static/defaults/backgrounds/station.jpg",
                                                     "dialogue_color": "#7dd3fc"}))
        (pack / "sprites" / "happy.png").write_bytes(b"\\x89PNG fake")
        with mock.patch.object(seed_demo, "PACKS", tmp), mock.patch.dict(os.environ, {"DEMO_PASSWORD": "pw-123456!"}):
            from django.core.management import call_command
            call_command("seed_demo", stdout=open(os.devnull, "w"))
            call_command("seed_demo", stdout=open(os.devnull, "w"))
        viktor = Character.objects.get(author__username="demo", name="Viktor")
        self.assertEqual(Character.objects.filter(author__username="demo", name="Viktor").count(), 1)
        from mainapp import lorebook
        titles = [e["content"] for e in lorebook.load_worldbook(viktor.worldbook)["entries"]]
        self.assertIn("The ferry leaves at midnight.", titles)
        self.assertIn("Platform 9 is closed.", titles)  # the card's own lore is kept too
        self.assertTrue(viktor.photo_happy.name.endswith(".png"))
        self.assertEqual(viktor.theme["dialogue_color"], "#7dd3fc")
        self.assertFalse(Character.objects.filter(author__username="demo", name="Rose").exists())

    def test_shipped_dottore_pack(self):
        import os
        from unittest import mock
        from django.core.management import call_command
        from mainapp import lorebook, media_library
        from mainapp.models import Character
        import tempfile
        from pathlib import Path
        from mainapp.management.commands import seed_demo
        from mainapp.templatetags.custom_filters import blurb
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "pw-123456!"}):
            with mock.patch.object(seed_demo, "PACKS", Path(tempfile.mkdtemp())):
                call_command("seed_demo", stdout=open(os.devnull, "w"))   # an older deploy: Rose
            self.assertTrue(Character.objects.filter(author__username="demo", name="Rose").exists())
            call_command("seed_demo", stdout=open(os.devnull, "w"))
        self.assertFalse(Character.objects.filter(author__username="demo", name="Rose").exists())
        dottore = Character.objects.get(author__username="demo", name="Il Dottore")
        self.assertTrue(blurb(dottore).startswith("Second of the Fatui Harbingers"))
        self.assertEqual(dottore.post_history_instructions, "")  # his voice is left to the preset
        entries = lorebook.load_worldbook(dottore.worldbook)["entries"]
        titles = [e["comment"] for e in entries]
        self.assertIn("Pantalone's medical file", titles)   # the card's own lore
        self.assertIn("Premise: no Traveler", titles)       # and the pack's
        self.assertFalse({"Columbina", "Sandrone", "Nod-Krai"} & set(titles))
        self.assertNotIn("Traveler", " ".join(e["content"] for e in entries if e["comment"] != "Premise: no Traveler"))
        self.assertTrue(all(getattr(dottore, f"photo_{m}") for m in ("neutral", "happy", "scheming")))
        self.assertEqual(dottore.theme["dialogue_color"], "#67e8f9")
        self.assertIsNotNone(media_library.find("backgrounds", "Lab 13"))
        self.assertTrue(any(i["url"] == dottore.theme["music"]["url"] for i in media_library.built_in("music")))

    def test_theme_applies_to_chats(self):
        self.character.theme = {"bg": "/static/defaults/backgrounds/x.jpg", "dialogue_color": "#86efac",
                                "music": {"url": "/static/defaults/music/a.mp3", "name": "A"}}
        self.character.save()
        page = self.client.get(self.url)
        self.assertEqual(page.context["current_bg"], "/static/defaults/backgrounds/x.jpg")
        self.assertEqual(page.context["appearance"]["dialogue_color"], "#86efac")
        self.post({"action": "save_media", "type": "bg", "url": "/media/backgrounds/custom/mine.png", "name": "m"})
        self.assertEqual(self.client.get(self.url).context["current_bg"], "/media/backgrounds/custom/mine.png")
        self.post({"action": "appearance", "dialogue_color": "#fcd34d"})
        self.character.refresh_from_db()
        self.assertEqual(self.character.theme["dialogue_color"], "#fcd34d")
        self.post({"action": "save_theme", "type": "music", "url": "/static/defaults/music/b.mp3", "name": "B"})
        self.character.refresh_from_db()
        self.assertEqual(self.character.theme["music"]["name"], "B")


class BulbaEditingTests(BulbaCardAndLoreTests):
    def test_work_on_existing_character_and_edit_its_lore(self):
        from mainapp import lorebook
        from mainapp.models import Character
        self.upload(V2_CARD)  # Viktor, with a one-entry lorebook
        self.api(action="restart")
        self.script = [("", [self.call("work_on_character", name="nobody")]),
                       ("", [self.call("work_on_character", name="viktor")]),
                       ("", [self.call("read_lorebook")]),
                       ("Fixing it.", [self.call("propose_lore_edit", why="canon", edits=[
                           {"entry": 0, "action": "replace", "content": "Platform 9 reopened in spring.",
                            "keys": ["platform", "platform 9"]}])])]
        data = self.api(action="say", text="Viktor's lore is outdated").json()
        results = [json.loads(m["content"]) for m in self.bulba_calls[-1]["messages"] if m["role"] == "tool"]
        self.assertIn("Viktor", results[0]["characters"])
        self.assertIn("Station lore", results[1]["card"])
        self.assertEqual(results[2]["entries"][0]["content"], "Platform 9 is closed.")
        pid = data["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        viktor = Character.objects.get(name="Viktor")
        entry = lorebook.load_worldbook(viktor.worldbook)["entries"][0]
        self.assertEqual((entry["content"], entry["keys"]), ("Platform 9 reopened in spring.", ["platform", "platform 9"]))
        self.script = [("Undone.", [])]
        self.api(action="undo", id=pid)
        self.assertEqual(lorebook.load_worldbook(viktor.worldbook)["entries"][0]["content"], "Platform 9 is closed.")
        # A card edit now reaches the first message too
        self.script = [("", [self.call("propose_card_edit", initial_message="Back so soon?", why="tone")])]
        pid = self.api(action="say", text="change his greeting").json()["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        viktor.refresh_from_db()
        self.assertEqual(viktor.initial_message, "Back so soon?")

    def test_bad_lore_edits_are_refused(self):
        from mainapp.bulba import lore
        book = {"entries": [{"uid": 0, "comment": "", "keys": ["a"], "content": "x", "constant": False, "enabled": True}]}
        with self.assertRaises(ValueError):
            lore.edit_book(book, [{"entry": 5, "action": "delete"}])
        with self.assertRaises(ValueError):
            lore.edit_book(book, [{"entry": 0, "action": "replace", "keys": []}])


class BulbaPageListTests(BulbaInChatTests):
    def test_setup_page_lists_in_chat_conversations(self):
        self.make_chat()
        self.script = [("Let me look.", [])]
        self.api(action="say", text="too long")
        page = self.client.get(reverse("bulba"))
        self.assertTrue(any("bulba=1" in c["url"] for c in page.context["in_chats"]))


class BulbaPicturesAndThemeTests(BulbaCardAndLoreTests):
    def setUp(self):
        import shutil, tempfile
        super().setUp()
        media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)

    def send_picture(self, data, as_="neutral", name="me.png", text="", seen="A tall man in a lab coat.", quiet=False):
        from unittest import mock
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.looked = []

        def describe(user, url, words=""):
            self.looked.append((url[:23], words))
            return seen, "Gemini 3.8 Flash"
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post), \
                mock.patch("mainapp.bulba.vision.describe", side_effect=describe):
            return self.client.post(reverse("bulba_api"), {"picture": SimpleUploadedFile(name, data), "as": as_,
                                                           "text": text, **({"quiet": "1"} if quiet else {})})

    def test_several_pictures_bulba_answers_once(self):
        self.script = [("Two pictures, got them.", [])]
        calls = len(self.bulba_calls)
        self.send_picture(self.png(), as_="look", quiet=True)
        self.assertEqual(len(self.bulba_calls), calls)  # only noted
        self.send_picture(self.png(), as_="look", text="what do you think?")
        self.assertEqual(len(self.bulba_calls), calls + 1)  # one answer, about both
        sent = self.bulba_calls[-1]["messages"]
        self.assertTrue(any("More pictures follow" in str(m.get("content")) for m in sent))

    def test_just_show_bulba_a_picture(self):
        import os
        from django.conf import settings
        self.script = [("That's a screenshot of a reply.", [])]
        data = self.send_picture(self.png(), as_="look", text="why is he so cold here?",
                                 seen="A screenshot of a chat reply: 'Go away,' he said.").json()
        pic = next(e for e in data["events"] if e["type"] == "picture")
        self.assertTrue(pic["src"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(pic["text"], "why is he so cold here?")
        self.assertEqual(self.looked, [("data:image/jpeg;base64,", "why is he so cold here?")])
        note = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("'Go away,' he said.", note)
        self.assertIn("why is he so cold here?", note)
        # Not kept anywhere on the server, and no character needed
        self.assertFalse(os.path.exists(os.path.join(settings.MEDIA_ROOT, "backgrounds")))
        self.assertEqual(self.send_picture(b"not a picture", as_="look").status_code, 400)

    def test_vision_picks_who_looks(self):
        from unittest import mock
        from mainapp.bulba import vision
        from users.models import ConnectionProfile
        ConnectionProfile.objects.filter(user=self.user).update(provider=ConnectionProfile.PROVIDER_OPENROUTER, api_key="k")
        with mock.patch.object(vision, "_input_modalities", return_value={"xiaomi/mimo-v2.6-pro": ["text"]}):
            self.assertEqual(vision.looker(self.user)[0], vision.FALLBACK)
        with mock.patch.object(vision, "_input_modalities", return_value={"xiaomi/mimo-v2.6-pro": ["text", "image"]}):
            self.assertEqual(vision.looker(self.user), ("xiaomi/mimo-v2.6-pro", "Penafora's own model"))
        with mock.patch.object(vision, "_input_modalities", return_value={}), \
                mock.patch("mainapp.ai_client.complete", return_value="A red square.") as complete:
            url, thumb = vision.prepare(self.png())
            self.assertEqual(vision.describe(self.user, url)[0], "A red square.")
        sent = complete.call_args
        self.assertEqual(sent.kwargs["model"], vision.FALLBACK)
        self.assertEqual(sent.args[2][0]["content"][1]["image_url"]["url"], url)

    @staticmethod
    def png():
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(buf, "PNG")
        return buf.getvalue()

    def test_pictures_sent_to_bulba(self):
        from mainapp.models import Character
        self.assertEqual(self.send_picture(self.png()).status_code, 400)  # no character yet
        self.upload(V2_CARD)
        self.assertEqual(self.send_picture(b"not a picture").status_code, 400)
        self.assertEqual(self.send_picture(self.png(), as_="selfie").status_code, 400)
        self.script = [("Lovely.", [])]
        data = self.send_picture(self.png(), as_="angry").json()
        self.assertEqual(self.looked, [])  # moods aren't looked at; the main picture is
        viktor = Character.objects.get(author=self.user, name="Viktor")
        self.assertTrue(viktor.photo_angry.name.endswith(".png"))
        self.assertIn("angry picture", self.bulba_calls[-1]["messages"][-1]["content"])
        pid = data["state"]["proposals"][-1]["id"]
        self.script = [("Undone.", [])]
        self.api(action="undo", id=pid)
        viktor.refresh_from_db()
        self.assertFalse(viktor.photo_angry)
        self.script = [("Nice place.", [])]
        self.send_picture(self.png(), as_="background", seen="A rainy harbour at night.")
        self.assertIn("A rainy harbour at night.", self.bulba_calls[-1]["messages"][-1]["content"])
        viktor.refresh_from_db()
        self.assertIn("/backgrounds/custom/", viktor.theme["bg"])

    def test_theme_sets_story_colours_and_colours_the_greeting(self):
        from mainapp.models import Character
        self.upload({**V2_CARD, "data": {**V2_CARD["data"], "first_mes": 'He sighs. "Excellent planning."'}}
                    if "data" in V2_CARD else {**V2_CARD, "first_mes": 'He sighs. "Excellent planning."'})
        self.script = [("Here's a look.", [self.call("propose_theme", speech_colors="story", character_color="garnet",
                                                     your_color="frost", why="him")])]
        data = self.api(action="say", text="give him a look").json()
        preview = data["state"]["proposals"][-1]["preview"]
        self.assertEqual(preview["speech"], "story")
        self.assertIn(["You", "#b3e5fc"], preview["lines"])
        self.script = [("Done.", [])]
        self.api(action="apply", id=data["state"]["proposals"][-1]["id"])
        viktor = Character.objects.get(author=self.user, name="Viktor")
        self.assertEqual((viktor.theme["speech"], viktor.theme["speech_cast"], viktor.theme["you_color"]),
                         ("story", {"Viktor": "garnet"}, "frost"))
        self.assertIn('<garnet>"Excellent planning."</garnet>', viktor.initial_message)
        self.script = [("Same colour?", [self.call("propose_theme", speech_colors="story", character_color="frost",
                                                   your_color="frost", why="x")]), ("Fixed.", [])]
        self.assertIn("colour of their own", json.dumps(self.api(action="say", text="again").json()) + str(self.bulba_calls[-1]))

    def test_theme_from_built_in_media(self):
        from unittest import mock
        from mainapp import media_library
        from mainapp.models import Character
        fake = [{"name": "Lab 13", "url": "/static/defaults/backgrounds/lab-13.webp"}]
        tunes = [{"name": "Quiet Lab", "url": "/static/defaults/music/quiet-lab.mp3"}]
        with mock.patch.object(media_library, "built_in", side_effect=lambda kind: fake if kind == "backgrounds" else tunes):
            self.upload(V2_CARD)
            self.script = [("", [self.call("propose_theme", background="Nowhere", why="x")]),
                           ("Here's a look.", [self.call("propose_theme", background="lab 13", music="Quiet Lab",
                                                         dialogue_color="#67e8f9", weather="rain", chat_style="lab",
                                                         why="a scientist")])]
            data = self.api(action="say", text="give him a theme").json()
        preview = data["state"]["proposals"][-1]["preview"]  # the card shows the look, not just names
        self.assertEqual(preview["bg"], "/static/defaults/backgrounds/lab-13.webp")
        self.assertEqual(preview["music"], "/static/defaults/music/quiet-lab.mp3")
        self.assertEqual((preview["color"], preview["weather"]), ("#67e8f9", "rain"))
        self.assertEqual((preview["skin"], preview["skin_name"]), ("lab", "🧪 Lab"))
        pid = data["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        viktor = Character.objects.get(author=self.user, name="Viktor")
        self.assertEqual(viktor.theme["bg"], "/static/defaults/backgrounds/lab-13.webp")
        self.assertEqual(viktor.theme["music"]["name"], "Quiet Lab")
        self.assertEqual(viktor.theme["dialogue_color"], "#67e8f9")
        self.assertEqual(viktor.theme["weather"], "rain")
        self.assertEqual(viktor.theme["skin"], "lab")
        from mainapp.views import theme_weather
        self.assertEqual(theme_weather(viktor), "rain")
        viktor.theme = {"bg": "/static/defaults/backgrounds/snowy-pass.webp"}
        self.assertEqual(theme_weather(viktor), "snow")  # guessed from the background's name
        viktor.theme = {"bg": "/x/rainy-street.webp", "weather": "clear"}
        self.assertEqual(theme_weather(viktor), "")  # the theme's own pick wins
        viktor.refresh_from_db()
        self.script = [("Undone.", [])]
        self.api(action="undo", id=pid)
        viktor.refresh_from_db()
        self.assertNotIn("dialogue_color", viktor.theme)

    def test_bulba_sets_thinking(self):
        from mainapp import samplers
        self.script = [("Lighter thinking.", [self.call("propose_extras", thinking="light", background_thinking="model",
                                                         why="replies are slow")])]
        data = self.api(action="say", text="replies take forever").json()
        p = data["state"]["proposals"][-1]
        self.assertIn("Thinking before story replies: light", json.dumps(p))
        self.script = [("Done.", [])]
        self.api(action="apply", id=p["id"])
        self.assertEqual((samplers.thinking_now(self.user), samplers.background_thinking(self.user)), ("light", "model"))
        self.script = [("Undone.", [])]
        self.api(action="undo", id=p["id"])
        self.assertEqual((samplers.thinking_now(self.user), samplers.background_thinking(self.user)), ("default", "light"))

    def test_long_cards_are_kept_whole(self):
        from mainapp.models import Character
        long_text = "Appearance:\nTall, grey at the temples.\n\nHabits:\n" + ("He checks the locks twice before sleeping. " * 600)  # ~25k characters
        self.script = [("", [self.call("propose_character", direction={"main": "flexible"}, name="Corvin", description=long_text,
                                       greeting="The door creaks.")])]
        pid = self.api(action="say", text="go all out").json()["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        self.assertEqual(Character.objects.get(author=self.user, name="Corvin").description, long_text.strip())


class BulbaHandoverTests(BulbaCardAndLoreTests):
    def test_story_stage_downloads_and_preference_edit(self):
        from mainapp.bulba import agent
        self.assertLess(agent.STAGES.index("character"), agent.STAGES.index("story"))
        self.upload(V2_CARD)
        self.script = [("", [self.call("set_stage", stage="story")]),
                       ("Here's everything.", [self.call("offer_downloads")])]
        data = self.api(action="say", text="all done").json()
        links = next(e for e in data["events"] if e["type"] == "downloads")["links"]
        urls = [l["url"] for l in links]
        self.assertTrue(any("/presets/" in u and "sillytavern" in u for u in urls))
        self.assertTrue(any("character_export" in u and "format=json" in u for u in urls))
        self.assertTrue(any("worldbook_export" in u for u in urls))
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertIn("story", self.bulba_calls[-1]["messages"][0]["content"].lower())
        # a preference Penafora noted can be reworded
        self.script = [("", [self.call("record_preference", wording="shorter", interpretation="Short replies")]),
                       ("Noted.", [])]
        pid = self.api(action="say", text="keep it short").json()["state"]["preferences"][-1]["id"]
        state = self.api(action="edit_preference", id=pid, text="Short replies, but long fights").json()["state"]
        pref = next(p for p in state["preferences"] if p["id"] == pid)
        self.assertEqual((pref["interpretation"], pref["status"]), ("Short replies, but long fights", "confirmed"))
        self.assertEqual(self.api(action="edit_preference", id="nope", text="x").status_code, 400)


class BulbaTuningTests(BulbaCardAndLoreTests):
    def apply_and_undo(self, pid, check_applied, check_undone):
        self.script = [("Done.", [])]
        self.assertEqual(self.api(action="apply", id=pid).status_code, 200)
        check_applied()
        self.script = [("Undone.", [])]
        self.api(action="undo", id=pid)
        check_undone()

    def propose(self, tool, **args):
        self.script = [("", [self.call("read_settings")]), ("Here.", [self.call(tool, why="x", **args)])]
        data = self.api(action="say", text="tune it").json()
        return data, data["state"]["proposals"][-1]["id"] if data["state"]["proposals"] else None

    def test_samplers(self):
        from mainapp import presets, samplers
        data, pid = self.propose("propose_samplers", changes=[{"key": "max_tokens", "value": 3000},
                                                             {"key": "temperature", "on": True, "value": 9}])
        read = json.loads(next(m["content"] for m in self.bulba_calls[-1]["messages"] if m["role"] == "tool"))
        self.assertIn("max_tokens", read["samplers"])
        s = lambda: samplers.normalize(presets.get_active(self.user).data.get("samplers"))
        before = s()
        self.apply_and_undo(pid, lambda: (self.assertEqual(s()["max_tokens"], {"on": True, "value": 3000}),
                                          self.assertEqual(s()["temperature"]["value"], 2)),  # clamped
                            lambda: self.assertEqual(s(), before))

    def test_trackers_greetings_rules_and_lore_settings(self):
        from mainapp import lorebook, regex_rules, trackers
        from mainapp.models import Character
        card = json.loads(json.dumps(V2_CARD))
        card["data"].setdefault("extensions", {})["regex_scripts"] = [
            {"id": "r1", "scriptName": "Hide stats", "findRegex": "/STATS.*/g", "replaceString": "", "disabled": False}]
        self.upload(card)
        viktor = lambda: Character.objects.get(author=self.user, name="Viktor")
        _, pid = self.propose("propose_trackers", turn_on=["secrets"], turn_off=["world"],
                              custom_fields=[{"label": "Trust", "type": "meter", "min": 0, "max": 10}])
        cfg = lambda: trackers.normalize_config(viktor().tracker_config)
        self.apply_and_undo(pid, lambda: (self.assertTrue(cfg()["trackers"]["secrets"]["on"]),
                                          self.assertFalse(cfg()["trackers"]["world"]["on"]),
                                          self.assertTrue(cfg()["trackers"]["custom"]["on"]),
                                          self.assertEqual(cfg()["custom_fields"][0]["label"], "Trust")),
                            lambda: self.assertTrue(cfg()["trackers"]["world"]["on"]))
        before = viktor().alternate_greetings
        _, pid = self.propose("propose_greetings", greetings=["Rain again.", "The ferry's late."])
        self.apply_and_undo(pid, lambda: self.assertEqual(viktor().alternate_greetings, ["Rain again.", "The ferry's late."]),
                            lambda: self.assertEqual(viktor().alternate_greetings, before))
        rules = lambda: {r["id"]: r["enabled"] for r in regex_rules.card_rules(viktor())}
        rid = next(iter(rules()))
        _, pid = self.propose("propose_card_rules", rules=[{"id": rid, "enabled": False}])
        self.apply_and_undo(pid, lambda: self.assertFalse(rules()[rid]), lambda: self.assertTrue(rules()[rid]))
        settings = lambda: lorebook.load_worldbook(viktor().worldbook)["settings"]
        old_depth = settings()["scan_depth"]
        _, pid = self.propose("propose_lore_settings", scan_depth=8, recursive_scan=True)
        self.apply_and_undo(pid, lambda: (self.assertEqual(settings()["scan_depth"], 8),
                                          self.assertTrue(settings()["recursive_scan"])),
                            lambda: self.assertEqual(settings()["scan_depth"], old_depth))

    def test_story_systems(self):
        from mainapp import trackers
        from mainapp.models import Character
        self.upload(V2_CARD)
        viktor = lambda: Character.objects.get(author=self.user, name="Viktor")
        systems = lambda: trackers.normalize_config(viktor().tracker_config)["systems"]
        data, pid = self.propose("propose_story_systems", systems=[
            {"type": "meter", "id": "trust", "label": "Trust", "max": 10, "start": 2, "cooldown": 3},
            {"type": "clock", "label": "Clock"},
            {"type": "event", "label": "The ball", "at_day": 3, "at_time": "20:00", "guidance": "The masquerade begins."}])
        card = data["state"]["proposals"][-1]
        self.assertIn("Trust (0–10): starts at 2", " ".join(card["summary"]))
        self.apply_and_undo(pid, lambda: self.assertEqual([s["id"] for s in systems()][:2], ["trust", "clock"]),
                            lambda: self.assertEqual(systems(), []))
        _, again = self.propose("propose_story_systems", systems=[
            {"type": "event", "label": "Ball", "guidance": "Dance."}])
        self.assertEqual(again, pid)  # no new proposal: events need a clock

    def test_mood_pictures_button_needs_a_neutral_picture(self):
        from django.core.files.base import ContentFile
        from mainapp.models import Character
        self.upload(V2_CARD)
        self.script = [("Add a picture first.", [self.call("offer_mood_pictures")])]
        data = self.api(action="say", text="make his moods").json()
        self.assertFalse(any(e["type"] == "make_pictures" for e in data["events"]))
        viktor = Character.objects.get(author=self.user, name="Viktor")
        viktor.photo_neutral.save("v.png", ContentFile(b"\x89PNG fake"), save=True)
        self.script = [("A few cents each; press it if you like.", [self.call("offer_mood_pictures")])]
        data = self.api(action="say", text="make his moods").json()
        ev = next(e for e in data["events"] if e["type"] == "make_pictures")
        self.assertEqual(len(ev["moods"]), 8)
        self.assertIn(viktor.slug, ev["url"])


class GreetingNameTests(ChatPromptTests):
    def test_the_greeting_follows_the_persona_made_later(self):
        from mainapp import chats
        self.character.initial_message = "{{char}} looks up. \"You're late, {{user}}.\""
        self.character.save()
        chat = chats.create(self.character)
        login = self.user.persona_name or self.user.name or self.user.username  # the login only as a last resort
        self.assertIn(f"You're late, {login}.", chats.read(chat)["messages"][0][2])
        self.user.persona_name = "Reza"
        self.user.save()
        self.client.get(self.url + f"?chat={chat.id}")
        self.assertIn("You're late, Reza.", chats.read(chat)["messages"][0][2])
        # an edited greeting stays as they wrote it
        f = chats.read(chat)
        f["messages"][0] = ["assistant", "", "My own opening, Reza.", "neutral", 1]
        chats.write(chat, f)
        self.user.persona_name = "Kaveh"
        self.user.save()
        self.client.get(self.url + f"?chat={chat.id}")
        self.assertEqual(chats.read(chat)["messages"][0][2], "My own opening, Reza.")


class BulbaIdeasTests(ChatPromptTests):
    def test_ideas_extra(self):
        from unittest import mock
        from mainapp import extras
        self.assertNotContains(self.client.get(self.url), 'id="ideasBtn"')
        extras.set_ideas(self.user, True)
        self.assertContains(self.client.get(self.url), 'id="ideasBtn"')
        reply = '{"ideas": ["I ask about the ferry.", "I leave without a word.", "I hand her the key."]}'
        with mock.patch("mainapp.ai_client.complete", return_value=reply) as complete:
            data = self.post({"action": "ideas"}).json()
        self.assertEqual(data["ideas"][0], "I ask about the ferry.")
        self.assertEqual(data["mode"], "player")
        self.assertEqual(complete.call_args.args[1], "bulba")  # on Penafora's model
        self.assertIn("as ", complete.call_args.args[2][0]["content"])
        with mock.patch("mainapp.ai_client.complete", return_value="no json here"):
            self.assertFalse(self.post({"action": "ideas"}).json()["success"])
        # directing: what could happen next
        from mainapp import presets
        from mainapp.bulba import control
        active = presets.get_active(self.user)
        active.data = control.apply_to_preset(presets.normalize(active.data), "director")
        active.save()
        with mock.patch("mainapp.ai_client.complete", return_value=reply) as complete:
            self.assertEqual(self.post({"action": "ideas"}).json()["mode"], "director")
        self.assertIn("directs", complete.call_args.args[2][0]["content"])

    def test_ideas_follow_the_story_point_of_view_never_i(self):
        from unittest import mock
        from mainapp import presets
        active = presets.get_active(self.user)
        data = presets.normalize(active.data)
        data["blocks"].insert(0, presets.normalize_block({"name": "Basics", "kind": "prompt", "content":
            "Narrate in third person (\"she steps inside\").\nWrite in past tense.\n"
            "Put speech in double quotes and actions in *asterisks*."}))
        active.data = data
        active.save()
        reply = '{"ideas": ["a", "b", "c"]}'
        with mock.patch("mainapp.ai_client.complete", return_value=reply) as complete:
            self.post({"action": "ideas"})
        system = complete.call_args.args[2][0]["content"]
        self.assertIn("third person", system)
        self.assertIn('Never "I"', system)
        self.assertIn("Past tense", system)
        self.assertIn("*asterisks*", system)
        # once they've written, the ideas copy them
        from mainapp import chats
        chat = self.character.chats.first()
        f = chats.read(chat)
        chats.write(chat, {**f, "messages": [*f["messages"], ["user", "", "I look around.", "neutral", 1]]})
        with mock.patch("mainapp.ai_client.complete", return_value=reply) as complete:
            self.post({"action": "ideas"})
        self.assertIn("recent messages are written", complete.call_args.args[2][0]["content"])

    def test_extras_page_saves_ideas(self):
        from mainapp import extras
        from users.views import apply_extras
        apply_extras(self.user, {"ideas": True})
        self.assertTrue(extras.ideas_on(self.user))


class TagFilterTests(ChatPromptTests):
    def test_character_list_offers_its_tags(self):
        from mainapp.models import TagPost
        t = TagPost.objects.create(tag="Genshin Impact", slug="genshin-impact")
        self.character.tags.add(t)
        page = self.client.get(reverse("characters_list"))
        self.assertEqual(page.context["all_tags"], ["Genshin Impact"])
        self.assertContains(page, 'data-tags="genshin impact|"')


ELEVEN_VOICES = {"voices": [
    {"voice_id": "v-narr", "name": "Calm Narrator", "labels": {"gender": "male", "age": "middle_aged", "use_case": "narration"}},
    {"voice_id": "v-man", "name": "Brian", "labels": {"gender": "male", "age": "middle_aged"}},
    {"voice_id": "v-old", "name": "Grandpa", "labels": {"gender": "male", "age": "old"}},
    {"voice_id": "v-woman", "name": "Alice", "labels": {"gender": "female", "age": "young"}},
]}
REPLY = ('Rose looks up. "You\'re late," she whispers. The guard at the door coughs. '
         '"Papers, please." Rose sighs. *She turns back to the alembic.* "Let him in."')


class VoiceTests(ChatPromptTests):
    def setUp(self):
        import shutil, tempfile
        from users.models import ApiConfig
        super().setUp()
        media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        ApiConfig.objects.update_or_create(user=self.user, defaults={"eleven_key": "el-key"})
        from mainapp import voice
        voice._voice_cache.clear()
        self.eleven_calls = []

    def fake_eleven(self, method):
        from unittest import mock
        def call(url, headers=None, json=None, timeout=None, **kw):
            self.eleven_calls.append((url, json))
            resp = mock.Mock(status_code=200, ok=True, text="")
            if url.endswith("/voices"):
                resp.json.return_value = ELEVEN_VOICES
            else:
                resp.content = b"ID3fake-mp3"
            return resp
        return call

    def attribution(self, *a, **kw):
        return json.dumps({"lines": {"1": {"speaker": "Rose", "cue": "whispers"}, "3": {"speaker": "guard", "cue": ""},
                                     "5": {"speaker": "Rose", "cue": ""}},
                           "people": {"guard": {"gender": "male", "age": "old"}}})

    def test_segments_keep_the_text(self):
        from mainapp import voice
        segs = voice.segments(REPLY)
        self.assertEqual([s["kind"] for s in segs], ["narration", "speech", "narration", "speech", "narration", "speech"])
        self.assertEqual(segs[1]["text"], "You're late,")
        self.assertEqual(segs[4]["text"], "Rose sighs. She turns back to the alembic.")  # markdown gone

    def test_voice_action_end_to_end(self):
        from unittest import mock
        from mainapp.models import Chat
        self.client.get(self.url)
        chat = Chat.objects.filter(character=self.character).first()
        data = json.loads(open(chat.log_file.path).read())
        data["messages"] = [["assistant", "10:00", REPLY, "neutral", 1]]
        open(chat.log_file.path, "w").write(json.dumps(data))
        with mock.patch("mainapp.voice.requests.get", side_effect=self.fake_eleven("get")), \
             mock.patch("mainapp.voice.requests.post", side_effect=self.fake_eleven("post")), \
             mock.patch("mainapp.ai_client.complete", side_effect=self.attribution):
            say = lambda body: self.client.post(self.url, json.dumps(body), content_type="application/json").json()
            first = say({"action": "voice", "index": 0})  # (self.post would replace the faked requests.post)
            again = say({"action": "voice", "index": 0})
        self.assertTrue(first["success"], first)
        self.assertEqual(first["url"], again["url"])  # saved: no second recording
        dialogue = [c[1] for c in self.eleven_calls if "text-to-dialogue" in c[0]]
        self.assertEqual(len(dialogue), 1)
        inputs = dialogue[0]["inputs"]
        self.assertEqual(dialogue[0]["model_id"], "eleven_v3")
        self.assertEqual(inputs[0], {"text": "Rose looks up.", "voice_id": "v-narr"})  # narrator
        self.assertEqual(inputs[1]["text"], "[whispers] You're late,")
        rose = inputs[1]["voice_id"]
        guard = next(i for i in inputs if i["text"] == "Papers, please.")["voice_id"]
        self.assertNotIn(rose, ("v-narr", guard))
        self.assertEqual(guard, "v-old")  # an old man for the old guard
        self.assertEqual(inputs[-1], {"text": "Let him in.", "voice_id": rose})
        saved = json.loads(open(chat.log_file.path).read())
        self.assertEqual(saved["voices"]["guard"], "v-old")  # he keeps his voice in this chat
        self.assertIn('data-audio-url="' + first["url"], self.client.get(self.url).content.decode())
        # an edited reply needs a new recording
        from mainapp import chats
        self.assertIsNone(chats.audio_of(("assistant", "", "changed", "neutral", 1, saved["messages"][0][5])))

    def test_cast_and_fallback_when_dialogue_is_refused(self):
        from unittest import mock
        from mainapp import voice
        self.character.voice_cast = {"Guard": "v-man"}
        self.character.eleven_voice_char_id = "v-woman"
        self.character.save()
        def post(url, headers=None, json=None, timeout=None, **kw):
            self.eleven_calls.append((url, json))
            if "text-to-dialogue" in url:
                return mock.Mock(status_code=403, ok=False, text="not on your plan")
            return mock.Mock(status_code=200, ok=True, content=b"ID3x", text="")
        with mock.patch("mainapp.voice.requests.get", side_effect=self.fake_eleven("get")), \
             mock.patch("mainapp.voice.requests.post", side_effect=post), \
             mock.patch("mainapp.ai_client.complete", side_effect=self.attribution):
            audio, cast = voice.voice_reply(self.user, self.character, REPLY, {}, "Me", "el-key")
        singles = [c for c in self.eleven_calls if "text-to-speech" in c[0]]
        self.assertTrue(any(u.endswith("v-man?output_format=mp3_44100_128") for u, _ in singles))  # the cast list
        self.assertTrue(all("[" not in body["text"] for _, body in singles))  # v3 cues dropped
        self.assertEqual(cast["guard"], "Brian")
        self.assertEqual(cast["Rose"], "Alice")

    def test_no_key_no_voice(self):
        from users.models import ApiConfig
        ApiConfig.objects.filter(user=self.user).update(eleven_key="")
        self.assertFalse(self.post({"action": "voice", "index": 0}).json()["success"])
        self.assertNotContains(self.client.get(self.url), 'data-action="play-sound"')


class BulbaVoicesTests(BulbaCardAndLoreTests):
    def test_bulba_picks_voices_by_name(self):
        from unittest import mock
        from users.models import ApiConfig
        from mainapp import voice
        from mainapp.models import Character
        voice._voice_cache.clear()
        self.upload(V2_CARD)
        self.script = [("", [self.call("read_voices")])] + [("Here.", [self.call(
            "propose_voices", narrator="Calm Narrator", character="Brian", cast=[{"name": "Mira", "voice": "Alice"}],
            why="fits")])]
        data = self.api(action="say", text="voices").json()
        read = json.loads(next(m["content"] for m in self.bulba_calls[-1]["messages"] if m["role"] == "tool"))
        self.assertIn("ElevenLabs key", read["error"])  # no key yet: nothing proposed
        ApiConfig.objects.update_or_create(user=self.user, defaults={"eleven_key": "el-key"})
        get = mock.Mock(return_value=mock.Mock(status_code=200, ok=True, json=mock.Mock(return_value=ELEVEN_VOICES)))
        self.script = [("", [self.call("read_voices")]), ("Here.", [self.call(
            "propose_voices", narrator="Calm Narrator", character="Brian", cast=[{"name": "Mira", "voice": "Alice"}],
            why="fits")])]
        with mock.patch("mainapp.voice.requests.get", get):
            data = self.api(action="say", text="voices").json()
        read = json.loads(next(m["content"] for m in reversed(self.bulba_calls[-1]["messages"]) if m["role"] == "tool"))
        self.assertNotIn("el-key", json.dumps(self.bulba_calls))  # the key never reaches Penafora
        pid = data["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        viktor = Character.objects.get(author=self.user, name="Viktor")
        self.assertEqual((viktor.eleven_voice_narr_id, viktor.eleven_voice_char_id, viktor.voice_cast),
                         ("v-narr", "v-man", {"Mira": "v-woman"}))
        self.script = [("Undone.", [])]
        self.api(action="undo", id=pid)
        viktor.refresh_from_db()
        self.assertEqual(viktor.voice_cast, {})


class ProposalEditingTests(BulbaCardAndLoreTests):
    def test_edit_a_persona_and_a_character_before_applying(self):
        from mainapp.models import Character
        self.script = [("Here you are.", [self.call("propose_persona", name="Olezhyk", description="A young shinobi.")])]
        data = self.api(action="say", text="me").json()
        p = data["state"]["proposals"][-1]
        self.assertEqual([f["path"] for f in p["editable"]], ["name", "description"])
        data = self.api(action="edit_proposal", id=p["id"], values={"description": "A tired shinobi with a bad knee."}).json()
        p = data["state"]["proposals"][-1]
        self.assertTrue(p["edited"])
        self.assertIn("A tired shinobi with a bad knee.", p["summary"])
        self.assertEqual(data["events"][-1]["text"], "Edited: You: Olezhyk")
        self.assertEqual(self.api(action="edit_proposal", id=p["id"], values={"name": " "}).status_code, 400)
        self.script = [("Done.", [])]
        self.api(action="apply", id=p["id"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.persona_description, "A tired shinobi with a bad knee.")
        self.assertIn("edited your proposal", json.dumps(self.bulba_calls[-1]["messages"]))  # Penafora is told
        # applied proposals can't be edited any more
        self.assertEqual(self.api(action="edit_proposal", id=p["id"], values={"description": "x"}).status_code, 400)

    def test_edit_lore_keys_and_preset_taste(self):
        self.upload(V2_CARD)
        self.script = [("Lore.", [self.call("propose_lorebook", why="x", entries=[
            {"title": "Ferry", "keys": ["ferry"], "content": "Leaves at midnight."}])])]
        p = self.api(action="say", text="lore").json()["state"]["proposals"][-1]
        paths = [f["path"] for f in p["editable"]]
        self.assertEqual(paths, ["entries.0.content", "entries.0.keys"])
        p = self.api(action="edit_proposal", id=p["id"], values={"entries.0.content": "Leaves at dawn.",
                                                               "entries.0.keys": "ferry, boat"}).json()["state"]["proposals"][-1]
        self.assertIn("  (when someone mentions ferry, boat) Leaves at dawn.", p["summary"])
        self.assertEqual(self.api(action="edit_proposal", id=p["id"], values={"entries.0.keys": " , "}).status_code, 400)
        # settings-like proposals have nothing to edit in place
        self.script = [("Extras.", [self.call("propose_extras", summary="auto", why="x")])]
        p = self.api(action="say", text="extras").json()["state"]["proposals"][-1]
        self.assertEqual(p["editable"], [])


class StageCatchUpTests(BulbaTests):
    def test_the_panel_follows_what_was_applied(self):
        self.script = [("Who are you?", [self.call("propose_persona", name="Ola", description="A courier.")])]
        data = self.api(action="say", text="hi").json()
        self.assertEqual(data["state"]["stage"], "extras")  # Penafora never called set_stage
        pid = data["state"]["proposals"][-1]["id"]
        self.script = [("Next, who do you want to talk to?", [])]
        data = self.api(action="apply", id=pid).json()
        self.assertEqual(data["state"]["stage"], "character")  # a persona made first: the character still comes
        self.assertTrue(any(e["type"] == "stage" and e["stage"] == "character" for e in data["events"]))
        self.assertIn("lore", self.bulba_calls[-1]["messages"][0]["content"].lower())  # the character guides
        self.script = [("Letters?", [self.call("propose_extras", story_extras=["documents"], game="off", why="x")])]
        self.assertEqual(self.api(action="say", text="no dice").json()["state"]["stage"], "story")
        # it never goes back on its own
        self.script = [("Persona again.", [self.call("set_stage", stage="persona")])]
        self.assertEqual(self.api(action="say", text="change me").json()["state"]["stage"], "persona")


class BulbaRewriteIntoChatTests(BulbaInChatTests):
    def test_use_the_rewrite_as_a_new_version(self):
        from mainapp import chats
        self.make_chat()
        before = chats.read(self.chat_obj)["messages"][-1][2]
        self.script = [("Here it is again.", [self.call("retry_reply")])]
        data = self.api(action="say", text="try again").json()
        ev = next(e for e in data["events"] if e["type"] == "samples")
        self.assertTrue(ev["retry_id"])
        data = self.api(action="use_retry", id=ev["retry_id"]).json()
        last = chats.read(self.chat_obj)["messages"][-1]
        self.assertEqual(last[2], "A shorter reply.")
        self.assertEqual([v["text"] for v in last[5]["swipes"]], [before, "A shorter reply."])  # the old one is kept
        self.assertEqual(self.api(action="use_retry", id=ev["retry_id"]).status_code, 400)  # only once

    def test_not_after_the_chat_moved_on(self):
        from mainapp import chats
        self.make_chat()
        self.script = [("Here.", [self.call("retry_reply")])]
        ev = next(e for e in self.api(action="say", text="again").json()["events"] if e["type"] == "samples")
        data = chats.read(self.chat_obj)
        data["messages"].append(["user", "10:00", "Next!", "neutral", 1])
        chats.write(self.chat_obj, data)
        self.assertEqual(self.api(action="use_retry", id=ev["retry_id"]).status_code, 400)


class SetupRoutesTests(BulbaTests):
    """The opening's two ways in, the Skip button and the progress panel."""

    def test_opening_offers_full_and_fast_for_free(self):
        data = self.client.get(reverse("bulba")).context["bulba_data"]
        self.assertEqual([c["route"] for c in data["events"][0]["choices"]], ["full", "fast"])
        self.assertIn("skip any step", data["events"][0]["text"])
        self.assertIn("one less thing tuned to you", data["events"][0]["text"])
        progress = data["state"]["progress"]
        self.assertEqual((progress["step"], progress["of"]), (1, 7))
        self.assertGreater(progress["questions_left"], 10)
        self.assertEqual(progress["stages"][0]["status"], "current")
        self.assertEqual(self.bulba_calls, [])

    def test_full_route_opens_with_the_extras_form_then_the_basics_form(self):
        from mainapp import ai_client
        from mainapp.bulba import watch
        self.client.get(reverse("bulba"))
        data = self.api(action="route", route="full").json()
        form = data["events"][-1]
        self.assertEqual((form["type"], form["part"]), ("extras_form", "setup"))
        self.assertTrue(form["values"]["watch"])  # on by default
        self.assertEqual(form["values"]["fix_model"], "bulba")
        self.assertEqual(data["state"]["stage"], "extras")
        data = self.api(action="extras_form", part="setup", answers={
            "summary": {"mode": "auto", "interval": 12}, "trackers": {"mode": "manual"},
            "sprites": False, "watch": False, "fix_model": "chat", "background": "chat"}).json()
        self.assertEqual(self.bulba_calls, [])  # both forms, no AI
        self.assertEqual(watch.memory(self.user)["fix_model"], "chat")
        self.assertEqual(data["state"]["stage"], "taste")
        self.assertEqual([e["type"] for e in data["events"]], ["action", "proposal", "stage", "bulba", "form"])
        self.assertEqual(data["state"]["proposals"][-1]["status"], "applied")
        self.assertEqual(ai_client.get_task_setting(self.user, "summary").interval, 12)
        self.assertFalse(watch.is_on(self.user))
        self.assertEqual(data["state"]["progress"]["stages"][0]["status"], "done")
        # Undo puts it back
        self.script = [("Undone.", [])]
        self.api(action="undo", id=data["state"]["proposals"][-1]["id"])
        self.assertTrue(watch.is_on(self.user))
        self.assertEqual(watch.memory(self.user)["fix_model"], "bulba")
        # Penafora knows what was picked
        self.script = [("Okay.", [])]
        self.api(action="say", text="hi")
        self.assertIn("Story summary: every 12 messages", json.dumps(self.bulba_calls[-1]["messages"]))

    def test_story_extras_in_one_form(self):
        from mainapp import extras
        self.client.get(reverse("bulba"))
        self.script = [("These fit a slow burn.", [self.call("show_extras_form", game="off",
                                                               story_extras=["milestones", "keepsakes"],
                                                               why="A slow burn: milestones and keepsakes.")])]
        data = self.api(action="say", text="what extras?").json()
        form = data["events"][-1]
        self.assertEqual((form["part"], form["values"]["story_extras"]), ("story", ["milestones", "keepsakes"]))
        self.script = [("Trackers next?", [])]
        data = self.api(action="extras_form", part="story",
                        answers={"game": "dice", "story_extras": ["milestones"], "ideas": True}).json()
        self.assertEqual(extras.kinds_for(self.user), ["milestones"])
        self.assertEqual([e["type"] for e in data["events"]][:3], ["action", "proposal", "stage"])
        self.assertEqual(data["state"]["stage"], "story")
        self.assertIn("Dice: dice only", self.bulba_calls[-1]["messages"][-1]["content"])
        self.assertEqual(self.api(action="extras_form", part="setup", answers={"watch": True}).status_code, 400)

    def test_fast_route_applies_a_ready_setup_then_character_then_persona(self):
        from mainapp import presets as presets_mod
        from mainapp.views import _appearance
        self.client.get(reverse("bulba"))
        data = self.api(action="route", route="fast").json()
        routes = [c["route"] for c in data["events"][-1]["choices"]]
        self.assertEqual(routes, ["fast:opus-experience-conversation", "fast:opus-experience-drama", "fast:opus-experience-storytelling",
                                  "fast:opus-experience-visual"])
        self.assertTrue(all(c["hint"] for c in data["events"][-1]["choices"]))
        data = self.api(action="route", route="fast:opus-director").json()
        # First the chat's memory (a slider with what a message costs), then who they are
        self.assertEqual((data["events"][-1]["type"], data["events"][-1]["part"]), ("extras_form", "memory"))
        self.assertIn("how much of the chat", data["events"][-2]["text"])
        data = self.api(action="extras_form", part="memory", answers={"chat_context": 64000}).json()
        from mainapp import samplers as samplers_mod
        size = samplers_mod.normalize(presets_mod.get_active(self.user).data.get("samplers"))["context_size"]
        self.assertEqual(size, {"on": True, "value": 64000})  # set on the ready setup it just made
        self.assertEqual(self.bulba_calls, [])  # all canned
        self.assertEqual(data["state"]["stage"], "character")  # the character first, then who they are
        self.assertIn("who do you want to talk to", data["events"][-1]["text"])
        self.assertIn("I have a card to import", [c["label"] for c in data["events"][-1]["choices"]])
        self.assertEqual(data["state"]["proposals"][-1]["status"], "applied")
        self.assertIn("Director", presets_mod.get_active(self.user).name)
        self.assertEqual(_appearance(self.user)["layout"], "book")  # directing comes with the book
        stages = {s["id"]: s["status"] for s in data["state"]["progress"]["stages"]}
        self.assertEqual(stages, {"extras": "skipped", "taste": "skipped", "preset": "done", "character": "current",
                                  "persona": "todo", "story": "todo", "done": "todo"})
        self.assertEqual([s["id"] for s in data["state"]["progress"]["stages"]][3:5], ["character", "persona"])
        # Penafora knows what happened when they answer
        self.script = [("Who, then?", [])]
        self.api(action="say", text="Il Dottore")
        sent = json.dumps(self.bulba_calls[-1]["messages"])
        self.assertIn("Fast route: Director seat", sent)
        self.assertIn("book (replies as chapters)", sent)

    def test_bad_routes_are_refused(self):
        self.client.get(reverse("bulba"))
        self.assertEqual(self.api(action="route", route="fast:mimo-director").status_code, 400)  # not this model's
        self.assertEqual(self.api(action="route", route="nonsense").status_code, 400)

    def test_skip_moves_on_and_tells_bulba(self):
        self.client.get(reverse("bulba"))
        self.script = [("How do you like replies to read?", [])]
        data = self.api(action="skip").json()
        self.assertEqual(data["state"]["stage"], "taste")
        self.assertEqual([e["type"] for e in data["events"]][:3], ["action", "stage", "bulba"])
        self.assertIn("pressed Skip", self.bulba_calls[-1]["messages"][-1]["content"])
        self.assertEqual(data["state"]["progress"]["stages"][0]["status"], "skipped")
        page = self.client.get(reverse("bulba")).context["bulba_data"]
        self.assertEqual([e["type"] for e in page["events"]][-3:], ["action", "stage", "bulba"])

    def test_nothing_to_skip_when_done(self):
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        BulbaSession.objects.filter(user=self.user).update(stage="done")
        self.assertEqual(self.api(action="skip").status_code, 400)

    def test_steps_inside_a_stage_tick_off(self):
        from mainapp.bulba import agent, progress
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, active=True)
        session.stage = "taste"
        session.events.append({"type": "action", "text": "Sent the basics"})
        taste = progress.progress(session, agent.STAGES)["stages"][1]
        self.assertEqual([s["done"] for s in taste["steps"]], [True, False, False])
        before = progress.progress(session, agent.STAGES)["questions_left"]
        session.events.append({"type": "samples", "samples": []})
        self.assertLess(progress.progress(session, agent.STAGES)["questions_left"], before)
        # Optional steps: text rules after the preset, story systems in the story stage
        session.proposals += [{"id": "a", "kind": "text_rules", "status": "applied"},
                              {"id": "b", "kind": "story_systems", "status": "applied"}]
        stages = {s["id"]: s for s in progress.progress(session, agent.STAGES)["stages"]}
        rules = next(s for s in stages["preset"]["steps"] if s["label"] == "Formatting clean-up")
        systems = next(s for s in stages["story"]["steps"] if s["label"] == "Story systems")
        self.assertTrue(rules["done"] and rules["optional"] and systems["done"])


class DirectorLaterTests(BulbaTests):
    def test_setup_bulba_can_switch_to_directing_after_the_preset(self):
        from mainapp.bulba import agent
        from mainapp.views import _appearance
        self.client.get(reverse("bulba"))
        self.api(action="route", route="fast")
        self.api(action="route", route="fast:opus-rich-scene")
        self.assertEqual(_appearance(self.user)["layout"], "chat")
        self.assertIn("propose_control", [t["function"]["name"] for t in agent.TOOLS])
        self.script = [("Directing, then.", [self.call("propose_control", mode="director", why="They want to steer.")])]
        data = self.api(action="say", text="Actually I want to direct the story from outside").json()
        self.assertIn("chats look like: chat bubbles", self.bulba_calls[-1]["messages"][0]["content"])
        pid = data["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        self.assertEqual(_appearance(self.user)["layout"], "book")

    def test_said_before_the_preset_it_shapes_the_preset(self):
        self.script = [("Noted.", [self.call("record_preference", wording="I direct", interpretation="Directs",
                                             scope="general", status="confirmed", key="control:director")])]
        self.api(action="say", text="I want to direct")
        self.script = [("", [self.call("propose_preset", starter="opus-rich-scene", taste="Dry.", why="x")])]
        proposal = self.api(action="say", text="build it").json()["state"]["proposals"][-1]
        self.assertIn("book layout", "\n".join(proposal["summary"]))


class WelcomeReadyPresetTests(TestCase):
    """The welcome page's ready presets: applied as they are, no Penafora."""

    def setUp(self):
        from users.models import ConnectionProfile
        self.user = get_user_model().objects.create_user(username="w", password="pw12345!")
        ConnectionProfile.objects.create(user=self.user, name="Main", api_key="sk-or-x", model="xiaomi/mimo-v2.6-pro")
        self.client.force_login(self.user)

    def post(self, **body):
        return self.client.post(reverse("users:welcome"), json.dumps(body), content_type="application/json")

    def test_saving_the_model_lists_its_ready_presets(self):
        data = self.post(model="mimo-v2-6-pro", skip_check=True).json()
        self.assertEqual([r["feel"] for r in data["ready"]], ["conversation", "drama", "storytelling", "visual"])
        self.assertTrue(all(r["tagline"] for r in data["ready"]))

    def test_a_ready_preset_is_applied_without_bulba(self):
        from mainapp import presets as presets_mod
        from mainapp.models import BulbaSession
        from mainapp.views import _appearance
        data = self.post(action="ready", starter="mimo-rich-scene").json()
        self.assertEqual(data["next"], reverse("characters_list"))
        self.assertIn("Rich scene", presets_mod.get_active(self.user).name)
        self.assertEqual(_appearance(self.user)["layout"], "chat")
        self.assertFalse(BulbaSession.objects.filter(user=self.user).exists())
        self.post(action="ready", starter="mimo-director")
        blocks = presets_mod.normalize(presets_mod.get_active(self.user).data)["blocks"]
        self.assertIn("Your character", [b["name"] for b in blocks])
        self.assertEqual(_appearance(self.user)["layout"], "book")
        self.assertEqual(self.post(action="ready", starter="mimo-frankenstein").status_code, 400)  # not a quick one


FEOFAN = ("He said Sofia wasn't the prettiest girl in Alykanas in 1981. He said she was the one who wouldn't give him "
          "back his own fishing net. He made her climb up for it. He watches the road. He said a girl who won't open "
          "her hand is worth more than gold. He said: don't let them buy that out of you.")


class WatchLogicTests(SimpleTestCase):
    """Penafora Watch's free parts: the same-openings check and when slips become a habit."""

    def test_same_openings_catches_he_he_he(self):
        from mainapp.bulba import watch
        self.assertIn("He said Sofia", watch.same_openings(FEOFAN))
        self.assertIsNone(watch.same_openings("Short. Too short."))
        varied = ("The road bends. She trots to keep up. A gull laughs somewhere. Feofan doesn't answer. "
                  "Then the cup box shifts under his arm. Nobody speaks for a while.")
        self.assertIsNone(watch.same_openings(varied))

    def data(self, slips, checked=(1, 3, 5, 7, 9, 11)):
        return {"log": slips, "checked": list(checked), "notices": []}

    def test_one_slip_is_nothing_a_repeat_is_a_habit(self):
        from mainapp.bulba import watch
        slip = lambda at: {"label": "forced_callback", "quote": f"the voice he used {at}", "at": at, "cause": "model"}
        data = self.data([slip(3)])
        self.assertEqual(watch.habits(data, []), [])  # once is nothing
        data["log"].append(slip(9))
        notes = watch.habits(data, [])  # twice in the last few replies is a habit
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["kind"], "pattern")
        self.assertIn("2 of the last 6", notes[0]["text"])
        self.assertEqual(len(notes[0]["quotes"]), 2)
        self.assertEqual(watch.habits(data, []), [])  # raised once
        # muted habits never come back
        self.assertEqual(watch.habits(self.data([slip(3), slip(9), slip(11)]), ["forced_callback"]), [])

    def test_old_slips_fall_out_of_the_window(self):
        from mainapp.bulba import watch
        slips = [{"label": "overexplaining", "quote": "q", "at": at, "cause": "model"} for at in (1, 3, 5)]
        self.assertEqual(watch.habits(self.data(slips, checked=(1, 3, 5, 7, 9, 11, 13, 15, 17)), []), [])

    def test_a_phrase_repeated_word_for_word_is_caught_for_free(self):
        from mainapp.bulba import watch
        tic = "Something dry and private moved at the corner of his mouth."
        msgs = [("assistant", "", "Hello there.", "", 1)]
        data = {"log": [], "checked": [], "free_checked": [], "notices": []}
        raised = []
        for n, text in enumerate([f"He looked up. {tic}", "A plain reply about the weather.",
                                  f"The pen stopped. {tic}", "Another reply, nothing odd.", f"Fine. {tic}"]):
            msgs += [("user", "", f"Line {n}.", "", 1), ("assistant", "", text, "", 1)]
            watch.free_checks(data, msgs)
            raised += watch.habits(data, [])
        self.assertEqual(len(raised), 1)  # on the third time, not before
        self.assertEqual(raised[0]["label"], "repeated_phrase")
        self.assertTrue(raised[0]["quotes"])
        self.assertTrue(all(q in tic for q in raised[0]["quotes"]))  # evidence belongs to this repeated sentence
        self.assertEqual(len(raised[0]["quotes"]), len(set(raised[0]["quotes"])))  # each quote once
        # ordinary filler isn't a phrase
        self.assertEqual(watch.repeated_phrases({1: "and then he said that", 3: "and then he said that",
                                                 5: "and then he said that"}, 5), [])

    def test_free_and_paid_slips_are_judged_over_their_own_replies(self):
        from mainapp.bulba import watch
        # the reader has only seen one reply so far: not enough to call anything a habit yet
        data = {"log": [{"label": "overexplaining", "quote": "q", "at": at, "cause": "model"} for at in (4,)],
                "checked": [4], "free_checked": [2, 4, 6, 8], "notices": []}
        self.assertEqual(watch.habits(data, []), [])

    def test_shape_length_and_thinking_are_checked_for_free(self):
        from mainapp import chats
        from mainapp.bulba import watch
        built = '*He turns.*\n\n"A line."\n\n*He waits.* Well?'
        msgs = [("assistant", "", "Hello.", "", 1)]
        data = {"log": [], "checked": [], "free_checked": [], "notices": []}
        for n in range(2):
            msgs += [("user", "", "ok", "", 1), ("assistant", "", built, "", 1)]
            watch.free_checks(data, msgs)
        self.assertIn("same_shape", [e["label"] for e in data["log"]])
        long_reply = chats.with_reasoning(("assistant", "", " ".join(["word"] * 600), "", 1), " ".join(["think"] * 1500))
        msgs += [("user", "", "go on", "", 1), long_reply]
        watch.free_checks(data, msgs)
        labels = [e["label"] for e in data["log"] if e["at"] == len(msgs) - 1]
        self.assertIn("overlong", labels)
        self.assertIn("long_thinking", labels)
        note = next(n for n in watch.habits(data, []) if n["label"] == "same_shape")
        self.assertTrue(note["nofix"])  # a preset fix, not something polish can rewrite

    def test_their_own_messages_are_brought_up_gently(self):
        from mainapp.bulba import watch
        slips = [{"label": "echoing_user", "quote": "q", "at": at, "cause": "their_messages"} for at in (1, 3, 5)]
        note = watch.habits(self.data(slips), [])[0]
        self.assertEqual(note["kind"], "user")
        self.assertIn("may partly come from your own messages", note["text"])
        self.assertIn("gently", watch.for_bulba(note))


class WatchChatTests(ChatPromptTests):
    """Penafora Watch in a chat, with a fake reader."""

    def setUp(self):
        super().setUp()
        self.reader_calls = []
        self.reader_answer = {"slips": [], "taste": []}

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        import json as json_mod
        from unittest import mock
        if json["messages"][0]["content"].startswith("# Penafora Watch"):
            self.reader_calls.append(json)
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": json_mod.dumps(self.reader_answer)}}],
                                      "usage": {"cost": 0.002}}
            return resp
        return super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)

    def chat_obj(self):
        return self.character.chats.first()

    def test_a_habit_the_model_keeps_writing_in_two_chats_is_learned_as_its_own(self):
        from mainapp.bulba import polish, watch
        mine = watch.user_data(self.user)
        mine["fix_known"] = True
        note = lambda **kw: {"kind": "pattern", "label": "unearned_depth", "causes": ["model"], "text": "Speeches.", **kw}
        first = note()
        self.assertTrue(watch.learn_from(self.user, mine, types.SimpleNamespace(id=1), [first]))
        self.assertEqual(mine["model_learned"]["test/model"], [])  # one chat isn't a habit of the model yet
        self.assertNotIn("learned", first)
        # their own messages or the setup count for nothing; another chat makes it the model's own
        watch.learn_from(self.user, mine, types.SimpleNamespace(id=2), [note(causes=["model", "their_messages"])])
        self.assertEqual(mine["model_learned"]["test/model"], [])
        second = note()
        watch.learn_from(self.user, mine, types.SimpleNamespace(id=2), [second])
        self.assertEqual(mine["model_learned"]["test/model"], ["unearned_depth"])
        self.assertTrue(second["learned"])
        self.assertIn("2 different chats", second["text"])
        watch.save_user_data(self.user, mine)
        self.assertIn("unearned_depth", polish.approved(self.user))  # fixed in its new replies
        nb = watch.notebook(self.user)["model"]["items"]
        self.assertEqual([i["key"] for i in nb if i.get("key")], ["unearned_depth"])
        # the Notebook switch stops it, and the default fixes switch covers it too
        watch.change_memory(self.user, "model_off", "unearned_depth")
        self.assertNotIn("unearned_depth", polish.approved(self.user))
        watch.change_memory(self.user, "model_on", "unearned_depth")
        watch.change_memory(self.user, "fix_known", new="")
        self.assertNotIn("unearned_depth", polish.approved(self.user))

    def test_reads_every_three_replies_and_raises_a_habit(self):
        page = self.client.get(self.url)
        self.assertTrue(page.context["watch_data"]["on"])
        self.assertTrue(page.context["watch_data"]["intro"])  # the first-time note
        dues = [self.post({"action": "chat", "message": f"Line {i}."}).json()["watch_due"] for i in range(5)]
        self.assertEqual(dues, [True, True, True, True, True])  # the first read after 2 replies (the greeting counts)
        self.reader_answer = {"slips": [{"reply": n, "label": "unearned_depth", "quote": f"wise line {n}",
                                         "cause": "model"} for n in (1, 3, 5)],
                              "taste": ["Keeps the banter, cuts the speeches"]}
        data = self.post({"action": "watch"}).json()
        self.assertEqual(len(self.reader_calls), 1)
        self.assertEqual(self.reader_calls[0]["model"], "xiaomi/mimo-v2.6-pro")  # Penafora's model, not the chat's
        prompt = self.reader_calls[0]["messages"][1]["content"]
        self.assertIn("## The character: Rose", prompt)
        self.assertIn("### Reply 5", prompt)
        self.assertEqual(data["watch"]["count"], 1)
        self.assertIn("in 3 of the last", data["watch"]["notices"][0]["text"])
        self.assertIn("wise line 1", data["watch"]["notices"][0]["quotes"])
        from mainapp.bulba import watch
        self.assertEqual(watch.user_data(self.user)["taste"], ["Keeps the banter, cuts the speeches"])
        # nothing new to read: no second (paid) read
        self.post({"action": "watch"})
        self.assertEqual(len(self.reader_calls), 1)

    def test_switching_it_back_on_shows_the_first_time_note_again(self):
        from mainapp.bulba import watch
        self.client.get(self.url)
        self.post({"action": "watch_settings", "keep_on": False})  # the note's "Turn it off"
        state = self.post({"action": "watch_settings"}).json()["watch"]
        self.assertEqual((state["on"], state["intro"]), (False, False))
        watch.set_on(self.user, True)  # Extras page, Penafora or the pen menu
        self.assertTrue(self.post({"action": "watch_settings"}).json()["watch"]["intro"])
        # the pen menu's switch for this chat only
        state = self.post({"action": "watch_settings", "chat_off": True}).json()["watch"]
        self.assertTrue(state["chat_off"])
        watch.set_on(self.user, False)
        state = self.post({"action": "watch_settings", "chat_off": False, "turn_on": True}).json()["watch"]
        self.assertEqual((state["on"], state["chat_off"]), (True, False))

    def test_their_own_dislikes_are_fixed_and_watched(self):
        from unittest import mock
        from types import SimpleNamespace
        from mainapp.bulba import watch, polish
        self.client.get(self.url)
        extras = reverse("users:extras")
        with mock.patch("mainapp.bulba.watch.ai_client.complete",
                        return_value='{"name": "constant smirking", "about": "A character smirks or smiles knowingly at the user."}'):
            word = self.client.post(extras, json.dumps({"action": "watch_memory", "op": "word_dislike",
                                                        "new": "he keeps smirking at everything I say"}),
                                    content_type="application/json").json()
        self.assertEqual(word["suggestion"]["name"], "constant smirking")
        state = self.client.post(extras, json.dumps({"action": "watch_memory", "op": "add_dislike", **word["suggestion"]}),
                                 content_type="application/json").json()["state"]
        fix = state["watch_memory"]["fix"][0]
        self.assertEqual((fix["label"], fix["about"]), ("other: constant smirking", "A character smirks or smiles knowingly at the user."))
        # the polisher gets their words; the reader looks for it with that label
        prompt = polish._prompt(self.character, self.chat_obj(), "He smirks.", [], "", ["other: constant smirking"])
        self.assertIn("smirks or smiles knowingly", prompt[1]["content"])
        for i in range(3):
            self.post({"action": "chat", "message": f"Line {i}."})
        self.post({"action": "watch"})
        self.assertIn("other: constant smirking: A character smirks", self.reader_calls[-1]["messages"][1]["content"])
        # Penafora in a chat can add one too; stopping it removes the wording
        result, _ = watch.tool_add_dislike(SimpleNamespace(user=self.user, chat=self.chat_obj()),
                                           {"name": "Em dashes", "about": "Sentences broken up with em dashes."})
        self.assertEqual(result["added"], "Em dashes")
        watch.change_memory(self.user, "stop_fix", "other: constant smirking")
        self.assertNotIn("other: constant smirking", watch.user_data(self.user)["dislikes"])
        # wording falls back to their own words when the model fails
        from mainapp import ai_client
        with mock.patch("mainapp.bulba.watch.ai_client.complete", side_effect=ai_client.AIError("down")):
            self.assertEqual(watch.word_dislike(self.user, "Too many sighs")["about"], "Too many sighs")

    def test_bulba_switches_it_when_asked(self):
        from types import SimpleNamespace
        from mainapp.bulba import watch
        self.client.get(self.url)
        session = SimpleNamespace(user=self.user, chat=self.chat_obj())
        result, events = watch.tool_set_watch(session, {"on": False, "scope": "this_chat"})
        self.assertIn("off in this chat", result["done"])
        self.assertTrue(events[0]["watch"]["chat_off"] and watch.is_on(self.user))
        result, _ = watch.tool_set_watch(session, {"on": False, "scope": "everywhere"})
        self.assertFalse(watch.is_on(self.user))
        watch.tool_set_watch(session, {"on": True, "scope": "everywhere"})
        state = watch.page_state(self.user, self.chat_obj())
        self.assertEqual((state["on"], state["chat_off"]), (True, False))

    def test_rewrites_and_edits_teach_it_and_reach_the_reader(self):
        from mainapp.bulba import watch
        self.post({"action": "chat", "message": "Hi."})
        self.post({"action": "regenerate"})
        self.post({"action": "edit", "index": 2, "text": "A reply, trimmed."})
        signals = watch.chat_data(self.chat_obj())["signals"]
        self.assertEqual([s["type"] for s in signals], ["rewritten", "edited"])
        for i in range(4):
            self.post({"action": "chat", "message": f"Go on {i}."})
        self.post({"action": "watch"})
        prompt = self.reader_calls[-1]["messages"][1]["content"]
        self.assertIn("Edited a reply from “A reply.” to “A reply, trimmed.”", prompt)
        self.assertEqual(watch.chat_data(self.chat_obj())["signals"], [])

    def test_mute_dismiss_and_switches(self):
        from mainapp.bulba import watch
        self.post({"action": "chat", "message": "Hi."})
        chat = self.chat_obj()
        data = watch.chat_data(chat)
        data["checked"] = [1, 3, 5]
        data["log"] = [{"label": "detail_fixation", "quote": "q", "at": at, "cause": "model"} for at in (1, 3, 5)]
        note = watch.habits(data, [])[0]
        watch.save_chat_data(chat, data)
        resp = self.post({"action": "watch_note", "id": note["id"], "status": "muted"}).json()
        self.assertEqual(resp["watch"]["count"], 0)
        self.assertIn("detail_fixation", watch.user_data(self.user)["muted"])
        self.assertEqual(self.post({"action": "watch_note", "id": "nope", "status": "muted"}).status_code, 400)
        # the first-time note: keep it on, or off; and off just for this chat
        state = self.post({"action": "watch_settings", "keep_on": True, "chat_off": True}).json()["watch"]
        self.assertEqual((state["on"], state["intro"], state["chat_off"]), (True, False, True))
        msgs = self.saved_messages()
        self.assertFalse(watch.due(self.user, chat, msgs + [["assistant", "", "x", "", 1]] * 6))
        state = self.post({"action": "watch_settings", "keep_on": False}).json()["watch"]
        self.assertFalse(state["on"])

    def test_watch_off_means_no_reads(self):
        from mainapp.bulba import watch
        watch.set_on(self.user, False)
        dues = [self.post({"action": "chat", "message": f"Line {i}."}).json()["watch_due"] for i in range(6)]
        self.assertFalse(any(dues))
        self.post({"action": "regenerate"})
        self.assertEqual(watch.chat_data(self.chat_obj())["signals"], [])  # nothing collected while it's off
        self.assertEqual(watch.user_data(self.user)["pace"]["n"], 0)

    def test_reply_pace(self):
        from mainapp.bulba import watch
        self.post({"action": "chat", "message": "Hi."})
        chat = self.chat_obj()
        t = 1_000_000.0
        for i in range(watch.PACE_MIN):  # their usual: about 30 seconds for a reply like this
            watch.on_reply_done(self.user, chat, [("assistant", "", "word " * 40, "", 1)], now=t)
            t += 30 + (i % 3) * 5
            self.assertIsNone(watch.on_user_message(self.user, chat, "a short answer back", now=t))
        notes = []
        for _ in range(3):  # then four minutes, three times running
            watch.on_reply_done(self.user, chat, [("assistant", "", "word " * 40, "", 1)], now=t)
            t += 240
            notes.append(watch.on_user_message(self.user, chat, "a short answer back", now=t))
        self.assertEqual([n is not None for n in notes], [False, False, True])
        self.assertEqual(notes[-1]["kind"], "pace")
        # a break isn't slowness
        watch.on_reply_done(self.user, chat, [("assistant", "", "word " * 40, "", 1)], now=t)
        self.assertIsNone(watch.on_user_message(self.user, chat, "back", now=t + 3600))

    def test_extras_page_switch(self):
        from mainapp.bulba import watch
        resp = self.client.post(reverse("users:extras"), json.dumps({"watch": False}), content_type="application/json")
        self.assertFalse(resp.json()["state"]["watch"])
        self.assertFalse(watch.is_on(self.user))
        self.assertContains(self.client.get(reverse("users:extras")), "Penafora Watch")


class WatchNoteInBulbaTests(BulbaInChatTests):
    def test_opening_a_note_starts_bulba_on_it(self):
        from mainapp.bulba import watch
        self.make_chat()
        data = watch.chat_data(self.chat_obj)
        data["checked"] = [1, 3, 5]
        data["log"] = [{"label": "forced_callback", "quote": f"the voice he used on Stelios {at}", "at": at,
                        "cause": "model"} for at in (1, 3, 5)]
        note = watch.habits(data, [])[0]
        watch.save_chat_data(self.chat_obj, data)
        self.script = [("Look: three replies borrow voices from earlier scenes.", [])]
        resp = self.api(action="note", id=note["id"]).json()
        sent = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("Penafora Watch noticed a habit", sent)
        self.assertIn("the voice he used on Stelios", sent)
        self.assertEqual(resp["watch"]["count"], 0)  # opened
        self.assertEqual(resp["events"][0], {"type": "action", "text": f"Penafora Watch: {note['title']}"})
        self.assertEqual(self.api(action="note", id="nope").status_code, 400)


class WatchMemoryTests(TestCase):
    """What Penafora Watch learned, on the Extras page: reword, forget, un-mute."""

    def setUp(self):
        from mainapp.bulba import watch
        self.user = get_user_model().objects.create_user(username="m", password="pw12345!")
        self.client.force_login(self.user)
        mine = watch.user_data(self.user)
        mine["taste"] = ["Cuts long descriptions of rooms", "Keeps the banter"]
        mine["muted"] = ["detail_fixation"]
        watch.save_user_data(self.user, mine)

    def post(self, **body):
        return self.client.post(reverse("users:extras"), json.dumps({"action": "watch_memory", **body}),
                                content_type="application/json")

    def test_page_shows_it(self):
        state = self.client.get(reverse("users:extras")).context["extras_data"]["watch_memory"]
        self.assertEqual(state["taste"], ["Cuts long descriptions of rooms", "Keeps the banter"])
        self.assertEqual(state["muted"], [{"label": "detail_fixation", "title": "Lingering on small details"}])

    def test_reword_forget_unmute(self):
        from mainapp.bulba import watch
        mem = self.post(op="edit", old="Keeps the banter", new="Keeps the banter, not the speeches").json()["state"]["watch_memory"]
        self.assertEqual(mem["taste"][1], "Keeps the banter, not the speeches")
        self.post(op="forget", old="Cuts long descriptions of rooms")
        self.post(op="unmute", old="detail_fixation")
        mine = watch.user_data(self.user)
        self.assertEqual((mine["taste"], mine["muted"]), (["Keeps the banter, not the speeches"], []))
        # stale or empty changes are refused
        self.assertEqual(self.post(op="forget", old="Cuts long descriptions of rooms").status_code, 400)
        self.assertEqual(self.post(op="edit", old="Keeps the banter, not the speeches", new=" ").status_code, 400)
        self.assertEqual(self.post(op="nonsense").status_code, 400)


class NotebookPageTests(TestCase):
    """Penafora's notebook: what Watch looks for (switchable), their own, their taste, the all-time spend."""

    def setUp(self):
        from mainapp.bulba import watch
        self.user = get_user_model().objects.create_user(username="nb", password="pw12345!")
        self.client.force_login(self.user)
        mine = watch.user_data(self.user)
        mine["taste"] = ["Keeps the banter"]
        mine["fix"] = ["overexplaining"]
        watch.save_user_data(self.user, mine)

    def post(self, **body):
        return self.client.post(reverse("users:notebook"), json.dumps({"action": "watch_memory", **body}),
                                content_type="application/json")

    def test_page_shows_everything(self):
        from users.models import UsageRecord
        UsageRecord.objects.create(user=self.user, task="chat", model="m", cost=1.25)
        UsageRecord.objects.create(user=self.user, task="bulba", model="m", cost=0.5)
        resp = self.client.get(reverse("users:notebook"))
        self.assertEqual(resp.status_code, 200)
        state = resp.context["notebook_data"]
        self.assertEqual(state["spent"], 1.75)
        self.assertEqual(state["month"], 1.75)
        common = {h["label"]: h for h in state["common"]}
        self.assertTrue(common["overexplaining"]["on"] and common["overexplaining"]["fixing"])
        self.assertTrue(all(h["about"] for h in state["common"]))
        self.assertEqual(state["taste"], ["Keeps the banter"])
        self.assertContains(self.client.get(reverse("users:extras")), "Open Penafora's notebook")

    def test_switch_built_in_habits_and_model_habits(self):
        from mainapp.bulba import watch
        state = self.post(op="mute", old="overexplaining").json()["state"]
        off = next(h for h in state["common"] if h["label"] == "overexplaining")
        self.assertFalse(off["on"])
        self.assertNotIn("overexplaining", watch.user_data(self.user)["fix"])  # off: not looked for, not fixed
        self.post(op="unmute", old="overexplaining")
        self.assertNotIn("overexplaining", watch.user_data(self.user)["muted"])
        self.assertEqual(self.post(op="mute", old="other: made up").status_code, 400)
        self.post(op="model_off", old="Fourth-wall leaks")
        self.assertEqual(watch.user_data(self.user)["model_off"], ["Fourth-wall leaks"])
        self.post(op="model_on", old="Fourth-wall leaks")
        self.assertEqual(watch.user_data(self.user)["model_off"], [])

    def test_own_dislike_listed(self):
        state = self.post(op="add_dislike", name="smirking", about="Smirks in reply to everything.").json()["state"]
        self.assertEqual(state["own"], [{"label": "other: smirking", "title": "Smirking",
                                         "about": "Smirks in reply to everything."}])

    def test_model_habit_switched_off_leaves_the_reader_prompt(self):
        from unittest import mock
        from mainapp.bulba import watch
        mine = watch.user_data(self.user)
        mine["model_off"] = ["Fourth-wall leaks"]
        profile = {"style": {"watch_for": ["Fourth-wall leaks", "Spatial mistakes in physical scenes"]}}
        character = mock.Mock(description="", personality="")
        character.name = "C"
        with mock.patch("mainapp.model_profiles.for_model", return_value=profile), \
                mock.patch("mainapp.ai_client.resolve", return_value=(None, "xiaomi/mimo")):
            text = watch._prompt(self.user, character, [["assistant", 0, "Hi."]], [0],
                                 {"signals": []}, mine, False)[1]["content"]
        self.assertIn("Spatial mistakes", text)
        self.assertNotIn("Fourth-wall leaks", text)


class WatchInBulbaContextTests(BulbaInChatTests):
    def test_in_chat_bulba_sees_what_watch_learned(self):
        from mainapp.bulba import watch
        self.make_chat()
        mine = watch.user_data(self.user)
        mine["taste"], mine["muted"] = ["Cuts long descriptions of rooms"], ["detail_fixation"]
        watch.save_user_data(self.user, mine)
        data = watch.chat_data(self.chat_obj)
        data["checked"] = [1, 3, 5]
        data["log"] = [{"label": "overexplaining", "quote": "q", "at": at, "cause": "model"} for at in (1, 3, 5)]
        watch.habits(data, [])
        watch.save_chat_data(self.chat_obj, data)
        self.script = [("Okay.", [])]
        self.api(action="say", text="It's off")
        system = self.bulba_calls[-1]["messages"][0]["content"]
        self.assertIn("- Cuts long descriptions of rooms", system)
        self.assertIn("don't mind (don't treat as problems): Lingering on small details", system)
        self.assertIn("Explaining what you already got (3 of the last 3 replies)", system)
        # off means it isn't used
        watch.set_on(self.user, False)
        self.api(action="say", text="Still off")
        self.assertNotIn("### What Penafora Watch knows", self.bulba_calls[-1]["messages"][0]["content"])


class PolishLogicTests(SimpleTestCase):
    """Penafora's polish: which fixes survive the free checks."""

    TEXT = ('He looked up. His voice is the one he used on Stelios in the water. <font color="#9cf">"Sit."</font> '
            'You sit down, feeling nervous. [[extra 1]] The pen scratches on.')

    def test_good_fixes_apply_and_bad_ones_are_dropped(self):
        from mainapp.bulba import polish
        new, kept = polish.apply_fixes(self.TEXT, [
            {"habit": "Forced callbacks", "find": "His voice is the one he used on Stelios in the water.",
             "replace": "His voice goes flat."},
            {"habit": "Deciding things for your character", "find": "You sit down, feeling nervous. ", "replace": ""},
            {"habit": "x", "find": "Not in the reply at all.", "replace": "y"},
            {"habit": "x", "find": '<font color="#9cf">"Sit."</font>', "replace": '"Sit."'},  # loses the colour tag
            {"habit": "x", "find": "[[extra 1]] The pen", "replace": "The pen"},  # loses the story extra
        ])
        self.assertEqual(len(kept), 2)
        self.assertIn("His voice goes flat.", new)
        self.assertNotIn("feeling nervous", new)
        self.assertIn('<font color="#9cf">', new)
        self.assertIn("[[extra 1]]", new)

    def test_too_much_rewritten_keeps_the_original(self):
        from mainapp.bulba import polish
        text = "A sentence that goes on. " * 40
        new, kept = polish.apply_fixes(text, [{"habit": "x", "find": text.strip(), "replace": "Something else."}])
        self.assertEqual((new, kept), (text, []))

    def test_a_phrase_found_twice_is_ambiguous(self):
        from mainapp.bulba import polish
        text = "He nods. Then he nods. And the long scene goes on and on for a good while after that."
        self.assertEqual(polish.apply_fixes(text, [{"habit": "x", "find": "nods.", "replace": "shrugs."}])[1], [])


class PolishChatTests(WatchChatTests):
    """Penafora's polish in a chat, with a fake rewriter."""

    def setUp(self):
        super().setUp()
        self.polish_calls = []
        self.polish_answer = {"fixes": []}
        from mainapp.bulba import watch
        watch.save_user_data(self.user, {**watch.user_data(self.user), "fix_known": False})  # only what they approve
        from unittest import mock
        from mainapp.bulba import polish
        every = mock.patch.object(polish, "FULL_EVERY", 1)  # (these tests: every reply gets the full check)
        every.start()
        self.addCleanup(every.stop)

    def test_free_checks_decide_and_only_flagged_sentences_are_sent(self):
        from unittest import mock
        from mainapp.bulba import polish
        self.approve("quiet_menace")  # a habit code can spot
        with mock.patch.object(polish, "FULL_EVERY", 3):
            self.post({"action": "chat", "message": "Go on."})  # "A reply.": nothing to fix
            self.assertFalse(self.post({"action": "polish"}).json()["changed"])
            self.assertEqual(self.polish_calls, [])  # no call at all
            msgs = self.saved_messages()
            text = "The rain stops. He did not raise his voice. The street is empty."
            msgs[-1] = [msgs[-1][0], msgs[-1][1], text, *msgs[-1][3:]]
            self.assertTrue(polish.due(self.user, self.character.chats.first(), msgs))
            self.polish_answer = {"fixes": [{"find": "He did not raise his voice.", "replace": "He answered at once."}]}
            with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
                new, fixes = polish.polish(self.user, self.character, self.character.chats.first(), msgs, "A long summary.")
        self.assertEqual(new, "The rain stops. He answered at once. The street is empty.")
        sent = self.polish_calls[-1]["messages"][1]["content"]
        self.assertIn("He did not raise his voice.", sent)
        self.assertNotIn("The street is empty", sent)  # only the flagged sentence
        self.assertNotIn("A long summary", sent)

    def test_habits_code_cant_spot_get_a_full_check_every_third_reply(self):
        from unittest import mock
        from mainapp.bulba import polish
        msgs = [("assistant", "", "A.", "neutral", 1)]
        with mock.patch.object(polish, "FULL_EVERY", 3):
            self.assertEqual([polish.full_turn(msgs * n) for n in (1, 2, 3, 4, 5, 6)], [False, False, True, False, False, True])

    def test_known_slop_is_fixed_by_default(self):
        from mainapp.bulba import polish, watch
        from unittest import mock
        watch.save_user_data(self.user, {**watch.user_data(self.user), "fix_known": True})
        with mock.patch.object(polish, "model_habits", return_value=["Smirks in every reply"]):
            habits = polish.approved(self.user)
            self.assertIn("stock_reactions", habits)
            self.assertIn("vague_emotion", habits)
            self.assertIn(polish.MODEL_KNOWN, habits)
            prompt = polish._prompt(self.character, self.character.chats.first() or self.chat_for_test(),
                                    "Text.", [], "", habits)[1]["content"]
        self.assertIn("Known habits of this model: Smirks in every reply", prompt)
        self.assertIn("hands clenching and unclenching", prompt)
        watch.change_memory(self.user, "mute", "vague_emotion")  # "I don't mind this" still wins
        self.assertNotIn("vague_emotion", polish.approved(self.user))
        watch.change_memory(self.user, "fix_known", new=False)  # the Notebook switch
        self.assertNotIn("stock_reactions", polish.approved(self.user))
        self.assertEqual(watch.notebook(self.user)["fix_known"], False)

    def chat_for_test(self):
        from mainapp import chats
        return chats.create(self.character)

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        import json as json_mod
        from unittest import mock
        if json["messages"][0]["content"].startswith("# Penafora's polish"):
            self.polish_calls.append(json)
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": json_mod.dumps(self.polish_answer)}}],
                                      "usage": {"cost": 0.001}}
            return resp
        return super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)

    def approve(self, label="overexplaining"):
        from mainapp.bulba import watch
        self.post({"action": "chat", "message": "Hi."})
        chat = self.chat_obj()
        data = watch.chat_data(chat)
        data["checked"] = data["free_checked"] = [1, 3, 5]
        data["log"] = [{"label": label, "quote": "which meant he was sad" if label == "repeated_phrase" else f"which meant he was sad {at}", "at": at, "cause": "model"}
                       for at in (1, 3, 5)]
        note = watch.habits(data, [])[0]
        watch.save_chat_data(chat, data)
        resp = self.post({"action": "watch_note", "id": note["id"], "status": "fix"}).json()
        self.assertEqual(resp["watch"]["count"], 0)
        return note

    def test_fix_this_automatically_polishes_the_latest_reply_now(self):
        self.approve()
        self.polish_answer = {"fixes": [{"find": "A reply.", "replace": "A reply, shorter."}]}
        data = self.post({"action": "polish", "now": True}).json()
        self.assertTrue(data["changed"])
        self.assertEqual(data["reply"], "A reply, shorter.")
        # 🧹 again: another pass over the polished text, the earlier fixes and the model's original kept
        self.polish_answer = {"fixes": [{"find": "shorter.", "replace": "short."}]}
        data = self.post({"action": "polish", "now": True}).json()
        self.assertEqual(data["reply"], "A reply, short.")
        self.assertEqual((data["polish"]["count"], data["polish"]["original"]), (2, "A reply."))
        self.polish_answer = {"fixes": []}
        self.assertIn("nothing more to change", self.post({"action": "polish", "now": True}).json()["reason"])
        self.post({"action": "chat", "message": "More."})
        self.polish_answer = {"fixes": []}
        self.assertIn("nothing to change", self.post({"action": "polish", "now": True}).json()["reason"])

    def test_a_free_habit_not_in_the_latest_reply_is_explained(self):
        self.approve("repeated_phrase")
        data = self.post({"action": "polish", "now": True}).json()
        self.assertFalse(data["changed"])
        self.assertIn("doesn't have it", data["reason"])
        self.assertEqual(self.polish_calls, [])  # no paid call for that

    def test_nothing_happens_until_a_habit_is_approved(self):
        data = self.post({"action": "chat", "message": "Hi."}).json()
        self.assertFalse(data["polish_due"])
        self.assertEqual(self.post({"action": "polish"}).json()["changed"], False)
        self.assertEqual(self.polish_calls, [])

    def test_an_approved_habit_is_fixed_in_new_replies(self):
        from mainapp import chats
        from mainapp.bulba import watch
        self.approve()
        self.assertEqual(watch.user_data(self.user)["fix"], ["overexplaining"])
        self.assertTrue(self.post({"action": "chat", "message": "Go on."}).json()["polish_due"])
        self.polish_answer = {"fixes": [{"habit": "Explaining what you already got", "find": "A reply.",
                                         "replace": "A quieter reply."}]}
        data = self.post({"action": "polish"}).json()
        self.assertTrue(data["changed"])
        self.assertEqual(data["reply"], "A quieter reply.")
        self.assertEqual(data["polish"]["original"], "A reply.")
        sent = self.polish_calls[0]
        self.assertEqual(sent["model"], "xiaomi/mimo-v2.6-pro")  # Penafora's model by default
        self.assertIn("which meant he was sad", sent["messages"][1]["content"])  # real quotes from this chat
        self.assertNotIn("Go on.", sent["messages"][1]["content"])  # the summary, not the chat
        last = self.saved_messages()[-1]
        self.assertEqual(last[2], "A quieter reply.")
        self.assertEqual(chats.polish_of(tuple(last))["original"], "A reply.")
        # only once per text
        self.post({"action": "polish"})
        self.assertEqual(len(self.polish_calls), 1)
        # the page shows it after a reload
        self.assertContains(self.client.get(self.url), 'class="polish-line"')
        # undo
        index = len(self.saved_messages()) - 1
        self.assertEqual(self.post({"action": "polish_undo", "index": index}).json()["reply"], "A reply.")
        self.assertIsNone(chats.polish_of(tuple(self.saved_messages()[-1])))
        self.assertEqual(self.post({"action": "polish_undo", "index": index}).status_code, 400)

    def test_the_broom_polishes_an_older_reply_and_shows_while_fixing(self):
        from mainapp import chats
        self.post({"action": "chat", "message": "First."})
        page = self.client.get(self.url)
        self.assertContains(page, 'data-action="polish"')         # on the AI's replies (hidden until fixing)
        self.assertEqual(page.context["watch_data"]["fixing"], [])
        self.approve()
        self.assertEqual(self.post({"action": "watch_settings"}).json()["watch"]["fixing"],
                         ["Explaining what you already got"])
        self.polish_answer = {"fixes": [{"find": "A reply.", "replace": "A quieter reply."}]}
        data = self.post({"action": "polish", "now": True, "index": 2}).json()
        self.assertEqual((data["changed"], data["index"], data["reply"]), (True, 2, "A quieter reply."))
        self.assertEqual(chats.polish_of(tuple(self.saved_messages()[2]))["original"], "A reply.")
        self.assertIn("no reply to polish", self.post({"action": "polish", "now": True, "index": 1}).json()["reason"])

    def test_watch_judges_what_the_model_wrote_and_says_when_a_fixed_habit_persists(self):
        from mainapp import chats
        from mainapp.bulba import watch
        tic = "Something dry and private moved at the corner of his mouth."
        msgs = [("assistant", "", "Hello.", "", 1)]
        for n in range(3):
            original = f"Reply {n}. {tic}"
            polished = chats.with_polish(("assistant", "", original, "", 1), f"Reply {n}.",
                                         {"original": original, "fixes": [{"before": tic, "after": ""}]})
            msgs += [("user", "", f"Line {n}.", "", 1), polished]
        self.assertEqual(watch.model_text(msgs[-1]), f"Reply 2. {tic}")
        data = {"log": [], "checked": [], "free_checked": [], "notices": []}
        raised = []
        for k in range(3, len(msgs) + 1, 2):  # after each reply
            watch.free_checks(data, msgs[:k])
            raised += watch.habits(data, [], "Rose", fixing=["repeated_phrase"])
        self.assertEqual(len(raised), 1)
        self.assertTrue(raised[0]["persisting"])
        self.assertIn("still writes it", raised[0]["text"])
        self.assertIn("propose_preset_edit", watch.for_bulba(raised[0]))

    def polished_reply(self, approve=True):
        if approve:
            self.approve()
        self.post({"action": "chat", "message": "Go on."})
        self.polish_answer = {"fixes": [{"habit": "Explaining what you already got", "find": "A reply.",
                                         "replace": "A quieter reply."}]}
        self.assertTrue(self.post({"action": "polish"}).json()["changed"])
        return len(self.saved_messages()) - 1

    def test_turning_down_a_polish_asks_right_away_and_teaches_the_polisher(self):
        from mainapp import chats
        from mainapp.bulba import watch
        index = self.polished_reply()
        self.assertEqual(chats.polish_of(tuple(self.saved_messages()[index]))["habits"], ["overexplaining"])
        state = self.post({"action": "polish_undo", "index": index}).json()["watch"]
        note = state["notices"][0]
        self.assertEqual((note["kind"], note["index"]), ("polish", index))
        self.assertIn("put the original back", note["text"])
        self.assertIn("A reply. → A quieter reply.", note["quotes"][0])
        self.assertEqual(watch.user_data(self.user)["polish"]["rejected"], 1)
        # "Rewrite it again": from the original, with what they turned down shown as what not to do
        self.polish_answer = {"fixes": [{"find": "A reply.", "replace": "Fine."}]}
        data = self.post({"action": "polish", "now": True, "again": True, "index": index}).json()
        self.assertEqual(data["reply"], "Fine.")
        self.assertIn("turned down before", self.polish_calls[-1]["messages"][1]["content"])
        self.assertIn("A quieter reply.", self.polish_calls[-1]["messages"][1]["content"])
        # again on an already polished reply starts over from the model's text
        self.polish_answer = {"fixes": [{"find": "A reply.", "replace": "Still fine."}]}
        self.assertEqual(self.post({"action": "polish", "now": True, "again": True, "index": index}).json()["reply"],
                         "Still fine.")
        # "Stop fixing this"
        note = self.post({"action": "polish_feedback", "index": index, "verdict": "down"}).json()["watch"]["notices"][0]
        self.post({"action": "watch_note", "id": note["id"], "status": "stop_fix"})
        self.assertEqual(watch.user_data(self.user)["fix"], [])

    def test_editing_or_regenerating_a_polished_reply_asks_and_replying_counts_as_kept(self):
        from mainapp.bulba import watch
        index = self.polished_reply()
        edit = self.post({"action": "edit", "index": index, "text": "My own words."}).json()
        self.assertIn("changed the polished reply", edit["watch"]["notices"][0]["text"])
        index = self.polished_reply(approve=False)
        regen = self.post({"action": "regenerate"}).json()
        self.assertIn("asked for a new reply", regen["watch"]["notices"][0]["text"])
        self.post({"action": "watch_note", "id": regen["watch"]["notices"][0]["id"], "status": "dismissed"})
        self.polish_answer = {"fixes": [{"find": "A reply.", "replace": "A quieter reply."}]}
        self.post({"action": "polish"})
        self.post({"action": "chat", "message": "Nice."})
        self.post({"action": "chat", "message": "Again."})  # counted once per reply
        stats = watch.user_data(self.user)["polish"]
        self.assertEqual((stats["kept"], stats["rejected"]), (1, 2))
        # 👍 on a polished reply
        self.polish_answer = {"fixes": [{"find": "A reply.", "replace": "A quieter reply."}]}
        self.post({"action": "polish"})
        last = len(self.saved_messages()) - 1
        self.assertTrue(self.post({"action": "polish_feedback", "index": last, "verdict": "up"}).json()["success"])
        self.assertEqual(watch.user_data(self.user)["polish"]["liked"], 1)
        self.assertEqual(self.post({"action": "polish_feedback", "index": 0, "verdict": "up"}).status_code, 400)

    def test_regenerate_and_continue_are_polished_too(self):
        self.approve()
        self.post({"action": "chat", "message": "Go on."})
        self.assertTrue(self.post({"action": "regenerate"}).json()["polish_due"])
        calls = len(self.polish_calls)
        # Continue: only the new part is cleaned, right away; what they already read isn't polished again
        self.assertFalse(self.post({"action": "continue"}).json()["polish_due"])
        self.assertEqual(len(self.polish_calls), calls + 1)

    def test_their_chat_model_if_they_choose_it(self):
        self.approve()
        resp = self.client.post(reverse("users:extras"), json.dumps({"action": "watch_memory", "op": "fix_model",
                                                                     "new": "chat"}), content_type="application/json")
        self.assertEqual(resp.json()["state"]["watch_memory"]["fix_model"], "chat")
        self.post({"action": "chat", "message": "Go on."})
        self.post({"action": "polish"})
        self.assertEqual(self.polish_calls[-1]["model"], "test/model")
        # and it can be stopped
        self.client.post(reverse("users:extras"), json.dumps({"action": "watch_memory", "op": "stop_fix",
                                                              "old": "overexplaining"}), content_type="application/json")
        self.assertFalse(self.post({"action": "chat", "message": "More."}).json()["polish_due"])

    def test_free_habits_only_call_when_the_reply_has_them(self):
        from mainapp.bulba import polish, watch
        mine = watch.user_data(self.user)
        mine["fix"] = ["same_openings"]
        watch.save_user_data(self.user, mine)
        self.assertFalse(self.post({"action": "chat", "message": "Hi."}).json()["polish_due"])  # "A reply." is fine
        msgs = [("assistant", "", "x", "", 1), ("user", "", "y", "", 1), ("assistant", "", FEOFAN, "", 1)]
        self.assertTrue(polish.due(self.user, self.chat_obj(), msgs))
        watch.set_on(self.user, False)
        self.assertFalse(polish.due(self.user, self.chat_obj(), msgs))  # off means off


class PolishInBulbaTests(BulbaInChatTests):
    """Asking the in-chat Penafora to fix a message, or to fix a habit automatically."""

    def setUp(self):
        super().setUp()
        self.polish_answer = {"fixes": []}
        self.polish_calls = []

    def bulba_post(self, url, headers=None, json=None, timeout=None, **kw):
        import json as json_mod
        from unittest import mock
        if json["messages"][0]["content"].startswith("# Penafora's polish"):
            self.polish_calls.append(json)
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": json_mod.dumps(self.polish_answer)}}],
                                      "usage": {"cost": 0.001}}
            return resp
        return super().bulba_post(url, headers=headers, json=json, timeout=timeout, **kw)

    def test_fix_a_reply_on_request_and_apply_it(self):
        from mainapp import chats
        self.make_chat()
        before = chats.read(self.chat_obj)["messages"][-1][2]
        self.polish_answer = {"fixes": [{"habit": "fewer metaphors", "find": before, "replace": "Plainer."}]}
        self.script = [("Here it is.", [self.call("polish_message", habits=["fewer metaphors"])])]
        data = self.api(action="say", text="Too many metaphors in that one, fix it").json()
        proposal = data["state"]["proposals"][-1]
        self.assertEqual(proposal["kind"], "message_fix")
        self.assertIn("After: Plainer.", "\n".join(proposal["summary"]))
        self.assertIn("What they asked for: fewer metaphors", self.polish_calls[0]["messages"][1]["content"])
        self.assertEqual(chats.read(self.chat_obj)["messages"][-1][2], before)  # nothing changes before Apply
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        last = tuple(chats.read(self.chat_obj)["messages"][-1])
        self.assertEqual(last[2], "Plainer.")
        self.assertEqual(chats.polish_of(last)["original"], before)  # Show original / Undo fixes under it
        self.script = [("Back.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertEqual(chats.read(self.chat_obj)["messages"][-1][2], before)

    def test_nothing_to_fix_makes_no_proposal(self):
        self.make_chat()
        self.script = [("", [self.call("polish_message", habits=["overexplaining"])]), ("It's clean already.", [])]
        data = self.api(action="say", text="Fix it").json()
        self.assertFalse([p for p in data["state"]["proposals"] if p["kind"] == "message_fix"])

    def test_fix_a_habit_automatically_after_apply(self):
        from mainapp.bulba import watch
        self.make_chat()
        self.script = [("Want that gone for good?", [self.call("fix_automatically", habits=["forced_callback"])])]
        proposal = self.api(action="say", text="Always fix the callbacks").json()["state"]["proposals"][-1]
        self.assertEqual(proposal["kind"], "auto_fix")
        self.assertEqual(watch.user_data(self.user)["fix"], [])  # only after Apply
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        self.assertEqual(watch.user_data(self.user)["fix"], ["forced_callback"])
        self.script = [("Undone.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertEqual(watch.user_data(self.user)["fix"], [])


class PolishWriteMyMessageTests(PolishChatTests):
    def test_write_my_message_is_polished_too(self):
        from mainapp.bulba import watch
        self.post({"action": "chat", "message": "Hi."})
        mine = watch.user_data(self.user)
        mine["fix"] = ["overexplaining", "writing_for_user"]
        watch.save_user_data(self.user, mine)
        self.polish_answer = {"fixes": [{"habit": "x", "find": "A reply.", "replace": "A short line."}]}
        data = self.post({"action": "expand", "text": "I wave"}).json()
        self.assertEqual((data["text"], data["polished"]), ("A short line.", 1))
        prompt = self.polish_calls[-1]["messages"][1]["content"]
        self.assertIn("Their message", prompt)
        self.assertNotIn("Deciding things for your character", prompt)  # not a habit their own message can have


class DirectorNoteTests(WatchChatTests):
    """The director's note sent on its own, Penafora's two ideas, and the "Director mode?" note."""

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        import json as json_mod
        from unittest import mock
        if "two director's notes" in json["messages"][0]["content"]:
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": json_mod.dumps(
                {"logical": "Rose answers the knock.", "creative": "The lights go out across the street."})}}]}
            return resp
        return super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)

    def test_a_note_alone_moves_the_story_on(self):
        from mainapp import chats
        self.post({"action": "chat", "message": "Hi."})
        before = len(self.saved_messages())
        data = self.post({"action": "chat", "message": "", "guidance": "The storm reaches the harbour."}).json()
        self.assertEqual(data["directed"], "")  # the note is a message of its own now, not a line on the reply
        msgs = self.saved_messages()
        self.assertEqual(len(msgs), before + 2)
        self.assertTrue(chats.is_note(tuple(msgs[-2])))
        self.assertEqual(msgs[-2][2], "The storm reaches the harbour.")
        self.assertEqual(msgs[-1][0], "assistant")
        sent = json.dumps(self.sent[-1]["messages"])
        self.assertIn("The note: The storm reaches the harbour.", sent)
        self.assertEqual(sent.count("The storm reaches the harbour."), 1)  # the slot only, not also in the history
        self.assertContains(self.client.get(self.url), 'class="message user note"')
        # Regenerate keeps the note in mind
        self.post({"action": "regenerate"})
        self.assertIn("The note: The storm reaches the harbour.", json.dumps(self.sent[-1]["messages"]))
        # Later replies still see it, framed as a direction (not words said in the story)
        self.post({"action": "chat", "message": "We wait."})
        self.assertIn("[Director's note, outside the story", json.dumps(self.sent[-1]["messages"]))
        # Edited like any message
        self.post({"action": "edit", "index": before, "text": "The storm passes."})
        self.assertTrue(chats.is_note(tuple(self.saved_messages()[before])))
        self.assertEqual(self.saved_messages()[before][2], "The storm passes.")
        # nothing at all is still nothing
        count = len(self.saved_messages())
        self.post({"action": "chat", "message": "", "guidance": " "})
        self.assertEqual(len(self.saved_messages()), count)

    def test_a_note_with_a_message_follows_it_and_old_chats_regenerate_with_theirs(self):
        from mainapp import chats
        self.post({"action": "chat", "message": "I open the door.", "guidance": "Rose is hiding something."})
        msgs = self.saved_messages()
        self.assertEqual([m[2] for m in msgs[-3:-1]], ["I open the door.", "Rose is hiding something."])
        self.assertTrue(chats.is_note(tuple(msgs[-2])) and not chats.is_note(tuple(msgs[-3])))
        # A chat from before: the note lived on the reply; regenerate still uses it
        data = chats.read(self.character.chats.first())
        data["messages"] = [m for m in data["messages"] if not chats.is_note(tuple(m))]
        data["messages"][-1] = list(chats.with_directed(tuple(data["messages"][-1]), "An old note."))
        chats.write(self.character.chats.first(), data)
        reply = self.post({"action": "regenerate"}).json()
        self.assertIn("The note: An old note.", json.dumps(self.sent[-1]["messages"]))
        self.assertEqual(reply["directed"], "An old note.")

    def test_be_creative_gives_two_notes(self):
        self.post({"action": "chat", "message": "Hi."})
        data = self.post({"action": "note_ideas"}).json()
        self.assertEqual((data["logical"], data["creative"]),
                         ("Rose answers the knock.", "The lights go out across the street."))

    def test_be_creative_survives_an_empty_or_cut_off_answer(self):
        # A model that thinks first can use up the limit and send nothing; the retry has more room, no JSON mode
        from unittest import mock
        from mainapp import views
        answers = iter(["", '{"logical": "Rose answers the knock.", "creative": "The lights go o'])
        calls = []
        def fake_complete(user, task, messages, **params):
            calls.append(params)
            return next(answers)
        self.post({"action": "chat", "message": "Hi."})
        with mock.patch("mainapp.views.ai_client.complete", side_effect=fake_complete):
            data = self.post({"action": "note_ideas"}).json()
        self.assertEqual(data["logical"], "Rose answers the knock.")
        self.assertTrue(data["creative"].startswith("The lights go o"))
        self.assertEqual(calls[0]["max_tokens"], 1500)
        self.assertNotIn("response_format", calls[1])
        self.assertEqual(calls[1]["max_tokens"], 3000)
        self.assertEqual(views._note_fields("logical: He waits.\ncreative: A bell rings."),
                         {"logical": "He waits.", "creative": "A bell rings."})

    def test_the_reader_judges_whether_their_messages_are_directions(self):
        self.client.get(self.url)
        for i in range(4):
            self.post({"action": "chat", "message": f"Have Rose do thing {i}."})
        self.reader_answer = {"slips": [], "taste": [], "they_direct": True}
        data = self.post({"action": "watch"}).json()
        self.assertIn("they_direct", self.reader_calls[-1]["messages"][1]["content"])
        self.assertEqual(data["watch"]["notices"][0]["title"], "Director mode?")
        self.assertIn("read more like directions", data["watch"]["notices"][0]["text"])
        # once offered, it isn't asked again
        for i in range(5):
            self.post({"action": "chat", "message": f"More {i}."})
        self.post({"action": "watch"})
        self.assertNotIn("they_direct", self.reader_calls[-1]["messages"][1]["content"])

    def test_steering_offers_director_mode_once_and_switches_with_undo(self):
        from mainapp import presets as presets_mod
        from mainapp.bulba import control
        from mainapp.views import _appearance
        self.client.get(self.url)
        for guidance in ("The storm comes.", "She hides the key."):
            state = self.post({"action": "chat", "message": "Hi.", "guidance": guidance}).json()["watch"]
        self.assertEqual(state["count"], 0)  # two notes: not yet
        state = self.post({"action": "chat", "message": "", "guidance": "She lies about the key."}).json()["watch"]
        note = state["notices"][0]
        self.assertEqual(note["title"], "Director mode?")
        data = self.post({"action": "director_mode", "id": note["id"]}).json()
        mode = control.mode_of(presets_mod.normalize(presets_mod.get_active(self.user).data))
        self.assertEqual((mode, data["layout"]), ("director", "book"))
        self.post({"action": "director_mode", "id": note["id"], "undo": True})
        mode = control.mode_of(presets_mod.normalize(presets_mod.get_active(self.user).data))
        self.assertEqual((mode, _appearance(self.user)["layout"]), ("dont", "chat"))
        # once per chat
        for _ in range(3):
            state = self.post({"action": "chat", "message": "", "guidance": "More rain."}).json()["watch"]
        self.assertEqual(state["count"], 0)

    def test_director_mode_is_offered_once_even_when_a_read_overlaps(self):
        # The paid read loads the chat's notes, waits for the model, then saves: an offer made meanwhile (a note
        # sent while it ran) must not be offered again by the read
        from unittest import mock
        from mainapp import ai_client
        from mainapp.bulba import watch
        self.client.get(self.url)
        for i in range(4):
            self.post({"action": "chat", "message": f"Have Rose do thing {i}."})
        real = ai_client.complete

        def slow_read(user, task, messages, **params):
            if task == "watch":
                watch.offer_director_for_book(self.user, self.chat_obj())  # happens while the model thinks
                return json.dumps({"slips": [], "taste": [], "they_direct": True})
            return real(user, task, messages, **params)
        with mock.patch("mainapp.bulba.watch.ai_client.complete", side_effect=slow_read):
            data = self.post({"action": "watch"}).json()
        offers = [n for n in data["watch"]["notices"] if n["kind"] == "director"]
        self.assertEqual(len(offers), 1)
        self.assertIn("book layout", offers[0]["text"])  # the first one stays
        # and another chat with the same character doesn't ask again
        self.post({"action": "new_chat"})
        other = self.character.chats.order_by("-id").first()
        self.assertIsNone(watch.offer_director_for_book(self.user, other))

    def test_director_mode_frames_every_direction(self):
        from mainapp import presets as presets_mod
        from mainapp.bulba import control
        active = presets_mod.get_active(self.user)
        active.data = control.apply_to_preset(presets_mod.normalize(active.data), "director")
        active.save()
        self.user.persona_name = "Anya"
        self.user.save()
        self.post({"action": "chat", "message": "Feofan arrives with a letter."})
        self.post({"action": "chat", "message": "Anya reads it aloud."})
        sent = self.sent[-1]["messages"]
        self.assertTrue(sent[-1]["content"].startswith("[Direction from the director"))
        self.assertIn("Anya reads it aloud.", sent[-1]["content"])
        self.assertIn("Anya is yours to write", sent[-1]["content"])
        earlier = next(m for m in sent if "Feofan arrives" in m["content"])
        self.assertTrue(earlier["content"].startswith("[Direction] "))
        self.assertEqual(self.saved_messages()[-2][2], "Anya reads it aloud.")  # saved as they wrote it
        # Regenerate frames it the same way; a note sent alone carries the same instruction
        self.post({"action": "regenerate"})
        self.assertTrue(self.sent[-1]["messages"][-1]["content"].startswith("[Direction from the director"))
        self.post({"action": "chat", "message": "", "guidance": "The letter is forged."})
        self.assertIn("Anya is yours to write", json.dumps(self.sent[-1]["messages"]))
        # Not in director mode: nothing added
        active.data = control.apply_to_preset(presets_mod.normalize(active.data), "dont")
        active.save()
        self.post({"action": "chat", "message": "Hello.", "guidance": "Rain."})
        self.assertNotIn("[Direction", json.dumps(self.sent[-1]["messages"]))
        self.assertNotIn("yours to write", json.dumps(self.sent[-1]["messages"]))

    def test_the_book_layout_offers_director_mode(self):
        self.client.get(self.url)
        data = self.post({"action": "appearance", "layout": "book"}).json()
        self.assertEqual(data["watch"]["notices"][0]["title"], "Director mode?")
        self.assertIn("only the look", data["watch"]["notices"][0]["text"])

    def test_no_offer_when_already_directing(self):
        from mainapp import presets as presets_mod
        from mainapp.bulba import control
        active = presets_mod.get_active(self.user)
        active.data = control.apply_to_preset(presets_mod.normalize(active.data), "director")
        active.save()
        self.client.get(self.url)
        self.assertEqual(self.post({"action": "appearance", "layout": "book"}).json()["watch"]["count"], 0)


class TasteIntoPresetTests(BulbaInChatTests):
    """What Penafora Watch learned about their taste, put into the preset with Penafora."""

    def test_offer_after_three_lines_then_apply_marks_them(self):
        from mainapp.bulba import watch
        self.make_chat()
        data = watch.chat_data(self.chat_obj)
        mine = watch.user_data(self.user)
        mine["taste"] = ["Cuts long descriptions of rooms", "Keeps the banter", "Dislikes speeches"]
        note = watch.offer_taste(data, mine)
        watch.save_user_data(self.user, mine)
        watch.save_chat_data(self.chat_obj, data)
        self.assertEqual(note["kind"], "taste")
        self.assertIsNone(watch.offer_taste(watch.chat_data(self.chat_obj), watch.user_data(self.user)))  # once
        self.script = [("Here's the change.", [self.call(
            "propose_preset_edit", edits=[{"action": "add", "block": "Your taste",
                                           "content": "Keep room descriptions to a line. Keep the banter."}],
            from_taste=["Cuts long descriptions of rooms", "Keeps the banter", "Not a learned line"], why="Their taste")])]
        data = self.api(action="note", id=note["id"]).json()
        self.assertIn("Penafora Watch learned these", self.bulba_calls[-1]["messages"][-1]["content"])
        self.assertIn("their persona, never the preset", self.bulba_calls[-1]["messages"][-1]["content"])
        proposal = data["state"]["proposals"][-1]
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        self.assertEqual(watch.user_data(self.user)["taste_in_preset"], ["Cuts long descriptions of rooms", "Keeps the banter"])
        self.assertEqual(watch.memory(self.user)["taste_in_preset"], ["Cuts long descriptions of rooms", "Keeps the banter"])
        self.script = [("Undone.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertEqual(watch.user_data(self.user)["taste_in_preset"], [])

    def test_they_correct_the_lines_before_bulba_words_them(self):
        from mainapp.bulba import watch
        self.make_chat()
        data = watch.chat_data(self.chat_obj)
        mine = watch.user_data(self.user)
        mine["taste"] = ["Likes technical competence", "Engages with the clinical register", "Writes their character as composed"]
        note = watch.offer_taste(data, mine)
        watch.save_user_data(self.user, mine)
        watch.save_chat_data(self.chat_obj, data)
        resp = self.post({"action": "watch_taste", "id": note["id"], "lines": [
            {"old": "Likes technical competence", "new": "Likes technical competence, shown in small details"},
            {"old": "Engages with the clinical register", "new": ""},
            {"old": "Writes their character as composed", "new": "Writes their character as composed"}]}).json()
        self.assertTrue(resp["success"])
        self.assertEqual(watch.user_data(self.user)["taste"],
                         ["Likes technical competence, shown in small details", "Writes their character as composed"])
        saved = next(n for n in watch.chat_data(self.chat_obj)["notices"] if n["id"] == note["id"])
        self.assertEqual(saved["quotes"], ["Likes technical competence, shown in small details",
                                           "Writes their character as composed"])
        self.script = [("Here's the change.", [])]
        self.api(action="note", id=note["id"])
        sent = self.bulba_calls[-1]["messages"][-1]["content"]
        self.assertIn("shown in small details", sent)
        self.assertNotIn("clinical register", sent)
        everything_out = self.post({"action": "watch_taste", "id": note["id"], "lines": [
            {"old": q, "new": ""} for q in saved["quotes"]]})
        self.assertEqual(everything_out.status_code, 400)
        self.assertEqual(len(watch.user_data(self.user)["taste"]), 2)  # nothing was dropped

    def test_lines_already_in_the_preset_are_not_offered(self):
        from mainapp.bulba import watch
        self.make_chat()
        mine = watch.user_data(self.user)
        mine["taste"] = ["A", "B", "C"]
        mine["taste_in_preset"] = ["A"]
        self.assertIsNone(watch.offer_taste(watch.chat_data(self.chat_obj), mine))  # only two new
        mine["taste"].append("D")
        self.assertEqual(watch.offer_taste(watch.chat_data(self.chat_obj), mine)["quotes"], ["B", "C", "D"])


class BulbaMemoryAndRulesTests(BulbaInChatTests):
    """Penafora in a chat sees the chat's memory and can fix it; it reads and changes text rules."""

    def seed_memory(self):
        from mainapp import chats
        data = chats.read(self.chat_obj)
        data["summary_parts"] = [{"text": "Wren met Rose at the tower gate.", "from": 0, "to": 2}]
        data["summary"] = "Wren met Rose at the tower gate."
        data["context_guides"] = {"note": "It's summer."}
        chats.write(self.chat_obj, data)

    def test_bulba_sees_what_the_ai_saw_and_fixes_the_summary(self):
        from mainapp import chats
        self.make_chat()
        self.seed_memory()
        self.script = [("Found it.", [self.call("propose_memory_edit", summary_piece=0,
                                                text="Wren met Rose at the north gate, at night.", why="Wrong gate")])]
        data = self.api(action="say", text="It keeps saying tower gate").json()
        system = self.bulba_calls[-1]["messages"][0]["content"]
        self.assertIn("Story summary (1 piece", system)
        self.assertIn("Pinned note: It's summer.", system)
        proposal = data["state"]["proposals"][-1]
        self.assertEqual(proposal["kind"], "memory_edit")
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        saved = chats.read(self.chat_obj)
        self.assertEqual(saved["summary_parts"][0]["text"], "Wren met Rose at the north gate, at night.")
        self.assertEqual(saved["summary"], "Wren met Rose at the north gate, at night.")
        self.script = [("Undone.", [])]
        self.api(action="undo", id=proposal["id"])
        self.assertEqual(chats.read(self.chat_obj)["summary_parts"][0]["text"], "Wren met Rose at the tower gate.")

    def test_pinned_note_fix_and_the_pen_menu_panel(self):
        from mainapp import chats
        self.make_chat()
        self.seed_memory()
        self.script = [("Stale note.", [self.call("propose_memory_edit", pinned_note="It's winter now.", why="Time passed")])]
        pid = self.api(action="say", text="why is it summer").json()["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        self.assertEqual(chats.read(self.chat_obj)["context_guides"], {"note": "It's winter now."})
        saw = self.post({"action": "ai_saw"}).json()
        self.assertEqual(saw["pinned_note"], "It's winter now.")
        self.assertEqual(saw["summary"][0]["text"], "Wren met Rose at the tower gate.")

    def test_text_rules_in_the_preset_and_their_own_list(self):
        from mainapp import presets as presets_mod, regex_rules
        self.make_chat()
        self.script = [("", [self.call("read_text_rules")]),
                       ("This one removes the asterisks.", [self.call(
                           "propose_text_rules", scope="mine", why="They hate asterisks",
                           changes=[{"action": "add", "name": "No asterisks", "find": r"/\*/g", "replace": "",
                                     "placement": [2], "mode": "display"}])])]
        data = self.api(action="say", text="get rid of the asterisks").json()
        self.assertIn('"mine": []', self.bulba_calls[1]["messages"][-1]["content"])
        proposal = data["state"]["proposals"][-1]
        self.script = [("Done.", [])]
        self.api(action="apply", id=proposal["id"])
        rule = regex_rules.user_rules(self.user)[0]
        self.assertEqual((rule["name"], rule["mode"]), ("No asterisks", "display"))
        # switch it off in a second proposal, then undo that
        self.script = [("Off.", [self.call("propose_text_rules", scope="mine", why="x",
                                           changes=[{"action": "switch", "id": rule["id"], "enabled": False}])])]
        pid = self.api(action="say", text="turn it off").json()["state"]["proposals"][-1]["id"]
        self.script = [("Done.", [])]
        self.api(action="apply", id=pid)
        self.assertFalse(regex_rules.user_rules(self.user)[0]["enabled"])
        self.script = [("Back.", [])]
        self.api(action="undo", id=pid)
        self.assertTrue(regex_rules.user_rules(self.user)[0]["enabled"])
        # a broken pattern is refused before it becomes a proposal
        self.script = [("", [self.call("propose_text_rules", scope="preset", why="x",
                                       changes=[{"action": "add", "name": "Bad", "find": "/(/g"}])]), ("Hm.", [])]
        self.api(action="say", text="add a rule")
        self.assertIn("Can't run on the server", self.bulba_calls[-1]["messages"][-1]["content"])
        self.assertEqual(presets_mod.normalize(presets_mod.get_active(self.user).data)["regex"], [])


class CondensedMessageTests(ChatPromptTests):
    """One message condensed for the AI: the prompt gets the short version, the chat keeps the whole text."""

    def test_condense_edit_redo_undo(self):
        from mainapp import chats
        self.post({"action": "chat", "message": "A very long message about the tower, the gate, the rain."})
        data = self.post({"action": "condense", "index": 1}).json()  # written by the model
        self.assertEqual(data["condensed"], "A reply.")
        self.post({"action": "condense", "index": 1, "text": "Asked about the tower."})  # their own edit
        msgs = self.saved_messages()
        self.assertEqual(msgs[1][2], "A very long message about the tower, the gate, the rain.")  # the chat keeps it all
        self.assertEqual(chats.condensed_of(tuple(msgs[1])), "Asked about the tower.")
        self.post({"action": "chat", "message": "Next."})
        sent = json.dumps(self.sent[-1]["messages"])
        self.assertIn("Asked about the tower.", sent)
        self.assertNotIn("the gate, the rain", sent)
        self.assertContains(self.client.get(self.url), 'data-condensed="Asked about the tower."')
        self.post({"action": "condense_undo", "index": 1})
        self.post({"action": "chat", "message": "Again."})
        self.assertIn("the gate, the rain", json.dumps(self.sent[-1]["messages"]))

    def test_editing_the_message_drops_its_condensed_version(self):
        from mainapp import chats
        self.post({"action": "chat", "message": "Long one."})
        self.post({"action": "condense", "index": 1, "text": "Short."})
        self.post({"action": "edit", "index": 1, "text": "Rewritten by hand."})
        self.assertEqual(chats.condensed_of(tuple(self.saved_messages()[1])), "")
        self.assertEqual(self.post({"action": "condense", "index": 99}).status_code, 400)


class StoryKeeperAndContinuityTests(WatchChatTests):
    """The Watch read also catches contradictions and facts worth keeping (no extra call)."""

    def read_with(self, answer):
        for i in range(5):
            self.post({"action": "chat", "message": f"Line {i}."})
        self.reader_answer = {"slips": [], "taste": [], **answer}
        return self.post({"action": "watch"}).json()["watch"]

    def test_getting_the_past_wrong_is_a_note_and_a_habit(self):
        from mainapp.bulba import watch
        self.client.get(self.url)
        state = self.read_with({"past": [{"reply": 2, "quote": "You walked out on me twice",
                                          "actually": "she left once, after the fire (summary)"}]})
        note = state["notices"][0]
        self.assertEqual(note["title"], "A reply got the past wrong")
        self.assertIn("she left once, after the fire", note["text"])
        self.assertEqual(len(self.reader_calls), 1)  # the same read, no extra call
        log = watch.chat_data(self.chat_obj())["log"]
        self.assertEqual([e["label"] for e in log], ["misremembered_past"])  # counts toward a habit too
        self.assertIn("misremembered_past", watch.LABELS)

    def test_facts_pile_up_then_a_keeper_note(self):
        from mainapp.bulba import watch
        self.client.get(self.url)
        state = self.read_with({"keep": [{"fact": "Rose has a scar on her left hand.", "where": "card"}]})
        self.assertEqual(state["count"], 0)  # one fact: not yet
        state = self.read_with({"keep": [{"fact": "The north gate is sealed at night.", "where": "lore"},
                                         {"fact": "Rose has a scar on her left hand.", "where": "card"}]})  # one repeat
        note = state["notices"][0]
        self.assertEqual(note["title"], "Worth keeping?")
        self.assertEqual(len(note["quotes"]), 2)
        self.assertIn("for_bulba", dir(watch))
        data = watch.chat_data(self.chat_obj())
        keeper = next(n for n in data["notices"] if n["kind"] == "keeper")
        told = watch.for_bulba(keeper)
        self.assertIn("The north gate is sealed at night. (belongs in the lorebook)", told)
        self.assertIn("propose_card_edit", told)

    def test_the_reader_sees_what_is_established(self):
        from mainapp import chats
        self.client.get(self.url)
        chat = self.chat_obj()
        data = chats.read(chat)
        data["summary_parts"] = [{"text": "Rose lost her brother in the war.", "from": 0, "to": 1}]
        data["context_guides"] = {"note": "It's winter."}
        chats.write(chat, data)
        self.read_with({})
        prompt = self.reader_calls[-1]["messages"][1]["content"]
        self.assertIn("Rose lost her brother in the war.", prompt)
        self.assertIn("## Pinned note\n\nIt's winter.", prompt)


class SceneMusicTests(ChatPromptTests):
    """The music follows the scene: off by default; a tiny pick every few replies; only built-in tracks."""

    def setUp(self):
        super().setUp()
        self.pick = "2"

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        from unittest import mock
        if json["messages"][0]["content"].startswith("You pick background music"):
            self.all_calls.append(json)
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": self.pick}}]}
            return resp
        return super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)

    def music_calls(self):
        return [c for c in self.all_calls if c["messages"][0]["content"].startswith("You pick background music")]

    def test_off_by_default_then_picks_every_few_replies(self):
        from mainapp import media_library
        tracks = media_library.built_in("music")
        self.assertFalse(self.post({"action": "chat", "message": "Hi."}).json()["music_due"])
        self.assertTrue(self.post({"action": "music_follow", "on": True}).json()["on"])
        self.assertTrue(self.post({"action": "chat", "message": "Into the desert."}).json()["music_due"])  # first one at once
        data = self.post({"action": "scene_music"}).json()
        self.assertEqual(data["music"]["name"], tracks[1]["name"])
        self.assertIn(tracks[0]["name"], self.music_calls()[-1]["messages"][1]["content"])
        dues = [self.post({"action": "chat", "message": f"On {i}."}).json()["music_due"] for i in range(3)]
        self.assertEqual(dues, [False, False, True])
        self.assertIsNone(self.post({"action": "scene_music"}).json()["music"])  # same track: no switch
        self.assertContains(self.client.get(self.url), "window.MUSIC_FOLLOW = true")

    def test_zero_keeps_the_track(self):
        self.post({"action": "music_follow", "on": True})
        self.post({"action": "chat", "message": "Hi."})
        self.pick = "0"
        self.assertIsNone(self.post({"action": "scene_music"}).json()["music"])


class FreeRecallTests(SimpleTestCase):
    """Old messages that fell out of the context come back when the scene brings them up (no AI)."""

    def history(self, texts):
        return [{"role": "user" if i % 2 else "assistant", "content": t} for i, t in enumerate(texts)]

    def test_rare_words_bring_back_the_newest_few(self):
        filler = [f"Ordinary talk number {i} about the weather and dinner." for i in range(20)]
        texts = (["Rose hid the brass compass under the floorboard."] + filler[:5]
                 + ["The compass again: Rose swore it points to her brother."] + filler[5:10]
                 + ["Rose dropped the compass into the canal."] + filler[10:15]
                 + ["Rose mentioned the compass to the guard."] + filler[15:]
                 + ["Where did you put it?", "Rose thinks of the compass and the floorboard."])
        from mainapp import recall
        h = self.history(texts)
        dropped = len(h) - 6
        picked = recall.pick(h, dropped)
        self.assertLessEqual(len(picked), recall.LIMIT)
        self.assertEqual(picked, sorted(picked))
        self.assertEqual(picked, [6, 12, 18])  # five old messages match: only the newest three come back
        self.assertTrue(all("compass" in h[i]["content"] for i in picked))
        # one very rare word is enough on its own ("floorboard" is said only twice)
        self.assertEqual(recall.pick(self.history(["The floorboard creaked."] + filler + ["What about the floorboard?", "Hm."]), 15), [0])

    def test_a_word_said_all_the_time_counts_for_nothing(self):
        from mainapp import recall
        texts = [f"Snezhnaya again, line {i}, the Snezhnaya cold." for i in range(30)] + ["We are in Snezhnaya.", "Snezhnaya, yes."]
        self.assertEqual(recall.pick(self.history(texts), 25), [])

    def test_nothing_left_out_nothing_recalled(self):
        from mainapp import recall
        self.assertEqual(recall.pick(self.history(["a b c d"] * 10), 0), [])

    def test_assemble_with_recall_adds_them_under_the_summary(self):
        from mainapp import recall
        calls = []
        def fake_assemble(preset, slots, history, names, *a, **k):
            calls.append(slots)
            return {"dropped": len(history) - 3, "messages": []}
        h = self.history(["The silver locket was buried by the fountain."] + [f"Plain line {i} today." for i in range(12)]
                         + ["Remember the locket?", "The fountain, yes. The locket."])
        built, recalled = recall.assemble_with_recall(fake_assemble, {}, {"summary": "So far."}, h, {"user": "Wren", "char": "Rose"})
        self.assertEqual(len(calls), 2)
        self.assertIn("Earlier in the story", calls[1]["summary"])
        self.assertTrue(calls[1]["summary"].startswith("So far."))
        self.assertEqual(recalled[0]["who"], "Rose")


class StoryLogicTests(SimpleTestCase):
    """Story systems (mainapp/story.py): the app keeps the rules, the model only reports what a scene did."""

    def systems(self, **meter):
        from mainapp import story
        return story.normalize_systems([
            {"type": "meter", "id": "trust", "label": "Trust", "max": 10, "start": 2, "step": 1, "cooldown": 2, **meter},
            {"type": "clock", "start_day": 1, "start_time": "08:00"},
            {"type": "event", "id": "ball", "label": "The ball", "at_day": 1, "at_time": "09:00", "guidance": "Music starts."},
            {"type": "event", "id": "tithe", "label": "Tithe", "at_day": 2, "every_days": 1, "guidance": "Collectors come."},
            {"type": "event", "label": "Broken"},                                  # no guidance: dropped
            {"type": "table", "id": "mood", "label": "City mood", "entries": [{"text": "calm", "weight": 3},
                                                                               {"text": "riot", "weight": 1}]}])

    def kept(self, st, systems, messages, change=1, minutes=0, reply="He nods."):
        from mainapp import story
        story.stage(st, {"_story": {"meters": {"trust": {"change": change, "why": "kept his word"}},
                                    "elapsed_minutes": minutes}}, len(messages), reply)
        return story.commit(st, systems, messages)

    def test_normalize(self):
        from mainapp import story
        systems = self.systems()
        self.assertEqual([s["type"] for s in systems], ["meter", "clock", "event", "event", "table"])
        self.assertEqual(systems[1]["id"], "clock")
        self.assertIsNone(story.normalize_system({"type": "spell"}))
        self.assertEqual(story.normalize_system({"type": "meter", "min": 5, "max": 1, "start": 99})["max"], 6)

    def test_meters_step_cooldown_and_only_kept_scenes(self):
        from mainapp import story
        systems = self.systems()
        st = story.state_of({}, systems)
        msgs = [("assistant", "", "He nods.", "", 1)]
        self.assertEqual(st["values"]["trust"], 2)
        self.kept(st, systems, msgs)
        self.assertEqual(st["values"]["trust"], 3)
        notes = self.kept(st, systems, msgs)  # cooldown: held
        self.assertIn("held", notes[0])
        self.assertEqual(st["values"]["trust"], 3)
        self.kept(st, systems, msgs)
        self.kept(st, systems, msgs)  # two replies later it can move again
        self.assertEqual(st["values"]["trust"], 4)
        # The reply it read was swiped away: nothing happens
        self.kept(st, systems, [("assistant", "", "Another version.", "", 1)])
        self.kept(st, systems, [("assistant", "", "x", "", 1)], reply="He nods.")
        self.assertEqual(st["values"]["trust"], 4)
        # A change of 0 or a bad answer does nothing
        story.stage(st, {"_story": "nonsense"}, 1, "He nods.")
        self.assertEqual(story.commit(st, systems, msgs), [])

    def test_clock_events_drift_and_rewind(self):
        from mainapp import story
        systems = self.systems(baseline=2, drift_days=1, cooldown=0)
        st = story.state_of({}, systems)
        msgs = [("assistant", "", "He nods.", "", 1)]
        story.snapshot(st, 1)
        self.kept(st, systems, msgs, change=1, minutes=90)       # 09:30: the ball happens
        self.assertEqual(story.clock_text(st["minutes"]), "Day 1, 09:30")
        self.assertEqual([d["label"] for d in st["due"]], ["The ball"])
        self.assertIn("Happening now (The ball): Music starts.", story.format_for_prompt(systems, st))
        story.snapshot(st, 3)
        self.kept(st, systems, msgs, change=1, minutes=0)
        self.assertEqual(st["due"], [])                           # it went into the reply they kept
        self.assertEqual(st["values"]["trust"], 4)
        self.kept(st, systems, msgs, change=0, minutes=3 * story.DAY)  # three days pass: drifts back, tithe due
        self.assertEqual(st["values"]["trust"], 2)
        self.assertEqual([d["label"] for d in st["due"]], ["Tithe"])
        self.assertEqual(st["fired"]["tithe"], 3)
        self.assertEqual(story.upcoming(systems, st)[0]["label"], "Tithe")
        back = story.state_of(story.rewind(st, 2), systems)  # messages from the 3rd on deleted
        self.assertEqual((back["values"]["trust"], story.clock_text(back["minutes"])), (2, "Day 1, 08:00"))
        fresh = story.state_of(story.rewind(st, 0), systems)
        self.assertEqual(fresh["values"]["trust"], 2)

    def test_tables(self):
        import random
        from mainapp import game, story
        systems = self.systems()
        tool = story.table_tool(systems)
        self.assertEqual(tool["function"]["parameters"]["properties"]["table"]["enum"], ["mood"])
        counts = {"calm": 0, "riot": 0}
        rng = random.Random(4)
        for _ in range(400):
            counts[story.draw(systems, "mood", rng)["result"]] += 1
        self.assertGreater(counts["calm"], counts["riot"] * 2)
        state = game.empty_state()
        built = game.add_to_request({"messages": [{"role": "user", "content": "hi"}], "params": {}}, "off", state,
                                    {"user": "Anya", "char": "Rose"}, tables=story.of_type(systems, "table"))
        self.assertEqual(built["params"]["tools"][0]["function"]["name"], "draw_from_table")
        self.assertIn("Random tables", built["messages"][0]["content"])
        result, ops = game.run_tool(state, "draw_from_table", {"table": "mood"}, rng)
        self.assertIn(result["result"], counts)
        self.assertTrue(game.describe(ops[0]).startswith("🃏 City mood: "))
        self.assertIn("error", game.run_tool(state, "draw_from_table", {"table": "nope"})[0])


class StoryChatTests(ChatPromptTests):
    """Story systems in the chat: read by the tracker call, kept only once they reply, in the prompt.
    (It also runs ChatPromptTests' own tests with story systems set up.)"""

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        from unittest import mock
        if json["messages"][0]["content"].startswith("You keep the story-state trackers"):
            self.all_calls.append(json)
            resp = mock.Mock(status_code=200)
            resp.json.return_value = {"choices": [{"message": {"content": self.tracker_reply}}]}
            return resp
        return super().fake_post(url, headers, json, timeout)

    def setUp(self):
        super().setUp()
        self.character.tracker_config = {"trackers": {"world": {"on": True}}, "systems": [
            {"type": "meter", "id": "trust", "label": "Trust", "max": 10, "start": 2, "cooldown": 0},
            {"type": "clock", "start_time": "08:00"},
            {"type": "event", "id": "ball", "label": "The ball", "at_time": "09:00", "guidance": "Music starts."}]}
        self.character.save()
        self.tracker_reply = json.dumps({"_story": {"meters": {"trust": {"change": 1, "why": "he helped"}},
                                                    "elapsed_minutes": 90},
                                         "world": {"location": "Square", "time": "11:40 pm"}})

    def story(self):
        from mainapp import chats
        return chats.read(self.character.chats.first()).get("story") or {}

    def test_kept_scene_moves_meters_and_clock(self):
        reply = self.post({"action": "chat", "message": "I help him up."}).json()
        self.assertTrue(reply["trackers_due"])
        self.assertEqual(reply["story"]["meters"][0]["value"], 2)
        resp = self.post({"action": "update_trackers"}).json()
        self.assertTrue(resp["success"])
        self.assertIn("_story", self.all_calls[-1]["messages"][0]["content"])
        self.assertNotIn("_story", resp["state"]["values"])
        self.assertTrue(resp["story"]["pending"])
        self.assertEqual(resp["story"]["meters"][0]["value"], 2)  # not yet: they haven't kept the scene
        reply = self.post({"action": "chat", "message": "We walk on."}).json()
        self.assertEqual(reply["story"]["meters"][0]["value"], 3)
        self.assertEqual(reply["story"]["clock"], "Day 1, 09:30")
        self.assertTrue(any("Trust: 2 → 3" in n for n in reply["story_notes"]))
        world = self.post({"action": "update_trackers"}).json()["state"]["values"]["world"]
        self.assertEqual((world["location"], world["date"], world["time"]), ("Square", "Day 1", "09:30"))
        system_text = "\n".join(m["content"] for m in self.sent[-1]["messages"] if m["role"] == "system")
        self.assertIn("Trust: 3/10", system_text)
        self.assertIn("Happening now (The ball): Music starts.", system_text)
        # Deleting their message rewinds the story systems
        resp = self.post({"action": "delete", "index": 3}).json()
        self.assertEqual(resp["story"]["meters"][0]["value"], 2)
        self.assertEqual(self.story()["values"]["trust"], 2)

    def test_world_time_always_follows_the_story_clock(self):
        self.post({"action": "chat", "message": "I help him up."})
        # Even re-running only the World tracker, its "11:40 pm" loses to the story clock
        world = self.post({"action": "update_trackers", "only": ["world"]}).json()["state"]["values"]["world"]
        self.assertEqual((world["location"], world["date"], world["time"]), ("Square", "Day 1", "08:00"))
        # A chat saved before this was kept shows them in agreement on the page
        from mainapp import chats
        chat = self.character.chats.first()
        data = chats.read(chat)
        data["trackers"]["values"]["world"]["time"] = "11:40 pm"
        chats.write(chat, data)
        page = self.client.get(reverse("chat", args=[self.character.slug]))
        state = page.context["trackers_data"]["state"]["values"]["world"]
        self.assertEqual(state["time"], "08:00")

    def test_the_rail_switches_trackers_for_the_character(self):
        resp = self.post({"action": "toggle_tracker", "tracker": "relationships", "on": True}).json()
        self.assertTrue(resp["success"])
        self.assertTrue(resp["config"]["trackers"]["relationships"]["on"])
        self.assertIn("relationships", [s["id"] for s in resp["specs"]])
        self.character.refresh_from_db()
        self.assertTrue(self.character.tracker_config["trackers"]["relationships"]["on"])
        self.assertTrue(self.character.tracker_config["trackers"]["world"]["on"])  # the others stay as they were
        self.assertEqual(len(self.character.tracker_config["systems"]), 3)        # and so do the story systems
        self.post({"action": "toggle_tracker", "tracker": "world", "on": False})
        self.character.refresh_from_db()
        self.assertFalse(self.character.tracker_config["trackers"]["world"]["on"])
        # Switched off, the tracker call no longer asks for it
        self.post({"action": "chat", "message": "Hi"})
        self.post({"action": "update_trackers"})
        self.assertNotIn('"world"', self.all_calls[-1]["messages"][0]["content"])
        self.assertEqual(self.post({"action": "toggle_tracker", "tracker": "nope", "on": True}).status_code, 400)

    def test_story_systems_alone_use_the_tracker_call(self):
        self.character.tracker_config = {**self.character.tracker_config, "trackers": {"world": {"on": False}}}
        self.character.save()
        self.assertTrue(self.post({"action": "chat", "message": "Hi"}).json()["trackers_due"])
        self.assertTrue(self.post({"action": "update_trackers"}).json()["success"])

    def test_edited_reply_never_counts(self):
        self.post({"action": "chat", "message": "I help him up."})
        self.post({"action": "update_trackers"})
        self.post({"action": "edit", "index": 2, "text": "He refuses my hand."})
        reply = self.post({"action": "chat", "message": "Fine."}).json()
        self.assertEqual(reply["story"]["meters"][0]["value"], 2)
        self.assertEqual(reply["story"]["clock"], "Day 1, 08:00")

    def test_setup_page_keeps_systems(self):
        url = reverse("tracker_setup", args=[self.character.slug])
        config = self.client.post(url, json.dumps({"trackers": {"stats": {"on": True}}}),
                                  content_type="application/json").json()["config"]
        self.assertEqual([s["type"] for s in config["systems"]], ["meter", "clock", "event"])

    def test_setup_page_edits_systems(self):
        url = reverse("tracker_setup", args=[self.character.slug])
        save = lambda systems: self.client.post(url, json.dumps({"trackers": {}, "systems": systems}),
                                                content_type="application/json")
        page = self.client.get(url).content.decode()
        self.assertIn("Story systems", page)
        # What the page sends: times in minutes, as the saved config has them
        resp = save([{"type": "clock", "start_day": 2, "start_time": 19 * 60 + 30},
                     {"type": "event", "label": "Gala", "at_day": 3, "at_time": 20 * 60, "guidance": "It begins."},
                     {"type": "meter", "label": "Warmth", "min": 0, "max": 5, "start": 1, "baseline": None}])
        systems = resp.json()["config"]["systems"]
        self.assertEqual((systems[0]["start_day"], systems[0]["start_time"]), (2, 19 * 60 + 30))
        self.assertEqual(systems[1]["at_time"], 20 * 60)
        self.assertIsNone(systems[2]["baseline"])
        self.assertEqual(save(systems).json()["config"]["systems"], systems)  # saving again changes nothing
        self.assertEqual(save([systems[1]]).status_code, 400)                # an event without a clock
        self.assertEqual(save([{"type": "table", "label": "Mood", "entries": [{"text": ""}]}]).status_code, 400)
        self.assertEqual(save([]).json()["config"]["systems"], [])


class WatchMarkupTests(SimpleTestCase):
    def test_a_found_phrase_is_shown_as_written(self):
        from mainapp.bulba import watch
        tagged = ['<font color=#b22222>"Mudra {0}."</font> He looks at the sea.'.format(w) for w in ("one", "two", "six", "ten")]
        msgs = [("assistant", "", t, "", 1) for t in tagged]
        data = {"log": [], "free_checked": [], "notices": []}
        watch.free_checks(data, msgs)
        entry = [e for e in data["log"] if e["quote"].startswith("font color b22222")][-1]  # still found
        self.assertEqual(entry["shown"], '<font color=#b22222>"Mudra ten."</font>')
        data["checked"], data["free_checked"] = [], [0, 1, 2, 3]  # as if each reply had been checked in turn
        note = watch.habits(data, [])[0]
        self.assertTrue(any(q.startswith('<font color=#b22222>"Mudra') for q in note["quotes"]))
        self.assertEqual(watch.raw_snippet("Nothing here.", "font color b22222 mu"), "")


class QuickSetupBesideBulbaTests(BulbaTests):
    """Quick setup shows what's set now (Penafora changes things beside it), and its Basics."""

    def post_quick(self, **data):
        return self.client.post(reverse("quick_setup"), json.dumps(data), content_type="application/json")

    def test_status_and_basics(self):
        from mainapp import presets, translation
        from mainapp.lorebook import save_worldbook
        from mainapp.models import Character, Worldbook
        wb = Worldbook.objects.create(title="Bridge", slug="bridge-q", author=self.user)
        save_worldbook(wb, {"title": "Bridge", "entries": [{"keys": ["bridge"], "content": "Fog."}]})
        Character.objects.create(name="Lucien", slug="lucien-q", author=self.user, worldbook=wb,
                                 theme={"skin": "parchment"})
        s = self.client.get(reverse("quick_setup") + "?status=1&character=lucien-q").json()
        self.assertEqual(s["worldbook"], "“Bridge” (1 entries)")
        self.assertIn("Parchment", s["look"])
        self.assertEqual([c["name"] for c in s["characters"]], ["Lucien"])
        page = self.client.get(reverse("quick_setup") + "?character=lucien-q")
        self.assertContains(page, 'id="qLanguage"')
        self.assertContains(page, "“Bridge” (1 entries)")
        self.post_quick(pov="second", tense="present", format="bogus", display_language="uk")
        self.user.refresh_from_db()
        self.assertEqual(self.user.display_language, "uk")
        basics = next(b for b in presets.normalize(presets.get_active(self.user).data)["blocks"] if b["name"] == "Basics")
        self.assertIn("second person", basics["content"])
        self.assertIn("present tense", basics["content"])
        self.post_quick(pov="", tense="past")  # changed again: the same block, not a second one
        blocks = [b for b in presets.normalize(presets.get_active(self.user).data)["blocks"] if b["name"] == "Basics"]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["content"], "Write in past tense.")

    def test_bulba_beside_it_opens_links_in_the_whole_window(self):
        page = self.client.get(reverse("bulba") + "?embed=1")
        self.assertContains(page, '<base target="_top">')
        self.assertNotContains(self.client.get(reverse("bulba")), '<base target="_top">')


class HelpAndToursTests(BulbaTests):
    """The guided tours' way into Penafora, "What's this?", and the app map Penafora explains from."""

    def explain(self, **body):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            return self.client.post(reverse("bulba_explain"), json.dumps(body), content_type="application/json")

    def test_the_tour_picks_the_quick_setup(self):
        resp = self.client.get(reverse("bulba") + "?route=fast")
        self.assertRedirects(resp, reverse("quick_setup"), fetch_redirect_response=False)
        page = self.client.get(reverse("quick_setup"))
        self.assertContains(page, "How roleplay works here")
        self.assertEqual(len(page.context["ready"]), 4)  # the model's tested writing styles
        self.assertContains(page, "Let Penafora do it", count=6)
        self.assertNotContains(page, ">None<")
        self.assertContains(self.client.get(reverse("bulba")), "Switch to the quick setup")  # halfway, too
        self.assertContains(self.client.get(reverse("bulba") + "?embed=1"), "helping with your setup")
        self.assertEqual(self.bulba_calls, [])  # no AI needed

    def test_quick_setup_saves_everything(self):
        from mainapp import presets as presets_mod
        from mainapp.models import Character
        ready = self.client.get(reverse("quick_setup")).context["ready"]
        Character.objects.create(name="Mira", slug="mira-quick", author=self.user)
        resp = self.client.post(reverse("quick_setup"), json.dumps({
            "starter": ready[0]["id"], "chat_context": 64000, "persona_name": "Wren",
            "persona_description": "A field medic.", "character": "mira-quick"}), content_type="application/json").json()
        self.assertEqual(resp["url"], reverse("chat", args=["mira-quick"]))
        self.user.refresh_from_db()
        self.assertEqual((self.user.persona_name, self.user.persona_description), ("Wren", "A field medic."))
        active = presets_mod.normalize(presets_mod.get_active(self.user).data)
        self.assertEqual(active["extras"]["starter"]["id"], ready[0]["id"])
        self.assertEqual(active["samplers"]["context_size"]["value"], 64000)
        count = presets_mod.Preset.objects.filter(user=self.user).count() if hasattr(presets_mod, "Preset") else None
        from mainapp.models import Preset
        before = Preset.objects.filter(user=self.user).count()
        self.client.post(reverse("quick_setup"), json.dumps({"starter": ready[0]["id"]}), content_type="application/json")
        self.assertEqual(Preset.objects.filter(user=self.user).count(), before)  # saving again makes no new preset
        bad = self.client.post(reverse("quick_setup"), json.dumps({"starter": "nonsense"}), content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        no_char = self.client.post(reverse("quick_setup"), json.dumps({}), content_type="application/json").json()
        self.assertIsNone(no_char["url"])

    def test_a_character_made_from_quick_setup_comes_back(self):
        resp = self.client.post(reverse("add_character") + "?next=quick", {"name": "Tov", "description": "x"})
        if resp.status_code == 302:
            self.assertTrue(resp["Location"].startswith(reverse("quick_setup") + "?character="))

    def test_the_tour_picks_the_full_setup(self):
        data = self.client.get(reverse("bulba") + "?route=full").context["bulba_data"]
        self.assertEqual(data["events"][1], {"type": "action", "text": "Full setup"})
        self.assertEqual(data["state"]["stage"], "extras")
        self.assertEqual(len(self.client.get(reverse("bulba") + "?route=nonsense").context["bulba_data"]["events"]),
                         len(data["events"]))

    def test_whats_this_answers_in_their_language_from_the_app_map(self):
        resp = self.explain(lang="uk", page="/main/presets/", page_title="Presets", tag="button",
                            label="Preview", heading="Your presets", question="")
        self.assertEqual(resp.json(), {"text": "Sample number 1."})
        sent = self.sample_calls[0]
        self.assertEqual(sent["model"], "xiaomi/mimo-v2.6-pro")  # Penafora's model, not the chat model
        self.assertIn("Answer in Ukrainian.", sent["messages"][0]["content"])
        self.assertIn("The app, page by page", sent["messages"][0]["content"])
        self.assertIn("'Preview'", sent["messages"][1]["content"])
        self.assertIn("Section: Your presets", sent["messages"][1]["content"])
        self.assertNotIn("sk-or-secret", json.dumps(sent))

    def test_whats_this_passes_their_question_and_the_known_help(self):
        self.explain(lang="en", label="🪶 Penafora", known="The setup quill.", question="Does it cost money?")
        user = self.sample_calls[0]["messages"][1]["content"]
        self.assertIn("Their question: Does it cost money?", user)
        self.assertIn("The app's own short help for it: The setup quill.", user)
        self.assertIn("Answer in English.", self.sample_calls[0]["messages"][0]["content"])

    def test_whats_this_needs_a_key_and_a_proper_request(self):
        self.assertEqual(self.client.get(reverse("bulba_explain")).status_code, 405)
        self.assertEqual(self.explain().status_code, 200)
        bad = self.client.post(reverse("bulba_explain"), "[1, 2]", content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.main.delete()
        resp = self.explain(label="Presets")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("OpenRouter or NanoGPT key", resp.json()["error"])

    def test_every_page_has_the_help_button_and_the_tour(self):
        for name in ("home", "presets", "bulba", "users:extras", "users:profile"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertIn('class="na-help-btn"', html, name)
            self.assertIn("js/tour.js", html, name)
            self.assertIn(reverse("bulba_explain"), html, name)

    def test_busy_pages_start_their_own_tour(self):
        from mainapp.models import Character
        character = Character.objects.create(author=self.user, name="Rose", slug="rose-tour", description="A florist.")
        for url, tour in ((reverse("users:extras"), "extras"), (reverse("presets"), "presets"),
                          (reverse("character", kwargs={"slug": character.slug}), "character"),
                          (reverse("add_character"), "character"),
                          (reverse("tracker_setup", kwargs={"slug": character.slug}), "trackers"),
                          (reverse("bulba"), "bulba"),
                          (reverse("worldbook_detail", kwargs={"slug": Worldbook.objects.create(
                              title="Lore", slug="lore-tour", author=self.user).slug}), "worldbook")):
            html = self.client.get(url).content.decode()
            self.assertIn("window.NA_PAGE_TOUR = {name: '%s', auto: true" % tour, html, url)

    def test_bulba_knows_the_app_map_in_setup_and_in_chats(self):
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        self.assertIn("The app, page by page", agent.system_prompt(session))
        self.assertIn('"What is this?"', agent.system_prompt(session))


class BulbaInChatKnowsTheAppTests(BulbaInChatTests):
    def test_bulba_in_a_chat_reads_the_app_map(self):
        from mainapp.bulba import doctor
        from mainapp.views import _bulba_chat_session
        self.make_chat()
        prompt = doctor.system_prompt(_bulba_chat_session(self.user, self.chat_obj))
        self.assertIn("The app, page by page", prompt)
        self.assertIn('"What is this?"', prompt)


class BasicsAndStoryFormTests(BulbaTests):
    """The basics form's new questions (2026-10-30 rules), and the story form's tracker chips."""

    def test_the_full_setup_writes_the_basics_block_like_quick_setup(self):
        from mainapp import basics
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        note = agent.apply_basics(session, {"pov": "third", "tense": "past", "interior": "enter",
                                            "genres": ["romance"], "keep_out": "gore", "pacing": "any"})
        self.assertIn("Basics block itself", note)
        self.assertEqual(agent.form_basics(session), {"pov": "third", "tense": "past", "interior": "enter",
                                                      "genres": ["romance"], "keep_out": "gore"})
        preset = agent.build_preset({"starter": "opus-experience-drama", "taste": "",
                                     "basics": agent.form_basics(session)})
        self.assertEqual(basics.read(preset), agent.form_basics(session))

    def test_initiative_invention_and_inner_thoughts_become_preferences(self):
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        note = agent.apply_basics(session, {"pacing": "slow", "initiative": "drive", "invention": "canon",
                                            "interior": "observe"})
        texts = [p["interpretation"] for p in session.preferences]
        self.assertTrue(any("start events and complications on their own" in t for t in texts))
        self.assertTrue(any("Leave gaps open rather than inventing" in t for t in texts))
        self.assertTrue(any("leave motives and feelings for the reader" in t for t in texts))
        self.assertIn("Who moves the story:", note)
        agent.apply_basics(session, {"initiative": "any"})
        self.assertEqual(len(session.preferences), len(texts))  # "no preference" records nothing
        agent.apply_basics(session, {"interior": "enter"})  # thoughts in their own words: marked for the chat
        self.assertTrue(any("<thought>" in p["interpretation"] for p in session.preferences))

    def make_character(self):
        from mainapp.models import BulbaSession, Character
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        character = Character.objects.create(author=self.user, name="Rose", slug="rose-form", description="A florist.")
        session.proposals.append({"id": "c1", "kind": "character", "status": "applied", "title": "Rose",
                                  "summary": [], "payload": {}, "result": {"slug": character.slug}})
        session.stage = "story"
        session.save()
        return session, character

    def test_story_form_trackers_are_pre_ticked_and_applied_with_undo(self):
        from mainapp.bulba import actions, agent
        session, character = self.make_character()
        result, events = agent.tool_show_extras_form(session, {"trackers": ["world", "relationships", "secrets"]})
        form = events[0]
        self.assertEqual(form["character"], "Rose")
        self.assertEqual(form["values"]["trackers"], ["world", "relationships", "secrets"])
        self.assertNotIn("custom", [t["id"] for t in form["trackers"]])
        session.events.append(form)
        session.save()
        self.script = [("Done.", [])]
        resp = self.api(action="extras_form", part="story",
                        answers={"game": "off", "story_extras": [], "ideas": False, "trackers": ["world", "secrets"]})
        self.assertEqual(resp.status_code, 200)
        from mainapp import trackers
        character.refresh_from_db()
        on = {t for t, c in trackers.normalize_config(character.tracker_config)["trackers"].items() if c["on"]}
        self.assertEqual(on, {"world", "secrets"})
        session.refresh_from_db()
        tracker_card = next(p for p in session.proposals if p["kind"] == "trackers")
        self.assertEqual(tracker_card["status"], "applied")
        actions.undo(session, tracker_card["id"])
        character.refresh_from_db()
        self.assertFalse(trackers.normalize_config(character.tracker_config)["trackers"]["secrets"]["on"])

    def test_story_form_without_a_character_has_no_trackers_row(self):
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        form = agent.tool_show_extras_form(session, {"trackers": ["world"]})[1][0]
        self.assertNotIn("trackers", form)

    def test_story_form_ticks_the_ideas_button_and_leaves_app_kept_trackers_to_extras(self):
        from mainapp import trackers
        from mainapp.bulba import agent
        session, character = self.make_character()
        form = agent.tool_show_extras_form(session, {"trackers": ["world", "milestones"]})[1][0]
        self.assertTrue(form["values"]["ideas"])  # on unless Penafora says otherwise
        ids = [t["id"] for t in form["trackers"]]
        self.assertNotIn("milestones", ids)  # these come with their story extras
        self.assertNotIn("scrapbook", ids)
        self.assertEqual(form["values"]["trackers"], ["world"])
        self.assertFalse(agent.tool_show_extras_form(session, {"ideas": False})[1][0]["values"]["ideas"])
        # sending the form never switches Milestones off behind their back
        config = trackers.normalize_config(character.tracker_config)
        config["trackers"]["milestones"]["on"] = True
        character.tracker_config = config
        character.save()
        made = agent.form_trackers(session, {"trackers": ["world"]})
        if made:
            card = next(p for p in session.proposals if p["id"] == made[0])
            self.assertNotIn("milestones", " ".join(card["summary"]).lower())

    def test_beside_the_quick_form_bulba_keeps_it_short(self):
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        self.assertNotIn("Beside the Quick setup form", agent.system_prompt(session))
        session.beside_quick = True
        self.assertIn("Save and start chatting", agent.system_prompt(session))


class MemoryAndCostTests(BulbaTests):
    """Penafora's setup form: the chat's memory (context size) with cost estimates from OpenRouter's prices."""

    PRICES = {"data": [{"id": "anthropic/claude-opus-5.5", "pricing": {"prompt": "0.000005", "completion": "0.000025"}},
                       {"id": "deepseek/deepseek-v4-flash", "pricing": {"prompt": "0.0000001", "completion": "0.0000004"}},
                       {"id": "broken", "pricing": {"prompt": "n/a"}}]}

    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        cache.clear()

    def prices(self, ok=True):
        from unittest import mock
        resp = mock.Mock(status_code=200)
        resp.json.return_value = self.PRICES
        resp.raise_for_status = mock.Mock() if ok else mock.Mock(side_effect=__import__("requests").HTTPError("503"))
        return mock.patch("mainapp.pricing.requests.get", return_value=resp)

    def test_prices_come_from_openrouter_and_are_cached(self):
        from mainapp import pricing
        with self.prices() as get:
            self.assertEqual(pricing.per_token("anthropic/claude-opus-5.5"), (0.000005, 0.000025))
            self.assertIsNone(pricing.per_token("broken"))
            pricing.per_token("deepseek/deepseek-v4-flash")
        self.assertEqual(get.call_count, 1)

    def test_no_price_list_means_no_estimate(self):
        from mainapp import pricing
        with self.prices(ok=False):
            self.assertIsNone(pricing.per_token("anthropic/claude-opus-5.5"))

    def test_setup_form_carries_the_memory_slider_and_prices(self):
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        with self.prices():
            event = agent.extras_form_event(session, "setup")
        self.assertEqual(event["window"]["max"], 1000000)            # Opus 5.5's window
        self.assertEqual(event["values"]["chat_context"], event["window"]["value"])
        self.assertEqual(event["prices"]["chat"], [0.000005, 0.000025])

    def test_chosen_memory_sets_the_preset_and_later_starters_and_undoes(self):
        from mainapp import ai_client, presets, samplers, starters
        from mainapp.bulba import actions, agent
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        before = samplers.normalize(presets.get_active(self.user).data.get("samplers"))["context_size"]
        payload, summary = agent.form_payload("setup", {"chat_context": 64000})
        self.assertEqual(payload, {"chat_context": 64000})
        self.assertIn("Chat memory: about 64,000 tokens", summary)
        p = agent._proposal(session, "extras", "Extras", summary, payload)
        actions.apply(session, p["id"])
        self.assertEqual(ai_client.get_task_setting(self.user, "chat").context, 64000)
        size = samplers.normalize(presets.get_active(self.user).data.get("samplers"))["context_size"]
        self.assertEqual(size, {"on": True, "value": 64000})
        actions.undo(session, p["id"])
        self.assertIsNone(ai_client.get_task_setting(self.user, "chat").context)
        self.assertEqual(samplers.normalize(presets.get_active(self.user).data.get("samplers"))["context_size"], before)
        # Chosen again, a ready setup made later keeps it instead of its own 48k
        actions.apply(session, agent._proposal(session, "extras", "Extras", summary, payload)["id"])
        obj = starters.apply(self.user, "opus-back-and-forth")
        self.assertEqual(samplers.normalize(obj.data["samplers"])["context_size"], {"on": True, "value": 64000})

    def test_jobs_default_to_128k_when_nothing_is_set(self):
        from mainapp import presets, samplers
        preset = presets.get_active(self.user)
        current = samplers.normalize(preset.data.get("samplers"))
        current["context_size"] = {"on": False, "value": 32000}
        preset.data = {**preset.data, "samplers": current}
        preset.save()
        self.assertEqual(samplers.job_window(self.user, "summary"), 128000 - 8192)

    def test_every_model_knows_its_window(self):
        from mainapp import model_profiles
        windows = {p["id"]: p["limits"]["context"] for p in model_profiles.all_profiles()}
        self.assertEqual(len(windows), 12)
        self.assertTrue(all(w >= 1000000 for w in windows.values()), windows)
        self.assertEqual(windows["mimo-v2-6-pro"], 1050000)


@override_settings(MEDIA_ROOT="/tmp/narrative-test-media")
class SecurityTests(TestCase):
    """Sign-up emails, encrypted API keys and the login limit (31 October 2026)."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def register(self, username, email):
        return self.client_class().post(reverse("users:register"), {
            "username": username, "email": email, "password1": "Lantern-Quay-81", "password2": "Lantern-Quay-81"})

    def test_email_is_required_and_unique_whatever_the_case(self):
        self.assertEqual(self.register("a1", "Mira@Example.com").status_code, 302)
        self.assertEqual(get_user_model().objects.get(username="a1").email, "mira@example.com")
        dup = self.register("a2", "MIRA@example.com")
        self.assertIn("already exists", str(dup.context["form"].errors["email"]))
        empty = self.register("a3", "")
        self.assertIn("required", str(empty.context["form"].errors["email"]))
        self.assertEqual(self.register("a4", "other@example.com").status_code, 302)  # nothing left over blocks others

    def test_profile_cannot_take_someone_elses_email(self):
        from users.forms import ProfileUserForm
        get_user_model().objects.create_user("owner", "taken@example.com", "pw12345!xyz")
        me = get_user_model().objects.create_user("me", "me@example.com", "pw12345!xyz")
        form = ProfileUserForm(data={"username": "me", "email": "Taken@Example.com"}, instance=me)
        self.assertFalse(form.is_valid())
        form = ProfileUserForm(data={"username": "me", "email": "ME@example.com"}, instance=me)
        self.assertTrue(form.is_valid(), form.errors)  # their own address, any case

    def test_api_keys_are_encrypted_in_the_database(self):
        from django.db import connection
        from users.models import ApiConfig, ConnectionProfile
        user = get_user_model().objects.create_user("k", "k@example.com", "pw12345!xyz")
        ConnectionProfile.objects.create(user=user, name="Main", api_key="sk-or-v1-secret-1234", model="m")
        ApiConfig.objects.create(user=user, eleven_key="eleven-secret")
        with connection.cursor() as c:
            c.execute("SELECT api_key FROM users_connectionprofile")
            raw = c.fetchone()[0]
            c.execute("SELECT eleven_key FROM users_apiconfig")
            raw_eleven = c.fetchone()[0]
        self.assertTrue(raw.startswith("enc1:") and "secret" not in raw)
        self.assertTrue(raw_eleven.startswith("enc1:") and "secret" not in raw_eleven)
        profile = ConnectionProfile.objects.get(user=user)
        self.assertEqual((profile.api_key, profile.key_hint), ("sk-or-v1-secret-1234", "…1234"))

    def test_old_plain_keys_still_read_and_a_changed_secret_reads_as_empty(self):
        from users import secret_fields
        self.assertEqual(secret_fields.decrypt("sk-or-plain"), "sk-or-plain")
        stored = secret_fields.encrypt("sk-or-v1-abc")
        with self.settings(SECRET_KEY="a-different-secret-key"):
            self.assertEqual(secret_fields.decrypt(stored), "")
        self.assertEqual(secret_fields.decrypt(stored), "sk-or-v1-abc")

    def test_too_many_wrong_passwords_lock_the_login(self):
        get_user_model().objects.create_user("lock", "lock@example.com", "Right-Pass-123")
        url = reverse("users:login")
        for _ in range(10):
            self.client.post(url, {"username": "lock", "password": "wrong"})
        page = self.client.post(url, {"username": "lock", "password": "Right-Pass-123"})
        self.assertContains(page, "Too many wrong passwords")
        self.assertNotIn("_auth_user_id", self.client.session)
        from django.core.cache import cache
        cache.clear()  # the lock has passed
        page = self.client.post(url, {"username": "lock", "password": "Right-Pass-123"})
        self.assertEqual(page.status_code, 302)

    def test_a_right_password_resets_the_count(self):
        from django.core.cache import cache
        get_user_model().objects.create_user("ok", "ok@example.com", "Right-Pass-123")
        url = reverse("users:login")
        for _ in range(5):
            self.client.post(url, {"username": "ok", "password": "wrong"})
        self.client.post(url, {"username": "ok", "password": "Right-Pass-123"})
        self.assertIsNone(cache.get("login-fail:user:ok"))


    def test_admin_is_off_and_its_login_form_has_the_lock(self):
        self.assertEqual(self.client.get("/admin/").status_code, 404)
        from django.contrib.admin.forms import AdminAuthenticationForm
        from users.forms import AdminLoginForm, LoginLock
        self.assertTrue(issubclass(AdminLoginForm, LoginLock) and issubclass(AdminLoginForm, AdminAuthenticationForm))


class EditableTextProposalTests(SimpleTestCase):
    """Penafora's text cards can be edited by hand: a memory fix and a fixed message too."""

    def session(self, *proposals):
        return types.SimpleNamespace(proposals=list(proposals))

    def test_memory_and_message_fix_are_editable(self):
        from mainapp.bulba import editing
        memory = {"id": "m", "kind": "memory_edit", "status": "pending", "title": "Story summary, piece 1",
                  "summary": ["Before:", "Old.", "After:", "Penafora's.", "Why:", "wrong name"],
                  "payload": {"what": "summary", "piece": 0, "before": "Old.", "text": "Penafora's."}}
        fix = {"id": "f", "kind": "message_fix", "status": "pending", "title": "Fixed reply (1 change)",
               "summary": ["Fix:", "  Before: a", "  After: b"],
               "payload": {"chat_id": 1, "index": 3, "original": "a", "text": "b", "fixes": []}}
        session = self.session(memory, fix)
        self.assertEqual([f["path"] for f in editing.fields(memory)], ["text"])
        p, changed = editing.edit(session, "m", {"text": "Mine."})
        self.assertEqual((p["payload"]["text"], p["summary"][3], p["summary"][-1]), ("Mine.", "Mine.", "wrong name"))
        p, _ = editing.edit(session, "f", {"text": "My version."})
        self.assertEqual(p["summary"], ["Your edited version:", "My version."])
        with self.assertRaises(ValueError):
            editing.edit(session, "f", {"text": "  "})
        pinned = {"id": "p", "kind": "memory_edit", "status": "pending", "title": "Pinned note",
                  "summary": ["Before:", "x", "After:", "y"], "payload": {"what": "pinned", "before": "x", "text": "y"}}
        p, _ = editing.edit(self.session(pinned), "p", {"text": ""})  # an empty pinned note removes it
        self.assertEqual(p["summary"][3], "(none)")


@override_settings(MEDIA_ROOT="/tmp/narrative-test-media-restore")
class RestoreBackupTests(TransactionTestCase):
    """restore_backup puts a downloaded backup back (outside a test transaction, as on the server)."""

    def test_backup_download(self):
        import io, os, shutil, zipfile
        from unittest import mock
        shutil.rmtree("/tmp/narrative-test-media-restore", ignore_errors=True)
        os.makedirs("/tmp/narrative-test-media-restore/backgrounds")
        with open("/tmp/narrative-test-media-restore/backgrounds/a.png", "wb") as f:
            f.write(b"png")
        get_user_model().objects.create_user("reader", "reader@example.com", "pw12345!xyz")
        self.client.login(username="reader", password="pw12345!xyz")
        url = reverse("users:stats") + "?format=backup"
        self.assertEqual(self.client.get(url).status_code, 404)  # not for everyone
        with mock.patch.dict(os.environ, {"STATS_USERS": "reader"}):
            self.assertContains(self.client.get(reverse("users:stats")), "Download backup")
            resp = self.client.get(url)
        self.assertEqual(resp["Content-Type"], "application/zip")
        raw = b"".join(resp.streaming_content)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertIn("db.sqlite3", z.namelist())
            self.assertIn("media/backgrounds/a.png", z.namelist())

    def test_restore_round_trip(self):
        import io, os, shutil
        from django.core.management import call_command
        from users import backup
        shutil.rmtree("/tmp/narrative-test-media-restore", ignore_errors=True)
        os.makedirs("/tmp/narrative-test-media-restore/backgrounds")
        with open("/tmp/narrative-test-media-restore/backgrounds/a.png", "wb") as f:
            f.write(b"png")
        get_user_model().objects.create_user("before", "before@example.com", "pw12345!xyz")
        handle, _ = backup.make_zip()
        path = "/tmp/narrative-test-restore.zip"
        with open(path, "wb") as f:
            f.write(handle.read())
        handle.close()
        get_user_model().objects.create_user("after", "after@example.com", "pw12345!xyz")
        os.remove("/tmp/narrative-test-media-restore/backgrounds/a.png")
        call_command("restore_backup", path, yes=True, stdout=io.StringIO())
        self.assertFalse(get_user_model().objects.filter(username="after").exists())
        self.assertTrue(get_user_model().objects.filter(username="before").exists())
        self.assertTrue(os.path.exists("/tmp/narrative-test-media-restore/backgrounds/a.png"))
        os.remove(path)


class LoginAndProfileFieldsTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = get_user_model().objects.create_user("Leonardo", "leo@example.com", "Right-Pass-123")

    def test_login_with_email_or_login(self):
        url = reverse("users:login")
        self.assertContains(self.client.get(url), "Login or email")
        self.assertEqual(self.client.post(url, {"username": "LEO@example.com", "password": "Right-Pass-123"}).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.post(url, {"username": "Leonardo", "password": "Right-Pass-123"}).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.post(url, {"username": "leo@example.com", "password": "nope"}).status_code, 200)

    def test_profile_and_signup_without_persona_or_last_name(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("users:profile"))
        self.assertContains(page, "Login")
        self.assertContains(page, "Date of birth")
        for gone in ("Last name", "Persona name", "Persona description", "Username"):
            self.assertNotContains(page, gone)
        self.assertContains(page, "You in stories")  # the persona Penafora makes can be edited here
        self.client.logout()
        page = self.client.get(reverse("users:register"))
        self.assertNotContains(page, "Persona")
        self.assertNotContains(page, "Last name")


    def test_edit_the_persona_on_the_profile(self):
        self.user.persona_name, self.user.persona_description = "Wren", "A field medic."  # as Penafora leaves it
        self.user.save()
        self.client.force_login(self.user)
        page = self.client.get(reverse("users:profile"))
        self.assertContains(page, 'value="Wren"')
        self.assertContains(page, "A field medic.")
        form = {"first_name": "", "date_birth": "", "username": self.user.username, "email": self.user.email,
                "persona_name": "Wren Vale", "persona_description": "  A medic who asks one question too many. "}
        self.client.post(reverse("users:profile"), form)
        self.user.refresh_from_db()
        self.assertEqual((self.user.persona_name, self.user.persona_description),
                         ("Wren Vale", "A medic who asks one question too many."))
        self.client.post(reverse("users:profile"), {**form, "persona_name": "", "persona_description": ""})
        self.user.refresh_from_db()
        self.assertEqual((self.user.persona_name, self.user.persona_description), ("", ""))


class ForgotPasswordTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = get_user_model().objects.create_user("forgetful", "Forget@Example.com", "Old-Pass-123")

    def ask(self, email, sent):
        import os
        from unittest import mock

        def brevo(url, json=None, headers=None, timeout=None):
            sent.append(json)
            return mock.Mock(status_code=201, text="")
        with mock.patch.dict(os.environ, {"BREVO_API_KEY": "k", "BREVO_SENDER_EMAIL": "app@example.com"}), \
                mock.patch("users.verification.requests.post", side_effect=brevo):
            return self.client.post(reverse("users:forgot"), {"email": email})

    def test_reset_by_email_link(self):
        import re
        from django.core.cache import cache
        self.assertContains(self.client.get(reverse("users:login")), reverse("users:forgot"))
        sent = []
        page = self.ask("forget@example.com", sent)  # any letter case
        self.assertContains(page, "a link to set a new password is on its way")
        self.assertEqual(sent[0]["to"][0]["email"].lower(), "forget@example.com")
        link = re.search(r"http://testserver(/users/reset/[^\s\"<]+)", sent[0]["textContent"]).group(1)
        # An unknown email gets the same page and no email
        other = []
        self.assertContains(self.ask("nobody@example.com", other), "a link to set a new password is on its way")
        self.assertEqual(other, [])
        # The link: a new password, the login lock lifted, and the link used up
        cache.set("login-fail:user:forgetful", 99, 600)
        self.assertContains(self.client.get(link), "Set a new password")
        page = self.client.post(link, {"new_password1": "Brand-New-Pass-456", "new_password2": "Brand-New-Pass-456"})
        self.assertContains(page, "Password changed")
        self.assertIsNone(cache.get("login-fail:user:forgetful"))
        self.assertTrue(self.client.login(username="forgetful", password="Brand-New-Pass-456"))
        self.client.logout()
        self.assertContains(self.client.get(link), "doesn")  # used once already
        self.assertContains(self.client.get("/users/reset/xx/yy/"), "doesn")

    def test_mismatched_passwords_and_no_email_setup(self):
        import re
        sent = []
        self.ask("forget@example.com", sent)
        link = re.search(r"http://testserver(/users/reset/[^\s\"<]+)", sent[0]["textContent"]).group(1)
        page = self.client.post(link, {"new_password1": "Brand-New-Pass-456", "new_password2": "different-789X"})
        self.assertNotContains(page, "Password changed")
        self.assertTrue(get_user_model().objects.get(username="forgetful").check_password("Old-Pass-123"))
        page = self.client.post(reverse("users:forgot"), {"email": "forget@example.com"})  # no Brevo variables
        self.assertContains(page, "set up on this server")

    def test_one_email_per_two_minutes(self):
        sent = []
        self.ask("forget@example.com", sent)
        self.ask("forget@example.com", sent)
        self.assertEqual(len(sent), 1)


@override_settings(MEDIA_ROOT="/tmp/narrative-test-media-delete")
class DeleteAccountTests(TestCase):
    def setUp(self):
        import os, shutil
        from django.core.files.base import ContentFile
        from mainapp.models import Character, Worldbook, Preset
        shutil.rmtree("/tmp/narrative-test-media-delete", ignore_errors=True)
        self.user = get_user_model().objects.create_user("gone", "gone@example.com", "Right-Pass-123")
        self.other = get_user_model().objects.create_user("stays", "stays@example.com", "Right-Pass-123")
        self.char = Character.objects.create(name="Mine", slug="mine-del", author=self.user)
        self.char.photo_neutral.save("mine.png", ContentFile(b"png"), save=True)
        self.theirs = Character.objects.create(name="Theirs", slug="theirs-del", author=self.other)
        Worldbook.objects.create(title="Book", slug="book-del", author=self.user)
        Preset.objects.create(user=self.user, name="P", data={})
        self.photo = self.char.photo_neutral.path
        self.upload_dir = os.path.join("/tmp/narrative-test-media-delete", "backgrounds", "custom", f"u{self.user.id}")
        os.makedirs(self.upload_dir)
        open(os.path.join(self.upload_dir, "room.png"), "wb").close()
        self.client.force_login(self.user)

    def test_needs_password_and_confirmation(self):
        url = reverse("users:delete_account")
        self.assertContains(self.client.get(reverse("users:profile")), url)
        self.assertContains(self.client.post(url, {"password": "wrong", "confirm": "on"}), "Wrong password")
        self.assertContains(self.client.post(url, {"password": "Right-Pass-123"}), "Tick the box")
        self.assertTrue(get_user_model().objects.filter(username="gone").exists())

    def test_deletes_everything_of_theirs_and_nothing_else(self):
        import os
        from mainapp.models import Character, Worldbook, Preset
        page = self.client.post(reverse("users:delete_account"), {"password": "Right-Pass-123", "confirm": "on"})
        self.assertContains(page, "Your account is deleted")
        self.assertFalse(get_user_model().objects.filter(username="gone").exists())
        self.assertFalse(Character.objects.filter(slug="mine-del").exists())
        self.assertFalse(Worldbook.objects.filter(slug="book-del").exists())
        self.assertFalse(Preset.objects.filter(name="P").exists())
        self.assertFalse(os.path.exists(self.photo))
        self.assertFalse(os.path.exists(self.upload_dir))
        self.assertTrue(Character.objects.filter(slug="theirs-del").exists())
        self.assertNotIn("_auth_user_id", self.client.session)


    def test_delete_one_character(self):
        import os
        from mainapp.models import Character, Chat, Worldbook
        book = Worldbook.objects.get(slug="book-del")
        self.char.worldbook = book
        self.char.save()
        Chat.objects.create(character=self.char, title="One")
        url = reverse("character_delete", args=["mine-del"])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(reverse("character_delete", args=["theirs-del"])).status_code, 404)
        self.assertContains(self.client.get(reverse("characters_list")), url)
        self.assertContains(self.client.get(reverse("character", args=["mine-del"])), 'id="deleteCharacterBtn"')
        data = self.client.post(url).json()
        self.assertEqual((data["success"], data["url"]), (True, reverse("characters_list")))
        self.assertFalse(Character.objects.filter(slug="mine-del").exists())
        self.assertFalse(Chat.objects.filter(title="One").exists())
        self.assertFalse(os.path.exists(self.photo))
        self.assertTrue(Worldbook.objects.filter(slug="book-del").exists())  # the worldbook stays
        self.assertTrue(Character.objects.filter(slug="theirs-del").exists())


@override_settings(MEDIA_ROOT="/tmp/narrative-test-media")
class UsageTests(TestCase):
    """Activity recording and the usage report (users/activity.py, users/usage.py)."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = get_user_model().objects.create_user("reader", "reader@example.com", "pw12345!xyz")
        self.client.force_login(self.user)

    def test_pages_and_actions_are_recorded_but_not_polls_or_strangers(self):
        from users.models import Activity
        self.client.get(reverse("home"))
        self.client.get(reverse("bulba_api"))  # a JSON poll: not a visit
        self.client.post(reverse("users:extras"), json.dumps({"sprites": True}), content_type="application/json")
        self.client.post(reverse("users:extras"), json.dumps({"sprites": False}), content_type="application/json")
        kinds = list(Activity.objects.filter(user=self.user).values_list("kind", "path"))
        self.assertEqual(kinds, [("page", "/"), ("action", "/users/extras/")])  # one action a minute
        self.client.logout()
        self.client.get(reverse("users:login"))
        self.assertEqual(Activity.objects.count(), 2)

    def test_report_counts_sessions_people_and_leaves_out_demo_and_staff(self):
        from datetime import timedelta
        from django.utils import timezone
        from users import usage
        from users.models import Activity, UsageRecord
        demo = get_user_model().objects.create_user("demo", "d@example.com", "pw12345!xyz")
        staff = get_user_model().objects.create_user("boss", "b@example.com", "pw12345!xyz", is_staff=True)
        start = (timezone.now() - timedelta(days=2)).replace(hour=9, minute=0)  # same day whatever the clock says
        for minutes in (0, 10, 25, 120, 130):  # two sessions: 25 minutes, then (95 min later) 10 minutes
            a = Activity.objects.create(user=self.user, kind="page", path="/")
            Activity.objects.filter(pk=a.pk).update(at=start + timedelta(minutes=minutes))
        a = Activity.objects.create(user=self.user, kind="page", path="/")  # and another day
        for u in (demo, staff):
            Activity.objects.create(user=u, kind="page", path="/")
        UsageRecord.objects.create(user=self.user, task="chat", model="m", cost=0.25)
        data = usage.report()
        self.assertEqual([r["username"] for r in data["users"]], ["reader"])
        row = data["users"][0]
        self.assertEqual((row["sessions"], row["active_days"], row["spend"]), (3, 2, 0.25))
        self.assertEqual(row["minutes"], 25 + 10 + 1)
        s = data["summary"]
        self.assertEqual((s["accounts"], s["active_users"], s["returning_users"], s["sessions"]), (1, 1, 1, 3))
        self.assertEqual(len(usage.report(exclude=(), include_staff=True)["users"]), 3)
        self.assertIn("reader", usage.csv_text(data))

    def test_report_shows_what_the_checkers_cost_per_100_replies(self):
        from users import usage
        from users.models import UsageRecord
        for _ in range(4):
            UsageRecord.objects.create(user=self.user, task="chat", model="m", cost=0.01)
        UsageRecord.objects.create(user=self.user, task="watch", model="m", cost=0.02)
        for _ in range(2):
            UsageRecord.objects.create(user=self.user, task="polish", model="m", cost=0.01)
        s = usage.report()["summary"]
        self.assertEqual((s["watch_cost_per_100_replies"], s["polish_cost_per_100_replies"],
                          s["polish_calls_per_100_replies"]), (0.5, 0.5, 50.0))

    def test_slips_per_100_replies_by_model(self):
        from mainapp.models import Character
        from mainapp import chats
        from users import usage
        rose = Character.objects.create(name="Rose", slug="rose-q", author=self.user, initial_message="Hi.")
        chat = chats.current(rose)
        chat.watch = {"quality": [{"model": "x/mimo", "replies": 6, "slips": 3}, {"model": "x/mimo", "replies": 4, "slips": 1},
                                  {"model": "g/flash", "replies": 5, "slips": 0}]}
        chat.save()
        self.assertEqual(usage.slips_by_model([self.user.id]), {"x/mimo": (40.0, 10), "g/flash": (0.0, 5)})
        s = usage.report()["summary"]
        self.assertEqual(s["slips_per_100:x/mimo"], "40.0 (10 replies read)")
        self.assertEqual(usage.label("slips_per_100:x/mimo"), "Watch: slips per 100 replies, x/mimo")

    def test_report_counts_bulbas_changes_and_messages(self):
        from mainapp.models import BulbaSession
        from users import usage
        BulbaSession.objects.create(user=self.user, target_model="x", mode="chat",
            events=[{"type": "user", "text": "too long"}, {"type": "assistant", "text": "ok"}, {"type": "user", "text": "yes"},
                    {"type": "action", "text": "card uploaded"}],
            proposals=[{"id": "a", "status": "applied"}, {"id": "b", "status": "undone"}, {"id": "c", "status": "pending"}])
        s = usage.report()["summary"]
        self.assertEqual((s["bulba_changes_accepted"], s["bulba_changes_proposed"], s["messages_to_bulba"]), (1, 3, 2))

    def test_director_notes_count_new_and_old_kind(self):
        from mainapp import chats
        from mainapp.models import Character, Chat
        from users import usage
        character = Character.objects.create(name="C", slug="c-usage", author=self.user)
        chat = Chat.objects.create(character=character)
        chats.write(chat, {"messages": [
            ("assistant", 0, "Hello.", "neutral", 0),
            ("user", 0, "Hi!", "neutral", 0),
            chats.as_note(("user", 0, "Make it rain.", "neutral", 0)),
            ("assistant", 0, "Rain.", "neutral", 0),
            ("assistant", 0, "Snow.", "neutral", 0, {"directed": "Make it snow."}),  # a note from before
        ]})
        row = usage.report()["users"][0]
        self.assertEqual((row["messages"], row["notes"], row["chats"]), (1, 2, 1))
        only_notes = Chat.objects.create(character=character)
        chats.write(only_notes, {"messages": [chats.as_note(("user", 0, "Begin.", "neutral", 0))]})
        data = usage.report()
        self.assertEqual((data["summary"]["notes_sent"], data["users"][0]["chats"]), (3, 2))

    def test_stats_page_is_only_for_staff_or_listed_users(self):
        import os
        from unittest import mock
        self.assertEqual(self.client.get(reverse("users:stats")).status_code, 404)
        with mock.patch.dict(os.environ, {"STATS_USERS": "someone, Reader"}):
            page = self.client.get(reverse("users:stats"))
            self.assertContains(page, "Per person")
            csv = self.client.get(reverse("users:stats") + "?format=csv")
            self.assertEqual(csv["Content-Type"], "text/csv")

    def test_usage_report_command_runs(self):
        import io
        from django.core.management import call_command
        out = io.StringIO()
        call_command("usage_report", stdout=out)
        self.assertIn("active users", out.getvalue())


@override_settings(MEDIA_ROOT="/tmp/narrative-test-media")
class EmailVerificationTests(TestCase):
    """Sign-up email verification through Brevo (users/verification.py); Brevo itself is faked."""
    ENV = {"BREVO_API_KEY": "brevo-test-key", "BREVO_SENDER_EMAIL": "team@example.com", "BREVO_SENDER_NAME": "NA"}

    def setUp(self):
        import os
        from unittest import mock
        from django.core.cache import cache
        cache.clear()
        self.env = mock.patch.dict(os.environ, self.ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.sent = []
        self.brevo = mock.patch("users.verification.requests.post", side_effect=self.fake_brevo)
        self.brevo.start()
        self.addCleanup(self.brevo.stop)

    def fake_brevo(self, url, json=None, headers=None, timeout=None):
        from unittest import mock
        self.sent.append({"url": url, "json": json, "headers": headers})
        return mock.Mock(status_code=201, text="{}")

    def sign_up(self):
        return self.client.post(reverse("users:register"), {
            "username": "nova", "email": "nova@example.com", "password1": "Lantern-Quay-81", "password2": "Lantern-Quay-81"})

    def link(self):
        import re
        return re.search(r'href="(http[^"]+)"', self.sent[-1]["json"]["htmlContent"]).group(1)

    def test_sign_up_sends_a_link_and_waits_until_it_is_clicked(self):
        resp = self.sign_up()
        self.assertRedirects(resp, reverse("users:verify"))
        self.assertEqual(self.sent[0]["headers"]["api-key"], "brevo-test-key")
        self.assertEqual(self.sent[0]["json"]["to"][0]["email"], "nova@example.com")
        self.assertEqual(self.sent[0]["json"]["sender"], {"email": "team@example.com", "name": "NA"})
        self.assertContains(self.client.get(reverse("users:verify")), "nova@example.com")
        # Nothing else opens yet; data requests get a clear refusal
        self.assertRedirects(self.client.get(reverse("home")), reverse("users:verify"))
        self.assertEqual(self.client.post(reverse("users:extras"), "{}", content_type="application/json").status_code, 403)
        # The link confirms the account and lets them in
        resp = self.client.get(self.link())
        self.assertRedirects(resp, reverse("users:welcome"))
        self.assertTrue(get_user_model().objects.get(username="nova").email_verified)
        self.assertEqual(self.client.get(reverse("users:extras")).status_code, 200)

    def test_the_link_works_on_another_device_and_bad_links_are_refused(self):
        self.sign_up()
        link = self.link()
        other = self.client_class()
        self.assertRedirects(other.get(link), reverse("users:welcome"))  # signed in there too
        self.assertEqual(self.client_class().get(link.rstrip("/")[:-3] + "xyz/").status_code, 400)

    def test_send_again_waits_a_minute(self):
        from django.core.cache import cache
        self.sign_up()
        page = self.client.post(reverse("users:verify"))
        self.assertContains(page, "just sent")
        self.assertEqual(len(self.sent), 1)
        cache.clear()
        page = self.client.post(reverse("users:verify"))
        self.assertContains(page, "Sent again")
        self.assertEqual(len(self.sent), 2)

    def test_existing_accounts_and_staff_are_not_held(self):
        old = get_user_model().objects.create_user("old", "old@example.com", "pw12345!xyz")
        self.assertTrue(old.email_verified)
        self.client.force_login(old)
        self.assertEqual(self.client.get(reverse("users:extras")).status_code, 200)

    def test_without_brevo_sign_up_works_as_before(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"BREVO_API_KEY": ""}):
            self.assertRedirects(self.sign_up(), reverse("users:welcome"))
        self.assertTrue(get_user_model().objects.get(username="nova").email_verified)
        self.assertEqual(self.sent, [])


class BugFormTests(TestCase):
    def test_the_bug_form_link_reaches_signed_in_pages_only(self):
        import os
        from unittest import mock
        user = get_user_model().objects.create_user("bugs", "bugs@example.com", "pw12345!xyz")
        url = "https://docs.google.com/forms/d/e/X/viewform?entry.1=NA_PAGE&entry.2=NA_LOGIN"
        with mock.patch.dict(os.environ, {"BUG_FORM_URL": url}):
            self.assertNotContains(self.client.get(reverse("users:login")), "docs.google.com")
            self.client.force_login(user)
            page = self.client.get(reverse("users:extras"))
        self.assertContains(page, 'bug: "https://docs.google.com/forms/d/e/X/viewform?entry.1\\u003DNA_PAGE')
        self.assertContains(page, 'login: "bugs"')


class WatchEvidenceRegressionTests(SimpleTestCase):
    def test_unrelated_phrase_matches_do_not_combine_into_a_habit(self):
        from mainapp.bulba import watch
        data = {"log": [{"label": "repeated_phrase", "quote": phrase, "shown": phrase,
                         "at": at, "cause": "model"}
                        for phrase, positions in (("you told me yesterday", (1, 3)),
                                                  ("we should leave now", (3, 5))) for at in positions],
                "checked": [], "free_checked": [1, 3, 5], "notices": []}
        self.assertEqual(watch.habits(data, []), [])

    def test_phrase_notice_contains_evidence_for_one_phrase_only(self):
        from mainapp.bulba import watch
        data = {"log": [{"label": "repeated_phrase", "quote": phrase,
                         "shown": f"Reply {at}: {phrase}", "at": at, "cause": "model"}
                        for phrase in ("his hand opened and closed", "something changed in his gaze")
                        for at in (1, 3, 5)],
                "checked": [], "free_checked": [1, 3, 5], "notices": []}
        note = watch.habits(data, [])[0]
        self.assertEqual(note["count"], 3)
        self.assertTrue(all("his hand opened and closed" in q for q in note["quotes"]))

    def test_distinct_semantic_habits_can_qualify_together(self):
        from mainapp.bulba import watch
        quotes = {"stock_reactions": "рука стискається і розтискається",
                  "vague_emotion": "щось у погляді стає різкішим",
                  "echoing_user": "ти стоїш поруч, і ти мажеш вуха кремом"}
        data = {"log": [{"label": label, "quote": quote, "at": at, "cause": "model"}
                        for label, quote in quotes.items() for at in (1, 3)],
                "checked": [1, 3], "notices": []}
        notes = watch.habits(data, [])
        self.assertEqual({n["label"] for n in notes}, set(quotes))
        self.assertTrue(all(n["count"] == 2 for n in notes))

    def test_all_pending_findings_reach_the_ui_with_individual_counts(self):
        from unittest.mock import patch
        from mainapp.bulba import watch
        notices = [{"id": str(i), "label": "vague_emotion", "status": "new", "count": 2, "of": 3}
                   for i in range(5)]
        with patch.object(watch, "chat_data", return_value={"notices": notices}), \
             patch.object(watch, "is_on", return_value=True), \
             patch.object(watch, "user_data", return_value={"fix": [], "intro_seen": True}):
            state = watch.page_state(None, None)
        self.assertEqual(state["count"], 5)
        self.assertEqual([n["id"] for n in state["notices"]], ["4", "3", "2", "1", "0"])
        self.assertTrue(all(n["count"] == 2 and n["of"] == 3 for n in state["notices"]))


class TomatoPitTests(TestCase):
    """🍅 The secret Tomato Pit: progress on the account, added up from every device."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="thrower", password="pw12345!")
        self.client.force_login(self.user)

    def post(self, body):
        return self.client.post(reverse("tomato_state"), json.dumps(body), content_type="application/json").json()

    def test_throws_from_two_devices_add_up_and_achievements_merge(self):
        self.assertEqual(self.client.get(reverse("tomato_pit")).status_code, 200)
        self.assertEqual(self.client.get(reverse("tomato_state")).json()["count"], 0)
        self.post({"add": 40, "add_waits": 2, "ach": {"first": 1}, "days": ["2026-11-09"], "best10": 31, "found": True})
        state = self.post({"add": 15, "ach": {"rage": 2}, "days": ["2026-11-10"], "skin": "carrot"})
        self.assertEqual((state["count"], state["waits"], state["best10"], state["skin"]), (55, 2, 31, "carrot"))
        self.assertEqual(set(state["ach"]), {"first", "rage"})
        self.assertEqual(state["days"], ["2026-11-09", "2026-11-10"])
        self.assertTrue(state["found"])

    def test_every_achievement_is_a_badge_to_wear_and_secrets_stay_hidden(self):
        from mainapp import tomato_machine as M, tomatoes
        self.assertEqual(len(M.THROW_BADGES), 26)
        state = self.post({"ach": {"first": 1, "midnight": 2, "made_up": 3}})
        self.assertEqual(sorted(state["new_badges"]), ["🍅 Badge: First blood", "🕛 Badge: Witching hour"])
        self.assertEqual(self.post({"ach": {"first": 1}})["new_badges"], [])  # given once
        prizes = {p["id"]: p for p in M.public(tomatoes.score_of(self.user))["prizes"]}
        self.assertEqual(prizes["badge_throw_midnight"]["name"], "Badge: Witching hour")  # hers now: shown
        self.assertEqual((prizes["badge_throw_leet"]["name"], prizes["badge_throw_leet"]["emoji"]), ("Badge: ???", "❔"))
        self.assertEqual(M.equip(self.user, "badge", "badge_throw_first")["equipped"]["badge"], "badge_throw_first")
        self.assertNotIn("badge_throw_first", [p["id"] for t in ("common", "rare", "legendary") for p in M.pool(t)])  # never pulled

    def test_the_pit_joins_the_menu_once_found(self):
        page = self.client.get(reverse("characters_list"))
        self.assertNotContains(page, "🍅 Pit")
        self.post({"found": True, "ach": {"pit": 1}})
        self.assertContains(self.client.get(reverse("characters_list")), "🍅 Pit")
        self.assertEqual(self.client.get(reverse("tomato_pit")).status_code, 200)

    def test_nonsense_is_bounded(self):
        state = self.post({"add": 10 ** 9, "best10": 10 ** 6, "add_waits": -5, "ach": "x", "days": "y"})
        self.assertEqual((state["count"], state["best10"], state["waits"]), (3000, 200, 0))
        self.assertEqual(self.client.post(reverse("tomato_state"), "{", content_type="application/json").status_code, 400)

    def test_needs_an_account(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("tomato_state")).status_code, 302)


class TomatoGalleryTests(TestCase):
    """🖼 Saved splat walls: only ever splats, private until shared, likes from others only."""

    SPLAT = {"x": 100, "y": 200, "r": 30, "c": "#e0352b", "k": "🍅", "e": True, "rot": 1.2, "seed": 77, "t": "drip"}

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="painter", password="pw12345!")
        self.other = get_user_model().objects.create_user(username="critic", password="pw12345!")
        self.client.force_login(self.user)

    def save(self, **body):
        body = {"title": "Sunset", "bg": "brick", "splats": [self.SPLAT], **body}
        return self.client.post(reverse("tomato_art"), json.dumps(body), content_type="application/json")

    def test_pages_open(self):
        self.assertContains(self.client.get(reverse("tomato_gallery")), "Splat Gallery")
        page = self.client.get(reverse("tomato_pit"))
        self.assertContains(page, "Save to gallery")
        self.assertContains(page, 'value="scene:cyberpunk.webp"')  # the story backgrounds are offered as walls

    def test_only_real_splats_are_kept(self):
        junk = [
            {**self.SPLAT, "c": "url(javascript:alert(1))"},       # not a colour
            {**self.SPLAT, "k": "<img src=x>"},                     # not a thrown thing
            {**self.SPLAT, "k": "BUY NOW"},                         # words aren't vegetables
            {**self.SPLAT, "x": "12"},                              # not a number
            "nonsense",
        ]
        out = self.save(splats=[*junk, {**self.SPLAT, "x": 99999, "t": "laser", "f": "url(x)", "s": 4}]).json()
        art = self.client.get(reverse("tomato_art_one", args=[out["id"]])).json()
        self.assertEqual(len(art["splats"]), 1)
        sp = art["splats"][0]
        self.assertEqual((sp["x"], sp["t"], sp["f"]), (1200, "splat", ""))  # clamped, known shape, filter dropped
        self.assertNotIn("s", sp)
        self.assertEqual(self.save(splats=junk).status_code, 400)   # nothing left: refused
        self.assertEqual(self.save(bg="scene:../../etc/passwd").json()["bg"], "night")
        self.assertEqual(self.save(bg="scene:desert.webp").json()["bg"], "scene:desert.webp")
        self.assertEqual(self.save(title="  a   " + "x" * 100).json()["title"], "a " + "x" * 58)

    def test_private_until_shared_and_only_the_owner_edits(self):
        art_id = self.save().json()["id"]
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("tomato_art_one", args=[art_id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("tomato_art") + "?scope=all").json()["items"], [])
        self.client.force_login(self.user)
        r = self.client.post(reverse("tomato_art_one", args=[art_id]), json.dumps({"shared": True, "title": "Dusk"}),
                             content_type="application/json").json()
        self.assertEqual((r["shared"], r["title"]), (True, "Dusk"))
        self.client.force_login(self.other)
        items = self.client.get(reverse("tomato_art") + "?scope=all").json()["items"]
        self.assertEqual([(i["title"], i["artist"], i["mine"]) for i in items], [("Dusk", "painter", False)])
        self.assertEqual(self.client.get(reverse("tomato_art")).json()["items"], [])  # "mine" is still empty for them
        self.assertEqual(self.client.post(reverse("tomato_art_one", args=[art_id]), json.dumps({"title": "Mine now"}),
                                          content_type="application/json").status_code, 403)
        self.assertEqual(self.client.delete(reverse("tomato_art_one", args=[art_id])).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.delete(reverse("tomato_art_one", args=[art_id])).status_code, 200)
        self.assertFalse(self.client.get(reverse("tomato_art")).json()["items"])

    def test_likes(self):
        art_id = self.save(shared=True).json()["id"]
        self.assertEqual(self.client.post(reverse("tomato_art_like", args=[art_id])).status_code, 400)  # not your own
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("tomato_art_like", args=[art_id])).json(), {"likes": 1, "liked": True})
        top = self.client.get(reverse("tomato_art") + "?scope=all&sort=liked").json()["items"][0]
        self.assertEqual((top["likes"], top["liked"]), (1, True))
        self.assertEqual(self.client.post(reverse("tomato_art_like", args=[art_id])).json(), {"likes": 0, "liked": False})

    def test_paging_and_the_limit(self):
        from mainapp import tomatoes
        from mainapp.models import TomatoArt
        TomatoArt.objects.bulk_create([TomatoArt(user=self.user, title=f"n{i}", splats=[self.SPLAT])
                                       for i in range(tomatoes.MAX_ART)])
        first = self.client.get(reverse("tomato_art")).json()
        self.assertEqual((len(first["items"]), first["more"]), (tomatoes.PAGE, True))
        self.assertEqual(self.save().status_code, 400)  # the gallery is full


class TomatoMachineTests(TestCase):
    """🎰 The Sauce-o-Matic: spins from chat tomatoes, fair draws with pity, Penafora's Promise, compost, perks."""

    def setUp(self):
        from mainapp.models import TomatoScore
        self.user = get_user_model().objects.create_user(username="gambler", password="pw12345!")
        self.client.force_login(self.user)
        self.score = TomatoScore.objects.create(user=self.user, wild=0)
        quiet_garden(self)

    def give(self, spins):
        from mainapp import tomato_machine as M
        self.score.refresh_from_db()
        self.score.wild += spins * M.SPIN_COST
        self.score.save()

    def machine(self, **body):
        if not body:
            return self.client.get(reverse("tomato_machine"))
        return self.client.post(reverse("tomato_machine"), json.dumps(body), content_type="application/json")

    class Rolls:  # random.Random stand-in: random() returns the given rolls in turn, choice() the first option
        def __init__(self, *rolls):
            self.rolls = list(rolls)

        def random(self):
            return self.rolls.pop(0) if self.rolls else 0.99

        def choice(self, seq):
            return seq[0]

    def test_spins_come_from_chat_tomatoes_and_are_spent(self):
        from mainapp import tomato_machine as M
        state = self.machine().json()
        self.assertEqual((state["spins"], state["toward"]), (1, 0))          # one on the house
        self.assertEqual(self.machine(action="spin", n=1).json()["spins"], 0)
        self.assertEqual(self.machine(action="spin", n=1).status_code, 400)  # nothing left to spend
        type(self.score).objects.filter(pk=self.score.pk).update(wild=M.SPIN_COST * 2 + 120)
        state = self.machine().json()
        self.assertEqual((state["spins"], state["toward"]), (2, 120))
        out = self.machine(action="spin", n=1).json()
        self.assertEqual((len(out["results"]), out["spins"]), (1, 1))
        self.assertEqual(self.machine(action="spin", n=10).status_code, 400)  # 1 spin left, not 10
        self.assertEqual(self.machine(action="spin", n=3).status_code, 400)   # one or ten only
        self.give(12)
        out = self.machine(action="spin", n=10).json()
        self.assertEqual((len(out["results"]), out["spins"]), (10, 3))
        self.assertEqual(len(out["history"]), 12)  # the free pull, one, then ten

    def test_pity_guarantees_a_rare_and_a_legendary(self):
        from mainapp import tomato_machine as M
        m = M._state(self.score)
        tiers = [M._draw(m, self.Rolls(*[0.99] * 60), None)["tier"] for _ in range(M.LEGEND_PITY)]
        self.assertTrue(all(t in ("rare", "legendary") for t in tiers[M.RARE_PITY - 1::M.RARE_PITY]))
        self.assertEqual(tiers.count("common"), M.LEGEND_PITY - 1 - (M.LEGEND_PITY - 1) // M.RARE_PITY)
        self.assertEqual(tiers[-1], "legendary")     # the 25th pull
        self.assertEqual((m["pity_legend"], m["pity_rare"]), (0, 0))

    def test_the_odds_hold_over_many_pulls(self):
        import random
        from mainapp import tomato_machine as M
        m, rng = M._state(self.score), random.Random(7)
        counts = {"common": 0, "rare": 0, "legendary": 0}
        for _ in range(20000):
            counts[M._draw(m, rng, None)["tier"]] += 1
        self.assertAlmostEqual(counts["legendary"] / 20000, .05, delta=.015)  # 4% plus what pity adds
        self.assertAlmostEqual(counts["rare"] / 20000, .23, delta=.03)

    def test_bulbas_promise_is_a_coin_flip_then_a_sure_thing(self):
        from mainapp import tomato_machine as M
        self.assertEqual(self.machine(action="promise", id="bean").status_code, 400)  # only legendaries
        self.assertEqual(self.machine(action="promise", id="gardener_robot").json()["promise"], "gardener_robot")
        self.score.refresh_from_db()
        m = M._state(self.score)
        lost = M._draw(m, self.Rolls(0.0, 0.9), None)   # legendary roll, then the 50/50 goes wrong
        self.assertEqual((lost["tier"], lost["promise"]), ("legendary", "lost"))
        self.assertNotEqual(lost["id"], "gardener_robot")
        self.assertTrue(m["promise_sure"])
        won = M._draw(m, self.Rolls(0.0, 0.9), None)    # same bad flip, but now it's guaranteed
        self.assertEqual((won["id"], won["promise"]), ("gardener_robot", "promise"))
        self.assertFalse(m["promise_sure"])

    def test_seasonal_skins_only_in_their_season(self):
        import datetime
        from mainapp import tomato_machine as M
        ids = lambda d: {p["id"] for p in M.pool("legendary", d)}
        self.assertIn("snow", ids(datetime.date(2026, 1, 5)))
        self.assertNotIn("jack", ids(datetime.date(2026, 1, 5)))
        self.assertIn("jack", ids(datetime.date(2026, 10, 31)))
        self.assertEqual(M.season(datetime.date(2026, 12, 1)), "winter")
        self.assertEqual(sum(1 for p in M.pool("legendary", datetime.date(2026, 7, 1)) if p.get("season")), 1)

    def test_duplicates_turn_into_compost_and_compost_into_spins(self):
        from mainapp import tomato_machine as M
        m = M._state(self.score)
        first = M._draw(m, self.Rolls(0.5), None)        # common: the first common in the list
        again = M._draw(m, self.Rolls(0.5), None)
        self.assertEqual((first["dup"], again["dup"], again["compost"]), (False, True, M.COMPOST_FOR["common"]))
        seed = next(p for p in M.PRIZES if p["kind"] == "seed" and p["tier"] == "common")
        m["items"][seed["id"]] = 3
        self.assertFalse(M._draw(m, type("R", (), {"random": lambda s: .5, "choice": lambda s, q: seed})(), None)["dup"])
        self.assertEqual(m["items"][seed["id"]], 4)        # seeds stack
        self.score.machine = {**m, "compost": 9}
        self.score.save()
        self.assertEqual(self.machine(action="compost").status_code, 400)
        self.score.machine = {**m, "compost": 12}
        self.score.save()
        state = self.machine(action="compost").json()
        self.assertEqual((state["compost"], state["spins"]), (2, 2))

    def test_golden_splats_give_free_spins_within_reason(self):
        self.client.post(reverse("tomato_state"), json.dumps({"add": 50, "add_wild": 50, "add_golden": 1}),
                         content_type="application/json")
        self.assertEqual(self.machine().json()["spins"], 2)   # the free one and the golden one
        self.client.post(reverse("tomato_state"), json.dumps({"add": 10, "add_wild": 10, "add_golden": 9}),
                         content_type="application/json")
        state = self.machine().json()
        self.assertEqual((state["spins"], state["golden"]), (2, 1))   # 60 chat throws can't be 10 golden ones
        self.client.post(reverse("tomato_state"), json.dumps({"add": 10, "add_golden": 5}),  # not at a chat: nothing
                         content_type="application/json")
        self.assertEqual(self.machine().json()["golden"], 1)

    def test_wearing_what_you_won(self):
        from mainapp.models import TomatoScore
        self.assertEqual(self.machine(action="equip", slot="hat", id="hat_crown").status_code, 400)  # not won yet
        TomatoScore.objects.filter(user=self.user).update(
            wild=10, month=tomatoes_month(), month_wild=10, on_board=True,
            machine={"items": {"hat_crown": 1, "badge_fire": 1, "pickle": 1}})
        self.assertEqual(self.machine(action="equip", slot="hat", id="badge_fire").status_code, 400)  # wrong slot
        self.machine(action="equip", slot="hat", id="hat_crown")
        self.machine(action="equip", slot="badge", id="badge_fire")
        state = self.client.get(reverse("tomato_state")).json()
        self.assertEqual(state["worn"], {"hat": "👑", "badge": "🔥"})
        self.assertEqual(state["prize_skins"], ["pickle"])
        self.assertEqual(self.client.get(reverse("tomato_board")).json()["top"][0]["badge"], "🔥")
        self.machine(action="equip", slot="hat", id=None)
        self.assertEqual(self.client.get(reverse("tomato_state")).json()["worn"], {"badge": "🔥"})

    def test_every_prize_skin_has_a_look_in_the_browser(self):
        from pathlib import Path
        from django.conf import settings
        from mainapp import tomato_machine as M
        js = (Path(settings.BASE_DIR) / "static" / "js" / "tomato.js").read_text(encoding="utf-8")
        for p in M.PRIZES:
            if p["kind"] == "skin":
                self.assertIn(f"id: '{p['id']}'", js, p["id"])
        self.assertEqual(len({p["id"] for p in M.PRIZES}), len(M.PRIZES))
        self.assertContains(self.client.get(reverse("tomato_pit")), "Sauce-o-Matic")


def quiet_garden(test):
    """No random mutations and no order board in tests about other things (OrderBoardTests covers them)."""
    from unittest import mock
    from mainapp import tomato_garden as G, tomato_house as H, tomato_village as V
    for mod, name, value in ((G, "MUTATION_ODDS", 10 ** 12), (G, "ORDERS_OPEN", 0), (G, "SEASON_GROW", 0), (G, "MOOD_COMPOST", 0), (G, "MOOD_EXTRA", 0), (H, "ENABLED", False), (V, "ENABLED", False)):
        patcher = mock.patch.object(mod, name, value)
        patcher.start()
        test.addCleanup(patcher.stop)


class TomatoGardenTests(TestCase):
    """🌻 The garden: seeds from the machine grow over real time, chat tomatoes water them, harvests make compost."""

    def setUp(self):
        from mainapp.models import TomatoScore
        self.user = get_user_model().objects.create_user(username="gardener", password="pw12345!")
        self.client.force_login(self.user)
        self.score = TomatoScore.objects.create(user=self.user, machine={"items": {"seed_tomato": 2, "lantern": 1}})
        quiet_garden(self)

    def do(self, **body):
        return self.client.post(reverse("tomato_garden_state"), json.dumps(body), content_type="application/json")

    def items(self, **items):
        self.score.refresh_from_db()
        self.score.machine = {**self.score.machine, "items": {**self.score.machine.get("items", {}), **items}}
        self.score.save()

    def age(self, hours):  # move every plant's planting time back
        self.score.refresh_from_db()
        g = self.score.garden
        for t in g["tiles"].values():
            if t.get("kind") == "plant":
                t["at"] -= int(hours * 3600)
        self.score.garden = g
        self.score.save()

    def tile(self, state, x, y):
        return next(t for t in state["tiles"] if (t["x"], t["y"]) == (x, y))

    def test_the_page_and_planting(self):
        self.assertContains(self.client.get(reverse("tomato_garden")), "The Garden")
        state = self.do(action="plant", x=0, y=0, id="seed_tomato").json()
        self.assertEqual((self.tile(state, 0, 0)["stage"], state["basket"]["seed_tomato"]), ("seed", 1))
        self.assertEqual(self.do(action="plant", x=0, y=0, id="seed_tomato").status_code, 400)   # taken
        self.assertEqual(self.do(action="plant", x=1, y=0, id="seed_carrot").status_code, 400)   # none of those
        self.assertEqual(self.do(action="plant", x=8, y=0, id="seed_tomato").status_code, 400)   # off the plot
        self.do(action="plant", x=1, y=0, id="seed_tomato")
        self.assertNotIn("seed_tomato", self.client.get(reverse("tomato_garden_state")).json()["basket"])

    def test_growing_harvesting_and_compost(self):
        self.do(action="plant", x=2, y=1, id="seed_tomato")
        self.age(12)
        state = self.client.get(reverse("tomato_garden_state")).json()
        self.assertEqual(self.tile(state, 2, 1)["stage"], "leafy")
        self.assertEqual(self.do(action="harvest", x=2, y=1).status_code, 400)  # not ripe
        self.age(12)
        state = self.do(action="harvest", x=2, y=1).json()
        self.assertEqual((state["tiles"], state["compost"], state["harvests"]), ([], 2, 1))
        self.assertIn("harvested a tomato", state["log"][0]["text"])

    def test_chat_tomatoes_water_the_garden(self):
        from mainapp import tomato_garden as G
        self.do(action="plant", x=0, y=0, id="seed_tomato")
        before = self.tile(self.client.get(reverse("tomato_garden_state")).json(), 0, 0)["progress"]
        self.client.post(reverse("tomato_state"), json.dumps({"add": 30, "add_wild": 30}), content_type="application/json")
        after = self.tile(self.client.get(reverse("tomato_garden_state")).json(), 0, 0)["progress"]
        self.assertAlmostEqual(after - before, 30 * G.WATER / (24 * 3600), places=3)
        self.client.post(reverse("tomato_state"), json.dumps({"add": 30}), content_type="application/json")  # the Pit: no water
        self.assertAlmostEqual(self.tile(self.client.get(reverse("tomato_garden_state")).json(), 0, 0)["progress"], after, places=3)

    def test_decorations_go_out_and_back(self):
        state = self.do(action="place", x=3, y=3, id="lantern").json()
        self.assertNotIn("lantern", state["basket"])
        self.assertEqual(self.do(action="place", x=4, y=3, id="lantern").status_code, 400)  # only had one
        state = self.do(action="remove", x=3, y=3).json()
        self.assertEqual((state["tiles"], state["basket"]["lantern"]), ([], 1))
        self.do(action="plant", x=5, y=0, id="seed_tomato")
        self.assertEqual(self.do(action="remove", x=5, y=0).status_code, 400)  # that's a plant
        self.assertEqual(self.do(action="dig", x=5, y=0).json()["tiles"], [])

    def test_gardeners_help(self):
        self.items(gardener_farmer=1, gardener_frog=1, gardener_witch=1, seed_tomato=2)
        self.do(action="plant", x=0, y=0, id="seed_tomato")
        self.do(action="plant", x=1, y=0, id="seed_tomato")
        self.age(20)  # 20 hours × 1.25 = ripe, thanks to Grandpa Pomodoro
        state = self.client.get(reverse("tomato_garden_state")).json()
        self.assertEqual({t["stage"] for t in state["tiles"]}, {"ripe"})
        self.do(action="harvest", x=0, y=0)
        state = self.do(action="harvest", x=1, y=0).json()
        self.assertEqual(state["compost"], 6)                      # 2 + 1 (Ribbit), twice
        self.assertEqual(state["basket"].get("seed_tomato"), 1)    # Basil: every second harvest gives the seed back
        self.items(gardener_robot=1)
        self.do(action="plant", x=2, y=0, id="seed_tomato")
        self.age(30)
        state = self.client.get(reverse("tomato_garden_state")).json()
        self.assertEqual(state["tiles"], [])                       # Hoe-Bot harvested it
        self.assertIn("Hoe-Bot 3000", state["log"][0]["text"])
        self.assertEqual(len(state["gardeners"]), 3)               # three at work at a time
        self.assertEqual(len(state["shed"]), 2)                    # the fourth, and their own little gardener


class TomatoBoardTests(TestCase):
    """🏆 Chat + Penafora tomatoes: counted apart from the Pit's, believed only at a human pace, ranked for those who join."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="thrower", password="pw12345!")
        self.client.force_login(self.user)

    def post(self, body):
        return self.client.post(reverse("tomato_state"), json.dumps(body), content_type="application/json").json()

    def board(self, body=None):
        if body is None:
            return self.client.get(reverse("tomato_board")).json()
        return self.client.post(reverse("tomato_board"), json.dumps(body), content_type="application/json")

    def test_only_chat_and_bulba_throws_count_and_never_more_than_were_thrown(self):
        state = self.post({"add": 30, "add_wild": 10})
        self.assertEqual((state["count"], state["wild"]), (30, 10))
        state = self.post({"add": 5, "add_wild": 50})        # more "wild" throws than throws: only the throws
        self.assertEqual((state["count"], state["wild"]), (35, 15))
        state = self.post({"add": 5, "add_wild": True})      # nonsense counts nothing
        self.assertEqual(state["wild"], 15)

    def test_a_script_is_held_to_a_human_pace(self):
        from mainapp import tomatoes
        state = self.post({"add": 3000, "add_wild": 3000})
        self.assertEqual(state["wild"], tomatoes.BURST * 5)  # the first sync: a few minutes' worth at most
        state = self.post({"add": 3000, "add_wild": 3000})
        self.assertLessEqual(state["wild"] - tomatoes.BURST * 5, tomatoes.BURST + tomatoes.RATE)
        self.assertEqual(state["count"], 6000)               # the personal total isn't limited this way

    def test_a_day_has_a_ceiling(self):
        from django.utils import timezone
        from mainapp import tomatoes
        from mainapp.models import TomatoScore
        TomatoScore.objects.create(user=self.user, wild=7000, day=timezone.now().date(),
                                   day_wild=tomatoes.DAY_MAX - 3, synced_at=timezone.now() - timezone.timedelta(hours=1))
        self.assertEqual(self.post({"add": 100, "add_wild": 100})["wild"], 7003)
        TomatoScore.objects.filter(user=self.user).update(day=timezone.now().date() - timezone.timedelta(days=1),
                                                         synced_at=timezone.now() - timezone.timedelta(hours=1))
        self.assertEqual(self.post({"add": 100, "add_wild": 100})["wild"], 7103)  # a new day starts fresh

    def test_the_board_shows_only_people_who_joined(self):
        from mainapp.models import TomatoScore
        other = get_user_model().objects.create_user(username="lurker", password="pw12345!")
        champ = get_user_model().objects.create_user(username="champ", password="pw12345!")
        TomatoScore.objects.create(user=other, wild=900, month=tomatoes_month(), month_wild=900)  # didn't join: never shown
        TomatoScore.objects.create(user=champ, wild=500, month=tomatoes_month(), month_wild=500, on_board=True)
        self.post({"add": 40, "add_wild": 40})
        b = self.board()
        self.assertEqual([r["name"] for r in b["top"]], ["champ"])
        self.assertEqual((b["me"]["wild"], b["me"]["on_board"], b["me"]["rank"]), (40, False, 2))  # would be #2
        b = self.board({"on_board": True}).json()
        self.assertEqual([(r["name"], r["me"]) for r in b["top"]], [("champ", False), ("thrower", True)])
        self.assertEqual((b["me"]["rank"], b["players"]), (2, 2))
        self.assertNotIn("lurker", json.dumps(b))
        b = self.board({"on_board": False}).json()
        self.assertEqual([r["name"] for r in b["top"]], ["champ"])

    def test_bad_requests(self):
        self.assertEqual(self.board({"on_board": "yes"}).status_code, 400)
        self.assertEqual(self.client.post(reverse("tomato_board"), "{", content_type="application/json").status_code, 400)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("tomato_board")).status_code, 302)


class EchoCutTests(SimpleTestCase):
    """A reply that copies their message back: the copied sentences are cut, nothing else."""
    THEIRS = ('"I think we should leave before the guards come back," I whisper, tugging at his sleeve and glancing '
              'toward the door. My heart is pounding.')
    REST = ('Dottore doesn\'t move. He turns the vial in the lamplight, watching the liquid crawl up the glass, and only '
            'then looks at you. "Leave? We have barely started. The guards answer to me, little one, and they will not '
            'come back until I ring for them." He sets the vial down with a soft click and reaches past you.')

    def test_a_copied_opening_is_cut(self):
        from mainapp import echo
        reply = ('"I think we should leave before the guards come back," you whisper, tugging at his sleeve and '
                 'glancing toward the door. Your heart is pounding.\n\n' + self.REST)
        text, cuts = echo.cut(reply, self.THEIRS)
        self.assertEqual(text, self.REST)
        self.assertEqual(len(cuts), 2)
        self.assertEqual(cuts[0]["habit"], "echoing_user")

    def test_what_is_not_a_copy_stays(self):
        from mainapp import echo
        self.assertEqual(echo.cut(self.REST, self.THEIRS), (self.REST, []))
        quoted = 'He snorts. "Before the guards come back," he repeats, amused. ' + self.REST  # a phrase thrown back
        self.assertEqual(echo.cut(quoted, self.THEIRS)[1], [])
        mostly = self.THEIRS.replace(" I ", " you ") + " He looks up."   # almost all copy: cutting would leave scraps
        self.assertEqual(echo.cut(mostly, self.THEIRS)[1], [])
        tagged = '<plum>"I think we should leave before the guards come back," you whisper' + "</plum> " + self.REST
        text = echo.cut(tagged, self.THEIRS)[0]
        self.assertEqual(text.count("<plum>"), text.count("</plum>"))  # never half a colour tag left behind


class EchoInChatTests(ChatPromptTests):
    """The cut in a real reply: saved without the copy, the original kept for Show original / Undo."""
    THEIRS = EchoCutTests.THEIRS

    def fake_post(self, url, headers=None, json=None, timeout=None, **kwargs):
        resp = super().fake_post(url, headers=headers, json=json, timeout=timeout, **kwargs)
        if "response_format" not in json and not json["messages"][0]["content"].startswith(("Existing summary", "Summarize")):
            copy = self.THEIRS.replace(" I ", " you ").replace("My heart", "Your heart")
            resp.json.return_value = {"choices": [{"message": {"content": copy + "\n\n" + EchoCutTests.REST}}]}
        return resp

    def test_the_copy_is_cut_and_can_be_undone(self):
        data = self.post({"action": "chat", "message": self.THEIRS}).json()
        self.assertEqual(data["reply"], EchoCutTests.REST)
        self.assertEqual(data["polish"]["count"], 2)
        saved = self.saved_messages()[-1]
        self.assertEqual(saved[2], EchoCutTests.REST)
        index = len(self.saved_messages()) - 1
        self.post({"action": "polish_undo", "index": index})
        self.assertTrue(self.saved_messages()[-1][2].startswith('"I think we should leave'))
        data = self.post({"action": "regenerate"}).json()                    # a new swipe is cut too
        self.assertEqual(data["reply"], EchoCutTests.REST)


class DirectorNoteLastTests(ChatPromptTests):
    """The director's note outranks everything: last in the request, inside their turn, saying it comes first."""

    def test_the_note_is_the_last_thing_the_model_reads(self):
        self.post({"action": "chat", "message": "I keep arguing with the guard about the toll.",
                   "guidance": "Cut to the next morning at the harbour."})
        last = self.sent[-1]["messages"][-1]
        self.assertEqual(last["role"], "user")
        self.assertTrue(last["content"].rstrip().endswith("The note: Cut to the next morning at the harbour.]"))
        self.assertIn("It comes first", last["content"])
        self.assertIn("make that move at the start of the reply", last["content"])
        joined = "\n".join(m["content"] for m in self.sent[-1]["messages"])
        self.assertLess(joined.index("arguing with the guard"), joined.index("Cut to the next morning"))

    def test_wherever_the_preset_put_it(self):
        from mainapp import presets
        obj = presets.get_active(self.user)
        data = presets.normalize(obj.data)
        for b in data["blocks"]:
            if b.get("kind") == "marker" and b.get("marker") == "director_note":
                b.update(position="relative", role="system")
        # moved up front, as a system message
        data["blocks"].sort(key=lambda b: 0 if b.get("marker") == "director_note" else 1)
        obj.data = data
        obj.save()
        self.post({"action": "chat", "message": "Hello there.", "guidance": "She is secretly the queen."})
        last = self.sent[-1]["messages"][-1]
        self.assertEqual(last["role"], "user")
        self.assertIn("The note: She is secretly the queen.", last["content"])
        self.assertEqual(sum("She is secretly the queen." in m["content"] for m in self.sent[-1]["messages"]), 1)

    def test_reminders_forbid_repeating_their_message(self):
        from mainapp import experiences
        for mode in ("dont", "write"):
            self.assertIn("never repeat, quote or retell it", experiences.catalog()["reminders"][mode])
        for mode, texts in experiences.legacy_reminders().items():  # no older wording hides inside a new one
            for t in texts:
                self.assertNotIn(t, experiences.catalog()["reminders"][mode])


# These two build on the chat test setup but run only their own tests
for _cls in (EchoInChatTests, DirectorNoteLastTests):
    for _name in [n for n in dir(ChatPromptTests) if n.startswith("test_")]:
        if _name not in _cls.__dict__:
            setattr(_cls, _name, None)


class CounterRefreshTests(SimpleTestCase):
    def test_an_unedited_mimo_counter_gets_the_no_repeat_line(self):
        from mainapp import presets, writing_quality as W
        old = W.catalog()["legacy_counters"]["mimo-v2-6-pro"][0]
        data = presets.normalize({"blocks": [{"id": W.COUNTER_ID, "name": W.COUNTER_NAME, "kind": "prompt", "content": old}]})
        self.assertIn("Never open a reply by repeating", data["blocks"][0]["content"])
        mine = old + " My own line."  # edited by them: left alone
        data = presets.normalize({"blocks": [{"id": W.COUNTER_ID, "name": W.COUNTER_NAME, "kind": "prompt", "content": mine}]})
        self.assertEqual(data["blocks"][0]["content"], mine)


class LiveWorkTests(StreamChatTests):
    """Leaving the page: a reply still being written can be followed again; Write my message waits in the box."""

    def key(self, kind):
        from mainapp import live
        return live.key(self.user, self.character.chats.first(), kind)

    def test_a_reply_still_being_written_is_followed_and_blocks_another(self):
        from mainapp import live
        self.stream_post({"action": "chat", "message": "Go"})   # makes the chat
        job = live.start(self.key("reply"), "reply")              # a reply still going on the server
        job.put('{"type": "delta", "text": "Half "}\n')
        page = self.client.get(self.url)
        self.assertContains(page, "window.LIVE_REPLY = true")
        busy = self.post({"action": "chat", "message": "Another"})
        self.assertEqual(busy.status_code, 409)
        resp = self.client.post(self.url, json.dumps({"action": "follow"}), content_type="application/json")
        stream = iter(resp.streaming_content)
        self.assertEqual(json.loads(next(stream)), {"type": "delta", "text": "Half "})   # what was written so far
        job.put('{"type": "delta", "text": "done."}\n')
        job.finish()
        self.assertEqual([json.loads(l) for l in stream if l.strip()], [{"type": "delta", "text": "done."}])
        self.assertEqual(self.client.post(self.url, json.dumps({"action": "follow"}),
                                          content_type="application/json").json(), {"none": True, "done": True})
        self.assertContains(self.client.get(self.url), "window.LIVE_REPLY = false")

    def test_stop_closes_the_reply(self):
        from mainapp import live
        job = live.Job("reply")
        closed = []

        def lines():
            try:
                yield "a\n"
                job.cancel = True
                yield "b\n"
            finally:
                closed.append(True)
        live.work_inline(job, lines())
        self.assertEqual((job.lines, closed, job.done), (["a\n", '{"type": "stopped"}\n'], [True], True))

    def test_write_my_message_waits_for_them(self):
        self.stream_post({"action": "chat", "message": "Go"})
        self.post({"action": "expand", "text": ""})              # they left before it came back
        self.assertContains(self.client.get(self.url), "window.LIVE_DRAFT = true")
        d = self.post({"action": "draft", "take": True}).json()
        self.assertEqual((d["state"], d["success"]), ("ready", True))
        self.assertTrue(d["text"])
        self.assertEqual(self.post({"action": "draft"}).json(), {"state": "none"})   # taken: gone
        self.assertContains(self.client.get(self.url), "window.LIVE_DRAFT = false")


for _name in [n for n in dir(StreamChatTests) if n.startswith("test_")]:
    if _name not in LiveWorkTests.__dict__:
        setattr(LiveWorkTests, _name, None)


class PitLayoutTests(TestCase):
    def test_numbers_on_top_then_the_leaderboard_and_folded_extras(self):
        user = get_user_model().objects.create_user(username="layout", password="pw12345!")
        self.client.force_login(user)
        html = self.client.get(reverse("tomato_pit")).content.decode()
        order = [html.index(f'id="{i}"') for i in ("sumTotal", "boardBox", "machBox", "throwBox", "wallBox", "skinsBox")]
        self.assertEqual(order, sorted(order))
        for i in ("sumCompost", "machCompostFill", "machCompostNote"):
            self.assertIn(f'id="{i}"', html)
        self.assertIn('<details class="pit-box pit-fold" id="achBox">', html)
        self.assertIn("wall\n      throws don't count anywhere", html)


class PitSoundAndTrackerLookTests(TestCase):
    def test_the_pit_has_its_radio_and_the_chat_its_tracker_looks(self):
        from pathlib import Path
        from django.conf import settings
        user = get_user_model().objects.create_user(username="listener", password="pw12345!")
        self.client.force_login(user)
        pit = self.client.get(reverse("tomato_pit")).content.decode()
        self.assertIn('id="radioBtn"', pit)
        self.assertIn("pit_sound.js", pit)
        js = (Path(settings.BASE_DIR) / "mainapp/static/mainapp/js/pit_sound.js").read_text(encoding="utf-8")
        music = Path(settings.BASE_DIR) / "static/defaults/music/pit"
        for track in ("moonlit-big-top", "moonlit-circus", "birch-moon-rite", "black-birch-sabbath",
                      "alba-fiorita", "luce-del-mattino", "obsidian-merchant"):
            self.assertIn(f"id: '{track}'", js)
            self.assertTrue((music / f"{track}.mp3").exists(), track)
        looks = (Path(settings.BASE_DIR) / "mainapp/static/mainapp/js/tracker_looks.js").read_text(encoding="utf-8")
        from mainapp import trackers
        for t in trackers.TRACKERS:
            if t["id"] != "custom":  # the custom tracker already has Penafora's designed looks
                self.assertIn(f"        {t['id']}(", looks, t["id"])


class DesignedLookTests(SimpleTestCase):
    def test_bulba_can_use_the_new_looks_colours_and_effects(self):
        from mainapp import trackers
        fields = trackers.normalize_custom_fields([
            {"label": "Thirst", "type": "meter", "min": 0, "max": 100, "look": "vial", "color": "#7f1d1d",
             "color2": "#ef4444", "effect": "pulse", "levels": [
                 {"from": 0, "to": 49, "name": "Sated", "color": "#22c55e", "icon": "😌"},
                 {"from": 50, "to": 100, "name": "Starving", "color": "red", "icon": "🧛"}]},
            {"label": "Days left", "type": "number", "look": "hourglass", "effect": "sparkles", "color2": "nope"},
        ])
        thirst, days = fields
        self.assertEqual((thirst["look"], thirst["color2"], thirst["effect"]), ("vial", "#ef4444", "pulse"))
        self.assertEqual((thirst["levels"][0]["color"], thirst["levels"][0]["icon"]), ("#22c55e", "😌"))
        self.assertNotIn("color", thirst["levels"][1])          # not a hex colour: left out
        self.assertEqual(days["look"], "hourglass")
        self.assertNotIn("effect", days)                         # not one of glow / pulse / shimmer
        self.assertNotIn("color2", days)
        for look in ("pips", "gauge", "thermometer", "segments", "tally"):
            self.assertEqual(trackers.normalize_custom_fields([{"label": "X", "type": "meter", "look": look}])[0]["look"], look)


class UnwatchedReplyTests(SimpleTestCase):
    """A reply they left mid-way is finished on the server, then polished there (the page isn't there to ask)."""

    def test_after_they_leave_the_server_does_what_the_page_would_have(self):
        import threading
        from django.test import override_settings
        from mainapp import live
        go_on, done, calls = threading.Event(), threading.Event(), []

        def lines():
            yield "a\n"
            go_on.wait(5)
            yield "b\n"
        job = live.Job("reply")
        with override_settings(LIVE_INLINE=False):
            live.run_in_background(job, lines(), unwatched=lambda: (calls.append(1), done.set()))
        page = job.follow()
        self.assertEqual(next(page), "a\n")     # the page watches...
        page.close()                            # ...and leaves
        go_on.set()
        self.assertTrue(done.wait(5))
        self.assertEqual((calls, job.lines, job.done), ([1], ["a\n", "b\n"], True))

    def test_nothing_extra_while_they_watch_or_when_nobody_ever_did(self):
        from mainapp import live
        calls = []
        job = live.Job("reply")
        live.work_inline(job, iter(["a\n"]))     # finished before any page looked: the page will ask itself
        self.assertFalse(job.watched)
        job2 = live.Job("reply")
        live.run_in_background(job2, iter(["a\n"]), unwatched=lambda: calls.append(1))
        self.assertEqual(calls, [])


class SmallFixesNovemberTests(SimpleTestCase):
    def test_a_marker_the_model_typed_itself_is_removed(self):
        from mainapp import extras
        text = '"Send it."\n[[extra: Message screen — Dottore and Pantalone]]\nHe read it.\n\n[[extra 1]]\n\n[[extra 7]]\nEnd.'
        out = extras.place(text, [{"type": "messages", "n": 1, "owner": "x", "messages": []}])
        self.assertNotIn("[[extra:", out)
        self.assertNotIn("[[extra 7]]", out)       # no tool gave that one out
        self.assertIn("[[extra 1]]", out)
        self.assertIn("never type a marker", extras.PLACING)

    def test_ukrainian_quotes_take_the_colour_too(self):
        from mainapp import speaker_colors as S
        out = S.tag_greeting("«Ти прийшов», — сказала вона. „Добре“, відповів він.", "plum")
        self.assertIn("<plum>«Ти прийшов»</plum>", out)
        self.assertIn("<plum>„Добре“</plum>", out)

    def test_story_colours_start_with_the_characters_and_remind_before_the_note(self):
        import types
        from mainapp import speaker_colors as S
        two = types.SimpleNamespace(name="Il Dottore", second_name="Pantalone", is_mult=True)
        self.assertEqual(S.with_characters({"dialogue_color": "#82aaff", "you_color": "plum"}, two),
                         {"Il Dottore": "cobalt", "Pantalone": "ember"})
        kept = S.with_characters({"speech_cast": {"Il Dottore": "jade"}}, two)
        self.assertEqual(kept["Il Dottore"], "jade")    # a colour already chosen stays
        last = S.remind([{"role": "user", "content": "Hi\n\n[Director's note for this reply, x]"}])[-1]["content"]
        self.assertLess(last.index(S.REMINDER), last.index("[Director's note"))
        self.assertTrue(S.remind([{"role": "user", "content": "Hi"}])[-1]["content"].endswith(S.REMINDER))

    def test_the_radio_is_one_list_for_the_pit_and_the_chat(self):
        from mainapp import media_library
        sets = media_library.radio()
        self.assertEqual([g["set"] for g in sets], ["Circus", "Witchy woods", "Mornings", "Luxury"])
        picker = media_library.radio_for_picker()
        self.assertEqual(len(picker), 7)
        self.assertTrue(all(p["name"].startswith("🎶 ") and p["url"].endswith(".mp3") for p in picker))
        self.assertNotIn("🔮🎭💫", [t["name"] for t in media_library.built_in("music")])  # not for Penafora's picks


class CardCheckTests(SimpleTestCase):
    FILL = " She keeps the shop open late on market days and closes it early when it rains, counts the till twice," \
           " and remembers every face that ever sold her something they regretted selling, and every price."
    GOOD = ("Identity:\n{{char}} is a pawnbroker.\n\nAppearance:\nShort, grey hair in a knot.\n\n"
            "Behavior:\nHaggles hard with strangers, overpays old friends and denies it." + FILL)

    def session(self, messages=()):
        import types
        return types.SimpleNamespace(messages=list(messages))

    def test_a_card_without_appearance_or_with_stock_labels_goes_back_once(self):
        from mainapp.bulba import card_check as C
        self.assertIsNone(C.review(self.session(), "Marta", self.GOOD))
        no_look = "Identity:\n{{char}} is a pawnbroker.\n\nBehavior:\nHaggles." + self.FILL
        self.assertIsNone(C.review(self.session(), "Marta", "A restorer."))   # one line they dictated: as it is
        err = C.review(self.session(), "Marta", no_look)
        self.assertIn("no Appearance part", err)
        typed = self.GOOD + "\nA cold genius with a predator's smile and a piercing gaze."
        err = C.review(self.session(), "Marta", typed)
        self.assertIn("“cold genius”", err)
        self.assertIn("“predator's smile”", err)
        # already sent back once in this conversation: through it goes, no loop
        self.assertIsNone(C.review(self.session([{"role": "tool", "content": '{"error": "' + err + '"}'}]), "Marta", typed))
        self.assertIsNone(C.review(self.session(), "Ira", "Зовнішність:\nВисока.\n\nПоведінка: тиха." + self.FILL))  # Ukrainian

    def test_the_guide_shows_a_compact_card_done_well(self):
        from pathlib import Path
        from django.conf import settings
        guide = (Path(settings.BASE_DIR) / "mainapp/data/bulba/guides/characters.md").read_text(encoding="utf-8")
        self.assertIn("### A compact card done well", guide)
        self.assertIn("Cut Background before you cut this", guide)


class CardSectionsTests(BulbaTests):
    """Structured cards (mainapp/card_sections.py): sections composed into the description, sorted from old
    cards, written by Penafora, edited section by section."""
    APPEAR = "Short, grey hair in a knot, ink on her cuffs, a coat two sizes too big that she never takes off."
    LONG = " She keeps the shop open late on market days, counts the till twice and remembers every face."

    def test_an_old_card_is_sorted_by_its_headings_without_losing_a_word(self):
        from mainapp import card_sections as cs
        text = ("Mara restores paintings at the city museum.\n[Appearance]\nTall, grey eyes.\n"
                "[How she behaves under pressure]\nGoes quiet, then precise.\n## Her favourite foods\nPlums.\n"
                "Speech: short sentences.")
        data, found = cs.from_text(text, "Mara")
        person = data["people"][0]["sections"]
        self.assertEqual(person["identity"]["text"], "Mara restores paintings at the city museum.")
        self.assertEqual(person["appearance"]["text"], "Tall, grey eyes.")
        self.assertEqual(person["personality"]["text"], "Goes quiet, then precise.")
        self.assertEqual(person["voice"]["text"], "short sentences.")
        self.assertIn("Plums.", data["extra"][0]["text"])  # an unknown heading: in "More", word for word
        self.assertGreater(cs.coverage(text, data), 0.9)
        composed = cs.compose(data)
        self.assertTrue(composed.startswith("[Who they are]\nMara restores"))
        data["people"][0]["sections"]["voice"]["on"] = False  # switched off: costs nothing
        self.assertNotIn("short sentences", cs.compose(data))
        self.assertEqual(cs.costs(data)["people"][0]["voice"], 0)

    def test_an_ensemble_composes_each_person_and_temperament_is_said_in_words(self):
        from mainapp import card_sections as cs
        data = cs.clean({"kind": "ensemble", "shared": {"setting": "A night ferry."},
                         "people": [{"name": "Ada", "sections": {"appearance": "Tall."},
                                     "temperament": {"pace": "slow", "route": "enemies", "start": "cold"}},
                                    {"name": "Bo", "sections": {"appearance": "Short."}}]})
        text = cs.compose(data)
        self.assertIn("[Setting]\nA night ferry.", text)
        self.assertIn("## Ada\n", text)
        self.assertIn("## Bo\n", text)
        self.assertIn("slow to warm up; a relationship with them leans toward enemies; their attitude to {{user}} starts as: cold", text)
        self.assertEqual(cs.temperament_of(type("C", (), {"sections": data})(), "Ada")["route"], "enemies")
        changed = cs.edit(data, [{"person": "Bo", "section": "voice", "text": "Mumbles."},
                                 {"person": "Cy", "section": "appearance", "text": "Red coat."},
                                 {"section": "between", "text": "Ada owes Bo money."}])
        self.assertEqual([p["name"] for p in changed["people"]], ["Ada", "Bo", "Cy"])
        self.assertIn("Ada owes Bo money.", cs.compose(changed))
        with self.assertRaises(ValueError):
            cs.edit(cs.empty(), [{"section": "nonsense"}])
        joined = cs.edit(data, [{"person": "Dee", "section": "appearance", "text": "Grey coat."},
                                {"person": "Dee", "temperament": {"pace": "slow", "route": "rivals", "start": "old grudge",
                                                                  "matrix": {"Er": 11, "nope": 5}}},
                                {"person": "Ada", "temperament": {"start": "thawing"}}])
        dee = cs.temperament_of(type("C", (), {"sections": joined})(), "Dee")
        self.assertEqual((dee["route"], dee["pace"], dee["matrix"]), ("rivals", "slow", {"Er": 11}))
        ada = cs.temperament_of(type("C", (), {"sections": joined})(), "Ada")
        self.assertEqual((ada["route"], ada["start"]), ("enemies", "thawing"))  # only what was given changes

    def test_bulba_writes_a_card_as_sections_and_apply_keeps_them(self):
        from mainapp.models import Character
        sections = {"kind": "ensemble", "shared": {"setting": "A pawnshop by the river."},
                    "people": [{"name": "Marta", "sections": {"identity": "A pawnbroker." + self.LONG, "appearance": self.APPEAR},
                                "temperament": {"pace": "slow", "route": "mentor", "start": "wary"}},
                               {"name": "Ilko", "sections": {"identity": "Her nephew.", "appearance": "Gangly, freckled."},
                                "temperament": {"pace": "fast", "route": "basic", "start": "curious"}}]}
        self.script = [("Here they are.", [self.call("propose_character", direction={"main": "flexible"}, name="Marta", greeting="*The bell rings.*",
                                                     sections=sections)])]
        from mainapp.models import BulbaSession
        self.client.get(reverse("bulba"))
        BulbaSession.objects.filter(user=self.user, mode="setup").update(stage="done")  # several people: after onboarding
        data = self.api(action="say", text="two of them please").json()
        proposal = data["state"]["proposals"][0]
        self.assertIn("2 people in one card: Marta, Ilko", json.dumps(proposal))
        self.api(action="apply", id=proposal["id"])
        c = Character.objects.get(author=self.user, name="Marta")
        self.assertEqual(c.sections["kind"], "ensemble")
        self.assertEqual((c.is_mult, c.second_name), (True, "Ilko"))
        self.assertIn("## Ilko\n[Who they are]\nHer nephew.", c.description)

    def test_a_section_card_without_an_appearance_goes_back(self):
        from mainapp.bulba import card_check as C
        import types
        sections = {"people": [{"name": "Marta", "sections": {"identity": {"text": "x"}, "appearance": {"text": ""}}}]}
        found = C.problems("word " * 50, sections)
        self.assertTrue(found and "Marta" in found[0])
        self.assertIsNone(C.review(types.SimpleNamespace(messages=[]), "Marta", "word " * 50,
                                   {"people": [{"name": "M", "sections": {"appearance": {"text": "Tall."}}}]}))

    def test_the_page_sorts_saves_and_goes_back_to_one_box(self):
        from mainapp.models import Character
        from unittest import mock
        c = Character.objects.create(name="Mara", slug="mara-cs", author=self.user,
                                     description="Mara restores paintings.\n[Appearance]\nTall.\n[Personality]\nDry.\n[Background]\nA bindery.")
        url = reverse("character_sections", args=[c.slug])
        self.assertIsNone(self.client.get(url).json()["sections"])
        post = lambda **b: self.client.post(url, json.dumps(b), content_type="application/json")
        sorted_ = post(action="structure").json()  # its own headings did it: no AI
        self.assertEqual(sorted_["sections"]["people"][0]["sections"]["appearance"]["text"], "Tall.")
        c.refresh_from_db()
        self.assertEqual(c.sections, {})  # nothing saved before Save
        saved = post(action="save", sections=sorted_["sections"]).json()
        self.assertTrue(saved["saved"])
        c.refresh_from_db()
        self.assertTrue(c.description.startswith("[Who they are]\nMara restores paintings."))
        self.assertEqual(c.sections["people"][0]["name"], "Mara")
        post(action="plain")
        c.refresh_from_db()
        self.assertEqual(c.sections, {})
        self.assertIn("[Appearance]\nTall.", c.description)  # the composed text stays
        # A card with no headings: Penafora sorts it; whatever it drops comes back in "More" (switched off)
        c.description = "A long rambling card about Mara, who is tall and dry and grew up above a bindery in the old town."
        c.save()
        answer = json.dumps({"kind": "character", "people": [{"name": "Mara", "sections": {"appearance": "tall"}}], "more": ""})
        with mock.patch("mainapp.ai_client.complete", return_value=answer):
            got = post(action="structure").json()["sections"]
        self.assertEqual(got["extra"][-1]["title"], "The card as it was")
        self.assertFalse(got["extra"][-1]["on"])
        other = get_user_model().objects.create_user(username="other", password="pw12345!")
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_a_persona_from_sections(self):
        self.script = [("Here you are.", [self.call("propose_persona", name="Sam",
                                                    sections={"identity": "A courier.", "appearance": "Wiry, scarred knuckles.",
                                                              "wants": "To pay off the bike."})])]
        data = self.api(action="say", text="me").json()
        proposal = data["state"]["proposals"][0]
        self.api(action="apply", id=proposal["id"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.persona_description,
                         "[Name & pronouns]\nA courier.\n\n[Appearance]\nWiry, scarred knuckles.\n\n[Connection to the story]\nTo pay off the bike.")
        from mainapp import card_sections
        found, rest = card_sections.split_persona(self.user.persona_description + "\n\nLoves plums.")
        self.assertEqual(found["appearance"], "Wiry, scarred knuckles.")
        self.assertEqual(found["connection"], "To pay off the bike.\n\nLoves plums.")  # after a part: in that part


class StoryMemoryTests(ChatPromptTests):
    """Story memory (mainapp/story_memory.py): milestones per scene, facts and who knows them, who is who,
    relationship routes from the card's temperament, the Summary panel's tab, and what the model reads."""

    ANSWER = {"continues": False, "title": "The third sublevel", "where": "Dottore's lab, third sublevel", "when": "night",
              "who": ["Rose", "Ivan"],
              "summary": "Rose met Ivan, Dottore's new guard on the third sublevel, who let her pass for a vial of ink.",
              "facts": [{"fact": "Rose carries a forged pass.", "known_by": ["Rose"], "hidden_from": ["Ivan"]}],
              "people": [{"name": "Ivan", "kind": "person", "identity": "Dottore's new guard on the third sublevel"}],
              "relationships": [{"from": "Rose", "to": "Ivan", "step": 1, "trust": 1, "why": "He let her pass."}]}

    def test_a_new_chat_uses_memory_and_flags_the_update_every_four_messages(self):
        first = self.post({"action": "chat", "message": "One"}).json()  # greeting + 2 = 3
        self.assertFalse(first["memory_due"])
        self.assertFalse(first["summary_due"])
        second = self.post({"action": "chat", "message": "Two"}).json()  # 5
        self.assertTrue(second["memory_due"])
        from mainapp import chats
        self.assertEqual(chats.read(self.character.chats.first())["summary_mode"], "memory")

    def test_an_update_writes_a_milestone_the_model_then_reads(self):
        from unittest import mock
        self.post({"action": "chat", "message": "I show the guard my pass."})
        self.post({"action": "chat", "message": "I walk on."})
        with mock.patch("mainapp.story_memory.ai_client.complete", return_value=json.dumps(self.ANSWER)) as call:
            d = self.post({"action": "memory_run"}).json()
        self.assertTrue(d["success"])
        self.assertIn("they meet Ivan, Dottore's new guard", call.call_args[0][2][0]["content"])  # the prompt's rule
        m = d["memory"]["milestones"][0]
        self.assertEqual((m["title"], m["open"], m["from"], m["to"]), ("The third sublevel", True, 0, 5))
        self.assertEqual(d["memory"]["people"][0]["identity"], "Dottore's new guard on the third sublevel")
        self.assertEqual(d["left"], 0)
        self.post({"action": "chat", "message": "And then?"})
        system = "\n".join(x["content"] for x in self.sent[-1]["messages"] if x["role"] == "system")
        self.assertIn("[Story memory]", system)
        self.assertIn("Rose met Ivan, Dottore's new guard", system)
        self.assertIn("Rose knows: Rose carries a forged pass", system)  # 🔐 as the holder's own knowledge
        self.assertNotIn("NOT known to", system)  # never a list of who doesn't know (that's what leaks it)
        # The panel switches this chat to the manual summary: memory isn't sent any more
        self.post({"action": "memory_mode", "mode": "manual"})
        self.post({"action": "chat", "message": "Later."})
        system = "\n".join(x["content"] for x in self.sent[-1]["messages"] if x["role"] == "system")
        self.assertNotIn("[Story memory]", system)

    def test_a_chat_from_before_stays_on_the_manual_summary(self):
        from mainapp import story_memory
        self.assertEqual(story_memory.mode_of({"messages": [1, 2, 3, 4, 5]}), "manual")
        self.assertEqual(story_memory.mode_of({"summary_parts": [{"text": "x"}], "messages": [1]}), "manual")
        self.assertEqual(story_memory.mode_of({"messages": [1]}), "memory")
        from users.models import TaskSetting
        TaskSetting.objects.create(user=self.user, task="memory", enabled=False)
        self.assertEqual(story_memory.chat_mode(self.user, {"messages": [1]}), "manual")

    def test_scenes_continue_close_and_never_grow_forever(self):
        from mainapp import story_memory as M
        mem = M.fold(M.empty(), {"continues": False, "title": "A", "summary": "First."}, 0, 4)
        mem = M.fold(mem, {"continues": True, "title": "A", "summary": "First, then more."}, 4, 8)
        self.assertEqual(len(mem["milestones"]), 1)
        self.assertEqual((mem["milestones"][0]["to"], mem["milestones"][0]["summary"]), (8, "First, then more."))
        mem = M.fold(mem, {"continues": False, "close_with": "They left.", "title": "B", "summary": "Second."}, 8, 12)
        self.assertEqual([(m["title"], m["open"]) for m in mem["milestones"]], [("A", False), ("B", True)])
        self.assertTrue(mem["milestones"][0]["summary"].endswith("They left."))
        long = M.fold(M.empty(), {"title": "Long", "summary": "x"}, 0, 4)
        long = M.fold(long, {"continues": True, "summary": "y"}, 4, 40)  # past MAX_SCENE: a new one starts
        self.assertEqual(len(long["milestones"]), 2)
        # Messages deleted: what memory knew of them goes
        trimmed = M.trim_to(mem, 6)
        self.assertEqual([m["title"] for m in trimmed["milestones"]], ["A"])
        self.assertTrue(trimmed["milestones"][0]["stale"])

    def test_relationships_start_from_the_temperament_and_move_a_step_at_a_time(self):
        from mainapp import card_sections, story_memory as M
        self.character.sections = card_sections.clean({"people": [{"name": "Rose", "sections": {"appearance": "Tall."},
                                                                    "temperament": {"pace": "slow", "route": "enemies"}}]})
        change = lambda: {"relationships": [{"from": "Rose", "to": "Sam", "step": 1, "tension": 2, "why": "A fight."}], "summary": "x"}
        mem = M.fold(M.empty(), change(), 0, 4, self.character)
        r = mem["relationships"][0]
        self.assertEqual((r["route"], r["stage"], r["pace"]), ("enemies", "stranger", "slow"))
        mem = M.fold(mem, {**change(), "continues": True}, 4, 8, self.character)  # 2 points, slow needs 3
        self.assertEqual(mem["relationships"][0]["stage"], "stranger")
        mem = M.fold(mem, {**change(), "continues": True}, 8, 12, self.character)
        self.assertEqual(mem["relationships"][0]["stage"], "wary")
        for i in range(3):  # the same milestone again: never a second step in it
            mem = M.fold(mem, {**change(), "continues": True}, 12 + i, 13 + i, self.character)
        self.assertEqual(mem["relationships"][0]["stage"], "wary")
        mem = M.fold(mem, {"continues": False, "summary": "y", "relationships": [{"from": "Rose", "to": "Sam", "route": "enemies_to_lovers", "why": "A truce."}]}, 16, 20, self.character)
        self.assertEqual((mem["relationships"][0]["route"], mem["relationships"][0]["stage"]), ("enemies_to_lovers", "grudging respect"))
        text = M.prompt_text(mem)
        self.assertIn("Rose toward Sam: grudging respect (route: enemies to lovers; trust", text)

    def test_cutting_memory_rolls_relationships_back(self):
        from mainapp import story_memory as M
        ch = lambda a, b, t, why: {"from": a, "to": b, "trust": t, "why": why}
        mem = M.fold(M.empty(), {"summary": "1", "relationships": [ch("Rose", "Sam", 2, "Saved her.")]}, 0, 4)
        mem = M.fold(mem, {"summary": "2", "relationships": [ch("Rose", "Sam", -2, "Lied."), ch("Sam", "Ivan", 1, "Met.")]}, 4, 8)
        mem = M.fold(mem, {"summary": "3", "relationships": [ch("Rose", "Sam", -2, "Betrayed.")]}, 8, 12)
        self.assertEqual(mem["relationships"][0]["trust"], 3)
        cut = M.trim_to(mem, 6)  # inside the second scene: back to after the first
        self.assertEqual([(r["from"], r["to"], r["trust"]) for r in cut["relationships"]], [("Rose", "Sam", 7)])
        self.assertEqual(mem["relationships"][0]["trust"], 3)  # the original is untouched
        self.assertEqual(len(mem["relationships"]), 2)

    def test_the_panel_edits_and_old_chats_build_in_chunks(self):
        from unittest import mock
        from mainapp import chats
        for i in range(10):
            self.post({"action": "chat", "message": f"Message {i}"})
        chat = self.character.chats.first()
        chats.write(chat, {**chats.read(chat), "summary_mode": "manual", "memory": {}})
        self.post({"action": "memory_mode", "mode": "memory"})
        with mock.patch("mainapp.story_memory.ai_client.complete", return_value=json.dumps(self.ANSWER)):
            d = self.post({"action": "memory_run", "catch_up": True}).json()
            self.assertEqual(d["left"], 21 - 16)
            d = self.post({"action": "memory_run", "catch_up": True}).json()
        self.assertEqual(d["left"], 0)
        mid = d["memory"]["milestones"][-1]["id"]
        d = self.post({"action": "memory_edit", "kind": "milestone", "id": mid, "title": "Mine", "summary": "My words."}).json()
        self.assertEqual(d["memory"]["milestones"][-1]["summary"], "My words.")
        d = self.post({"action": "memory_edit", "kind": "relationship", "id": "0", "stage": "friend"}).json()
        self.assertEqual(d["memory"]["relationships"][0]["stage"], "friend")
        fid = d["memory"]["facts"][0]["id"]
        d = self.post({"action": "memory_edit", "kind": "fact", "id": fid, "hidden_from": "Ivan, Sam"}).json()
        self.assertEqual(d["memory"]["facts"][0]["hidden_from"], ["Ivan", "Sam"])
        self.post({"action": "edit", "index": 3, "text": "Changed."})
        self.assertTrue(any(m.get("stale") for m in chats.read(chat)["memory"]["milestones"]))
        d = self.post({"action": "memory_settings", "every": 6}).json()
        self.assertEqual(d["every"], 6)

    def test_bulba_watch_sees_the_secrets(self):
        from mainapp import chats, story_memory
        from mainapp.bulba import memory
        self.post({"action": "chat", "message": "Hi"})
        chat = self.character.chats.first()
        mem = story_memory.fold(story_memory.empty(), self.ANSWER, 0, 3)
        chats.write(chat, {**chats.read(chat), "memory": mem, "summary_mode": "memory"})
        saw = memory.what_the_ai_saw(chat)
        self.assertEqual(saw["mode"], "memory")
        self.assertIn("Rose carries a forged pass. (NOT known to Ivan)", saw["secrets"])


for _name in [n for n in dir(ChatPromptTests) if n.startswith("test_")]:
    if not hasattr(StoryMemoryTests, _name) or getattr(StoryMemoryTests, _name) is getattr(ChatPromptTests, _name):
        setattr(StoryMemoryTests, _name, None)  # the chat tests run once, in their own class


class MemoryModelTests(TestCase):
    def test_story_memory_runs_where_the_summary_does_unless_it_has_its_own(self):
        from mainapp import ai_client
        from users.models import ConnectionProfile, TaskSetting
        user = get_user_model().objects.create_user(username="mm", password="pw12345!")
        main = ConnectionProfile.objects.create(user=user, name="Main", api_key="k", model="big/model")
        cheap = ConnectionProfile.objects.create(user=user, name="Cheap", api_key="k", model="small/model")
        self.assertEqual(ai_client.resolve(user, "memory")[1], "big/model")
        TaskSetting.objects.create(user=user, task="summary", profile=cheap)
        self.assertEqual(ai_client.resolve(user, "memory")[1], "small/model")
        TaskSetting.objects.create(user=user, task="memory", profile=main, model="own/model")
        self.assertEqual(ai_client.resolve(user, "memory")[1], "own/model")


class CardLookAndQuickViewTests(StoryMemoryTests):
    """The Characters page dresses each card in the character's colour; the chat's quick view shows the card and,
    from story memory, where the relationship stands."""

    def test_the_list_card_carries_the_characters_colour_kind_and_route(self):
        from mainapp import card_sections
        from mainapp.templatetags.custom_filters import card_look
        self.character.theme = {"dialogue_color": "#4dd0e1", "bg": "/static/x.webp"}
        self.character.sections = card_sections.clean({"kind": "ensemble", "people": [
            {"name": "Rose", "sections": {"appearance": "Tall."}, "temperament": {"route": "enemies"}}, {"name": "Bo"}]})
        self.character.save()
        look = card_look(self.character)
        self.assertEqual((look["color"], look["bg"], look["badge"], look["route"]), ("#4dd0e1", "/static/x.webp", "👥 2", "⚔️ Enemies"))
        page = self.client.get(reverse("characters_list"))
        self.assertContains(page, "--card-accent: #4dd0e1;")
        self.assertContains(page, "⚔️ Enemies")

    def test_the_quick_view_shows_the_card_and_the_relationship_in_this_chat(self):
        from mainapp import card_sections, chats, story_memory
        self.character.sections = card_sections.clean({"people": [{"name": "Rose", "sections": {
            "identity": "A courier for {{user}}'s guild.", "appearance": "Short, red coat."},
            "temperament": {"pace": "slow", "route": "rivals", "start": "wary"}}]})
        self.character.save()
        self.post({"action": "chat", "message": "Hi"})
        chat = self.character.chats.first()
        mem = story_memory.fold(story_memory.empty(), self.ANSWER, 0, 3, self.character)
        chats.write(chat, {**chats.read(chat), "memory": mem, "summary_mode": "memory"})
        d = self.client.get(reverse("character_quick", args=[self.character.slug]) + f"?chat={chat.id}").json()
        self.assertEqual(d["people"][0]["appearance"], "Short, red coat.")
        self.assertNotIn("{{user}}", d["people"][0]["identity"])
        self.assertEqual(d["people"][0]["route"], "Rivals")
        self.assertEqual(d["relationships"][0]["from"], "Rose")
        self.assertEqual(d["met"][0]["name"], "Ivan")
        self.assertTrue(d["memory_on"])
        self.assertContains(self.client.get(self.url), "quick_card.js")
        other = get_user_model().objects.create_user(username="nosy", password="pw12345!")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("character_quick", args=[self.character.slug])).status_code, 404)


for _name in [n for n in dir(StoryMemoryTests) if n.startswith("test_")]:
    if getattr(CardLookAndQuickViewTests, _name, None) is getattr(StoryMemoryTests, _name, None):
        setattr(CardLookAndQuickViewTests, _name, None)


class BulbaConnectionsTests(BulbaTests):
    """Penafora switches models and connections as cards they Apply, and never sees a key."""

    def test_read_shows_no_key_and_use_new_model_apply_and_undo(self):
        from mainapp import ai_client
        from users.models import ConnectionProfile
        self.script = [("Here's what runs where.", [self.call("read_connections")])]
        self.api(action="say", text="what model am I on?")
        read = [m for m in self.bulba_calls[-1]["messages"] if m.get("role") == "tool"][-1]["content"]
        self.assertIn("anthropic/claude-opus-5.5", read)
        self.assertNotIn("sk-or-secret", read)
        # A new connection with the same key and a cheaper model, used for story memory at once
        self.script = [("Here.", [self.call("propose_connection_change", action="new", name="Cheap", copy_key_from="Main",
                                            model="google/gemini-3.8-flash", job="memory")])]
        p = self.api(action="say", text="cheaper memory please").json()["state"]["proposals"][-1]
        self.assertEqual(p["kind"], "connections")
        self.api(action="apply", id=p["id"])
        cheap = ConnectionProfile.objects.get(user=self.user, name="Cheap")
        self.assertEqual((cheap.api_key, cheap.model), ("sk-or-secret", "google/gemini-3.8-flash"))
        self.assertEqual(ai_client.resolve(self.user, "memory")[0].name, "Cheap")
        self.api(action="undo", id=p["id"])
        self.assertFalse(ConnectionProfile.objects.filter(user=self.user, name="Cheap").exists())
        self.assertEqual(ai_client.resolve(self.user, "memory")[0].name, "Main")
        # The chat on another model
        self.script = [("Done.", [self.call("propose_connection_change", action="use", connection="Main", model="deepseek/deepseek-v4-pro")])]
        p = self.api(action="say", text="switch").json()["state"]["proposals"][-1]
        self.api(action="apply", id=p["id"])
        self.assertEqual(ai_client.resolve(self.user, "chat")[1], "deepseek/deepseek-v4-pro")
        # A bare name isn't a model id
        self.script = [("Hm.", [self.call("propose_connection_change", action="model", connection="Main", model="opus")])]
        self.api(action="say", text="opus")
        err = [m for m in self.bulba_calls[-1]["messages"] if m.get("role") == "tool"][-1]["content"]
        self.assertIn("full id", err)


class ChatLookTests(BulbaTests):
    """Custom chat looks: a recipe Penafora fills, checked here, turned into the chat page's styles."""
    PURPL = {"name": "Purpl", "base": "light", "colors": {"page": "#d9cdee", "text": "#1f1a2e", "accent": "#7a5cc7",
                                                          "outline": "url(evil)"},
             "font": "gaegu", "bold": True, "bubble": {"shape": "wobbly", "outline": "sketch", "shadow": "offset", "name_tag": "tab"},
             "frame": "sticker", "background": "blobs", "texture": "grain", "effect": "sparkles", "sound": "soft",
             "buttons": "sticker", "extra": "<script>"}

    def test_the_recipe_is_checked_and_becomes_styles(self):
        from mainapp import chat_looks
        r = chat_looks.clean({**self.PURPL, "frame": "spaceship", "font": "Comic Sans; } body { display:none"})
        self.assertEqual(r["colors"]["outline"], chat_looks.DEFAULTS["light"]["outline"])  # not a colour: the default
        self.assertEqual((r["frame"], r["font"]), ("circle", "system"))
        self.assertNotIn("extra", r)
        css = chat_looks.css(self.PURPL, 'Il "Dottore"', "Sam")
        self.assertIn("body.skin-custom", css)
        self.assertIn('--look-char: "Il \\"Dottore\\""', css)
        self.assertIn("'Gaegu', 'Pangolin', cursive", css)  # Cyrillic letters in a look-alike
        self.assertNotIn("url(evil)", css)
        self.assertIn("family=Gaegu:wght@400;700&family=Pangolin", chat_looks.fonts_url(self.PURPL))

    def test_bulba_proposes_a_look_and_the_chat_wears_it(self):
        from mainapp.models import Character
        c = Character.objects.create(name="Ant", slug="ant-look", author=self.user, initial_message="Hi.")
        from mainapp.models import BulbaSession
        self.api(action="say", text="hi")
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        session.focus = c
        session.save()
        self.script = [("Here's purpl.", [self.call("read_look_options"), self.call("propose_chat_look", look=self.PURPL)])]
        p = self.api(action="say", text="make it look like this picture").json()["state"]["proposals"][-1]
        self.assertEqual(p["kind"], "chat_look")
        self.assertIn("Gaegu", json.dumps(p["summary"]))
        self.api(action="apply", id=p["id"])
        c.refresh_from_db()
        self.assertEqual((c.theme["skin"], c.theme["look"]["name"]), ("custom", "Purpl"))
        page = self.client.get(reverse("chat", args=[c.slug]))
        self.assertContains(page, "skin-custom")
        self.assertContains(page, "fonts.googleapis.com/css2?family=Gaegu")
        self.assertContains(page, "chat_look.js")
        self.assertContains(page, 'data-skin="custom"')
        self.api(action="undo", id=p["id"])
        c.refresh_from_db()
        self.assertNotIn("look", c.theme)
        self.assertNotContains(self.client.get(reverse("chat", args=[c.slug])), "skin-custom")


class ChatLookChangeTests(ChatLookTests):
    def test_small_changes_by_bulba_or_by_hand_and_only_safe_pictures(self):
        from mainapp import chat_looks
        from mainapp.models import BulbaSession, Character
        r = chat_looks.clean({"background": "picture", "picture": "https://evil.example/x.png"})
        self.assertEqual((r["background"], r["picture"]), ("gradient", ""))  # not one of the app's pictures
        r = chat_looks.clean({"background": "picture", "picture": "/static/defaults/backgrounds/desert.webp", "veil": 140})
        self.assertEqual((r["picture"], r["veil"]), ("/static/defaults/backgrounds/desert.webp", 90))
        self.assertIn("url('/static/defaults/backgrounds/desert.webp')", chat_looks.css(r))
        c = Character.objects.create(name="Ant", slug="ant-change", author=self.user, initial_message="Hi.",
                                     theme={"skin": "custom", "look": chat_looks.clean(self.PURPL)})
        self.api(action="say", text="hi")
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        session.focus = c
        session.save()
        self.script = [("Darker.", [self.call("propose_chat_look", changes={"colors": {"page": "#2a2140"}})])]
        p = self.api(action="say", text="the background is a weird shade").json()["state"]["proposals"][-1]
        self.assertIn("Colour page: #d9cdee → #2a2140", p["summary"])
        self.api(action="apply", id=p["id"])
        c.refresh_from_db()
        self.assertEqual((c.theme["look"]["colors"]["page"], c.theme["look"]["font"]), ("#2a2140", "gaegu"))  # the rest stays
        # By hand, in the pen menu: only colours and the background
        resp = self.client.post(reverse("chat", args=[c.slug]), json.dumps({"action": "look_adjust", "changes": {
            "background": "picture", "picture": "/static/defaults/backgrounds/desert.webp", "veil": 40, "font": "vt323"}}),
            content_type="application/json").json()
        self.assertTrue(resp["success"])
        c.refresh_from_db()
        self.assertEqual((c.theme["look"]["background"], c.theme["look"]["font"]), ("picture", "gaegu"))


for _name in [n for n in dir(ChatLookTests) if n.startswith("test_")]:
    if getattr(ChatLookChangeTests, _name, None) is getattr(ChatLookTests, _name, None):
        setattr(ChatLookChangeTests, _name, None)


class LookPreviewAndOnboardingTests(ChatLookTests):
    def test_the_card_previews_the_look_and_the_form_sets_story_memory(self):
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession, Character
        from mainapp import ai_client
        c = Character.objects.create(name="Ant", slug="ant-preview", author=self.user, initial_message="Hi.")
        self.api(action="say", text="hi")
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        session.focus = c
        session.save()
        self.script = [("Here.", [self.call("propose_chat_look", look=self.PURPL)])]
        p = self.api(action="say", text="purple please").json()["state"]["proposals"][-1]
        page = self.client.get(reverse("bulba_look_preview", args=[p["id"]]))
        self.assertEqual(page["X-Frame-Options"], "SAMEORIGIN")  # Penafora's card frames it
        self.assertContains(page, "skin-custom")
        self.assertContains(page, "Ant")
        self.assertContains(page, "family=Gaegu")
        self.assertEqual(self.client.get(reverse("bulba_look_preview", args=["nope"])).status_code, 404)
        # The extras form's story memory row
        self.assertIn("memory", agent.extras_form_event(session, "setup")["values"])
        payload, summary = agent.form_payload("setup", {"memory": {"on": True, "interval": 6}})
        self.assertEqual(payload["memory"], {"on": True, "interval": 6})
        from users.views import apply_extras
        apply_extras(self.user, payload)
        self.assertEqual(ai_client.get_task_setting(self.user, "memory").interval, 6)
        apply_extras(self.user, {"memory": {"on": False}})
        self.assertFalse(ai_client.get_task_setting(self.user, "memory").enabled)


for _name in [n for n in dir(ChatLookTests) if n.startswith("test_")]:
    if getattr(LookPreviewAndOnboardingTests, _name, None) is getattr(ChatLookTests, _name, None):
        setattr(LookPreviewAndOnboardingTests, _name, None)


class TomatoBannerTests(TomatoMachineTests):
    """🏮 Banners on the Sauce-o-Matic: a seasonal one with rate-ups and guarantees, the standard one for the rest."""
    from datetime import date
    NOV, JAN = date(2026, 11, 16), date(2027, 1, 10)

    def test_the_seasonal_banner_runs_in_its_months_and_holds_its_own_things(self):
        from mainapp import tomato_machine as M
        self.assertTrue(M.banner_open("lantern", self.NOV))
        self.assertFalse(M.banner_open("lantern", self.JAN))
        self.assertEqual(M.banner_ends("lantern", self.NOV).isoformat(), "2026-11-30")
        standard = {p["id"] for t in ("common", "rare", "legendary") for p in M.pool(t, self.NOV)}
        self.assertFalse(standard & {"lantern_tomato", "gardener_death", "jack_lantern", "trail_wisp", "companion_lantern"})
        self.assertIn("seed_monster", standard)  # seeds are always in the machine; cosmetics are seasonal
        self.give(1)
        with self.assertRaises(ValueError):
            M.spin(self.user, 1, today=self.JAN, banner="lantern")
        public = M.public(self.score, self.NOV)
        self.assertEqual([b["id"] for b in public["banners"]], ["lantern", "standard"])
        self.assertEqual([b["id"] for b in M.public(self.score, self.JAN)["banners"]], ["standard"])

    def test_rate_up_guarantee_after_a_miss_and_its_own_pity(self):
        # (the state a spin returns is today's: pinned to November, when Lantern Night runs)
        from datetime import datetime, timezone as dt_tz
        from unittest import mock as _mock
        with _mock.patch("mainapp.tomato_machine.timezone.now", return_value=datetime(2026, 11, 16, 12, tzinfo=dt_tz.utc)):
            self._rate_up_in_november()

    def _rate_up_in_november(self):
        from mainapp import tomato_machine as M
        self.give(5)
        # A legendary (roll .01 < 4%), then the 50/50 lost (.9): a standard legendary, and the next one is featured
        out, state = M.spin(self.user, 1, rng=self.Rolls(.01, .9), today=self.NOV, banner="lantern")
        self.assertEqual((out[0]["tier"], out[0]["promise"]), ("legendary", "lost"))
        self.assertNotIn(out[0]["id"], ("lantern_tomato", "gardener_death"))
        lantern = next(b for b in state["banners"] if b["id"] == "lantern")
        self.assertTrue(lantern["sure"])
        self.assertEqual(state["pity"]["legend"], 0)  # the standard banner's pity is its own
        # With the promise on Mr. Death, the guaranteed one is him
        M.promise(self.user, "gardener_death", banner="lantern")
        out, state = M.spin(self.user, 1, rng=self.Rolls(.01, .9), today=self.NOV, banner="lantern")
        self.assertEqual((out[0]["id"], out[0]["promise"]), ("gardener_death", "promise"))
        # A rare (roll .1): featured half the time
        out, _ = M.spin(self.user, 1, rng=self.Rolls(.1, .2), today=self.NOV, banner="lantern")
        self.assertEqual((out[0]["tier"], out[0]["id"]), ("rare", "jack_lantern"))
        with self.assertRaises(ValueError):
            M.promise(self.user, "gardener_frog", banner="lantern")  # not featured there
        with self.assertRaises(ValueError):
            M.promise(self.user, "gardener_death")  # only on its banner

    def test_the_corner_lantern_is_worn_and_mr_death_collects_his_dues(self):
        from mainapp import tomato_machine as M, tomato_garden as G
        self.score.machine = {"items": {"companion_lantern": 1, "gardener_death": 1}}
        self.score.save()
        M.equip(self.user, "companion", "companion_lantern")
        self.score.refresh_from_db()
        self.assertEqual(M.worn(self.score)["companion"], "companion_lantern")
        m = M._state(self.score)
        g = G._state(self.score)
        got = []
        for i in range(3):
            g["tiles"][f"{i},0"] = {"kind": "plant", "seed": "seed_monster", "at": 0, "boost": 0}
            got.append(G._harvest(g, m, f"{i},0"))
        self.assertEqual(got, [8, 8, 11])  # every third harvest: +3


for _name in [n for n in dir(TomatoMachineTests) if n.startswith("test_")]:
    if getattr(TomatoBannerTests, _name, None) is getattr(TomatoMachineTests, _name, None):
        setattr(TomatoBannerTests, _name, None)


class SmallFixesSixteenthTests(StoryMemoryTests):
    def test_story_colours_fill_themselves_and_purpl_is_a_ready_style(self):
        from mainapp import speaker_colors
        self.character.theme = {"speech": "story"}
        self.character.save()
        page = self.client.get(self.url)
        self.character.refresh_from_db()
        self.assertIn("Rose", self.character.theme["speech_cast"])
        self.assertTrue(self.character.theme["you_color"])
        self.assertIn(self.character.theme["you_color"], speaker_colors.for_writing_user(speaker_colors.settings(self.character), "Sam"))
        self.assertContains(page, 'data-skin="purpl"')
        self.post({"action": "set_skin", "skin": "purpl"})
        page = self.client.get(self.url)
        self.assertContains(page, "skin-custom")
        self.assertContains(page, "light-style")  # deeper speech shades on its light bubbles
        self.assertNotContains(page, 'id="lookAdjust"')  # a ready look isn't theirs to adjust


for _name in [n for n in dir(StoryMemoryTests) if n.startswith("test_")]:
    if getattr(SmallFixesSixteenthTests, _name, None) is getattr(StoryMemoryTests, _name, None):
        setattr(SmallFixesSixteenthTests, _name, None)


class BatchTwoSeventeenthTests(StoryMemoryTests):
    def test_mimo_gets_the_thinking_leash_and_room_for_it(self):
        from mainapp import thinking
        self.assertTrue(thinking.needs_leash("xiaomi/mimo-v2.6-pro", "default"))
        self.assertFalse(thinking.needs_leash("xiaomi/mimo-v2.6-pro", "off"))
        self.assertFalse(thinking.needs_leash("anthropic/claude-opus-5.5", "full"))
        msgs, params = thinking.leash([{"role": "user", "content": "Hi\\n\\n[Director's note for this reply: rain]"}], {"max_tokens": 1000})
        self.assertLess(msgs[-1]["content"].index("How to think"), msgs[-1]["content"].index("Director's note"))
        self.assertEqual(params["max_tokens"], 1000 + thinking.LEASH_ROOM)

    def test_a_thinking_block_can_be_deleted(self):
        from mainapp import chats
        self.post({"action": "chat", "message": "Hi"})
        chat = self.character.chats.first()
        data = chats.read(chat)
        data["messages"][-1] = chats.with_reasoning(data["messages"][-1], "I should greet them.")
        chats.write(chat, data)
        self.assertTrue(self.post({"action": "delete_thoughts", "index": len(data["messages"]) - 1}).json()["success"])
        self.assertEqual(chats.reasoning_of(chats.read(chat)["messages"][-1]), "")

    def test_the_extras_page_shows_each_characters_trackers_and_story_memory(self):
        page = self.client.get(reverse("users:extras"))
        self.assertContains(page, "Each character's trackers")
        self.assertContains(page, reverse("tracker_setup", args=[self.character.slug]))
        self.assertContains(page, 'name="memory"')


for _name in [n for n in dir(StoryMemoryTests) if n.startswith("test_")]:
    if getattr(BatchTwoSeventeenthTests, _name, None) is getattr(StoryMemoryTests, _name, None):
        setattr(BatchTwoSeventeenthTests, _name, None)


class ExtraMoodsTests(StoryMemoryTests):
    PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00"
           b"\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")

    def test_own_moods_are_uploaded_picked_and_shown(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from mainapp import sprites, views
        url = reverse("character_moods", args=[self.character.slug])
        d = self.client.post(url, {"emotion": "Smug!", "picture": SimpleUploadedFile("s.png", self.PNG, "image/png")}).json()
        self.assertIn("smug", d["first"])
        self.character.refresh_from_db()
        self.assertIn("smug", sprites.emotions(self.character))
        self.assertEqual(views._photo(self.character, "photo", "smug"), d["first"]["smug"])
        self.assertEqual(self.client.post(url, {"emotion": "happy", "picture": SimpleUploadedFile("h.png", self.PNG, "image/png")}).status_code, 400)
        d = self.client.post(url, json.dumps({"remove": "smug"}), content_type="application/json").json()
        self.assertEqual(d["first"], {})


for _name in [n for n in dir(StoryMemoryTests) if n.startswith("test_")]:
    if getattr(ExtraMoodsTests, _name, None) is getattr(StoryMemoryTests, _name, None):
        setattr(ExtraMoodsTests, _name, None)


class RewriteLineTests(BulbaTests):
    def test_a_silent_rewrite_gets_a_line_from_bulba(self):
        from unittest import mock
        from mainapp.bulba import agent
        from mainapp.models import BulbaSession
        self.api(action="say", text="hi")
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        fake = ({"rewritten_reply": "x"}, [{"type": "samples", "samples": [{"label": "Again", "text": "x"}], "retry_id": "r1"}])
        self.script = [("", [self.call("write_samples")])]
        with mock.patch.dict(agent.HANDLERS, {"write_samples": lambda s, a: fake}), \
                mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            events = agent.run_turn(session, "rewrite it")
        self.assertEqual(events[-1]["type"], "bulba")
        self.assertIn("Use this in the chat", events[-1]["text"])


for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(RewriteLineTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(RewriteLineTests, _name, None)


class JobsContextTests(BulbaTests):
    def test_bulba_and_the_extras_page_limit_what_background_jobs_read(self):
        from mainapp import ai_client
        self.script = [("Done.", [self.call("propose_extras", jobs_context=24000)])]
        p = self.api(action="say", text="my summaries cost too much").json()["state"]["proposals"][-1]
        self.assertIn("24,000", json.dumps(p["summary"]))
        self.api(action="apply", id=p["id"])
        for task in ("summary", "memory", "trackers"):
            self.assertEqual(ai_client.get_task_setting(self.user, task).context, 24000)
        self.api(action="undo", id=p["id"])
        self.assertIsNone(ai_client.get_task_setting(self.user, "summary").context)
        self.client.post(reverse("users:extras"), json.dumps({"jobs_context": 16384}), content_type="application/json")
        self.assertEqual(ai_client.get_task_setting(self.user, "memory").context, 16384)


for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(JobsContextTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(JobsContextTests, _name, None)


class GardenCrewTests(TomatoMachineTests):
    def test_the_newer_gardeners_do_their_jobs(self):
        from unittest import mock
        from mainapp import tomato_garden as G, tomato_machine as M
        self.assertEqual({M.BY_ID[p]["tier"] for p in ("gardener_kid", "gardener_hedgehog", "gardener_bees", "gardener_owl", "gardener_chef")},
                         {"common", "rare", "legendary"})
        m = M._state(self.score)
        m["items"].update({"gardener_kid": 1, "gardener_bees": 1})
        m["crew"] = ["gardener_kid", "gardener_bees"]
        self.assertAlmostEqual(G.growth("seed_carrot", m), 1.10)  # Pip's small can
        self.assertAlmostEqual(G.growth("seed_rose", m), 1.50)  # and Ottilie's bees, for flowers
        g = G._state(self.score)
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_rose", "at": 0, "boost": 0}
        G._harvest(g, m, "0,0", rng=self.Rolls(.99, .1))  # no mutation; 1 in 3: honey
        self.assertEqual(g["shelf"].get("honey"), 1)
        m["items"]["gardener_hedgehog"] = 1
        m["crew"] = ["gardener_hedgehog"]
        before = m["items"].get("seed_tomato", 0)
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_carrot", "at": 0, "boost": 0}
        G._harvest(g, m, "0,0", rng=self.Rolls(.99, .1))  # 1 in 6: a seed in the hedge
        self.assertEqual(m["items"]["seed_tomato"], before + 1)
        m["items"]["gardener_owl"] = 1
        m["crew"] = ["gardener_owl"]
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
        self.enterContext(mock.patch.object(G, "MUTATION_ODDS", 20))
        with mock.patch.object(G, "_night", return_value=True):
            G._harvest(g, m, "0,0", rng=self.Rolls(.08, .9))
            self.assertIsNotNone(g.get("mutation"))  # 2 in 20 at night
        with mock.patch.object(G, "_night", return_value=False):
            g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
            g["mutation"] = None
            G._harvest(g, m, "0,0", rng=self.Rolls(.08, .9))
            self.assertIsNone(g["mutation"])  # 1 in 20 by day

    def test_their_own_gardener_from_the_start(self):
        from mainapp import tomato_garden as G, tomato_machine as M
        self.score.machine = {"items": {}}
        self.score.save()
        state = G.public(self.score)
        self.assertEqual([x["id"] for x in state["gardeners"]], ["gardener_mine"])  # at work with nothing else
        self.assertEqual(state["prizes"]["gardener_mine"]["name"], "Your little gardener")
        m = M._state(self.score)
        self.assertAlmostEqual(G.growth("seed_tomato", m), 1.15)
        self.assertAlmostEqual(G.growth("seed_carrot", m), 1.0)
        variant = next((k for k, c in G.CROPS.items() if c.get("base") == "seed_tomato"), None)
        if variant:
            self.assertAlmostEqual(G.growth(variant, m), 1.15)  # a tomato mutation is still a tomato
        G.act(self.user, {"action": "crew", "id": "gardener_mine", "on": False})
        self.score.refresh_from_db()
        self.assertAlmostEqual(G.growth("seed_tomato", M._state(self.score)), 1.0)  # resting: no boost

    def test_the_maker(self):
        from mainapp import tomato_garden as G
        self.score.machine = {"items": {}}
        self.score.save()
        G.act(self.user, {"action": "me_look", "look": {"name": "Tomasz", "hat": "beanie", "hat_color": "p", "shirt": "y"}})
        self.score.refresh_from_db()
        state = G.public(self.score)
        self.assertEqual(state["me"]["name"], "Tomasz")
        self.assertEqual((state["me"]["hat"], state["me"]["hat_color"], state["me"]["shirt"]), ("beanie", "p", "y"))
        self.assertEqual(state["me"]["hair"], "short")  # untouched parts keep their default
        self.assertEqual(state["prizes"]["gardener_mine"]["name"], "Tomasz")
        with self.assertRaises(ValueError):
            G.act(self.user, {"action": "me_look", "look": {"hat": "crown-of-thorns"}})
        G.act(self.user, {"action": "crew", "id": "gardener_mine", "on": False})
        self.score.refresh_from_db()
        self.assertIn("Tomasz went to rest", G.public(self.score)["log"][0]["text"])

    def test_three_gardeners_at_work_the_rest_in_the_shed(self):
        from mainapp import tomato_garden as G
        self.score.machine = {"items": {"gardener_farmer": 1, "gardener_frog": 1, "gardener_robot": 1, "gardener_witch": 1}}
        self.score.save()
        self.score.refresh_from_db()
        state = G.public(self.score)
        self.assertEqual(len(state["gardeners"]), 3)
        self.assertEqual([x["id"] for x in state["shed"]], ["gardener_witch", "gardener_mine"])  # theirs too
        with self.assertRaises(ValueError):
            G.act(self.user, {"action": "crew", "id": "gardener_witch", "on": True})
        G.act(self.user, {"action": "crew", "id": "gardener_frog", "on": False})
        G.act(self.user, {"action": "crew", "id": "gardener_witch", "on": True})
        from mainapp import tomato_machine as M
        self.score.refresh_from_db()
        m = M._state(self.score)
        self.assertTrue(G._has(m, "gardener_witch"))
        self.assertFalse(G._has(m, "gardener_frog"))  # resting: no extra compost from him


for _name in [n for n in dir(TomatoMachineTests) if n.startswith("test_")]:
    if getattr(GardenCrewTests, _name, None) is getattr(TomatoMachineTests, _name, None):
        setattr(GardenCrewTests, _name, None)


class FirstSnowBannerTests(TomatoMachineTests):
    """❄️ First Snow, the December banner: the snow globe tomato, Babbo Natale, the snowman, snow trail and globe."""
    from datetime import date
    NOV, DEC, JAN = date(2026, 11, 20), date(2026, 12, 5), date(2027, 1, 10)

    def test_each_banner_runs_for_its_month(self):
        from mainapp import tomato_machine as M
        self.assertEqual([b["id"] for b in M.public(self.score, self.NOV)["banners"]], ["lantern", "standard"])
        self.assertEqual([b["id"] for b in M.public(self.score, self.DEC)["banners"]], ["winter", "standard"])
        self.assertEqual([b["id"] for b in M.public(self.score, self.JAN)["banners"]], ["standard"])
        self.assertEqual(M.banner_ends("winter", self.DEC).isoformat(), "2026-12-31")
        winter = next(b for b in M.public(self.score, self.DEC)["banners"] if b["id"] == "winter")
        self.assertTrue(winter["art"].endswith("snow_globe.png"))
        standard = {p["id"] for t in ("common", "rare", "legendary") for p in M.pool(t, self.DEC)}
        self.assertFalse(standard & {"globe_tomato", "gardener_babbo", "snowman", "trail_snow", "companion_globe"})
        self.give(1)
        out, _ = M.spin(self.user, 1, rng=self.Rolls(.01, .1), today=self.DEC, banner="winter")
        self.assertIn(out[0]["id"], ("globe_tomato", "gardener_babbo"))

    def test_babbo_natale_leaves_one_present_a_day_and_the_snowman_stands_in_the_garden(self):
        from datetime import date
        from mainapp import tomato_machine as M, tomato_garden as G
        self.score.machine = {"items": {"gardener_babbo": 1, "snowman": 1}}
        self.score.save()
        m, g = M._state(self.score), G._state(self.score)
        seed = G._babbo(g, m, today=date(2026, 12, 5))
        self.assertIn(seed, G.CROPS)
        self.assertEqual(m["items"][seed], 1)
        self.assertIsNone(G._babbo(g, m, today=date(2026, 12, 5)))  # one a day
        self.assertIsNotNone(G._babbo(g, m, today=date(2026, 12, 6)))
        self.assertIn("Babbo Natale", g["log"][0]["text"])
        state = G.act(self.user, {"action": "place", "x": 1, "y": 1, "id": "snowman"})
        self.assertEqual([t["id"] for t in state["tiles"] if t["kind"] == "decor"], ["snowman"])
        self.assertTrue(any(x["id"] == "gardener_babbo" for x in state["gardeners"]))
        m["crew"] = []  # resting in the shed: no presents
        self.assertIsNone(G._babbo(g, m, today=date(2026, 12, 7)))


for _name in [n for n in dir(TomatoMachineTests) if n.startswith("test_")]:
    if getattr(FirstSnowBannerTests, _name, None) is getattr(TomatoMachineTests, _name, None):
        setattr(FirstSnowBannerTests, _name, None)


class OrderBoardTests(TestCase):
    """📋 The garden's order board and 🧬 mutations."""
    class Rolls:
        def __init__(self, *rolls, pick=0):
            self.rolls, self.pick = list(rolls), pick

        def random(self):
            return self.rolls.pop(0) if self.rolls else .99

        def choice(self, seq):
            return seq[min(self.pick, len(seq) - 1)]

    def setUp(self):
        from mainapp.models import TomatoScore
        self.user = get_user_model().objects.create_user(username="grocer", password="pw12345!")
        self.score = TomatoScore.objects.create(user=self.user, wild=0, machine={"items": {"seed_tomato": 3}})
        from unittest import mock
        from mainapp import tomato_house as H
        patcher = mock.patch.object(H, "ENABLED", False)  # the cottage has its own tests (CottageQuestTests)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_one_new_order_a_day_up_to_three_and_they_expire(self):
        from datetime import date
        from unittest import mock
        from mainapp import tomato_machine as M, tomato_garden as G
        m, g = M._state(self.score), G._state(self.score)
        first = G._orders(g, m, rng=self.Rolls(), today=date(2026, 12, 1))
        self.assertEqual((first["needs"], first["have"]), ({"seed_tomato": first["needs"]["seed_tomato"]}, {"seed_tomato": 0}))
        self.assertTrue(100 <= first["reward"] <= 300)
        self.assertIsNone(G._orders(g, m, rng=self.Rolls(), today=date(2026, 12, 1)))  # one a day
        G._orders(g, m, rng=self.Rolls(), today=date(2026, 12, 2))
        G._orders(g, m, rng=self.Rolls(), today=date(2026, 12, 3))
        self.assertIsNone(G._orders(g, m, rng=self.Rolls(), today=date(2026, 12, 4)))  # the board is full
        self.assertEqual(len(g["orders"]), 3)
        with mock.patch.object(G, "_now", return_value=G._now() + 4 * 86400):
            G._orders(g, m, rng=self.Rolls(), today=date(2026, 12, 5))
        self.assertEqual(len(g["orders"]), 1)  # three gave up waiting, one new went up
        self.assertIn("gave up waiting", " ".join(x["text"] for x in g["log"]))

    def test_harvests_go_to_the_shelf_and_are_given_to_orders_which_pay_tomatoes(self):
        from mainapp import tomato_machine as M, tomato_garden as G
        m, g = M._state(self.score), G._state(self.score)
        g["orders"] = [{"id": 1, "needs": {"seed_tomato": 2}, "have": {"seed_tomato": 0}, "reward": 160,
                        "from": "the bakery", "posted": 0, "due": G._now() + 3600}]
        for i in range(3):
            g["tiles"][f"{i},0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
            self.assertEqual(G._harvest(g, m, f"{i},0", rng=self.Rolls()), 2)  # compost as usual
        self.assertEqual((g["shelf"], g["orders"][0]["have"]), ({"seed_tomato": 3}, {"seed_tomato": 0}))  # nothing given yet
        self.assertEqual(G.give(g, m, 1), 2)  # handed over: only what the order needs
        self.assertEqual((g["orders"], m["earned"], g["filled"], g["shelf"]), ([], 160, 1, {"seed_tomato": 1}))
        with self.assertRaises(ValueError):
            G.give(g, m, 1)  # gone
        g["shelf"] = {"seed_carrot": G.SHELF_MAX}
        g["tiles"]["5,0"] = {"kind": "plant", "seed": "seed_carrot", "at": 0, "boost": 0}
        G._harvest(g, m, "5,0", rng=self.Rolls())
        self.assertEqual(g["shelf"]["seed_carrot"], G.SHELF_MAX)  # a full shelf: composted
        self.score.machine, self.score.garden = m, g
        self.score.wild, self.score.month, self.score.month_wild = 200, tomatoes_month(), 200
        self.score.save()
        self.assertEqual(M.spins_left(self.score), 2)  # one on the house + (200 thrown + 160 earned) // 300
        self.assertEqual(M.public(self.score)["toward"], 60)
        from mainapp import tomatoes
        self.assertEqual(tomatoes.board(self.user)["me"]["wild"], 200)  # the leaderboard counts throws only

    def test_mutations_triple_compost_or_give_a_spin_and_go_in_the_almanac(self):
        from mainapp import tomato_machine as M, tomato_garden as G
        m, g = M._state(self.score), G._state(self.score)
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
        self.assertEqual(G._harvest(g, m, "0,0", rng=self.Rolls(.01, .9)), 6)  # a common one: triple compost
        self.assertEqual(g["almanac"], {"heart_tomato": 1})
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
        self.assertEqual(G._harvest(g, m, "0,0", rng=self.Rolls(.01, .1)), 2)  # the rare one: a spin
        self.assertEqual((g["almanac"]["golden_tomato"], m["bonus"], g["mutation"]["id"]), (1, 1, "golden_tomato"))
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
        self.assertEqual(G._harvest(g, m, "0,0", rng=self.Rolls(.06)), 2)  # 1 in 20: most harvests are plain
        self.score.machine, self.score.garden = m, g
        self.score.save()
        state = G.public(self.score)
        self.assertEqual(sum(1 for a in state["almanac"] if a["got"]), 2)
        self.assertEqual(state["mutation_odds"], 20)

    def test_mutations_sit_on_the_shelf_as_themselves_until_used(self):
        from mainapp import tomato_machine as M, tomato_garden as G
        m, g = M._state(self.score), G._state(self.score)
        for roll in (.01, .01, .1):  # two heart-shaped, one golden
            g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
            G._harvest(g, m, "0,0", rng=self.Rolls(.01, .9 if roll == .01 else .1))
        self.assertEqual(g["odd_shelf"]["seed_tomato"], {"heart_tomato": 2, "golden_tomato": 1})
        g["shelf"]["seed_tomato"] = 2  # one used up in the pot: the rare one stays longest
        self.assertEqual(G.tidy_odd_shelf(g), {"seed_tomato": {"golden_tomato": 1, "heart_tomato": 1}})
        self.score.machine, self.score.garden = m, g
        self.score.save()
        jars = G.public(self.score)["odd_shelf"]["seed_tomato"]
        self.assertEqual({(j["id"], j["n"], j["seed"]) for j in jars},
                         {("golden_tomato", 1, "seed_golden_tomato"), ("heart_tomato", 1, "seed_heart_tomato")})

    def test_a_mutation_gives_its_seed_and_a_planted_one_can_come_out_as_itself(self):
        from mainapp import tomato_machine as M, tomato_garden as G
        m, g = M._state(self.score), G._state(self.score)
        g["tiles"]["0,0"] = {"kind": "plant", "seed": "seed_tomato", "at": 0, "boost": 0}
        G._harvest(g, m, "0,0", rng=self.Rolls(.01, .1))  # a golden tomato
        self.assertEqual(m["items"]["seed_golden_tomato"], 1)
        self.score.machine, self.score.garden = m, g
        self.score.save()
        state = G.act(self.user, {"action": "plant", "x": 1, "y": 1, "id": "seed_golden_tomato"})
        tile = state["tiles"][0]
        self.assertEqual((tile["look"], tile["variant"]), ("seed_tomato", "golden_tomato"))
        self.assertIn("seed_golden_tomato", state["prizes"])
        self.score.refresh_from_db()
        m, g = M._state(self.score), G._state(self.score)
        g["orders"] = [{"id": 1, "seed": "seed_tomato", "n": 1, "got": 0, "reward": 100, "from": "the bakery",
                        "posted": 0, "due": G._now() + 3600}]  # (an order saved before dishes: still understood)
        self.score.garden = g
        g = G._state(self.score)
        spins = m["bonus"]
        G._harvest(g, m, "1,1", rng=self.Rolls(.2))  # kept (rare: 25%): golden again, a spin and its seed back
        self.assertEqual((m["bonus"], m["items"]["seed_golden_tomato"], g["almanac"]["golden_tomato"]), (spins + 1, 1, 2))
        G.give(g, m, 1)
        self.assertEqual(m["earned"], 100)  # it still counts as a tomato for orders
        g["tiles"]["1,1"] = {"kind": "plant", "seed": "seed_golden_tomato", "at": 0, "boost": 0}
        m["items"]["seed_golden_tomato"] = 0
        self.assertEqual(G._harvest(g, m, "1,1", rng=self.Rolls(.5, .9)), 2)  # not kept, no new mutation: a plain one
        self.assertEqual((m["bonus"], m["items"]["seed_golden_tomato"]), (spins + 1, 0))


class CottageQuestTests(TestCase):
    """🏡 The cottage: Il Dattore builds it in five stages with Pantaleone's money."""
    def setUp(self):
        from mainapp.models import TomatoScore
        self.user = get_user_model().objects.create_user(username="tenant", password="pw12345!")
        self.score = TomatoScore.objects.create(user=self.user, wild=0, machine={"items": {}})

    def fresh(self):
        from mainapp import tomato_machine as M, tomato_garden as G
        self.score.refresh_from_db()
        return M._state(self.score), G._state(self.score)

    def harvest(self, g, m, seed, n):
        from mainapp import tomato_garden as G

        class Never:
            def random(self):
                return .99
        for i in range(n):
            g["tiles"]["0,0"] = {"kind": "plant", "seed": seed, "at": 0, "boost": 0}
            G._harvest(g, m, "0,0", rng=Never())

    def test_the_first_visit_starts_it_and_a_stage_is_built_and_unlocks(self):
        from unittest import mock
        from mainapp import tomato_garden as G, tomato_house as H
        state = G.visit(self.user)
        self.assertEqual(state["house"]["scene"]["key"], "intro")
        self.assertEqual(state["house"]["current"]["id"], "foundation")
        self.assertEqual(state["basket"]["seed_tomato"], 5)  # Il Dattore bought the seeds
        with self.assertRaises(ValueError):
            G.act(self.user, {"action": "build"})  # nothing harvested yet
        m, g = self.fresh()
        self.harvest(g, m, "seed_tomato", 5)
        G.give(g, m, "house")  # 🧺 from the shelf
        self.assertEqual(g["house"]["have"], {"seed_tomato": 5})
        m["compost"] = 20
        self.score.machine, self.score.garden = m, g
        self.score.save()
        state = G.act(self.user, {"action": "build"})
        self.assertEqual((state["compost"], state["house"]["building"] > 0), (5, True))
        self.score.refresh_from_db()
        self.assertEqual(self.score.machine["earned"], H.BONUS)  # in within three days: Pantaleone tips
        self.assertFalse(H.has(self.score.garden, "mailbox"))
        with mock.patch.object(G, "_now", return_value=G._now() + 7 * 3600):
            state = G.visit(self.user)
        self.assertEqual((state["house"]["stage"], state["house"]["scene"]["key"]), (1, "foundation"))
        self.assertEqual(state["orders_max"], 4)  # the mailbox
        self.assertEqual(state["house"]["current"]["id"], "walls")
        self.assertEqual((state["basket"]["seed_carrot"], state["basket"]["seed_sunflower"]), (6, 4))

    def test_harvests_go_to_the_cottage_first_and_unlocks_change_the_garden(self):
        from mainapp import tomato_garden as G, tomato_house as H
        G.visit(self.user)
        m, g = self.fresh()
        g["orders"] = [{"id": 9, "needs": {"seed_tomato": 1}, "have": {"seed_tomato": 0}, "reward": 100,
                        "from": "the bakery", "posted": 0, "due": G._now() + 3600}]
        self.harvest(g, m, "seed_tomato", 6)
        G.give(g, m, "house")
        G.give(g, m, 9)
        self.assertEqual((g["house"]["have"]["seed_tomato"], g["orders"], m["earned"]), (5, [], 100))  # 5 to the house, 1 to the bakery
        g["house"]["stage"] = 4  # everything up to the kitchen built
        self.assertTrue(all(H.has(g, u) for u in ("mailbox", "plot", "barrel", "kitchen")))
        self.assertEqual(G.rows(g), 6)
        self.score.machine, self.score.garden = m, g
        self.score.save()
        self.assertEqual(G.act(self.user, {"action": "plant", "x": 0, "y": 5, "id": "seed_tomato"})["rows"], 6)  # the sixth row
        self.assertEqual(G.public(self.score)["water"], 150)  # the rain barrel

    def test_the_kitchen_posts_dish_orders_paid_double_and_the_porch_wants_mutations(self):
        from datetime import date
        from mainapp import tomato_machine as M, tomato_garden as G, tomato_house as H

        class Dish:
            def random(self):
                return .1

            def choice(self, seq):
                return seq[0]
        m, g = M._state(self.score), G._state(self.score)
        g["house"] = {"stage": 4, "begun": 1}
        order = G._orders(g, m, rng=Dish(), today=date(2026, 12, 1))
        self.assertEqual((order["dish"], order["needs"]), ("Tomato soup", {"seed_tomato": 3, "seed_carrot": 1}))
        self.assertTrue(200 <= order["reward"] <= 600)
        self.harvest(g, m, "seed_tomato", 3)
        self.harvest(g, m, "seed_carrot", 1)
        G.give(g, m, order["id"])
        self.assertEqual((g["orders"], m["earned"]), ([], order["reward"]))
        m["compost"] = 500
        self.assertEqual(H.ready(g, m), (False, "Il Dattore needs 3 different mutations for it (0 found so far)."))
        g["almanac"] = {"heart_tomato": 1, "giant_pumpkin": 2, "purple_carrot": 1}
        self.assertTrue(H.ready(g, m)[0])


class LookShelfTests(ChatLookTests):
    def test_looks_go_on_the_shelf_and_any_chat_can_wear_them(self):
        from mainapp import chat_looks
        from mainapp.models import BulbaSession, Character
        c = Character.objects.create(name="Ant", slug="ant-shelf", author=self.user, initial_message="Hi.")
        other = Character.objects.create(name="Bo", slug="bo-shelf", author=self.user, initial_message="Hi.")
        self.api(action="say", text="hi")
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        session.focus = c
        session.save()
        self.script = [("Here.", [self.call("propose_chat_look", look=self.PURPL)])]
        p = self.api(action="say", text="purple").json()["state"]["proposals"][-1]
        self.api(action="apply", id=p["id"])
        shelf = chat_looks.shelf(self.user)
        self.assertEqual([i["look"]["name"] for i in shelf], ["Purpl"])
        sid = shelf[0]["id"]
        url = reverse("chat", args=[other.slug])
        page = self.client.get(url)
        self.assertContains(page, f'data-skin="shelf:{sid}"')
        post = lambda body: self.client.post(url, json.dumps(body), content_type="application/json").json()
        self.assertTrue(post({"action": "set_skin", "skin": f"shelf:{sid}"})["success"])
        self.assertContains(self.client.get(url), "skin-custom")
        post({"action": "shelf", "do": "give", "id": sid})
        other.refresh_from_db()
        self.assertEqual((other.theme["skin"], other.theme["look"]["name"]), ("custom", "Purpl"))
        post({"action": "shelf", "do": "remove", "id": sid})
        self.assertEqual(chat_looks.shelf(self.user), [])


for _name in [n for n in dir(ChatLookTests) if n.startswith("test_")]:
    if getattr(LookShelfTests, _name, None) is getattr(ChatLookTests, _name, None):
        setattr(LookShelfTests, _name, None)


class BulbaTextingTests(BulbaTests):
    """🪶📱 Penafora inside the messenger: one conversation per messenger chat, cards for the texting profile."""
    def setUp(self):
        super().setUp()
        from mainapp.models import Character, MessengerThread
        self.char = Character.objects.create(name="Shinso", slug="shinso-txt", author=self.user, initial_message="...",
                                             scenario="A hero school sparring match.")
        self.thread = MessengerThread.objects.create(user=self.user, title="Shinso")
        self.thread.characters.add(self.char)

    def tapi(self, **body):
        from unittest import mock
        with mock.patch("mainapp.ai_client.requests.post", side_effect=self.fake_post):
            return self.client.post(reverse("bulba_api") + f"?thread={self.thread.id}", json.dumps(body),
                                    content_type="application/json")

    def test_the_panel_reads_the_chat_and_its_cards_change_the_texting_profile_only(self):
        from mainapp import messenger
        page = self.client.get(reverse("bulba_texting", args=[self.thread.id]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(page, f"?thread={self.thread.id}")
        self.script = [("Let me look.", [self.call("read_texting_chat")]),
                       ("Here.", [self.call("propose_texting_profile", changes={
                           "scenario": "They met at a 24-hour laundromat at 3am."}, why="As you said.")])]
        data = self.tapi(action="say", text="We met at a laundromat at 3am, not at school").json()
        system = self.bulba_calls[0]["messages"][0]["content"]
        self.assertIn("The rule above all", system)
        names = {t["function"]["name"] for t in self.bulba_calls[0]["tools"]}
        self.assertTrue({"read_texting_chat", "propose_texting_profile", "retry_texting_reply"} <= names)
        self.assertNotIn("propose_card_edit", names)  # the roleplay card isn't changed from here
        read = next(m for m in self.bulba_calls[1]["messages"] if m.get("role") == "tool")
        self.assertIn("Shinso", read["content"])
        p = data["state"]["proposals"][-1]
        self.assertEqual(p["kind"], "texting_profile")
        self.tapi(action="apply", id=p["id"])
        self.char.refresh_from_db()
        self.assertEqual(messenger.char_profile(self.char)["scenario"], "They met at a 24-hour laundromat at 3am.")
        self.assertEqual(self.char.scenario, "A hero school sparring match.")  # the roleplay card stays
        self.tapi(action="undo", id=p["id"])
        self.char.refresh_from_db()
        self.assertEqual(messenger.char_profile(self.char)["scenario"], "A hero school sparring match.")

    def test_the_chat_scenario_card(self):
        self.client.get(reverse("bulba_texting", args=[self.thread.id]))
        self.script = [("Here.", [self.call("propose_texting_chat", scenario_override="Stuck at the airport.",
                                            events=[{"text": "Flight leaves", "when": "Friday 9am"}])])]
        p = self.tapi(action="say", text="we're stuck at the airport").json()["state"]["proposals"][-1]
        self.tapi(action="apply", id=p["id"])
        self.thread.refresh_from_db()
        self.assertEqual(self.thread.data["scenario_override"], "Stuck at the airport.")
        self.tapi(action="undo", id=p["id"])
        self.thread.refresh_from_db()
        self.assertNotIn("scenario_override", self.thread.data)

    def test_the_chat_persona_and_photo_mood_card(self):
        self.client.get(reverse("bulba_texting", args=[self.thread.id]))
        self.script = [("Here.", [self.call("propose_texting_chat", persona={"name": "Mika", "description": "A night-shift nurse."},
                                            photo_mood="sweet")])]
        data = self.tapi(action="say", text="in this chat I'm Mika, a nurse; and keep the photos cute").json()
        self.assertIn("offer_choices", {t["function"]["name"] for t in self.bulba_calls[0]["tools"]})
        p = data["state"]["proposals"][-1]
        self.tapi(action="apply", id=p["id"])
        self.thread.refresh_from_db()
        self.assertEqual(self.thread.data["persona"]["name"], "Mika")
        self.assertEqual(self.thread.data["photo_mood"], "sweet")
        self.tapi(action="undo", id=p["id"])
        self.thread.refresh_from_db()
        self.assertNotIn("photo_mood", self.thread.data)

class BulbaStoryPersonaTests(BulbaTests):
    """🎭 A persona just for one character's story (their usual persona stays)."""
    def test_story_persona_goes_to_that_characters_chats_only(self):
        from mainapp import chats
        from mainapp.models import Character
        self.user.persona_name, self.user.persona_description = "Anya", "Herself."
        self.user.save()
        self.script = [("Here.", [self.call("propose_character", direction={"main": "flexible"}, name="Dottore", description="A scholar first. Tall, masked, pale hair.",
                                            scenario="A lab.", greeting="Hello there.")])]
        made = self.api(action="say", text="make Dottore").json()["state"]["proposals"][-1]
        self.script = [("Done.", [])]
        self.api(action="apply", id=made["id"])
        dottore = Character.objects.get(author=self.user, name="Dottore")
        old_chat = chats.current(dottore)
        self.script = [("Here.", [self.call("propose_persona", name="Mira", description="His lab assistant.", scope="story")])]
        p = self.api(action="say", text="just for this story I'm his assistant Mira").json()["state"]["proposals"][-1]
        self.script = [("Done.", [])]
        self.api(action="apply", id=p["id"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.persona_name, "Anya")  # the usual one stays
        self.assertEqual(chats.read(old_chat)["persona"]["name"], "Mira")
        dottore.refresh_from_db()
        self.assertEqual(dottore.theme["story_persona"]["name"], "Mira")  # new chats start with it
        self.api(action="undo", id=p["id"])
        dottore.refresh_from_db()
        self.assertNotIn("story_persona", dottore.theme)
        self.assertEqual(chats.read(old_chat)["persona"], {})


for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(BulbaStoryPersonaTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(BulbaStoryPersonaTests, _name, None)
for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(BulbaTextingTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(BulbaTextingTests, _name, None)


class WeeklyAndRetentionTests(TestCase):
    """📊 Week by week (Sunday to Saturday) and who came back."""
    def test_weekly_totals_and_retention(self):
        from datetime import datetime, timedelta
        from django.utils import timezone
        from unittest import mock
        from users import usage
        from users.models import Activity
        User = get_user_model()
        now = timezone.make_aware(datetime(2026, 11, 19, 12, 0))  # a Thursday
        ann = User.objects.create_user(username="ann", password="pw12345!")
        bob = User.objects.create_user(username="bob", password="pw12345!")
        User.objects.filter(id__in=(ann.id, bob.id)).update(date_joined=now - timedelta(days=40))
        def act(user, when):
            a = Activity.objects.create(user=user, kind="page", path="/")
            Activity.objects.filter(id=a.id).update(at=when)
        start = now - timedelta(days=40)
        act(ann, start); act(ann, start + timedelta(minutes=20))       # a 20-minute session
        act(ann, start + timedelta(days=8))                              # back on day 8
        act(bob, start)                                                  # never back
        act(ann, now - timedelta(hours=1)); act(bob, now - timedelta(hours=2))
        with mock.patch("users.usage.timezone.now", return_value=now):
            data = usage.report()
        this_week = data["weekly"][0]
        self.assertEqual(this_week["week"].weekday(), 6)  # Sunday
        self.assertEqual((this_week["sessions"], this_week["people"]), (2, 2))
        self.assertEqual(data["retention"]["days"][1], {"eligible": 2, "back": 2, "share": 100})
        self.assertEqual(data["retention"]["days"][30]["share"], 100)  # both were active today, day 40
        cohort = data["retention"]["cohorts"][0]
        # signed up on a Saturday: day 8 falls in calendar week 2 after the signup week (ann, not bob)
        self.assertEqual((cohort["people"], cohort["weeks"]), (2, [0, 50, 0, 0]))
        with mock.patch("users.usage.timezone.now", return_value=now):
            monday = usage.report(week_starts="monday")
        self.assertEqual(monday["weekly"][0]["week"].weekday(), 0)  # 📅 Monday weeks, when asked

    def test_a_late_night_session_splits_its_minutes_at_midnight(self):
        from datetime import datetime, timedelta
        from django.utils import timezone
        from users import usage
        late = timezone.make_aware(datetime(2026, 11, 21, 23, 0))  # a Saturday, 23:00, to Sunday 04:00
        mins = usage.minutes_by_day((late, late + timedelta(hours=5)))
        self.assertEqual(sorted(mins.values()), [60, 240])
        rows = usage.weekly({1: [(late, late + timedelta(hours=5))]}, late + timedelta(days=1), weeks=2)
        self.assertEqual([(r["minutes"], r["sessions"]) for r in rows], [(240, 0), (60, 1)])  # the session: once, where it began


class PersonaMoodUploadTests(TestCase):
    def test_any_persona_mood_can_be_uploaded(self):
        import io
        from PIL import Image
        user = get_user_model().objects.create_user(username="moody", password="pw12345!")
        self.client.force_login(user)
        buf = io.BytesIO(); Image.new("RGB", (30, 40), "red").save(buf, "PNG"); buf.seek(0); buf.name = "angry.png"
        out = self.client.post(reverse("persona_sprite"), {"emotion": "angry", "file": buf}).json()
        user.refresh_from_db()
        self.assertTrue(user.persona_photo_angry)
        self.assertEqual(out["field"], "persona_photo_angry")
        bad = io.BytesIO(b"not a picture"); bad.name = "x.png"
        self.assertEqual(self.client.post(reverse("persona_sprite"), {"emotion": "sad", "file": bad}).status_code, 400)
        buf.seek(0)
        self.assertEqual(self.client.post(reverse("persona_sprite"), {"emotion": "hungry", "file": buf}).status_code, 400)


class LoreGlossaryTests(TestCase):
    """📖 Lore terms underlined in replies: the glossary the chat page gets."""
    def test_glossary_keeps_plain_keys(self):
        from mainapp import lorebook
        book = lorebook.normalize_book({"entries": [
            {"comment": "Voynich Guild", "keys": ["Voynich Guild", "/guild\\s+\\w+/", "VG"], "content": "The merchant guild. " * 30},
            {"comment": "Off", "keys": ["Hidden"], "content": "x", "enabled": False}]})
        g = lorebook.glossary(book)
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["keys"], ["Voynich Guild"])  # no regexes, nothing under 3 letters
        self.assertTrue(g[0]["text"].endswith("…"))


class CardFocusTests(TestCase):
    """🎯 What a card is mainly about: kept on its sections, and Penafora gives the words to it."""
    def test_focus_is_kept_and_guides_filling(self):
        from unittest import mock
        from mainapp import card_sections
        data = card_sections.clean({"kind": "character", "focus": ["plot", "relationship", "nonsense"],
                                    "people": [{"name": "Ann", "sections": {"identity": "A spy."}}]})
        self.assertEqual(data["focus"], ["plot", "relationship"])
        self.assertIn("goals, conflicts, secrets", card_sections.focus_note(data))
        user = get_user_model().objects.create_user(username="focus", password="pw12345!")
        with mock.patch("mainapp.ai_client.complete", return_value='{"people": [{"name": "Ann", "sections": {}}]}') as c:
            card_sections.fill_empty(user, data)
        self.assertIn("This card's focus: Plot, Relationship", c.call_args.args[2][1]["content"])
        self.assertEqual(card_sections.focus_note(card_sections.clean({"kind": "character"})), "")


class CardSearchTests(TestCase):
    """🔎 Cards from Chub and Janitor (the sites answered by stand-ins here)."""
    def setUp(self):
        from mainapp.models import BulbaSession
        self.user = get_user_model().objects.create_user(username="seeker", password="pw12345!")
        self.session = BulbaSession.objects.create(user=self.user, target_model="x")

    @staticmethod
    def answer(data, status=200, content=b""):
        from unittest import mock
        r = mock.Mock(status_code=status, ok=status < 400, content=content)
        r.json.return_value = data
        return r

    def test_search_hides_adult_cards_unless_mature_is_on(self):
        from unittest import mock
        from mainapp.bulba import cardsearch
        nodes = {"data": {"nodes": [{"fullPath": "anon/dottore", "name": "Dottore", "tagline": "Mad scientist", "nTokens": 1800},
                                    {"fullPath": "anon/spicy", "name": "Spicy", "nsfw": True}]}}
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer(nodes)) as get, \
                mock.patch("mainapp.mature.wanted", return_value=False):
            found = cardsearch.search_chub(self.user, "dottore")
        self.assertEqual([f["name"] for f in found], ["Dottore"])
        self.assertEqual(get.call_args.kwargs["params"]["nsfw"], "false")
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer(nodes)), \
                mock.patch("mainapp.mature.wanted", return_value=True):
            self.assertEqual(len(cardsearch.search_chub(self.user, "dottore")), 2)

    def test_a_chub_card_comes_in_with_its_lorebook_and_undo_removes_it(self):
        from unittest import mock
        from mainapp.bulba import cardsearch
        from mainapp.models import Character
        node = {"node": {"name": "Dottore", "topics": ["Genshin"], "definition": {
            "name": "Dottore", "personality": "{{char}} is a scientist with a mask.", "first_message": "Ah. You.",
            "scenario": "His lab.", "embedded_lorebook": {"entries": [{"keys": ["Fatui"], "content": "An army.", "enabled": True}]}}}}
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer(node)), \
                mock.patch("mainapp.mature.wanted", return_value=False):
            out, events = cardsearch.tool_bring_in_card(self.session, {"where": "https://chub.ai/characters/anon/dottore"})
        self.assertTrue(out.get("done"), out)
        made = Character.objects.get(author=self.user, name="Dottore")
        self.assertEqual(made.initial_message, "Ah. You.")
        self.assertTrue(out["has_lorebook"])
        self.assertTrue(made.worldbook_id)

    def test_janitor_hidden_cards_risu_and_adult_cards_say_why(self):
        from unittest import mock
        from mainapp.bulba import cardsearch
        link = "https://janitorai.com/characters/0b1e2f3a-1111-2222-3333-444455556666_character-dottore"
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer({"name": "D", "showdefinition": False})):
            out, _ = cardsearch.tool_bring_in_card(self.session, {"where": link})
        self.assertIn("hid this card's definition", out["error"])
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer({"name": "D", "is_nsfw": True,
                                                                                           "personality": "x"})), \
                mock.patch("mainapp.mature.wanted", return_value=False):
            out, _ = cardsearch.tool_bring_in_card(self.session, {"where": link})
        self.assertIn("marked as adult", out["error"])
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer({"chat_name": "Dottore", "personality": "Masked.",
                                                                                           "first_message": "Hm."})):
            out, _ = cardsearch.tool_bring_in_card(self.session, {"where": link})
        self.assertEqual(out["character"], "Dottore")
        out, _ = cardsearch.tool_bring_in_card(self.session, {"where": "https://realm.risuai.net/character/abc"})
        self.assertIn("Download (PNG)", out["error"])
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer({}, status=403)):
            out, _ = cardsearch.tool_bring_in_card(self.session, {"where": link})
        self.assertIn("logged-in browser", out["error"])  # Janitor turning us away: the ways that work
        with mock.patch("mainapp.bulba.cardsearch.requests.get", return_value=self.answer({}, status=403)):
            out, _ = cardsearch.tool_find_card(self.session, {"query": "x"})
        self.assertIn("turned the request away", out["error"])

    def test_every_bulba_mode_has_it(self):
        from mainapp.bulba import agent, doctor, texting
        names = lambda tools: {t["function"]["name"] for t in tools}
        self.assertTrue({"find_card", "bring_in_card"} <= names(agent.TOOLS))
        self.assertTrue({"find_card", "bring_in_card"} <= names(doctor.tools()))
        self.assertTrue({"find_card", "bring_in_card"} <= names(texting.tools()))


class LibraryUploadTests(TestCase):
    """🎵🖼️ Backgrounds and music uploaded from the stats page, for everyone."""
    def test_owner_uploads_a_background_and_a_radio_track(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from mainapp import media_library
        User = get_user_model()
        owner = User.objects.create_user(username="owner", password="pw12345!", is_staff=True)
        other = User.objects.create_user(username="someone", password="pw12345!")
        self.client.force_login(other)
        pic = SimpleUploadedFile("lab.png", b"\\x89PNG\\r\\n\\x1a\\nfake", content_type="image/png")
        self.assertEqual(self.client.post(reverse("users:stats_library"), {"kind": "backgrounds", "file": pic}).status_code, 404)
        self.client.force_login(owner)
        pic = SimpleUploadedFile("lab.png", b"\\x89PNG\\r\\n\\x1a\\nfake", content_type="image/png")
        self.client.post(reverse("users:stats_library"), {"kind": "backgrounds", "name": "Rainy lab", "file": pic})
        self.assertIn("Rainy lab", [b["name"] for b in media_library.built_in("backgrounds")])
        song = SimpleUploadedFile("night.mp3", b"ID3fake", content_type="audio/mpeg")
        self.client.post(reverse("users:stats_library"), {"kind": "radio", "name": "🌙🎻", "set": "", "new_set": "Night shift", "file": song})
        night = next(g for g in media_library.radio() if g["set"] == "Night shift")
        self.assertEqual(night["tracks"][0]["name"], "🌙🎻")
        bad = SimpleUploadedFile("x.exe", b"MZ", content_type="application/octet-stream")
        resp = self.client.post(reverse("users:stats_library"), {"kind": "music", "file": bad})
        self.assertIn("doesn", resp["Location"])
        page = self.client.get(reverse("users:stats"))
        self.assertContains(page, "Rainy lab")
        path = media_library.uploads()["backgrounds"][0]["file"]
        self.client.post(reverse("users:stats_library"), {"remove": path})
        self.assertNotIn("Rainy lab", [b["name"] for b in media_library.built_in("backgrounds")])
        media_library.remove(media_library.uploads()["radio"][0]["file"])  # (tidy up the test's files)


class ReadableLookTests(TestCase):
    """👓 A look Penafora makes is never unreadable: faint text is lightened or darkened until it reads."""
    def test_dark_on_dark_is_fixed_and_good_colours_stay(self):
        from mainapp import chat_looks as L
        bad = L.clean({"base": "dark", "colors": {"surface": "#1b2a3a", "bubble_ai": "#22303f", "bubble_user": "#283545",
                                                  "page": "#101820", "text": "#3b2a55", "muted": "#4a3a66"}})
        c = bad["colors"]
        self.assertGreaterEqual(min(L.contrast(c["text"], c[s]) for s in L.SURFACES), 4.5)
        self.assertGreaterEqual(min(L.contrast(c["muted"], c[s]) for s in L.SURFACES), 3.6)
        good = L.clean({"base": "light", "colors": {"text": "#2b2440"}})
        self.assertEqual(good["colors"]["text"], "#2b2440")  # already readable: untouched
        css = L.css(bad)
        self.assertIn(".tracker-panel", css)  # the tracker cards take the look's own panel colour


class ExtrasCustomObjectTests(TestCase):
    """✨ "My own object" from the Extras page, saved in the active preset."""
    def test_switched_on_with_a_description(self):
        from mainapp import experiences, presets
        user = get_user_model().objects.create_user(username="maker", password="pw12345!")
        self.client.force_login(user)
        resp = self.client.post(reverse("users:extras"), json.dumps({"custom_object": {"on": True, "text": "A quest log card"}}),
                                content_type="application/json").json()
        self.assertEqual(resp["state"]["custom_object"], {"on": True, "text": "A quest log card"})
        item = next(m for m in experiences.module_states(presets.normalize(presets.get_active(user).data)) if m["key"] == experiences.CUSTOM_OBJECT)
        self.assertTrue(item["on"])
        resp = self.client.post(reverse("users:extras"), json.dumps({"custom_object": {"on": False, "text": "A quest log card"}}),
                                content_type="application/json").json()
        self.assertFalse(resp["state"]["custom_object"]["on"])


class BulbaChatPersonaTests(BulbaTests):
    """🎭 Penafora on the chat page: a persona just for this chat."""
    def test_chat_scope(self):
        from mainapp import chats
        from mainapp.models import BulbaSession, Character
        dottore = Character.objects.create(name="Dottore", slug="dott-chatp", author=self.user, initial_message="Hm.")
        chat = chats.current(dottore)
        session = BulbaSession.objects.create(user=self.user, target_model="x", mode="chat", chat=chat)
        from mainapp.bulba import agent, actions
        out, _ = agent.tool_propose_persona(session, {"name": "Mira", "scope": "chat",
                                                      "sections": {"pronouns": "Mira, she/her", "appearance": "Tall, ink-stained."}})
        session.save()
        actions.apply(session, out["proposal"])
        self.assertEqual(chats.read(chat)["persona"]["name"], "Mira")
        self.assertIn("[Appearance]", chats.read(chat)["persona"]["description"])
        actions.undo(session, out["proposal"])
        self.assertEqual(chats.read(chat)["persona"], {})


for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(BulbaChatPersonaTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(BulbaChatPersonaTests, _name, None)


class BulbaOrderTests(BulbaTests):
    """🪶 Every Penafora knows the setup order, and calls out a proposal still waiting for Apply."""
    def test_order_and_waiting_proposals(self):
        from mainapp import chats
        from mainapp.models import BulbaSession, Character
        from mainapp.bulba import agent, doctor
        dottore = Character.objects.create(name="Dottore", slug="dott-order", author=self.user, initial_message="Hm.")
        setup = BulbaSession.objects.create(user=self.user, target_model="x", mode="setup")
        chat = BulbaSession.objects.create(user=self.user, target_model="x", mode="chat", chat=chats.current(dottore))
        for session, prompt in ((setup, agent.system_prompt), (chat, doctor.system_prompt)):
            text = prompt(session)
            self.assertIn("always in this order", text)
            self.assertLess(text.index("2. Who the user is in this story"), text.index("3. Where the story starts"))
            self.assertIn("NOTHING IS PERMANENT", text)
            self.assertNotIn("WAITING FOR APPLY", text)
        agent._proposal(chat, "card_edit", "Card: Dottore, shorter", ["x"], {})
        self.assertIn("WAITING FOR APPLY right now: “Card: Dottore, shorter”", doctor.system_prompt(chat))


    def test_a_lorebook_has_a_kind_and_its_size(self):
        from unittest import mock
        from mainapp.models import BulbaSession, Character
        from mainapp.bulba import lore
        dottore = Character.objects.create(name="Dottore", slug="dott-lore-kind", author=self.user, initial_message="Hm.")
        session = BulbaSession.objects.create(user=self.user, target_model="x", mode="setup")
        entry = lambda i: {"keys": [f"place{i}"], "content": f"Place {i} is a lab.", "comment": f"Place {i}"}
        with mock.patch("mainapp.bulba.lore.target_character", return_value=dottore), \
             mock.patch("mainapp.bulba.polish.clean_written", side_effect=lambda u, d, k: d):
            out, _ = lore.tool_propose_lorebook(session, {"type": "essentials", "entries": [entry(i) for i in range(9)], "why": "x"})
            self.assertIn("at most 8 entries", out["error"])
            out, _ = lore.tool_propose_lorebook(session, {"type": "essentials", "entries": [entry(i) for i in range(3)], "why": "x"})
        self.assertIn("Essentials, 3 entries", session.proposals[-1]["summary"][0])

    def test_a_card_cleaned_once_on_request(self):
        from unittest import mock
        from mainapp import card_sections, chats
        from mainapp.models import BulbaSession, Character
        from mainapp.bulba import actions, doctor, watch
        pan = Character.objects.create(name="Pantalone", slug="pan-clean", author=self.user, initial_message="Hm.",
                                       scenario="A meeting on the top floor.")
        card_sections.apply(pan, {"kind": "character", "people": [{"name": "Pantalone", "sections": {
            "personality": {"text": "Never raises his voice. Never forgets an account.", "on": True},
            "appearance": {"text": "Tall, grey suit.", "on": True}}}]})
        pan.save()
        session = BulbaSession.objects.create(user=self.user, target_model="x", mode="chat", chat=chats.current(pan))
        watch.change_memory(self.user, "fix_known", new=False)  # asked for: it runs even with the switch off
        def fake(user, texts, what="character card", force=False):
            self.assertTrue(force)
            return {k: ("Speaks precisely when angry and goes after the person's weak point." if "Never" in v else v)
                    for k, v in texts.items()}
        with mock.patch("mainapp.bulba.polish.clean_written", side_effect=fake):
            out, _ = doctor.tool_clean_card_writing(session, {})
        self.assertEqual(out["status"], "waiting for Apply")
        session.save()
        actions.apply(session, out["proposal"])
        pan.refresh_from_db()
        person = card_sections.clean(pan.sections)["people"][0]["sections"]
        self.assertIn("goes after the person's weak point", person["personality"]["text"])
        self.assertEqual(person["appearance"]["text"], "Tall, grey suit.")
        with mock.patch("mainapp.bulba.polish.clean_written", side_effect=lambda u, t, w="", force=False: t):
            out, _ = doctor.tool_clean_card_writing(session, {})
        self.assertIn("fine as it is", out["result"])

for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(BulbaOrderTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(BulbaOrderTests, _name, None)


class BulbaBasicsTests(BulbaTests):
    """Point of view, reply length and the other form settings, from Penafora in a chat: the same lines the form writes."""
    def test_basics_replace_their_own_line(self):
        from mainapp import basics, chats, presets
        from mainapp.models import BulbaSession, Character
        from mainapp.bulba import actions, doctor
        dottore = Character.objects.create(name="Dottore", slug="dott-basics", author=self.user, initial_message="Hm.")
        session = BulbaSession.objects.create(user=self.user, target_model="x", mode="chat", chat=chats.current(dottore))
        out, _ = doctor.tool_propose_basics(session, {"pov": "second", "why": "x"})
        session.save()
        actions.apply(session, out["proposal"])
        self.assertEqual(basics.read(presets.normalize(presets.get_active(self.user).data)).get("pov"), "second")
        out, _ = doctor.tool_propose_basics(session, {"pov": "first", "why": "they asked"})
        session.save()
        actions.apply(session, out["proposal"])
        data = presets.normalize(presets.get_active(self.user).data)
        self.assertEqual(basics.read(data).get("pov"), "first")
        text = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("Narrate in second person", text)  # replaced, not a second rule beside it
        self.assertEqual(text.count("Narrate in first person"), 1)
        actions.undo(session, out["proposal"])
        self.assertEqual(basics.read(presets.normalize(presets.get_active(self.user).data)).get("pov"), "second")

    def test_applied_preset_changes_are_remembered_for_a_rebuild(self):
        from mainapp import chats, presets
        from mainapp.models import BulbaSession, Character
        from mainapp.bulba import actions, doctor
        dottore = Character.objects.create(name="Dottore", slug="dott-log", author=self.user, initial_message="Hm.")
        session = BulbaSession.objects.create(user=self.user, target_model="x", mode="chat", chat=chats.current(dottore))
        out, _ = doctor.tool_propose_preset_edit(session, {"edits": [{"action": "remind", "content": "Short."}], "why": "x"})
        session.save()
        actions.apply(session, out["proposal"])
        log = presets.normalize(presets.get_active(self.user).data)["extras"]["bulba_edits"]
        self.assertEqual(log[-1]["edits"], [{"action": "remind", "content": "Short."}])
        actions.undo(session, out["proposal"])
        self.assertFalse(presets.normalize(presets.get_active(self.user).data)["extras"].get("bulba_edits"))


for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(BulbaBasicsTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(BulbaBasicsTests, _name, None)


class AfterNewCardTests(BulbaTests):
    """🧭 After a new character, Penafora goes on to the persona, the world and the extras."""
    def test_bulba_is_told_to_go_on_after_a_new_character(self):
        self.script = [("Here.", [self.call("propose_character", direction={"main": "flexible"}, name="Rafe", description="A tired detective. Tall, grey coat.",
                                            scenario="A rainy city.", greeting="You again.")])]
        made = self.api(action="say", text="make me a detective").json()["state"]["proposals"][-1]
        self.script = [("Who are you in this story?", [])]
        self.bulba_calls.clear()
        self.api(action="apply", id=made["id"])
        sent = json.dumps(self.bulba_calls[-1]["messages"])
        self.assertIn("NEXT, after this new character", sent)
        self.assertIn("2) Who the user is in this story", sent)
        self.assertIn("propose_persona: their usual persona, one just for this story, or just for one chat", sent)


for _name in [n for n in dir(BulbaTests) if n.startswith("test_")]:
    if getattr(AfterNewCardTests, _name, None) is getattr(BulbaTests, _name, None):
        setattr(AfterNewCardTests, _name, None)


class BulbaModelChangeTests(TestCase):
    """🔁 After Penafora changes the chat's model, it hears whether the preset still fits (as the chat page would)."""
    def test_the_preset_offer_reaches_bulba(self):
        from unittest import mock
        from mainapp.bulba import connections, doctor
        user = get_user_model().objects.create_user(username="switcher", password="pw12345!")
        offer = {"kind": "offer_rebuild", "preset": "Drama · Gemini", "from": "Gemini 4 Argon", "to": "MiMo v2.6 Pro", "pair": "a>b"}
        with mock.patch("mainapp.preset_upgrade.pending", return_value=offer):
            note = connections.after_model_change(user)
        self.assertIn("rebuild it for MiMo v2.6 Pro", note)
        with mock.patch("mainapp.preset_upgrade.pending", return_value=None):
            self.assertEqual(connections.after_model_change(user), "")
        self.assertIn("propose_connection_change", {t["function"]["name"] for t in doctor.tools()})  # in chats too
