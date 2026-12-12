"""🎭 Pictures for who the user is in one chat (the chat page's "this chat only" persona).

Their usual persona keeps its pictures on the account (User.persona_photo_*). A chat persona keeps its own in the
chat file, next to its name and description:

    persona = {"name", "description", "pictures": {"neutral": path, "happy": path…}, "avatar": path}

- `pictures` are the mood pictures for the big side panel; a mood with no picture shows the neutral one.
- `avatar` is the small round picture by their messages; without one, the neutral picture stands in.
- Paths are storage names (default_storage). An older chat persona from Screen may carry "photo" (a URL): it counts
  as the neutral picture.
- A card's story persona (Character.theme["story_persona"]) can carry them too, so new chats start with them.
"""
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

MOODS = ("neutral", "happy", "sad", "angry", "surprised", "scared", "confused", "calm", "scheming")
MAX_BYTES = 15 * 1024 * 1024


def own(persona):
    """This chat has its own persona (else it follows the usual one)."""
    return bool(isinstance(persona, dict) and str(persona.get("name") or "").strip())


def _url(path):
    path = str(path or "")
    if not path:
        return ""
    if path.startswith(("/", "http://", "https://")):  # a URL already (an older "photo")
        return path
    try:
        return default_storage.url(path)
    except Exception:  # noqa: BLE001 a missing file shows no picture rather than breaking the page
        return ""


def picture(persona, mood="neutral"):
    """The URL of the picture for this mood (falling back to neutral), or ""."""
    if not own(persona):
        return ""
    pics = persona.get("pictures") if isinstance(persona.get("pictures"), dict) else {}
    return _url(pics.get(mood if mood in MOODS else "neutral") or pics.get("neutral") or persona.get("photo"))


def avatar(persona):
    """The URL of the small picture by their messages: their avatar, else the neutral picture."""
    if not own(persona):
        return ""
    return _url(persona.get("avatar")) or picture(persona, "neutral")


def public(persona):
    """What the chat page's persona form shows: each mood's URL and the avatar's."""
    pics = persona.get("pictures") if own(persona) and isinstance(persona.get("pictures"), dict) else {}
    return {"pictures": {m: _url(pics.get(m)) for m in MOODS if pics.get(m)},
            "avatar": _url(persona.get("avatar")) if own(persona) else "",
            "legacy": _url(persona.get("photo")) if own(persona) and not pics.get("neutral") else ""}


def _ext(data):
    return "jpg" if data[:3] == b"\xff\xd8\xff" else "webp" if data[:4] == b"RIFF" else "png"


def check_picture(data):
    """Raises ValueError unless `data` is a picture of a sensible size."""
    if not data:
        raise ValueError("No picture came through.")
    if len(data) > MAX_BYTES:
        raise ValueError("That picture is over 15 MB.")
    from PIL import Image, UnidentifiedImageError
    import io
    try:
        Image.open(io.BytesIO(data)).verify()
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ValueError("That file isn't a picture.")


def store(user, data):
    """Saves the picture's bytes; returns its storage path."""
    return default_storage.save(f"personas/chat/{user.id}/{uuid.uuid4().hex[:12]}.{_ext(data)}", ContentFile(data))


def put(persona, slot, path):
    """The persona with `slot` ("avatar" or a mood) set to `path` ("" takes it away). A new dict."""
    persona = dict(persona or {})
    if slot == "avatar":
        persona["avatar"] = path
        if not path:
            persona.pop("avatar", None)
        return persona
    pics = dict(persona.get("pictures") or {})
    if path:
        pics[slot] = path
    else:
        pics.pop(slot, None)
    persona["pictures"] = pics
    return persona


def read(persona, mood="neutral"):
    """The bytes of a mood's picture (for making the others from it), or None."""
    pics = persona.get("pictures") if isinstance(persona.get("pictures"), dict) else {}
    path = str(pics.get(mood) or "")
    if not path or path.startswith(("/", "http")):
        return None
    try:
        with default_storage.open(path, "rb") as f:
            return f.read()
    except Exception:  # noqa: BLE001
        return None


