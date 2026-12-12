"""
🧭 Story direction: what kind of story a card is (romance, adventure, mystery…), so the chat model keeps the story
on that track instead of wandering into things that don't matter to it.

- A card has a main direction and an optional second one; "flexible" (the default) adds nothing to the prompt.
- Stored on the card in card_data["extensions"]["narrative"]["direction"] = {"main", "second"} (so it survives
  export and import), and mirrored as the card's tags (Romance, Adventure…) for the Characters page filter.
- A chat can override the card's direction (⚙ This chat, or Penafora in the chat): chat file "direction".
- Imported cards get one from their tags (from_tags), shown on the card and changeable.
- The prompt gets one line (line_for), in StoryState.
"""
import re

# key: (label, emoji, what the story is about, said to the model)
DIRECTIONS = {
    "romance": ("Romance", "💗", "the relationship with {{user}} is the heart of the story: chemistry, closeness, "
                "the moments between them; side plots serve it"),
    "adventure": ("Adventure", "🗺️", "the story moves: journeys, goals, obstacles and discoveries, with something "
                  "to do and somewhere to go in most scenes"),
    "mystery": ("Mystery", "🔍", "something is hidden and the story is finding it out: clues, suspects, things that "
                "don't add up, revealed piece by piece, never all at once"),
    "horror": ("Horror", "🕯️", "dread first: unease that builds, the wrong detail, what isn't seen; the threat "
               "is real and doesn't go away because it's inconvenient"),
    "drama": ("Drama", "🎭", "people under pressure: conflicting wants, choices that cost something, consequences "
              "that stay"),
    "slice_of_life": ("Slice of life", "☕", "everyday life is the story: small moments, routines, ordinary days "
                      "that matter; no plot has to be forced in"),
    "comedy": ("Comedy", "😂", "it's meant to be funny: comic timing, mishaps, banter; serious moments stay short"),
    "dark_romance": ("Dark romance", "🥀", "romance with danger and moral greyness: power, obsession, things that "
                     "shouldn't be wanted, all inside the story's own limits"),
    "found_family": ("Found family", "🏡", "people who aren't family becoming one: belonging, loyalty, looking "
                     "after each other, the group's bonds"),
    "angst": ("Angst", "🌧️", "emotional pain is the point: longing, loss, regret, things unsaid; relief comes "
              "slowly and is earned"),
    "fluff": ("Fluff", "🧸", "warm and soft: comfort, affection and happy moments, low stakes, nothing grim"),
    "hurt_comfort": ("Hurt/comfort", "🩹", "someone gets hurt (body or heart) and someone looks after them; the "
                     "care is the story"),
    "thriller": ("Thriller", "⏱️", "tension and stakes: danger close, time running out, twists, people who "
                 "can't be trusted"),
}
FLEXIBLE = "flexible"
LABELS = {FLEXIBLE: "Flexible", **{k: v[0] for k, v in DIRECTIONS.items()}}

# Words in an imported card's tags (any case, any separator) → direction
TAG_WORDS = [
    ("dark_romance", r"dark[\s_-]*romance|yandere"),
    ("hurt_comfort", r"hurt[\s/_&-]*comfort"),
    ("found_family", r"found[\s_-]*family"),
    ("slice_of_life", r"slice[\s_-]*of[\s_-]*life|sol\b|wholesome"),
    ("romance", r"romance|romantic|love|dating|lovers"),
    ("adventure", r"adventure|quest|exploration|rpg"),
    ("mystery", r"mystery|detective|investigation|whodunit"),
    ("horror", r"horror|creepy|gore|eldritch"),
    ("thriller", r"thriller|suspense|crime"),
    ("drama", r"drama|tragedy"),
    ("comedy", r"comedy|funny|humou?r|parody"),
    ("angst", r"angst"),
    ("fluff", r"fluff|cozy|cosy"),
]


def key_of(value):
    """A direction key from a key or a label ("Slice of life" → slice_of_life), or "" when unknown/flexible."""
    s = re.sub(r"[\s/-]+", "_", str(value or "").strip().lower())
    s = {"hurt_and_comfort": "hurt_comfort", "hurt&comfort": "hurt_comfort"}.get(s, s)
    if s in DIRECTIONS:
        return s
    for k, (label, _, _) in DIRECTIONS.items():
        if str(value or "").strip().lower() == label.lower():
            return k
    return ""


def normalize(raw):
    """{"main", "second"} with known keys ("" for none); a second without a main moves up; no repeats."""
    if isinstance(raw, str):
        raw = {"main": raw}
    raw = raw if isinstance(raw, dict) else {}
    main, second = key_of(raw.get("main")), key_of(raw.get("second"))
    if not main and second:
        main, second = second, ""
    if second == main:
        second = ""
    return {"main": main, "second": second}


