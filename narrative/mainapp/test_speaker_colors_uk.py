"""Story colours written by a model in another language: no tag may show as code (mainapp/speaker_colors.py)."""
from django.test import SimpleTestCase

from mainapp import speaker_colors as sc


class TranslatedTagTests(SimpleTestCase):
    def test_ukrainian_tones_and_colours_are_understood(self):
        self.assertEqual(sc.strip_tags('<plum:шепіт>"Так."</plum>'), '"Так."')
        self.assertEqual(sc.strip_tags("<сливовий>«Так.»</сливовий>"), "«Так.»")
        self.assertEqual(sc.colour_of("Сливовий"), "plum")
        self.assertEqual(sc.tone_of("шепіт"), "whisper")

    def test_an_invented_colour_in_cyrillic_is_dropped_not_shown(self):
        self.assertEqual(sc.strip_tags("<лісовий>«Так.»</лісовий>"), "«Так.»")

    def test_real_markup_and_ordinary_text_stay(self):
        self.assertEqual(sc.strip_tags("<b>bold</b> and <i>this</i>"), "<b>bold</b> and <i>this</i>")
        self.assertEqual(sc.strip_tags("Ratio 3:4, time: \"later\""), "Ratio 3:4, time: \"later\"")

    def test_a_bare_marker_before_ukrainian_quotes(self):
        self.assertEqual(sc.strip_tags('Він сказав: plum:"шепіт"«Так.»'), "Він сказав: «Так.»")

    def test_the_page_gets_the_translations(self):
        data = sc.page_data()
        self.assertEqual(data["aliases"]["сливовий"], "plum")
        self.assertEqual(data["tone_aliases"]["шепіт"], "whisper")
