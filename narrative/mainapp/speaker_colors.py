"""
Speech colours. Each character picks one of two ways (kept on the character's theme, so every chat with them agrees):

- "app" (App colour): the model is never told about colours; the chat paints all speech in one colour from the
  palette below (theme["dialogue_color"]), over any colour the model wrote anyway.
- "story" (Story colours): the model colours speech itself with short named tags, <plum>"Words."</plum>, and the
  chat turns each name into its shade (a brighter one on dark chat styles, a deeper one on light ones). The cast
  list (who has which colour) goes into every request so the colours stay the same; side characters the model
  meets later take a free colour from the palette themselves.
- Either way, the user's own colour (theme["you_color"]) paints the speech in their messages, and in story mode the
  model and Write for me use it for {{user}}'s lines.
- Optional tone marks (theme["speech_tones"]): <plum:whisper>"..."</plum> also changes how the line looks.

New characters set up with Penafora start in story mode; older ones (no "speech" key) stay on the app colour.
"""
import re

# name → (shade on dark chat styles, shade on light ones: parchment, lab)
PALETTE = {
    "plum": ("#c792ea", "#7b3f9e"),
    "ember": ("#ff8a65", "#b4441f"),
    "saffron": ("#ffd166", "#8a6100"),
    "moss": ("#a5d6a7", "#2e6b34"),
    "lagoon": ("#4dd0e1", "#00707e"),
    "frost": ("#b3e5fc", "#2b6a8f"),
    "lilac": ("#d1b3ff", "#6a42b0"),
    "rosewood": ("#f48fb1", "#a3285a"),
    "honey": ("#e6b980", "#7d5326"),
    "fern": ("#7ed6a0", "#1f7a4a"),
    "cobalt": ("#82aaff", "#2848a8"),
    "garnet": ("#ff6b81", "#a0172f"),
    "peony": ("#ffb3d9", "#a33a76"),
    "jade": ("#64d8b4", "#127358"),
    "dusk": ("#b8a4d6", "#574379"),
    "pearl": ("#e8e6e3", "#4a4642"),
}
# tone → what it means (for the model); the chat styles each one (chat_page.css, .sc.t-<tone>)
TONES = {
    "whisper": "hushed, under the breath",
    "shout": "loud, raised",
    "drawl": "slow, stretched out",
    "tremble": "shaky, unsteady",
    "sharp": "clipped, cutting",
}
MODES = ("story", "app")
MAX_CAST = 24
DEFAULT_APP = "#e594f2"
# Models write the tags loosely now and then: <plum:"drawl">, < plum : drawl >, <Plum>, <plum=whisper>; all count.
# A model writing in another language may translate them (<сливовий>, <plum:шепіт>): letters of any alphabet count,
# and known translations map back (ALIASES, TONE_ALIASES)
TAG = re.compile(r"<\s*(/?)\s*([^\W\d_]+)(?:\s*[:=]\s*[\"']?([^\W\d_]+)[\"']?)?\s*>")
# …or lose the brackets altogether right before the speech: plum:"drawl""Now." (the marker is dropped)
BARE = re.compile(r"\b([^\W\d_]+)\s*:\s*\"([^\W\d_]+)\"(?=\s*[\"“«])")
# Ukrainian (and Russian) names a model gave the palette's colours and tones when writing in that language
ALIASES = {
    "сливовий": "plum", "слива": "plum", "сливовый": "plum", "жар": "ember", "вуглина": "ember", "шафран": "saffron",
    "шафрановий": "saffron", "мох": "moss", "лагуна": "lagoon", "іній": "frost", "мороз": "frost", "иней": "frost",
    "бузок": "lilac", "бузковий": "lilac", "сирень": "lilac", "палісандр": "rosewood", "мед": "honey", "медовий": "honey",
    "мёд": "honey", "папороть": "fern", "папоротник": "fern", "кобальт": "cobalt", "гранат": "garnet", "півонія": "peony",
    "пион": "peony", "нефрит": "jade", "сутінки": "dusk", "сумерки": "dusk", "перлина": "pearl", "перли": "pearl",
    "жемчуг": "pearl",
}
TONE_ALIASES = {
    "шепіт": "whisper", "пошепки": "whisper", "шепот": "whisper", "шёпот": "whisper", "крик": "shout",
    "кричить": "shout", "протяжно": "drawl", "тягуче": "drawl", "тремтіння": "tremble", "тремтливо": "tremble",
    "дрожь": "tremble", "різко": "sharp", "резко": "sharp",
}


