"""A character's page address is always valid, also for a login that is an email (it once held '@' and dots)."""
import importlib

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp import cards
from mainapp.models import Character


class CharacterSlugTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="someone@example.com", password="pw12345!")

    def test_an_email_login_never_ends_up_in_an_address(self):
        slug = cards.character_slug(self.user, "Il Dottore")
        self.assertEqual(slug, "someone-il-dottore")
        self.assertTrue(cards.SAFE_SLUG.match(slug))
        Character.objects.create(name="Il Dottore", slug=slug, author=self.user)
        self.assertEqual(cards.character_slug(self.user, "Il Dottore"), "someone-il-dottore-2")
        self.assertTrue(cards.SAFE_SLUG.match(cards.character_slug(self.user, "Дотторе")))  # a name in Cyrillic too

    def test_the_migration_repairs_a_broken_address_and_the_pages_open_again(self):
        broken = Character.objects.create(name="Il Dottore", slug="x", author=self.user)
        Character.objects.filter(pk=broken.pk).update(slug="someone@example.com-il-dottore")
        fix = importlib.import_module("mainapp.migrations.0049_fix_invalid_character_slugs").fix
        fix(apps, None)
        broken.refresh_from_db()
        self.assertEqual(broken.slug, "someone-il-dottore")
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("characters_list")).status_code, 200)
