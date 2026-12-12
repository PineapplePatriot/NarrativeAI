"""🪞 A new card from one they already have (an AU, an older or younger version, another scenario), or an outfit of the
same character instead.

- read_card: Penafora reads another of their characters without switching to it (work_on_character switches).
- propose_character with based_on + bring: a NEW character written from the old card; on Apply the chosen parts
  are copied over (copy_from). The original is never changed.
- propose_outfit: the same character, other pictures for an AU or another story (mainapp/outfits.py), picked per chat.
"""
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.text import slugify

from mainapp import outfits, sprites

BRING = {
    "pictures": "its pictures (moods, extra moods, the second character's)",
    "lorebook": "a copy of its lorebook (changes to one don't touch the other)",
    "trackers": "its trackers and their settings",
    "look": "its chat look (background, music, speech colours, chat style)",
    "voices": "its voices",
}


def find(user, name):
    from mainapp.models import Character
    name = str(name or "").strip()
    mine = Character.objects.filter(author=user)
    return (mine.filter(name__iexact=name).first() or mine.filter(name__icontains=name).first()) if name else None


def _names(user):
    from mainapp.models import Character
    return list(Character.objects.filter(author=user).values_list("name", flat=True)[:50])


def tool_read_card(session, args):
    from mainapp.bulba.lore import card_report
    character = find(session.user, args.get("name"))
    if character is None:
        return {"error": "No character by that name." if args.get("name") else "Which one?",
                "characters": _names(session.user)}, []
    return {"card": card_report(character), "has_pictures": bool(character.photo_neutral),
            "outfits": [o["name"] for o in outfits.all_of(character)],
            "note": "Read only: nothing switched. For a variant, propose_character with based_on and bring; "
                    "for the same person in other clothes, propose_outfit."}, []


def _copy_file(field, new_name):
    try:
        with field.open("rb") as f:
            raw = f.read()
    except Exception:
        return None
    return raw, new_name


def copy_from(source, target, bring):
    """Copies the chosen parts of `source` onto the new `target` (saved). Returns (what was copied, a new
    worldbook's id or None)."""
    done, new_wb = [], None
    bring = [b for b in bring or [] if b in BRING]
    base = slugify(target.name) or "character"
    if "pictures" in bring:
        n = 0
        for prefix in ("photo", "photo_second"):
            for mood in sprites.BUILT_IN:
                field = getattr(source, f"{prefix}_{mood}", None)
                if field:
                    got = _copy_file(field, f"{base}-{prefix}-{mood}.png")
                    if got:
                        getattr(target, f"{prefix}_{mood}").save(got[1], ContentFile(got[0]), save=False)
                        n += 1
        extra = {}
        for slot, moods in (source.extra_sprites or {}).items():
            if not isinstance(moods, dict):
                continue
            for mood, path in moods.items():
                try:
                    with default_storage.open(path, "rb") as f:
                        raw = f.read()
                except Exception:
                    continue
                ext = str(path).rsplit(".", 1)[-1][:5] if "." in str(path) else "png"
                extra.setdefault(slot, {})[mood] = default_storage.save(
                    f"sprites/{base}-{slot}-{slugify(mood) or 'mood'}-{uuid.uuid4().hex[:6]}.{ext}", ContentFile(raw))
                n += 1
        if extra:
            target.extra_sprites = extra
        if n:
            done.append(f"{n} pictures")
    if "lorebook" in bring and source.worldbook_id:
        from mainapp.lorebook import load_worldbook, save_worldbook
        from mainapp.models import Worldbook
        from mainapp.cards import _unique_slug
        book = load_worldbook(source.worldbook)
        title = f"{source.worldbook.title} ({target.name})"[:200]
        wb = Worldbook(title=title, slug=_unique_slug(Worldbook, slugify(title) or "worldbook"),
                       description=source.worldbook.description, author=target.author)
        book["title"] = title
        save_worldbook(wb, book)
        target.worldbook, new_wb = wb, wb.id
        done.append(f"a copy of the lorebook “{source.worldbook.title}”")
    if "trackers" in bring and source.tracker_config:
        target.tracker_config = dict(source.tracker_config)
        done.append("the trackers")
    if "look" in bring and source.theme:
        theme = {k: v for k, v in dict(source.theme).items() if k != "story_persona"}  # who they are is asked anew
        target.theme = {**(target.theme or {}), **theme}
        done.append("the chat look")
    if "voices" in bring:
        for f in ("eleven_voice_char_id", "eleven_voice_narr_id", "eleven_voice_second_id"):
            setattr(target, f, getattr(source, f))
        target.voice_cast = dict(source.voice_cast or {})
        done.append("the voices")
    target.save()
    return done, new_wb


def tool_propose_outfit(session, args):
    """The same character in other clothes: an outfit (its own pictures), picked per chat."""
    from mainapp.bulba.agent import _proposal
    character = find(session.user, args.get("character"))
    if character is None:
        return {"error": "Which character?", "characters": _names(session.user)}, []
    name = str(args.get("name") or "").strip()[:60]
    if not name:
        return {"error": "Name the outfit (e.g. Modern AU)."}, []
    p = _proposal(session, "outfit", f"Outfit: {character.name} · {name}",
                  [f"A new set of {character.name}'s pictures called “{name}”, picked per chat (pen menu → ⚙ This "
                   "chat → 👗). Its pictures are made on the character's page, from the usual ones.",
                   str(args.get("why") or "")[:300]],
                  {"character_id": character.id, "name": name})
    return {"proposed": p["id"]}, [{"type": "proposal", "id": p["id"]}]


def apply_outfit(session, p):
    from django.urls import reverse
    from mainapp import outfits
    from mainapp.models import Character
    character = Character.objects.filter(author=session.user, id=p["payload"]["character_id"]).first()
    if character is None:
        raise ValueError("That character is gone.")
    outfit = outfits.create(character, p["payload"]["name"])
    p["undo"] = {"character_id": character.id, "outfit": outfit["id"]}
    url = reverse("character", kwargs={"slug": character.slug}) + "#outfitsSection"
    return (f"The outfit “{outfit['name']}” is made. Its pictures: [{character.name}'s page, 👗 Outfits]({url}) "
            "(✨ Make the missing pictures draws them from the usual ones). Then pick it in a chat: pen menu → "
            "⚙ This chat → 👗.")


def undo_outfit(session, before):
    from mainapp import outfits
    from mainapp.models import Character
    character = Character.objects.filter(author=session.user, id=before.get("character_id")).first()
    if character and outfits.get(character, before.get("outfit")):
        outfits.delete(character, before["outfit"])


def tool_defs(fn, STR):
    return [
        fn("read_card", "Read one of their other characters' cards WITHOUT switching to it (work_on_character "
           "switches): for a new card based on it, or to take it as a reference. An unknown name lists them.",
           {"name": STR}),
        fn("propose_outfit", "The same character in other clothes or another AU, without a new card: an outfit "
           "(its own set of pictures, picked per chat). Write your message first.",
           {"character": STR, "name": {"type": "string", "description": "e.g. Modern AU, School uniform"}, "why": STR},
           ["character", "name"]),
    ]


HANDLERS = {"read_card": tool_read_card, "propose_outfit": tool_propose_outfit}
TURN_ENDING = {"propose_outfit"}