def colour_of(name):
    """A tag's name as a palette colour ("" when it isn't one, in any language we know)."""
    name = str(name or "").lower()
    return name if name in PALETTE else ALIASES.get(name, "")


def tone_of(tone):
    tone = str(tone or "").lower()
    return tone if tone in TONES else TONE_ALIASES.get(tone, "")


def stray(name):
    """A tag in a non-Latin alphabet that isn't a known colour: a model's own invented colour tag, never real
    markup (HTML tags are Latin), so it's dropped rather than shown as code."""
    return bool(name) and not str(name).isascii() and not colour_of(name)


def name_of(value):
    """A palette name from a name or one of its shades ("" when it isn't one)."""
    value = str(value or "").strip().lower()
    if value in PALETTE:
        return value
    return next((n for n, shades in PALETTE.items() if value in shades), "")


def light_of(color):
    """The light-style shade of an app colour, when it's one of the palette's ("" otherwise: mixed in CSS)."""
    n = name_of(color)
    return PALETTE[n][1] if n else ""


def settings(character):
    """{"mode", "cast": {name: colour}, "you": colour or "", "tones": bool} for this character."""
    theme = (getattr(character, "theme", None) or {}) if character is not None else {}
    mode = theme.get("speech") if theme.get("speech") in MODES else ("story" if theme.get("dialogue_color") == "preset"
                                                                      else "app")
    return {"mode": mode, "cast": clean(theme.get("speech_cast")), "you": name_of(theme.get("you_color")),
            "tones": bool(theme.get("speech_tones"))}


def clean(raw):
    out = {}
    for name, color in (raw.items() if isinstance(raw, dict) else []):
        name = " ".join(str(name or "").split())[:60]
        color = name_of(color)
        if name and color and len(out) < MAX_CAST:
            out[name] = color
    return out


def with_characters(theme, character):
    """Story colours switched on: the character (and the second one on a two-character card) join the cast if they
    aren't in it yet, the main one in its app colour when that's a palette colour. Returns the new cast."""
    cast = clean(theme.get("speech_cast"))
    you = name_of(theme.get("you_color"))
    names = [getattr(character, "name", ""), getattr(character, "second_name", "") if getattr(character, "is_mult", False) else ""]
    for i, who in enumerate(n for n in names if n and n.strip()):
        if who in cast:
            continue
        own = name_of(theme.get("dialogue_color")) if i == 0 else ""
        cast[who] = own if own and own not in cast.values() and own != you else first_free(cast, you)
    return cast


def fill_cast(character):
    """Story colours on but nobody coloured yet (a chat already going, a theme set before colours): the character
    (and the second one) get their colours and the user a free one of their own, saved on the card, so the model
    and Write for me know them from the next reply. Returns True when something changed."""
    theme = dict(getattr(character, "theme", None) or {})
    if settings(character)["mode"] != "story":
        return False
    cast = with_characters(theme, character)
    you = name_of(theme.get("you_color")) or first_free(cast)
    if cast == clean(theme.get("speech_cast")) and you == name_of(theme.get("you_color")):
        return False
    theme["speech_cast"], theme["you_color"] = cast, you
    character.theme = theme
    character.save(update_fields=["theme"])
    return True


REMINDER = "[Speech colours: every spoken line goes in its speaker's colour tag, as in the cast list above.]"


def remind(messages):
    """The request with REMINDER in its last turn: just before a director's note (which stays the very last
    thing), else at the end. A request that doesn't end on their turn gets it as a turn of its own."""
    messages = [dict(m) for m in messages]
    last = messages[-1] if messages else None
    if not last or last.get("role") != "user" or not isinstance(last.get("content"), str):
        return messages + [{"role": "user", "content": REMINDER}]
    text = last["content"]
    at = text.rfind("[Director's note for this reply")
    last["content"] = (text[:at] + REMINDER + "\n\n" + text[at:]) if at >= 0 else (text.rstrip() + "\n\n" + REMINDER)
    return messages


