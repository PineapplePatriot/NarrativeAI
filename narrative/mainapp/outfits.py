"""👗 Outfits: other sets of a character's chat pictures (a Modern AU, another scenario), picked per chat.

A character keeps its usual pictures (Character.photo_*). An outfit is a named set of its own: mood pictures for
the character (and the second one on a two-character card) and, if they like, its own profile picture. A chat that
picks an outfit shows it; every other chat keeps the usual pictures. A mood the outfit has no picture for shows the
outfit's neutral one (never the usual outfit's, which would change clothes mid-scene).

Stored in Character.outfits: {id: {"name", "pictures": {"photo_happy": path, "photo_second_neutral": path…},
"avatar": path}}; the chat's pick is "outfit" in its chat file (mainapp/views.py chat_state).

While the chat page answers, the chat's outfit is "active" for that character (activate / deactivate, per thread):
mainapp/views.py _photo asks url_for first, so every picture the chat page shows follows it.
"""
import threading
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.text import slugify

from mainapp import sprites

PREFIXES = ("photo", "photo_second")
MAX_OUTFITS = 12
MAX_BYTES = 15 * 1024 * 1024

_local = threading.local()


def all_of(character):
    """[{"id", "name", "pictures", "avatar"}] in the order they were made."""
    raw = character.outfits if isinstance(getattr(character, "outfits", None), dict) else {}
    out = []
    for oid, o in raw.items():
        if isinstance(o, dict):
            out.append({"id": oid, "name": str(o.get("name") or "Outfit")[:60],
                        "pictures": {k: v for k, v in (o.get("pictures") or {}).items() if valid_key(k) and v},
                        "avatar": str(o.get("avatar") or "")})
    return out


def get(character, oid):
    return next((o for o in all_of(character) if o["id"] == oid), None) if oid else None


def valid_key(key):
    prefix, _, mood = str(key).rpartition("_")
    return prefix in PREFIXES and mood in sprites.BUILT_IN


def _url(path):
    try:
        return default_storage.url(path) if path else None
    except Exception:  # a storage that can't make a url for it
        return None


# --- the chat page's outfit -------------------------------------------------------------------------------------

def activate(character, oid):
    """The chat page is answering for this character in a chat that wears this outfit ("" / None: the usual)."""
    outfit = get(character, oid) if character is not None else None
    _local.active = (character.pk, outfit) if outfit else None


def deactivate():
    _local.active = None


def _active(character):
    active = getattr(_local, "active", None)
    if active and character is not None and getattr(character, "pk", None) == active[0]:
        return active[1]
    return None


def url_for(character, prefix, emotion):
    """The active outfit's picture for this mood (else its neutral one); None when no outfit is active, or the outfit
    has no pictures for this person (prefix) at all."""
    outfit = _active(character)
    if not outfit or prefix not in PREFIXES:
        return None
    pics = outfit["pictures"]
    path = pics.get(f"{prefix}_{emotion}") or pics.get(f"{prefix}_neutral")
    return _url(path)


def avatar_for(character):
    """The active outfit's profile picture (else its neutral one), or None."""
    outfit = _active(character)
    if not outfit:
        return None
    return _url(outfit["avatar"]) or _url(outfit["pictures"].get("photo_neutral"))


# --- making and changing them (the character page) --------------------------------------------------------------

def _save_all(character, items):
    character.outfits = {o["id"]: {"name": o["name"], "pictures": o["pictures"], "avatar": o["avatar"]} for o in items}
    character.save(update_fields=["outfits"])


def create(character, name):
    items = all_of(character)
    if len(items) >= MAX_OUTFITS:
        raise ValueError(f"A character can have up to {MAX_OUTFITS} outfits.")
    name = str(name or "").strip()[:60]
    if not name:
        raise ValueError("Give the outfit a name (e.g. Modern AU).")
    outfit = {"id": uuid.uuid4().hex[:10], "name": name, "pictures": {}, "avatar": ""}
    _save_all(character, items + [outfit])
    return outfit


def rename(character, oid, name):
    items = all_of(character)
    outfit = next((o for o in items if o["id"] == oid), None)
    name = str(name or "").strip()[:60]
    if outfit is None or not name:
        raise ValueError("That outfit is gone." if outfit is None else "Give it a name.")
    outfit["name"] = name
    _save_all(character, items)
    return outfit


def _delete_file(path):
    try:
        if path:
            default_storage.delete(path)
    except Exception:
        pass


def delete(character, oid):
    items = all_of(character)
    outfit = next((o for o in items if o["id"] == oid), None)
    if outfit is None:
        raise ValueError("That outfit is gone.")
    for path in [*outfit["pictures"].values(), outfit["avatar"]]:
        _delete_file(path)
    _save_all(character, [o for o in items if o["id"] != oid])


def set_picture(character, oid, slot, raw, filename="picture.png"):
    """slot: "avatar" or a mood key ("photo_happy", "photo_second_neutral"); raw: the picture's bytes, or None to
    take it away."""
    items = all_of(character)
    outfit = next((o for o in items if o["id"] == oid), None)
    if outfit is None:
        raise ValueError("That outfit is gone.")
    if slot != "avatar" and not valid_key(slot):
        raise ValueError("Which picture?")
    old = outfit["avatar"] if slot == "avatar" else outfit["pictures"].get(slot)
    path = ""
    if raw is not None:
        if len(raw) > MAX_BYTES:
            raise ValueError("That picture is over 15 MB.")
        from PIL import Image, UnidentifiedImageError
        import io
        try:
            Image.open(io.BytesIO(raw)).verify()
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
            raise ValueError("That file isn't a picture.")
        ext = (str(filename).rsplit(".", 1)[-1].lower() if "." in str(filename) else "png")[:5]
        ext = ext if ext in ("png", "jpg", "jpeg", "webp", "gif") else "png"
        name = f"outfits/{character.pk}/{slugify(outfit['name']) or 'outfit'}-{slot}-{uuid.uuid4().hex[:6]}.{ext}"
        path = default_storage.save(name, ContentFile(raw))
    if slot == "avatar":
        outfit["avatar"] = path
    elif path:
        outfit["pictures"][slot] = path
    else:
        outfit["pictures"].pop(slot, None)
    _save_all(character, items)
    if old and old != path:
        _delete_file(old)
    return outfit


def pack(character, outfit):
    """For the page: names and urls."""
    return {"id": outfit["id"], "name": outfit["name"], "avatar": _url(outfit["avatar"]) or "",
            "pictures": {k: _url(v) for k, v in outfit["pictures"].items()}}