def prompt(persona, mood, hint="", note=""):
    """What the image model is asked for this mood. Raises ValueError if there's nothing to draw from."""
    who = str(persona.get("name") or "the user's character")
    if mood == "neutral":
        looks = "\n".join(t for t in (str(persona.get("description") or "")[:2500], str(hint or "")[:600]) if t.strip())
        if not looks.strip():
            raise ValueError("Write who you are here first (how you look helps most), or upload a picture.")
        text = (f"A character portrait of {who}, for a visual-novel style chat: one person, waist up, facing the "
                "viewer, a calm neutral expression, a simple background that suits them. Draw them as this "
                f"description says (appearance first; leave out anything that isn't visible):\n{looks}\n"
                "Illustrated, consistent and clean. No text, no borders, no extra people.")
    elif mood == "avatar":
        text = (f"This is {who}. Make a small round-profile picture of exactly the same person: head and shoulders, "
                "centred, looking at the viewer, a calm friendly expression, the same face, hair, outfit and art "
                "style, a plain soft background. No text, no borders, no extra people.")
    else:
        text = (f"This is {who}. Make a new picture of exactly the same character: same face, hair, body, outfit, "
                "art style, framing, lighting and background. Only the expression and body language change: show "
                f"them {mood}. No text, no borders, no extra people.")
    note = " ".join(str(note or "").split())[:500]
    if note:
        text += f"\nTheir note for this picture (follow it exactly): {note}"
    return text


def make(user, persona, mood, hint="", note=""):
    """Draws the picture for `mood` ("avatar" or a mood) with the image model and stores it. Returns (path, cost).
    Raises ValueError (nothing to draw from) or ai_client.AIError."""
    from mainapp import ai_client
    reference = None
    if mood != "neutral":
        reference = read(persona, "neutral")
        if reference is None:
            raise ValueError("Make or upload the neutral picture first: the others are drawn from it.")
    text = prompt(persona, mood, hint, note)
    kind = ("image/png" if reference and reference.startswith(b"\x89PNG") else "image/webp"
            if reference and reference[:4] == b"RIFF" else "image/jpeg")
    image, cost = ai_client.generate_image(user, text, reference, kind)
    return store(user, image), cost


def path_of(url):
    """The storage path behind one of our media URLs (a Screen persona's "photo"), or "" if it isn't one."""
    from django.conf import settings
    url = str(url or "")
    base = settings.MEDIA_URL or "/media/"
    if not url.startswith(base):
        return ""
    path = url[len(base):].split("?", 1)[0]
    if ".." in path or path.startswith("/"):
        return ""
    try:
        return path if default_storage.exists(path) else ""
    except Exception:  # noqa: BLE001
        return ""


def _copy(path):
    """A copy of a stored picture (so two owners never delete each other's file). Returns its bytes, or None."""
    try:
        with default_storage.open(path, "rb") as f:
            return f.read()
    except Exception:  # noqa: BLE001
        return None


def has_any(persona):
    pics = persona.get("pictures") if own(persona) and isinstance(persona.get("pictures"), dict) else {}
    return bool(any(pics.values()) or (own(persona) and (persona.get("avatar") or path_of(persona.get("photo")))))


def to_account(user, persona):
    """🎭 The chat persona becomes their usual one: its pictures go onto the profile (copies). Moods it has no
    picture for are cleared there (they'd show someone else); the profile picture changes only if it has an avatar.
    Does nothing to the pictures when the chat persona has none. Returns the fields changed."""
    from django.core.files.base import ContentFile as CF
    if not has_any(persona):
        return []
    pics = dict(persona.get("pictures") or {})
    if not pics.get("neutral") and path_of(persona.get("photo")):
        pics["neutral"] = path_of(persona.get("photo"))
    changed = []
    for mood in MOODS:
        field = f"persona_photo_{mood}"
        data = _copy(pics[mood]) if pics.get(mood) else None
        if data:
            getattr(user, field).save(f"persona-{user.id}-{mood}.{_ext(data)}", CF(data), save=False)
        else:
            setattr(user, field, None)
        changed.append(field)
    data = _copy(persona["avatar"]) if persona.get("avatar") else None
    if data:
        user.photo.save(f"user-{user.id}.{_ext(data)}", CF(data), save=False)
        changed.append("photo")
    user.save(update_fields=changed)
    return changed


def from_known(user, persona, known):
    """The persona with the pictures of someone they played before (`known`, one of messenger.known_personas):
    a roleplay chat's full set, or a Screen chat's one picture as the neutral one. Copies, never shared files."""
    persona = dict(persona or {})
    pics = {}
    for mood, path in (known.get("pictures") or {}).items():
        data = _copy(path) if mood in MOODS and path else None
        if data:
            pics[mood] = store(user, data)
    if not pics.get("neutral"):
        src = path_of(known.get("photo"))
        data = _copy(src) if src else None
        if data:
            pics["neutral"] = store(user, data)
    if pics:
        persona["pictures"] = pics
        persona.pop("photo", None)
    data = _copy(known["avatar"]) if known.get("avatar") else None
    if data:
        persona["avatar"] = store(user, data)
    return persona
