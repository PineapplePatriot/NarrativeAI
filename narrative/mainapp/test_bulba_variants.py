"""🪞 A new card from one they already have, or an outfit of it (mainapp/bulba/variants.py)."""
import io
import shutil
import tempfile

from django.core.files.base import ContentFile
from django.test import override_settings
from PIL import Image

from mainapp import tests as base
from mainapp.models import BulbaSession, Character, Worldbook

MEDIA = tempfile.mkdtemp()
APPEAR = "Short, grey hair in a knot, ink on her cuffs, a coat two sizes too big that she never takes off."
LONG = (" She keeps the shop open late on market days, counts the till twice and remembers every face. She lends "
        "money to people she likes and charges the rest double, and she has never once said sorry first.")


def png():
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


@override_settings(MEDIA_ROOT=MEDIA)
class VariantTests(base.BulbaTests):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def source(self):
        from mainapp.lorebook import save_worldbook
        wb = Worldbook(title="Riverside", slug="riverside-v", author=self.user)
        save_worldbook(wb, {"title": "Riverside", "description": "", "entries": [
            {"uid": 0, "keys": ["river"], "content": "The river floods in spring.", "comment": "River"}]})
        c = Character.objects.create(author=self.user, name="Marta", slug="marta-v", description="A pawnbroker." + LONG,
                                     initial_message="Hi.", worldbook=wb, tracker_config={"trackers": {"world": {"on": True}}})
        c.photo_neutral.save("m.png", ContentFile(png()), save=True)
        return c

    def test_in_chat_bulba_can_read_other_cards(self):
        from mainapp.bulba import agent, doctor
        names = {t["function"]["name"] for t in doctor.tools()}
        self.assertTrue({"read_card", "propose_outfit", "propose_character"} <= names)
        self.assertIn("read_card", agent.HANDLERS)

    def test_read_card_does_not_switch(self):
        c = self.source()
        from django.urls import reverse
        self.client.get(reverse("bulba"))
        session = BulbaSession.objects.get(user=self.user, mode="setup")
        from mainapp.bulba import variants
        result, _ = variants.tool_read_card(session, {"name": "marta"})
        self.assertIn("pawnbroker", result["card"])
        self.assertIsNone(session.focus)
        self.assertIn("Marta", variants.tool_read_card(session, {"name": "nobody"})[0]["characters"])

    def test_a_variant_brings_what_was_picked_and_leaves_the_original(self):
        src = self.source()
        sections = {"kind": "character", "people": [{"name": "Marta", "sections": {
            "identity": "A pawnbroker in a modern city." + LONG, "appearance": APPEAR},
            "temperament": {"pace": "slow", "route": "mentor", "start": "wary", "matrix": {"Sg": 9, "M": 50, "zz": 4}}}]}
        self.script = [("Here's modern Marta.", [self.call("propose_character", direction={"main": "flexible"}, name="Marta (Modern AU)",
                                                            greeting="*The shop bell is a phone ping now.*",
                                                            sections=sections, based_on="Marta",
                                                            bring=["pictures", "lorebook", "trackers"])])]
        data = self.api(action="say", text="a modern AU of Marta").json()
        p = data["state"]["proposals"][0]
        self.assertIn("based on Marta", " ".join(p["summary"]))
        data = self.api(action="apply", id=p["id"]).json()
        new = Character.objects.get(author=self.user, name="Marta (Modern AU)")
        self.assertTrue(new.photo_neutral)
        self.assertNotEqual(new.photo_neutral.name, src.photo_neutral.name)  # its own copy of the file
        self.assertNotEqual(new.worldbook_id, src.worldbook_id)  # its own copy of the lorebook
        self.assertIn("Riverside", new.worldbook.title)
        self.assertEqual(new.tracker_config, src.tracker_config)
        from mainapp import card_sections, relations
        temper = card_sections.temperament_of(new, "Marta")
        self.assertEqual(temper["matrix"], {"Sg": 9, "M": 20})  # clamped, unknown axes dropped
        state = relations.empty()
        relations.ensure_pair(state, "Marta", "Ana", relations.cast_of(new)["Marta"])
        self.assertEqual(relations.values(state["pairs"][relations.key("Marta", "Ana")])["Sg"], 9)
        src.refresh_from_db()
        self.assertIn("A pawnbroker.", src.description)  # the original is untouched
        copy_wb = new.worldbook_id
        self.api(action="undo", id=p["id"])
        self.assertFalse(Character.objects.filter(name="Marta (Modern AU)").exists())
        self.assertFalse(Worldbook.objects.filter(id=copy_wb).exists())
        self.assertTrue(Worldbook.objects.filter(id=src.worldbook_id).exists())

    def test_a_card_without_temperament_is_sent_back(self):
        sections = {"kind": "character", "people": [{"name": "Rin", "sections": {
            "identity": "A courier." + LONG, "appearance": APPEAR}}]}
        self.script = [("x", [self.call("propose_character", direction={"main": "flexible"}, name="Rin", greeting="Hi.", sections=sections)]),
                       ("Let me set that.", [])]
        data = self.api(action="say", text="go").json()
        self.assertEqual(data["state"]["proposals"], [])

    def test_an_unknown_original(self):
        self.script = [("x", [self.call("propose_character", direction={"main": "flexible"}, name="Y", description="Someone." + LONG + APPEAR,
                                        greeting="Hi.", based_on="Nobody")]), ("Sorry.", [])]
        data = self.api(action="say", text="go").json()
        self.assertEqual(data["state"]["proposals"], [])

    def test_an_outfit_instead(self):
        src = self.source()
        self.script = [("An outfit, then.", [self.call("propose_outfit", character="Marta", name="Modern AU")])]
        data = self.api(action="say", text="same Marta, modern clothes").json()
        p = data["state"]["proposals"][0]
        self.assertEqual(p["kind"], "outfit")
        self.api(action="apply", id=p["id"])
        src.refresh_from_db()
        from mainapp import outfits
        self.assertEqual([o["name"] for o in outfits.all_of(src)], ["Modern AU"])
        self.api(action="undo", id=p["id"])
        src.refresh_from_db()
        self.assertEqual(outfits.all_of(src), [])


for _name in [n for n in vars(base.BulbaTests) if n.startswith("test_")]:
    setattr(VariantTests, _name, None)