def first_free(cast, you=""):
    taken = set(cast.values()) | {you}
    return next((n for n in PALETTE if n not in taken), "plum")


def for_prompt(s, user_name="{{user}}"):
    """The story-mode instruction (empty in app mode: the model isn't told about colours)."""
    if s["mode"] != "story":
        return ""
    given = [f"{n}: {c}" for n, c in s["cast"].items()]
    if s["you"]:
        given.append(f"{user_name}: {s['you']}")
    free = [n for n in PALETTE if n not in set(s["cast"].values()) | {s["you"]}]
    lines = ["### Speech colours",
             "Wrap every spoken line in its speaker's colour tag; the tag's name is the colour: "
             "<plum>\"Spoken words.\"</plum>. Only the quoted words go inside: never narration, actions or who said "
             "it. One line, one tag, closed right after the closing quote. In a language that marks speech with "
             "«angle quotes», „low-high quotes“ or dashes (Ukrainian, Russian, French...), tag the same way: "
             "<plum>«Слова.»</plum>, and for a dash line — <plum>Слова,</plum> — сказала вона. — <plum>Ще слова.</plum>",
             ("Colours already given (keep them exactly, every time): " + "; ".join(given) + ".") if given else "",
             "Anyone else who speaks takes a colour nobody has yet, from: " + ", ".join(free or PALETTE)
             + "; and keeps it for the rest of the story.",
             "Use only these names as tags: no hex codes, no <font> or <span> tags for speech."]
    if s["tones"]:
        lines.append("Where the delivery matters, add a tone after the colour: <plum:whisper>\"...\"</plum> "
                     "(closing tag without it). Tones: " + "; ".join(f"{t} ({m})" for t, m in TONES.items())
                     + ". Most lines need none.")
    return "\n".join(l for l in lines if l)


def for_writing_user(s, user_name="{{user}}"):
    """What Write for me (and the director) hear about the user's own colour in story mode."""
    if s["mode"] != "story" or not s["you"]:
        return ""
    return (f"Speech colours: every line {user_name} says goes in their colour tag, <{s['you']}>\"...\"</{s['you']}>, "
            "every time, with only the quoted words inside; anyone else who speaks keeps their own colour tag.")


def tag_greeting(text, color):
    """A greeting written before colours were chosen: its untagged spoken lines take the character's colour."""
    if not text or not color or TAG.search(text) and any(colour_of(m.group(2)) for m in TAG.finditer(text)):
        return text
    parts = re.split(r"(<[^>]*>|`+[^`]*`+)", text)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\"([^\"\n]+)\"", lambda m: f"<{color}>\"{m.group(1)}\"</{color}>", parts[i])
        parts[i] = re.sub(r"“([^”\n]+)”", lambda m: f"<{color}>“{m.group(1)}”</{color}>", parts[i])
        parts[i] = re.sub(r"«([^»\n]+)»", lambda m: f"<{color}>«{m.group(1)}»</{color}>", parts[i])
        parts[i] = re.sub(r"„([^“”\n]+)([“”])", lambda m: f"<{color}>„{m.group(1)}{m.group(2)}</{color}>", parts[i])
    return "".join(parts)


def strip_tags(text):
    """The text without colour tags (for reading aloud, copying and background jobs that quote it)."""
    text = TAG.sub(lambda m: "" if colour_of(m.group(2)) or stray(m.group(2)) else m.group(0), text or "")
    return BARE.sub(lambda m: "" if colour_of(m.group(1)) else m.group(0), text)


def css():
    """The palette's shades for the chat page (dark styles, then the light ones: body.light-style, parchment and lab)."""
    dark = "".join(f".sc-{n}{{--sc:{d}}}body.you-{n}{{--you:{d}}}" for n, (d, _) in PALETTE.items())
    light = "".join(f"body.light-style .sc-{n}{{--sc:{l}}}body.light-style.you-{n}{{--you:{l}}}"
                    for n, (_, l) in PALETTE.items())
    return dark + light


def page_data():
    return {"palette": {n: list(s) for n, s in PALETTE.items()}, "tones": list(TONES), "aliases": ALIASES,
            "tone_aliases": TONE_ALIASES}
