"""
Gallery: the phone's picture storage. Two shelves:
- the photos sent in the chats (read from the chats themselves: a deleted message takes its photo along), and
- everyone's pictures: each character's profile pictures and references, their chat expressions, and the looks drawn
  for episodes (every mood), plus your persona's.
"""
from django.core.files.storage import default_storage

from mainapp import messenger
from mainapp.models import Character, EpisodeLook

MOODS = ("neutral", "happy", "sad", "angry", "surprised", "scared", "confused", "calm", "scheming")


def _field_url(field):
    try:
        return field.url if field else ""
    except Exception:  # noqa: BLE001 - a missing file is just not shown
        return ""


def _look_groups(looks):
    out = []
    for look in looks:
        items = []
        for mood, entry in sorted((look.moods or {}).items(), key=lambda kv: (kv[0] != "neutral", kv[0])):
            path = (entry or {}).get("cut") or (entry or {}).get("raw")
            if path:
                items.append({"url": default_storage.url(path), "label": mood, "cut": bool(entry.get("cut"))})
        if items:
            out.append({"title": f"Episode look · {look.name}", "note": look.outfit[:200], "items": items,
                        "kind": "look", "setting": look.setting})
    return out


def _dedupe(items):
    seen, out = set(), []
    for i in items:
        if i["url"] and i["url"] not in seen:
            seen.add(i["url"])
            out.append(i)
    return out


def people(user):
    """[{key, name, avatar, groups: [{title, items: [{url, label}]}]}]: you first, then each character."""
    looks = list(EpisodeLook.objects.filter(author=user, trial=False).select_related("character"))
    me = messenger.user_profile(user)
    mine = _dedupe([{"url": u, "label": l} for u, l in ((me.get("avatar_url"), "profile picture"),
                                                         (me.get("neutral_url"), "reference")) if u])
    out = [{"key": "user", "name": me.get("display_name") or "You", "avatar": me.get("avatar_url") or "",
            "groups": ([{"title": "Profile", "items": mine, "kind": "profile"}] if mine else [])
            + _look_groups([l for l in looks if l.character_id is None])}]
    for c in Character.objects.filter(author=user, side_story__isnull=True).order_by("name"):
        prof = messenger.char_profile(c)
        profile = _dedupe([{"url": prof.get("avatar_url") or "", "label": "profile picture"},
                           {"url": prof.get("neutral_url") or "", "label": "reference"}]
                          + [{"url": u, "label": "extra reference"} for u in prof.get("extra_refs") or []])
        sprites = _dedupe([{"url": _field_url(getattr(c, "photo_" + m, None)), "label": m} for m in MOODS])
        groups = ([{"title": "Profile", "items": profile, "kind": "profile"}] if profile else []) \
            + ([{"title": "Chat expressions", "items": sprites, "kind": "sprites"}] if sprites else []) \
            + _look_groups([l for l in looks if l.character_id == c.pk])
        out.append({"key": c.slug, "name": prof.get("display_name") or c.name, "avatar": prof.get("avatar_url") or "",
                    "groups": groups})
    return out