def of_card(character):
    data = getattr(character, "card_data", None) or {}
    ext = data.get("extensions") if isinstance(data.get("extensions"), dict) else {}
    mine = ext.get("narrative") if isinstance(ext.get("narrative"), dict) else {}
    return normalize(mine.get("direction"))


def of_chat(chat_data, character):
    """The chat's own direction if it set one, else the card's."""
    own = (chat_data or {}).get("direction") if isinstance(chat_data, dict) else None
    if isinstance(own, dict) and own.get("set"):
        return {**normalize(own), "from_chat": True}
    return {**of_card(character), "from_chat": False}


def set_card(character, direction, save=True):
    """Stores the card's direction and keeps its direction tags in step (other tags are left alone)."""
    d = normalize(direction)
    data = dict(character.card_data or {})
    ext = dict(data.get("extensions") or {}) if isinstance(data.get("extensions"), dict) else {}
    mine = dict(ext.get("narrative") or {}) if isinstance(ext.get("narrative"), dict) else {}
    mine["direction"] = d
    ext["narrative"] = mine
    data["extensions"] = ext
    character.card_data = data
    if save:
        character.save(update_fields=["card_data"])
        sync_tags(character, d)
    return d


def sync_tags(character, direction):
    from django.utils.text import slugify
    from mainapp.models import TagPost
    if not getattr(character, "pk", None):
        return
    wanted = {LABELS[k] for k in (direction["main"], direction["second"]) if k}
    direction_labels = {v[0].lower() for v in DIRECTIONS.values()}
    for tag in list(character.tags.all()):
        if tag.tag.lower() in direction_labels and tag.tag not in wanted:
            character.tags.remove(tag)
    have = {t.tag.lower() for t in character.tags.all()}
    for label in wanted:
        if label.lower() not in have:
            tag = TagPost.objects.filter(tag__iexact=label).first() or \
                TagPost.objects.get_or_create(slug=slugify(label), defaults={"tag": label})[0]
            character.tags.add(tag)


def chats_with_own(character, limit=5):
    """[(chat title, label)] for this card's chats that picked their own direction (shown on the edit page)."""
    from mainapp import chats
    out = []
    for chat in character.chats.all()[:20]:
        try:
            own = chats.read(chat).get("direction")
        except Exception:  # an unreadable chat just isn't listed
            continue
        if isinstance(own, dict) and own.get("set"):
            out.append((chat.title or "A chat", label_of(normalize(own))))
        if len(out) >= limit:
            break
    return out


def set_chat(chat_data, direction):
    """A chat's own direction; None (or {"set": False}) goes back to the card's."""
    if direction is None or (isinstance(direction, dict) and direction.get("set") is False):
        chat_data.pop("direction", None)
        return None
    chat_data["direction"] = {**normalize(direction), "set": True}
    return chat_data["direction"]


def from_tags(tags):
    """The best direction for an imported card's tags: the first two that match, in tag order."""
    found = []
    for tag in tags or []:
        text = str(tag or "").lower()
        for k, pattern in TAG_WORDS:
            if re.search(pattern, text) and k not in found:
                found.append(k)
                break
    return normalize({"main": found[0] if found else "", "second": found[1] if len(found) > 1 else ""})


def line_for(direction, user_name="the user"):
    """The one line the chat model reads, or "" for flexible."""
    d = normalize(direction)
    if not d["main"]:
        return ""
    label, _, about = DIRECTIONS[d["main"]]
    text = f"Story direction: {label.lower()}: {about}."
    if d["second"]:
        l2, _, about2 = DIRECTIONS[d["second"]]
        text += f" With a thread of {l2.lower()}: {about2}."
    text += " Keep scenes on this; leave out what doesn't serve it, unless {{user}} takes the story elsewhere."
    return text.replace("{{user}}", user_name or "the user")


def label_of(direction):
    d = normalize(direction)
    if not d["main"]:
        return "Flexible"
    return " + ".join(f"{DIRECTIONS[k][1]} {DIRECTIONS[k][0]}" for k in (d["main"], d["second"]) if k)


def choices():
    """For pages and Penafora: [{"key", "label", "emoji", "about"}], flexible first."""
    return [{"key": FLEXIBLE, "label": "Flexible", "emoji": "🧭", "about": "no direction: the story goes wherever"}] + \
        [{"key": k, "label": v[0], "emoji": v[1], "about": v[2]} for k, v in DIRECTIONS.items()]
