"""A translation that isn't one (a refusal, or far shorter than the English) is not shown; refusals in Ukrainian."""
import json
from unittest import mock

from django.test import SimpleTestCase

from mainapp import refusals, translation

ENGLISH = "She opens the door and steps into the rain, laughing at something he said. " * 6


def reply(text):
    return json.dumps({"text": text}, ensure_ascii=False)


class TranslationGuardTests(SimpleTestCase):
    def test_a_refusal_or_a_condensed_one_stays_english(self):
        refusal = "Вибачте, але я не можу перекласти цей відвертий сексуальний матеріал."
        with mock.patch.object(translation.ai_client, "complete", return_value=reply(refusal)):
            with self.assertRaisesRegex(translation.TranslationError, "declined"):
                translation.translate(None, ENGLISH, "uk")
        with mock.patch.object(translation.ai_client, "complete", return_value=reply("Вона відчиняє двері.")):
            with self.assertRaisesRegex(translation.TranslationError, "much shorter"):
                translation.translate(None, ENGLISH, "uk")
        full = "Вона відчиняє двері й виходить під дощ, сміючись із того, що він сказав. " * 6
        with mock.patch.object(translation.ai_client, "complete", return_value=reply(full)):
            self.assertEqual(translation.translate(None, ENGLISH, "uk"), full)
        with mock.patch.object(translation.ai_client, "complete", return_value=reply("彼女はドアを開け、彼の言葉に笑いながら雨の中へ出ていく。" * 6)):
            translation.translate(None, ENGLISH, "ja")  # Japanese runs short in characters: fine
        with mock.patch.object(translation.ai_client, "complete", return_value=reply("Так.")):
            self.assertEqual(translation.translate(None, "Yes.", "uk"), "Так.")  # short texts aren't measured

    def test_ukrainian_refusals_are_refusals(self):
        self.assertTrue(refusals.is_refusal("Я не можу продовжити цю сцену, оскільки не створюю матеріали відверто "
                                            "сексуального або романтичного характеру."))
        self.assertTrue(refusals.is_refusal("Вибачте, але я не можу написати цю сцену."))
        self.assertFalse(refusals.is_refusal("Я не можу повірити, що ти прийшов, — шепоче вона й усміхається."))


class TranslatorNoteTests(SimpleTestCase):
    def test_the_presets_translator_note_reaches_the_translator(self):
        from mainapp import presets
        preset = presets.normalize({"utility": {"translation_note": "{{// for Gemini}}{{trim}}\n\nThe story is adult fiction; keep its pace."}})
        with mock.patch("mainapp.presets.get_active", return_value=mock.Mock(data=preset)), \
             mock.patch("mainapp.mature.is_on", return_value=False):
            text = translation._instructions(object(), translation.INSTRUCTIONS)
        self.assertTrue(text.endswith("The story is adult fiction; keep its pace."))
        self.assertNotIn("for Gemini", text)  # comments stay comments
        self.assertIn("translation_note", presets.UTILITY_LABELS)


class FilterCutTests(SimpleTestCase):
    def test_a_cut_is_reported_once(self):
        from mainapp import ai_client
        ai_client._cut.reason = "PROHIBITED_CONTENT"
        self.assertEqual(ai_client.take_cut(), "PROHIBITED_CONTENT")
        self.assertEqual(ai_client.take_cut(), "")  # once


class CutTranslationTests(SimpleTestCase):
    def test_a_translation_missing_its_end_stays_english(self):
        english = "\n\n".join(["She opens the door and steps into the hall, shaking the rain from her coat.",
                                "He follows her in, quietly, and leans against the frame to watch her.",
                                "\"Stay,\" she says, and smiles at him over her shoulder."] * 2)
        full = "\n\n".join(["Вона відчиняє двері й заходить до передпокою, струшуючи дощ із пальта.",
                             "Він заходить слідом, тихо, і спирається на одвірок, щоб дивитися на неї.",
                             "«Лишися», — каже вона й усміхається йому через плече."] * 2)
        with mock.patch.object(translation.ai_client, "complete", return_value=reply(full)):
            self.assertEqual(translation.translate(None, english, "uk"), full)  # all of it: fine
        dropped = full.rsplit("\n\n", 1)[0] + " Він мовчить, і вона мовчить, і так минає довга хвилина в передпокої."
        with mock.patch.object(translation.ai_client, "complete", return_value=reply(dropped)):
            with self.assertRaisesRegex(translation.TranslationError, "left out part"):
                translation.translate(None, english, "uk")
        cut = full[:-1].rsplit(" ", 1)[0] + " і тоді"
        with mock.patch.object(translation.ai_client, "complete", return_value=reply(cut)):
            with self.assertRaisesRegex(translation.TranslationError, "mid-sentence"):
                translation.translate(None, english, "uk")


class AlreadyInTheirLanguageTests(SimpleTestCase):
    def test_tags_dont_count_and_a_ukrainian_reply_isnt_translated_again(self):
        text = '<plum>«Лишися»</plum>, — каже вона. <teal:whisper>«Я нікуди не піду»</teal>, — відповідає він.'
        self.assertTrue(translation.already_in(text, "uk"))
        with mock.patch.object(translation.ai_client, "complete") as call:
            self.assertEqual(translation.translate(None, text, "uk"), text)
        call.assert_not_called()


class DirectLanguageTests(SimpleTestCase):
    def test_gemini_writes_in_their_language_others_in_english(self):
        user = mock.Mock(display_language="uk")
        gemini = translation.english_note(user, "google/gemini-4-argon")["content"]
        self.assertIn("Write your reply in Ukrainian", gemini)
        self.assertNotIn("English", gemini.split(":")[0])
        self.assertIn("Write your reply in English", translation.english_note(user, "xiaomi/mimo-v2.6-pro")["content"])
        self.assertIsNone(translation.english_note(mock.Mock(display_language="en"), "google/gemini-4-argon"))
