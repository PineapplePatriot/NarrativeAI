"""
Telegram-style Messenger & Digital Screen Hub (Phase F).

Lives inside the Screen Hub (`/main/screen/`), where the Messenger is the first app alongside
Moments (profile status/stories feed) and Notes & Files.

Key capabilities:
- 1-on-1 and multi-character Group Chats (`MessengerThread`), separate from narrative roleplay chats.
- Separate `Character.messenger_profile` so modernizing a character (Modern AU) or setting a texting
  scenario never overwrites their main roleplay card. Penafora can draft the Modern AU profile automatically,
  and every field is editable by hand.
- Frankenstein-inspired Texting Preset & safeguards: zero stage directions (`*sighs*`), natural multi-bubble
  bursts, distinct texting fingerprints from each character's Voice & Temperament sections, anti-therapy-speak,
  anti-occupation-metaphor spam, and strict phone-medium knowledge limits.
- Real-time clock & events: passes actual time of day, day of the week, real time elapsed since the last text,
  and scheduled real-time events.
- Rich Telegram media & formatting: reactions, stickers (character mood sprites + built-in + custom),
  in-world files, ElevenLabs voice notes with `[ >A ]` transcript toggle, Nano Banana casual/tease photos
  using the character's neutral sprite as reference, and profile/bio/status updates by both characters and user.
"""
from django.urls import reverse
import base64
import hashlib
import json
import logging
import re
import time
import uuid
from datetime import datetime
from django.core.files.base import ContentFile
from django.db import transaction
from django.core.files.storage import default_storage
from django.utils import timezone

from mainapp import ai_client, card_sections, chats, sprites, story_memory, voice, writing_quality
from mainapp.models import Character, ChatSettings, MessengerThread

log = logging.getLogger(__name__)

WALLPAPERS = {
    "tg-night": {"name": "Telegram Night", "bg": "linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0f172a 100%)"},
    "tg-emerald": {"name": "Emerald Dusk", "bg": "linear-gradient(135deg, #06281e 0%, #0f3d2e 50%, #071f18 100%)"},
    "tg-twilight": {"name": "Cyber Twilight", "bg": "linear-gradient(135deg, #16113a 0%, #2a1b4e 50%, #120d2b 100%)"},
    "tg-sakura": {"name": "Midnight Sakura", "bg": "linear-gradient(135deg, #2b1222 0%, #3d1a30 50%, #1c0b16 100%)"},
    "tg-amber": {"name": "Warm Espresso", "bg": "linear-gradient(135deg, #241710 0%, #362218 50%, #1a100b 100%)"},
    "tg-slate": {"name": "Minimal Slate", "bg": "linear-gradient(135deg, #18181b 0%, #27272a 100%)"},
    "tg-light": {"name": "Daylight Sky", "bg": "linear-gradient(135deg, #dbeafe 0%, #eff6ff 50%, #e0e7ff 100%)", "light": True},
}

# 🖼️ The picture model for the messenger's photos and references ("" = the app's default, MAI-Image-2.7); all take
# reference pictures. A model OpenRouter stops listing falls back to the default.
PICTURE_MODELS = {
    "microsoft/mai-image-2.7": "MAI-Image-2.7 (Microsoft): precise, consistent",
    "microsoft/mai-image-2.7-flash": "MAI-Image-2.7 Flash (Microsoft): faster, cheaper",
    "google/gemini-3.1-flash-image": "Nano Banana 2 (Google): reads several reference pictures",
}


def make_picture(user, prompt, references=None, model=None):
    """One picture for the messenger, on the user's chosen picture model (their profile tab).

    `model` given ("" = the app's default) is used as it is: when OpenRouter doesn't offer it, that's an error, never
    a quiet switch to another model (episode looks pick their own model and must be drawn with it)."""
    strict = model is not None
    model = (model if strict else user_profile(user).get("image_model")) or None
    profile = ai_client.main_profile(user)
    if model and profile is not None and profile.provider == ai_client.ConnectionProfile.PROVIDER_OPENROUTER:
        listed = [m["id"] for m in ai_client.image_models()]
        if listed and model not in listed:
            if strict:
                name = PICTURE_MODELS.get(model, model).split(":")[0]
                raise ai_client.AIError(f"{name} isn't available on OpenRouter right now. Pick another picture model, "
                                        "or try again later.")
            log.warning("messenger: picture model %s isn't on OpenRouter's list; using the default", model)
            model = None
    return ai_client.generate_image(user, prompt, references=references, model=model)


# 🎨 Ready chat themes (bubbles, accent, a matching background), per chat; "" = the app's purple
THEMES = {"classic": "Telegram classic", "forest": "Forest", "rose": "Rose", "sepia": "Sepia evening"}


REACTIONS = ["❤️", "🔥", "👍", "😂", "😮", "😢", "👀", "🎉", "😡", "🤔"]

BUILT_IN_STICKERS = [
    {"id": "bulba_wave", "pack": "Penafora & Friends", "name": "Penafora Wave", "emoji": "🪶👋", "label": "Hey there!"},
    {"id": "bulba_judge", "pack": "Penafora & Friends", "name": "Penafora Judging", "emoji": "🪶😒", "label": "Seriously?"},
    {"id": "bulba_hype", "pack": "Penafora & Friends", "name": "Penafora Hype", "emoji": "🪶✨", "label": "Let's go!"},
    {"id": "bulba_tea", "pack": "Penafora & Friends", "name": "Penafora Sipping Tea", "emoji": "🪶☕", "label": "Spill the tea"},
    {"id": "tomato_splat", "pack": "Penafora & Friends", "name": "Tomato Splat", "emoji": "🍅💥", "label": "SPLAT!"},
    {"id": "tomato_love", "pack": "Penafora & Friends", "name": "Golden Tomato", "emoji": "🍅💛", "label": "Approved"},
    {"id": "cat_stare", "pack": "Penafora & Friends", "name": "Midnight Cat", "emoji": "🐈‍⬛👀", "label": "Watching you"},
    {"id": "coffee_sos", "pack": "Penafora & Friends", "name": "Need Coffee", "emoji": "☕🆘", "label": "Too early"},
]

# Speaker name colors for group chats (Telegram palette)
NAME_COLORS = ["#60a5fa", "#f472b6", "#34d399", "#fbbf24", "#a78bfa", "#fb7185", "#38bdf8", "#f97316"]


# ---------------------------------------------------------------------------
# User & Character Messenger Profiles
# ---------------------------------------------------------------------------

def _default_handle(name):
    cleaned = re.sub(r"[^a-z0-9_]+", "_", str(name or "user").lower()).strip("_")
    return "@" + (cleaned[:24] or "stranger")


def user_profile(user):
    """The signed-in user's Messenger profile and Screen Hub settings (kept on ChatSettings.appearance['messenger'])."""
    from mainapp.cards import user_name
    settings_obj = ChatSettings.objects.filter(author=user).first()
    raw = ((settings_obj.appearance or {}).get("messenger") if settings_obj else None) or {}
    raw = raw if isinstance(raw, dict) else {}
    display_name = str(raw.get("display_name") or user_name(user) or user.username).strip()[:80]
    avatar = ""
    if getattr(user, "persona_photo_neutral", None) and user.persona_photo_neutral:
        try:
            avatar = user.persona_photo_neutral.url
        except Exception:
            avatar = ""
    if not avatar and getattr(user, "photo", None) and user.photo:
        try:
            avatar = user.photo.url
        except Exception:
            avatar = ""
    return {
        "display_name": display_name,
        "handle": str(raw.get("handle") or _default_handle(display_name))[:32],
        "bio": str(raw.get("bio") or "").strip()[:240],
        "status_emoji": str(raw.get("status_emoji") or "✨").strip()[:12],
        "avatar_url": str(raw.get("avatar_url") or avatar),
        "stories": [s for s in (raw.get("stories") or []) if isinstance(s, dict)][:30],
        "custom_stickers": [s for s in (raw.get("custom_stickers") or []) if isinstance(s, dict) and s.get("url")][-200:],
        "tz": str(raw.get("tz") or "")[:64],  # 🌍 the browser's time zone
        "texting_style": str(raw.get("texting_style") or "").strip()[:2000],  # ✍️ how the user texts (Penafora writes like it)
        "notes": [n for n in (raw.get("notes") or []) if isinstance(n, dict)][:100],
        "browser_notifications": bool(raw.get("browser_notifications", False)),
        "in_app_toasts": bool(raw.get("in_app_toasts", True)),
        "spontaneous_texts": bool(raw.get("spontaneous_texts", False)),
        "spontaneous_minutes": max(2, min(1440, int(raw.get("spontaneous_minutes") or 15))),
        "auto_photos": bool(raw.get("auto_photos", False)),
        "auto_voice": bool(raw.get("auto_voice", False)),
        "auto_statuses": bool(raw.get("auto_statuses", True)),  # ✨ characters post statuses on their own now and then
        "default_bg": raw.get("default_bg") if raw.get("default_bg") in WALLPAPERS else "tg-night",
        "image_model": raw.get("image_model") if raw.get("image_model") in PICTURE_MODELS else "",
    }


def save_user_profile(user, updates):
    """Save changes to the user's Messenger profile or settings."""
    current = user_profile(user)
    if not isinstance(updates, dict):
        return current
    for str_key, limit in (("display_name", 80), ("handle", 32), ("bio", 240), ("status_emoji", 12), ("avatar_url", 500), ("tz", 64),
                            ("texting_style", 2000)):
        if str_key in updates and updates[str_key] is not None:
            val = str(updates[str_key]).strip()[:limit]
            if str_key == "handle" and val and not val.startswith("@"):
                val = "@" + re.sub(r"[^a-zA-Z0-9_.]", "_", val)
            current[str_key] = val
    for bool_key in ("browser_notifications", "in_app_toasts", "spontaneous_texts", "auto_photos", "auto_voice", "auto_statuses"):
        if bool_key in updates:
            current[bool_key] = bool(updates[bool_key])
    if "spontaneous_minutes" in updates:
        try:
            current["spontaneous_minutes"] = max(2, min(1440, int(updates["spontaneous_minutes"])))
        except (TypeError, ValueError):
            pass
    if "image_model" in updates and (updates["image_model"] in PICTURE_MODELS or not updates["image_model"]):
        current["image_model"] = updates["image_model"] or ""
    if "default_bg" in updates and updates["default_bg"] in WALLPAPERS:
        current["default_bg"] = updates["default_bg"]
    for list_key in ("stories", "custom_stickers", "notes"):
        if isinstance(updates.get(list_key), list):
            current[list_key] = [x for x in updates[list_key] if isinstance(x, dict)][-200:] if list_key == "custom_stickers" \
                else [x for x in updates[list_key] if isinstance(x, dict)][:100]

    settings_obj, _ = ChatSettings.objects.get_or_create(author=user)
    app = dict(settings_obj.appearance or {})
    app["messenger"] = current
    settings_obj.appearance = app
    settings_obj.save(update_fields=["appearance"])
    return current


def char_avatar(character):
    """Best avatar URL for a character."""
    raw = getattr(character, "messenger_profile", None) or {}
    if isinstance(raw, dict):
        if raw.get("avatar_url"):
            return str(raw["avatar_url"])
        if raw.get("neutral_url"):
            return str(raw["neutral_url"])
    if getattr(character, "photo_neutral", None) and character.photo_neutral:
        try:
            return character.photo_neutral.url
        except Exception:
            pass
    return ""


def char_neutral_url(character):
    """Primary neutral reference image URL for a character."""
    raw = getattr(character, "messenger_profile", None) or {}
    if isinstance(raw, dict) and raw.get("neutral_url"):
        return str(raw["neutral_url"])
    if getattr(character, "photo_neutral", None) and character.photo_neutral:
        try:
            return character.photo_neutral.url
        except Exception:
            pass
    if isinstance(raw, dict) and raw.get("avatar_url"):
        return str(raw["avatar_url"])
    return ""


def char_profile(character):
    """Normalized Messenger profile for a character. Never mutates their main roleplay card."""
    raw = getattr(character, "messenger_profile", None)
    raw = raw if isinstance(raw, dict) else {}
    mode = raw.get("mode") if raw.get("mode") in ("canon", "modern_au") else "canon"
    default_bio = ""
    if character.personality:
        default_bio = character.personality.strip().splitlines()[0][:140]
    elif character.description:
        default_bio = character.description.strip().splitlines()[0][:140]
    default_app = ""
    if character.sections:
        cleaned = card_sections.clean(character.sections)
        if cleaned and cleaned.get("people"):
            default_app = (cleaned["people"][0].get("sections", {}).get("appearance") or {}).get("text") or ""
    if not default_app:
        default_app = (character.description or "")[:800]
    extra_refs = [str(u).strip()[:500] for u in (raw.get("extra_refs") or []) if str(u or "").strip()][:4]
    voice_id = str(raw.get("voice_id") or getattr(character, "eleven_voice_char_id", "") or "").strip()[:80]
    voice_model = str(raw.get("voice_model") or voice.OPENROUTER_TTS_MODEL_DEFAULT).strip()
    if voice_model not in voice.OPENROUTER_TTS_MODELS:
        voice_model = voice.OPENROUTER_TTS_MODEL_DEFAULT
    return {
        "mode": mode,
        "display_name": str(raw.get("display_name") or character.name).strip()[:100] or character.name,
        "handle": str(raw.get("handle") or _default_handle(character.slug or character.name))[:32],
        "bio": str(raw.get("bio") if "bio" in raw else default_bio).strip()[:240],
        "status_emoji": str(raw.get("status_emoji") or "💬").strip()[:12],
        "online_status": str(raw.get("online_status") or "online").strip()[:40],
        "modern_persona": str(raw.get("modern_persona") or "").strip()[:6000],
        "texting_style": str(raw.get("texting_style") or "").strip()[:2000],
        "scenario": str(raw.get("scenario") if "scenario" in raw else (character.scenario or "")).strip()[:4000],
        "first_text": str(raw.get("first_text") or "").strip()[:1000],
        "appearance_notes": str(raw.get("appearance_notes") if "appearance_notes" in raw else default_app).strip()[:2000],
        "art_style_notes": str(raw.get("art_style_notes") or "").strip()[:600],
        "neutral_url": char_neutral_url(character),
        "extra_refs": extra_refs,
        # 🎨 their own sticker pack in the texting look: [{"mood", "url"}] (else the roleplay moods are the stickers)
        "sticker_pack": [{"mood": str(s.get("mood") or "")[:30], "url": str(s.get("url") or "")[:500]}
                         for s in (raw.get("sticker_pack") or []) if isinstance(s, dict) and s.get("url")][:16],
        "voice_id": voice_id,
        "voice_model": voice_model,
        "share_memory": raw.get("share_memory", True) is not False,
        "avatar_url": char_avatar(character),
        "stories": [s for s in (raw.get("stories") or []) if isinstance(s, dict)][:30],
        "lore": clean_lore(raw.get("lore")),
        # ✨ how often they post statuses, as who they are (Penafora sets it; editable): rarely / sometimes / often
        "status_habit": raw.get("status_habit") if raw.get("status_habit") in STATUS_HABITS else "sometimes",
        # 🖼️ when they last changed their own profile picture, and the ones before
        "avatar_changed": float(raw.get("avatar_changed") or 0),
        "avatar_history": [str(u)[:500] for u in (raw.get("avatar_history") or []) if u][:8],  # 📚 the worldbook of this setup (the roleplay lorebook stays as it is)
    }


LORE_MAX = 24


def clean_lore(items):
    """📚 Texting worldbook entries: [{"title", "keys": [...], "content", "always"}]."""
    out = []
    for e in items if isinstance(items, list) else []:
        if not isinstance(e, dict) or not str(e.get("content") or "").strip():
            continue
        keys = e.get("keys") if isinstance(e.get("keys"), list) else str(e.get("keys") or "").split(",")
        out.append({"title": str(e.get("title") or "").strip()[:80],
                    "keys": [str(k).strip()[:40] for k in keys if str(k).strip()][:8],
                    "content": str(e["content"]).strip()[:800], "always": bool(e.get("always"))})
    return out[:LORE_MAX]


def lore_block(chars, messages):
    """📚 The texting worldbook entries that apply now (always-on ones, and those whose keys the recent texts name),
    read by the same engine as the roleplay lorebooks."""
    from mainapp import lorebook
    entries = [{"comment": e["title"], "keys": e["keys"], "content": e["content"], "constant": e["always"]}
               for c in chars for e in char_profile(c)["lore"]]
    if not entries:
        return ""
    book = lorebook.normalize_book({"entries": entries})
    recent = [{"text": m.get("text") or (m.get("voice") or {}).get("transcript") or ""} for m in messages[-6:]]
    return lorebook.format_for_prompt(lorebook.activate(book, recent)["entries"])


LORE_PROMPT = """You are Penafora, writing the worldbook for {char}'s texting setup in a messenger app: short entries the
chat model reads when they matter (its places, people, groups and recurring terms), so the texts stay consistent.

The setup ({mode}):
- Who {char} is here: {persona}
- How they and {user} know each other: {scenario}
{source}
Rules:
- {rule}
- Names of people stay as they are. Keep it to what this setup needs: 4 to 12 entries.
- Each entry: a title, 2-5 keys (words that appear in texts when it matters: names, nicknames, places), and the
  content in 1-3 plain sentences (under 60 words). "always": true only for one or two facts every reply needs.
- Never write about {user}'s feelings or decisions.

Answer with JSON only: {{"lore": [{{"title": "...", "keys": ["..."], "content": "...", "always": false}}]}}"""


def make_texting_lore(user, character, save=True):
    """📚 A worldbook for the texting setup: their roleplay lorebook adapted to it (in a Modern AU, a guild becomes a
    company, a kingdom a city), or a small new one from the card and the setup when they have none. Saved on the
    texting profile. Returns the entries."""
    from mainapp import lorebook
    from mainapp.cards import user_name
    prof = char_profile(character)
    source = ""
    if character.worldbook_id:
        book = lorebook.load_worldbook(character.worldbook)
        lines = [f"- {e.get('comment') or ', '.join(e.get('keys') or [])}: {str(e.get('content') or '')[:400]}"
                 for e in book["entries"] if e.get("enabled", True) and e.get("content")][:40]
        if lines:
            source = "\nTheir roleplay lorebook (adapt it; drop what this setup doesn't need):\n" + "\n".join(lines) + "\n"
    if not source:
        card = card_sections.compose(character.sections) if character.sections else (character.description or "")
        source = f"\nTheir roleplay card (they have no lorebook: draw the entries from it):\n{card[:3000]}\n"
    modern = prof["mode"] == "modern_au"
    prompt = LORE_PROMPT.format(
        char=character.name, user=user_name(user), mode="Modern AU: today's world" if modern else "their own world",
        persona=(prof.get("modern_persona") or "")[:1500] or "(as on the card)", scenario=(prof.get("scenario") or "")[:1000],
        source=source,
        rule=("Translate their world into today's: places become real-world kinds of places, groups become companies, "
              "families, teams or institutions, titles become jobs, magic or tech of their world becomes what it "
              "would be now; say what each one is NOW." if modern else
              "Keep their world as it is; add how texting works there if the setup says."))
    out = ask_json(user, prompt, need=("lore",), max_tokens=2500, task="summary", temperature=0.5)
    lore = clean_lore(out.get("lore"))
    if not lore:
        raise ai_client.AIError("Penafora's worldbook came back empty. Try again.")
    if save:
        save_char_profile(character, {"lore": lore})
    return lore


def _read_json(text):
    """The JSON object in a model's answer: thinking (<think>...</think>) and ``` fences removed. An answer cut off
    halfway still gives the fields that came through whole. {} when there's nothing usable."""
    from mainapp import thinking
    _, text = thinking.split(text or "")
    text = re.sub(r"```(?:json)?", "", text or "")
    start = text.find("{")
    if start < 0:
        return {}
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
        return obj if isinstance(obj, dict) else {}
    except ValueError:
        pass
    pairs = re.findall(r'"([A-Za-z_]+)"\s*:\s*"((?:[^"\\]|\\.)*)"', text[start:], re.S)  # the whole "key": "value"s
    out = {}
    for key, raw in pairs:
        try:
            out[key] = json.loads('"' + raw + '"')
        except ValueError:
            out[key] = raw
    return out


def ask_json(user, prompt, need, max_tokens=1600, task="bulba", temperature=0.6):
    """One JSON answer from Penafora (or another task's model) for the messenger. Thinking models (Penafora runs on MiMo)
    get room to think on top of the answer; the answer is read leniently (_read_json); if it still lacks the `need`
    fields, one more try asks for the JSON alone, kept short. Raises AIError in plain words."""
    from mainapp import thinking
    _, model = ai_client.resolve(user, task)
    thinks = thinking.needs_leash(model, "default")
    last = ""
    for attempt in range(2):
        text = prompt if attempt == 0 else (
            prompt + "\n\nIMPORTANT: answer with the JSON object only: no thinking out loud, no notes before or after it. "
                     "Keep every field brief so the whole object fits.")
        raw = ai_client.complete(user, task, [{"role": "user", "content": text}],
                                 max_tokens=max_tokens + (thinking.LEASH_ROOM if thinks else 0) + (800 if attempt else 0),
                                 temperature=temperature)
        last = raw or ""
        data = _read_json(last)
        if all(str(data.get(k) or "").strip() for k in need):
            return data
    log.warning("messenger: no usable JSON from %s (%s chars): %r", task, len(last), last[:300])
    raise ai_client.AIError("Penafora's answer came back cut off or empty twice. Try again in a moment; if it keeps "
                            "happening, the model may be busy.")


def is_set_up(character):
    """Whether the character has been adapted for texting (Penafora's modernize, or written by hand): a texting persona
    or texting style of their own. If not, the chat offers Penafora's setup."""
    raw = character.messenger_profile if isinstance(getattr(character, "messenger_profile", None), dict) else {}
    return bool(str(raw.get("modern_persona") or "").strip() or str(raw.get("texting_style") or "").strip())


def redraw_setup_look(user, character, outfit=""):
    """🪶 Penafora's second setup step: the character drawn again for this texting setup (modern clothes, say), from
    their current pictures so the face stays theirs. The new portrait becomes their messenger picture (neutral and
    avatar) with one waist-up reference of the outfit; the main roleplay card's pictures are left alone.
    Returns (profile, cost)."""
    prof = char_profile(character)
    outfit = str(outfit or "").strip()[:600]
    if outfit:  # their outfit for this setup goes into the notes every later photo reads
        base = re.sub(r"\n?Outfit in this setup:.*$", "", prof.get("appearance_notes") or "", flags=re.S).strip()
        prof = save_char_profile(character, {"appearance_notes": (base + "\nOutfit in this setup: " + outfit).strip()})
    refs = load_character_references(character)
    style = prof.get("art_style_notes") or "expressive digital character illustration, clean lines, rich atmospheric lighting"
    setting = "a modern-day setting" if prof.get("mode") == "modern_au" else "their own world"
    look = (prof.get("appearance_notes") or character.description or "")[:1200]
    same = ("Keep them the SAME person as in the reference pictures: same face, hair, eyes, skin and build. "
            if refs else "")
    cost, out = 0.0, {}
    for key, shot in (("neutral", "a clean chest-up three-quarter portrait, calm in-character expression"),
                      ("outfit", "a relaxed waist-up candid shot that shows the whole outfit and their posture")):
        prompt = (f"{same}Draw {character.name} as they are in {setting}, dressed for it. {shot.capitalize()}.\n"
                  f"How they look now: {look}\nArt style: {style}.")
        img, c = make_picture(user, prompt, references=refs)
        cost += float(c or 0)
        saved = default_storage.save(f"messenger/refs/{character.slug}-{key}-{uuid.uuid4().hex[:8]}.png", ContentFile(img))
        out[key] = default_storage.url(saved)
        if key == "neutral":
            refs = [(img, "image/png")] + refs[:3]  # the outfit shot follows the new portrait
    # the new look replaces the old references: kept, they'd pull every later photo back to the old outfit (a mask...)
    prof = save_char_profile(character, {"neutral_url": out["neutral"], "avatar_url": out["neutral"], "extra_refs": [out["outfit"]]})
    return prof, round(cost, 4)


def save_char_profile(character, updates):
    """Update `character.messenger_profile` without touching `character.description` or `character.scenario`."""
    current = char_profile(character)
    before_setting = tuple(current.get(k) for k in ("mode", "modern_persona", "scenario"))
    if not isinstance(updates, dict):
        return current
    if updates.get("mode") in ("canon", "modern_au"):
        current["mode"] = updates["mode"]
    for key, limit in (
        ("display_name", 100),
        ("handle", 32),
        ("bio", 240),
        ("status_emoji", 12),
        ("online_status", 40),
        ("modern_persona", 6000),
        ("texting_style", 2000),
        ("scenario", 4000),
        ("first_text", 1000),
        ("appearance_notes", 2000),
        ("art_style_notes", 600),
        ("neutral_url", 500),
        ("voice_id", 80),
        ("voice_model", 80),
        ("avatar_url", 500),
    ):
        if key in updates and updates[key] is not None:
            val = str(updates[key]).strip()[:limit]
            if key == "handle" and val and not val.startswith("@"):
                val = "@" + re.sub(r"[^a-zA-Z0-9_.]", "_", val)
            current[key] = val
    if current.get("voice_model") not in voice.OPENROUTER_TTS_MODELS:
        current["voice_model"] = voice.OPENROUTER_TTS_MODEL_DEFAULT
    if "avatar_changed" in updates:
        current["avatar_changed"] = float(updates["avatar_changed"] or 0)
    if isinstance(updates.get("avatar_history"), list):
        current["avatar_history"] = [str(u)[:500] for u in updates["avatar_history"] if u][:8]
    if updates.get("status_habit") in STATUS_HABITS:
        current["status_habit"] = updates["status_habit"]
    if isinstance(updates.get("lore"), list):
        current["lore"] = clean_lore(updates["lore"])
    if isinstance(updates.get("extra_refs"), list):
        current["extra_refs"] = [str(u).strip()[:500] for u in updates["extra_refs"] if str(u or "").strip()][:4]
    if isinstance(updates.get("sticker_pack"), list):
        current["sticker_pack"] = [{"mood": str(s.get("mood") or "")[:30], "url": str(s.get("url") or "")[:500]}
                                   for s in updates["sticker_pack"] if isinstance(s, dict) and s.get("url")][:16]
    if "share_memory" in updates:
        current["share_memory"] = bool(updates["share_memory"])
    if isinstance(updates.get("stories"), list):
        current["stories"] = [s for s in updates["stories"] if isinstance(s, dict)][:30]
    update_fields = ["messenger_profile"]
    if "voice_id" in updates and current.get("voice_id"):
        character.eleven_voice_char_id = current["voice_id"][:64]
        update_fields.append("eleven_voice_char_id")
    character.messenger_profile = current
    character.save(update_fields=update_fields)
    if current.get("mode") == "modern_au" and before_setting != tuple(current.get(k) for k in ("mode", "modern_persona", "scenario")):
        from mainapp.screen_lore import mark_modernized
        mark_modernized(character)
    return current


STICKER_MOODS = ("happy", "smug", "angry", "sleepy", "shocked", "love", "crying", "thumbs up")


def sticker_background(looks=""):
    """✂️ A flat key colour behind a sticker (one the figure doesn't wear), so the browser cuts it out and the white
    outline stays."""
    from mainapp import episode_looks
    hexcode, words, _ = episode_looks.KEYS[episode_looks.pick_key(str(looks or ""))]
    return f"a solid, completely flat {words} ({hexcode}) background outside the white outline, no shadow"


def make_sticker(user, character, mood):
    """🎨 One sticker of their pack, in their texting look: sticker style (bold white outline, plain background,
    big expression), the face kept from their texting pictures. Replaces that mood's sticker. Returns the profile."""
    mood = str(mood or "").strip().lower()[:30]
    if not mood:
        raise ValueError("Which mood?")
    prof = char_profile(character)
    refs = load_character_references(character)[:3]
    style = prof.get("art_style_notes") or "clean cute illustration"
    same = "The SAME person as in the reference pictures: same face, hair, eyes and outfit. " if refs else ""
    prompt = (f"A messenger sticker of {character.name}, feeling {mood}. {same}Sticker style: one figure (head and "
              f"shoulders or a small full body, slightly chibi), a big readable {mood} expression and pose, a thick white "
              f"outline around the figure, {sticker_background(prof.get('appearance_notes') or character.description)}, "
              f"no text, no frame. Art style: {style}.\n"
              f"How they look: {(prof.get('appearance_notes') or character.description or '')[:600]}")
    img, _ = make_picture(user, prompt, references=refs)
    url = default_storage.url(default_storage.save(f"messenger/stickers/{character.slug}-{uuid.uuid4().hex[:8]}.png", ContentFile(img)))
    pack = [s for s in prof.get("sticker_pack") or [] if s["mood"] != mood] + [{"mood": mood, "url": url}]
    return save_char_profile(character, {"sticker_pack": pack})


def custom_sticker(user, idea, character=None, of_me=False):
    """✨ A sticker from their own idea ("facepalming", "me with coffee", "a tired potato"), of a character (their
    pictures as references), of them (their persona picture), or of anything; added to "My Stickers". Returns it."""
    idea = str(idea or "").strip()[:300]
    if not idea:
        raise ValueError("What should the sticker show?")
    refs, who, look = [], "", ""
    if character is not None:
        refs = load_character_references(character)[:3]
        prof = char_profile(character)
        who, look = character.name, (prof.get("appearance_notes") or character.description or "")[:500]
    elif of_me and getattr(user, "persona_photo_neutral", None):
        item = _read_storage_image(user.persona_photo_neutral)
        if item:
            refs = [item]
        from mainapp.cards import user_name
        who, look = user_name(user), (getattr(user, "persona_description", "") or "")[:500]
    same = f"The SAME person as in the reference pictures ({who}): same face, hair and eyes. " if refs else ""
    prompt = (f"A messenger sticker: {idea}." + (f" It shows {who}. " if who else " ") + same +
              "Sticker style: one clear subject, slightly chibi, a big readable expression or pose, a thick white outline, "
              f"{sticker_background(look)}, no frame; text only if the idea asks for words."
              + (f"\nHow they look: {look}" if look else ""))
    img, _ = make_picture(user, prompt, references=refs)
    url = default_storage.url(default_storage.save(f"messenger/stickers/user{user.id}-{uuid.uuid4().hex[:8]}.png", ContentFile(img)))
    item = {"id": f"custom_{uuid.uuid4().hex[:8]}", "pack": "My Stickers", "name": idea[:40], "url": url}
    stickers = list(user_profile(user).get("custom_stickers") or []) + [item]
    save_user_profile(user, {"custom_stickers": stickers})
    return item


def telegram_pack(user, link):
    """📥 A Telegram sticker pack by its link (t.me/addstickers/NAME) or name, into the user's own stickers, through
    the bot token in settings (TELEGRAM_BOT_TOKEN). Still and video stickers; animated .tgs ones are skipped (they
    need a special player). Returns (pack title, added, skipped)."""
    import os
    import requests
    from django.conf import settings
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise ValueError("Telegram packs need a bot token in the server's settings (TELEGRAM_BOT_TOKEN).")
    name = re.sub(r"^.*addstickers/", "", str(link or "").strip()).strip("/ ").split("?")[0]
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", name):
        raise ValueError("That doesn't look like a sticker pack link (t.me/addstickers/…).")
    api = f"https://api.telegram.org/bot{token}"
    try:
        data = requests.get(f"{api}/getStickerSet", params={"name": name}, timeout=20).json()
    except (requests.RequestException, ValueError):
        raise ValueError("Telegram didn't answer. Try again in a moment.")
    if not data.get("ok"):
        raise ValueError("Telegram doesn't know that pack (check the link).")
    pack = data["result"]
    title = str(pack.get("title") or name)[:60]
    added, skipped = [], 0
    for st in (pack.get("stickers") or [])[:60]:
        if st.get("is_animated"):
            skipped += 1
            continue
        try:
            f = requests.get(f"{api}/getFile", params={"file_id": st["file_id"]}, timeout=20).json()
            path = f["result"]["file_path"]
            raw = requests.get(f"https://api.telegram.org/file/bot{token}/{path}", timeout=30).content
        except (requests.RequestException, ValueError, KeyError):
            skipped += 1
            continue
        ext = ".webm" if st.get("is_video") else ".webp"
        url = default_storage.url(default_storage.save(f"messenger/stickers/tg-{user.id}-{uuid.uuid4().hex[:8]}{ext}", ContentFile(raw)))
        added.append({"id": f"tg_{uuid.uuid4().hex[:8]}", "pack": title, "name": st.get("emoji") or "sticker",
                      "url": url, "video": bool(st.get("is_video"))})
    u_prof = user_profile(user)
    save_user_profile(user, {"custom_stickers": [*(u_prof.get("custom_stickers") or []), *added][-200:]})
    return title, len(added), skipped


def character_stickers(character):
    """All mood sprites of a character packaged as a Telegram Sticker Pack: their texting sticker pack when they
    have one (their texting look), else the roleplay card's mood pictures."""
    own = char_profile(character).get("sticker_pack") or []
    if own:
        return [{"id": f"char_{character.slug}_{s['mood'].replace(' ', '_')}", "pack": character.name, "char_slug": character.slug,
                 "mood": s["mood"], "name": f"{character.name} — {s['mood']}", "url": s["url"]} for s in own]
    pack = []
    for mood in sprites.BUILT_IN:
        field = getattr(character, f"photo_{mood}", None)
        if field:
            try:
                pack.append({
                    "id": f"char_{character.slug}_{mood}",
                    "pack": character.name,
                    "char_slug": character.slug,
                    "mood": mood,
                    "name": f"{character.name} — {mood.capitalize()}",
                    "url": field.url,
                })
            except Exception:
                continue
    for mood, url in sprites.extras(character).items():
        pack.append({
            "id": f"char_{character.slug}_{mood}",
            "pack": character.name,
            "char_slug": character.slug,
            "mood": mood,
            "name": f"{character.name} — {mood.capitalize()}",
            "url": url,
        })
    return pack


# ---------------------------------------------------------------------------
# Penafora Modern AU & Texting Profile Generator
# ---------------------------------------------------------------------------

MODERNIZE_PROMPT = """You are Penafora, preparing a character card for NarrativeAI's Telegram-style Messenger app.
The user wants to text with {char} ({mode_desc}).
Read {char}'s original roleplay card below and translate who they are into a sharp, specific Messenger profile
(without losing their temperament, flaws, goals, or how they treat {user}).

Rules:
- Keep their real personality, sharp edges, humour, and attitude toward {user} intact. Do NOT soften a villain or
  turn a reserved character into an eager texting buddy.
- If mode is "modern_au": adapt their fantasy/historical/sci-fi background and occupation into a fitting modern-day
  equivalent (e.g., an alchemist or mad scholar becomes a biomedical lab director or underground researcher; a knight
  becomes private security or a detective), while keeping their relationships and conflicts recognizable.
- If mode is "canon": keep them as the card has them: their own world, or today's if the card is already modern (then
  nothing needs translating). Still write a fresh `scenario` for this chat: why they and {user} text, and what's
  going on now (in another world, how they text there: a device, a communicator, letters by raven if that's the
  joke). When the directions drop them somewhere unexpected (a Victorian child at a fast-food place, a villain in a
  group chat for parents), go with it: they stay exactly themselves in that situation; that's the point.
- Write a distinct `texting_style`: how they punctuate, capitalize, whether they send short bursts or dry single lines,
  whether they use emojis (or hate them), and their typical texting habits.
- CARD AUDIT SAFEGUARDS:
  1. Never use static time anchors ("tonight", "right now", "this evening") in `modern_persona` or `bio` — those fields
     stay active across many days of real-time chatting.
  2. Never use absolutes like "always", "constantly", or "every message" for quirks, and do NOT include verbatim quoted
     catchphrases in `texting_style` (models will parrot them every turn).
- Pick a fitting default ElevenLabs voice (`voice_id`) from this list:
  Female: sarah (soft/warm), alice (confident British), bella (gentle/intimate), jessica (playful/bright), laura (upbeat/sassy), lily (velvety/theatrical British), matilda (composed/warm)
  Neutral: river (calm/gender-neutral)
  Male: george (warm British rasp), adam (deep/steady), bill (seasoned/crisp), brian (deep/comforting), callum (gravelly/edgy), charlie (casual Australian), chris (down-to-earth), daniel (authoritative British), eric (smooth/grounded), harry (fierce/dramatic), liam (youthful/energetic), roger (laid-back/confident), will (friendly/relaxed)
- Write a realistic `first_text` (1-2 sentences, pure text message, NO *asterisks* or narration) they would send to open a chat.
- TWO SEPARATE PROFILES: this texting profile is its own thing; the roleplay card stays as it is. `appearance_notes`
  describe how {char} looks IN THIS SETUP: keep face, hair, eyes, skin, build and age; in "modern_au" translate
  outfit, gear and accessories into what they'd wear in today's world (no armour, masks, weapons, robes or uniforms
  of their world unless the directions keep them). Change lore only as far as the setup needs.
- ASK, DON'T DECIDE: when a look or lore point is central to who they are (a mask they hide behind, a title, a
  scar, a secret, who knows what), don't quietly keep or drop it: make your best choice and put a short question
  about it in `questions` so {user} can say otherwise. List what differs from the roleplay card in `changes`.

Original card of {char}:
{card_text}

Their original roleplay scenario (background only: it describes the roleplay, not this texting setup{scenario_rule}):
{scenario}
{hint_block}
Answer with JSON only:
{{
  "handle": "@username_in_lowercase",
  "status_emoji": "one fitting emoji",
  "bio": "Their short Telegram bio (up to 140 chars, in their voice)",
  "modern_persona": "Who {char} is in this setup, what they do, their daily life and attitude toward {user} (4-7 sentences, no static 'tonight' anchors)",
  "texting_style": "How {char} texts: sentence length, punctuation, capitalization, emoji use, and habits (2-3 sentences, no verbatim catchphrases)",
  "appearance_notes": "Concrete visual description of {char} (face, hair, eyes, build, signature clothing/vibe) for consistent photo generation",
  "art_style_notes": "Visual art style to keep across all photos (e.g. 'semi-realistic painted anime illustration, warm cinematic lighting')",
  "voice_id": "one voice name from the list above",
  "scenario": "Why {char} and {user} have each other's contact and what is happening as the chat begins (2-4 sentences)",
  "first_text": "Their opening text message (no stage directions)",
  "status_habit": "How often {char} would post statuses/stories, as who they are: rarely, sometimes or often",
  "changes": ["What differs from the roleplay card in this setup, one short line each (job, look, lore)"],
  "questions": ["Up to 3 short questions for {user} about choices that are theirs to make (e.g. keep the mask?)"]
}}"""


CREATE_MESSENGER_CHAR_PROMPT = """You are Penafora, creating a brand-new Messenger-first character card for NarrativeAI's Telegram-style chat app.
The user wants to create a character to text with directly (without needing to write a full traditional roleplay card first).

User's idea / concept:
- Name (if given): {name_hint}
- Mode: {mode_desc}
- Concept / notes from {user}: {idea}

Rules:
- Build a vivid, distinct character with real motives, flaws, personal boundaries, and an authentic voice—never a generic eager assistant.
- CARD AUDIT SAFEGUARDS:
  1. Do NOT put static time anchors ("tonight", "this morning") inside `modern_persona` or `bio`.
  2. Do NOT use "always/constantly/every sentence" on quirks or put verbatim quoted catchphrases in `texting_style`.
- Write concrete `appearance_notes` (face, hair, eyes, build, everyday clothing) and `art_style_notes` (the exact visual style—e.g. 'clean anime illustration with soft atmospheric lighting' or 'cinematic semi-realistic digital portrait'—so every selfie, food snapshot, and scenery photo matches the same aesthetic).
- Pick the best-fitting voice from: sarah, alice, bella, jessica, laura, lily, matilda, river, george, adam, bill, brian, callum, charlie, chris, daniel, eric, harry, liam, roger, will.
- Write a natural `first_text` (1-2 sentences, pure text message, zero *asterisks* or stage directions).

Answer with JSON only:
{{
  "name": "Character's display name",
  "short_description": "One-line tagline (up to 120 chars)",
  "handle": "@username_in_lowercase",
  "status_emoji": "one fitting emoji",
  "bio": "Short Telegram bio in their voice (up to 140 chars)",
  "modern_persona": "Who they are, their occupation/daily life, temperament, flaws, and relationship with {user} (5-7 sentences)",
  "texting_style": "How they text: rhythm, capitalization, punctuation, emoji attitude, bubble length (2-3 sentences)",
  "appearance_notes": "Detailed physical appearance and clothing style (3-4 sentences)",
  "art_style_notes": "Consistent visual art style & lighting for all their photos (1 sentence)",
  "voice_id": "one voice name from the list",
  "scenario": "How they and {user} got each other's contact and the starting situation (2-4 sentences)",
  "first_text": "Their opening text message (pure text, no narration)"
}}"""


def modernize_with_bulba(user, character, mode="modern_au", hint="", save=True):
    """Ask Penafora's model to draft a Modern AU or Canon texting profile for `character`."""
    from mainapp.cards import user_name
    u_name = user_name(user)
    card_text = card_sections.compose(character.sections) if character.sections else (character.description or "")
    if character.personality:
        card_text = f"{card_text}\n\nPersonality: {character.personality}".strip()
    if character.example_dialogue:
        card_text = f"{card_text}\n\nExample dialogue:\n{character.example_dialogue[:1200]}".strip()

    mode = "modern_au" if mode == "modern_au" else "canon"
    mode_desc = ("Modern AU: translate their world and role into a modern-day setting"
                 if mode == "modern_au" else "Canon world with a texting scenario")
    hint = str(hint or "").strip()[:1500]
    hint_block = (f"\n=== {u_name}'S DIRECTIONS FOR THIS SETUP (binding) ===\n{hint}\n"
                  f"These are decisions {u_name} already made. Follow every one of them exactly: how they met, who they "
                  f"are to each other, jobs, places and anything else named here go into `scenario`, `modern_persona` "
                  f"and `first_text` as given. Do not replace them with circumstances from the original card or "
                  f"scenario, and do not invent different ones; only fill in what they left open.\n"
                  ) if hint else ""
    scenario_rule = "; where it disagrees with the directions below, the directions win" if hint else ""
    prompt = MODERNIZE_PROMPT.format(
        char=character.name,
        user=u_name,
        mode_desc=mode_desc,
        hint_block=hint_block,
        scenario_rule=scenario_rule,
        card_text=card_text[:6000] or character.name,
        scenario=(character.scenario or "None specified")[:2000],
    )
    parsed = ask_json(user, prompt, need=("bio", "modern_persona", "texting_style"), max_tokens=2600)
    picked_voice = str(parsed.get("voice_id") or "").strip().lower()
    if picked_voice not in voice.OPENROUTER_VOICE_NAMES:
        picked_voice = character.eleven_voice_char_id or "sarah"
    updates = {
        "mode": mode,
        "handle": parsed.get("handle") or _default_handle(character.name),
        "status_emoji": parsed.get("status_emoji") or "💬",
        "bio": parsed.get("bio") or "",
        "modern_persona": parsed.get("modern_persona") or "",
        "texting_style": parsed.get("texting_style") or "",
        "appearance_notes": parsed.get("appearance_notes") or "",
        "art_style_notes": parsed.get("art_style_notes") or "",
        "voice_id": picked_voice,
        "scenario": parsed.get("scenario") or "",
        "first_text": parsed.get("first_text") or "",
        "status_habit": str(parsed.get("status_habit") or "").strip().lower(),  # (kept only when it's one of the three)
    }
    notes = {k: [str(x).strip()[:300] for x in (parsed.get(k) or []) if str(x).strip()][:6]
             for k in ("changes", "questions") if isinstance(parsed.get(k), list)}  # shown with the draft, not saved
    if save:
        return {**save_char_profile(character, updates), "setup_notes": notes}
    merged = char_profile(character)
    merged.update(updates)
    return {**merged, "setup_notes": notes}


def create_messenger_character_with_bulba(user, idea, name="", mode="modern_au", generate_pics=False):
    """
    Create a brand-new `Character` tailored specifically for Messenger from a short idea/description,
    without requiring the user to build a traditional roleplay card first.
    Optionally generates their Neutral Portrait + 1 Extra Reference Picture via Nano Banana if `generate_pics=True`.
    """
    from django.utils.text import slugify
    from mainapp.cards import user_name
    u_name = user_name(user)
    idea_text = str(idea or "").strip()
    name_hint = str(name or "").strip()
    if not idea_text and not name_hint:
        raise ai_client.AIError("Give Penafora at least a name or a short character idea.")
    mode = "modern_au" if mode == "modern_au" else "canon"
    mode_desc = "Modern-day real-world setting" if mode == "modern_au" else "In-world / canon setting"
    prompt = CREATE_MESSENGER_CHAR_PROMPT.format(
        name_hint=name_hint or "(choose a fitting name)",
        mode_desc=mode_desc,
        user=u_name,
        idea=(idea_text or name_hint)[:3000],
    )
    parsed = ask_json(user, prompt, need=("name", "modern_persona", "texting_style"), max_tokens=3000, temperature=0.7)

    char_name = str(parsed.get("name") or name_hint or "New Contact").strip()[:100]
    base_slug = slugify(char_name) or "contact"
    slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"

    modern_persona = str(parsed.get("modern_persona") or "").strip()
    appearance_notes = str(parsed.get("appearance_notes") or "").strip()
    art_style_notes = str(parsed.get("art_style_notes") or "clean expressive digital illustration, natural atmospheric lighting").strip()
    texting_style = str(parsed.get("texting_style") or "").strip()
    scenario = str(parsed.get("scenario") or "").strip()
    first_text = str(parsed.get("first_text") or "Hey.").strip()
    picked_voice = str(parsed.get("voice_id") or "sarah").strip().lower()
    if picked_voice not in voice.OPENROUTER_VOICE_NAMES:
        picked_voice = "sarah"

    # Build clean card sections so the character also works seamlessly if opened in the library
    sections_data = {
        "version": 1,
        "people": [{
            "name": char_name,
            "role": "main",
            "sections": {
                "appearance": {"text": appearance_notes, "importance": "normal"},
                "temperament": {"text": modern_persona, "importance": "high"},
                "voice": {"text": texting_style, "importance": "high"},
                "background": {"text": scenario, "importance": "normal"},
            },
        }],
        "shared": {},
    }
    composed_desc = card_sections.compose(sections_data) or f"{modern_persona}\n\nAppearance: {appearance_notes}".strip()

    character = Character.objects.create(
        name=char_name,
        slug=slug,
        creator_notes=str(parsed.get("short_description") or parsed.get("bio") or char_name)[:200],
        description=composed_desc[:8000],
        personality=modern_persona[:1000],
        scenario=scenario[:4000],
        initial_message=first_text[:2000],
        sections=sections_data,
        eleven_voice_char_id=picked_voice,
        author=user,
    )
    save_char_profile(character, {
        "mode": mode,
        "display_name": char_name,
        "handle": parsed.get("handle") or _default_handle(char_name),
        "status_emoji": parsed.get("status_emoji") or "💬",
        "bio": parsed.get("bio") or "",
        "modern_persona": modern_persona,
        "texting_style": texting_style,
        "appearance_notes": appearance_notes,
        "art_style_notes": art_style_notes,
        "voice_id": picked_voice,
        "scenario": scenario,
        "first_text": first_text,
    })

    if generate_pics:
        try:
            generate_character_references_from_description(user, character, count=2)
        except Exception as e:
            log.info("Auto reference generation during character creation skipped: %s", e)

    return character


# ---------------------------------------------------------------------------
# Thread Data & Real-Time Clock / Events
# ---------------------------------------------------------------------------

def _place_photos(raw):
    return {str(k)[:120]: str(v)[:500] for k, v in (raw if isinstance(raw, dict) else {}).items() if v}


def thread_data(thread):
    raw = thread.data if isinstance(thread.data, dict) else {}
    return {
        **{k: raw[k] for k in ("lorebook", "lore_mode", "lore_pending", "lore_draft") if k in raw},
        "messages": [m for m in (raw.get("messages") or []) if isinstance(m, dict)],
        "bg": raw.get("bg") or "tg-night",
        "custom_bg_url": str(raw.get("custom_bg_url") or ""),
        "pinned_id": raw.get("pinned_id"),
        "unread": max(0, int(raw.get("unread") or 0)),
        "events": [e for e in (raw.get("events") or []) if isinstance(e, dict)],
        "scenario_override": str(raw.get("scenario_override") or "").strip()[:3000],
        "share_memory": raw.get("share_memory", True) is not False,
        # 🧠 which roleplay chat each character remembers (slug → chat id; none: their latest)
        "memory_from": {str(k)[:80]: int(v) for k, v in (raw.get("memory_from") or {}).items()
                        if str(v).isdigit()} if isinstance(raw.get("memory_from"), dict) else {},
        "last_auto_at": raw.get("last_auto_at"),
        "leave_on_read": bool(raw.get("leave_on_read", False)),
        # 🌐 Subtext, asked when the chat starts: they post on their own after it, they text about posts
        "subtext_live": bool(raw.get("subtext_live", False)),
        "subtext_talk": bool(raw.get("subtext_talk", False)),
        "subtext_mark": int(raw.get("subtext_mark") or 0),
        "subtext_after_episode": str(raw.get("subtext_after_episode") or "")[:600],
        # ✉️ Mail: letters on their own from this chat (asked in Mail), counted from mail_mark
        "mail_live": bool(raw.get("mail_live", False)),
        "mail_mark": int(raw.get("mail_mark") or 0),
        "mail_after_episode": str(raw.get("mail_after_episode") or "")[:600],
        # 👥 a group's way of talking: "conversation" (they answer you, and each other now and then) or "lively"
        "group_mode": raw.get("group_mode") if raw.get("group_mode") in GROUP_MODES else "conversation",
        # 🖼️ a group's own picture (they set it, or a member did); none: the members' pictures side by side
        "group_avatar": str(raw.get("group_avatar") or "")[:500],
        "group_avatar_changed": float(raw.get("group_avatar_changed") or 0),  # 🙈 per chat: they may answer up to 5 minutes later
        # 🧭 the "Before you start" card was answered; 🎭 who the user is in this chat only (else their usual persona)
        "started": bool(raw.get("started", False)),
        "persona": {k: str((raw.get("persona") or {}).get(k) or "").strip()[:{"name": 80, "description": 8000, "photo": 500, "style": 2000}[k]]
                    for k in ("name", "description", "photo", "style") if (raw.get("persona") or {}).get(k)}
                   if isinstance(raw.get("persona"), dict) else {},
        # 🧠 the chat's memory: a running summary of what fell out of view, and how many recent messages are read
        "memory": str(raw.get("memory") or "")[:6000],
        "memory_upto": max(0, int(raw.get("memory_upto") or 0)),
        "memory_stale": bool(raw.get("memory_stale", False)),  # a remembered message was deleted or changed
        # 🧩 continuity: replies since the last check, and what the last check found (None = all fine)
        "continuity_count": max(0, int(raw.get("continuity_count") or 0)),
        # 📍 right now, for everyone in the chat: {name: {"where", "around", "wearing"}}; scene_upto = messages read
        "scene": clean_scene(raw.get("scene")),
        "places": clean_places(raw.get("places")),
        # 📷 the first photo taken at each place: later photos there keep the same room (background reference)
        "place_photos": _place_photos(raw.get("place_photos")),
        "scene_upto": max(0, int(raw.get("scene_upto") or 0)),
        "continuity_note": raw.get("continuity_note") if isinstance(raw.get("continuity_note"), dict) else None,
        "context_size": raw.get("context_size") if raw.get("context_size") in CONTEXT_SIZES else 30,
        "theme": raw.get("theme") if raw.get("theme") in THEMES else "",
        "photo_mood": raw.get("photo_mood") if raw.get("photo_mood") in PHOTO_MOODS else "",  # 📸 how far tease photos go
        # 🕰️ the chat's own clock: seconds from real time (0 = real time), to pick up a night chat the next day
        "clock_offset": float(raw.get("clock_offset") or 0),
        "clock_mode": raw.get("clock_mode") if raw.get("clock_mode") in ("real", "resume", "set") else "real",
        "branch_of": raw.get("branch_of") if isinstance(raw.get("branch_of"), dict) else None,
        # 🔗 other phone chats this one remembers (their memory and last messages)
        "linked": [int(x) for x in (raw.get("linked") or []) if str(x).isdigit()][:LINKED_MAX],  # ⑂ where it branched from
        "regen_prev": [m for m in (raw.get("regen_prev") or []) if isinstance(m, dict)][:20],  # ↻ the take before
        # 🙈 a reply that comes later: only when, and why (no text yet: it's written when it's due, from the chat then)
        "pending": _pending(raw.get("pending")),
    }


def _pending(raw):
    if not isinstance(raw, dict) or not raw.get("at"):
        return None
    try:
        return {"at": float(raw["at"]), "reason": str(raw.get("reason") or "busy")[:80], "seen": bool(raw.get("seen")),
                "since": float(raw.get("since") or 0), "rolled": str(raw.get("rolled") or "")[:20],
                "cut": bool(raw.get("cut")), "writing": float(raw.get("writing") or 0)}
    except (TypeError, ValueError):
        return None


def chat_now(data):
    """🕰️ Now on the chat's clock, in seconds."""
    return time.time() + float(data.get("clock_offset") or 0)


# ⏰ Reminders: when an event is due, written loosely ("Friday 20:00 — dinner", "tomorrow 9am", "in 20 minutes",
# "at 18:30", "2026-11-21T20:00"). Read on the chat's clock; a time already past today means tomorrow.
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def parse_when(text, now_ts):
    """The moment `text` names, in seconds on the same clock as `now_ts`, or None when it names no time."""
    import datetime as dt
    timedelta = dt.timedelta
    low = str(text or "").lower()
    now = timezone.localtime(dt.datetime.fromtimestamp(now_ts, dt.timezone.utc))
    m = re.search(r"\bin\s+(\d{1,3})\s*(min|minute|minutes|h|hr|hour|hours)\b", low)
    if m:
        n = int(m.group(1))
        return now_ts + n * (3600 if m.group(2).startswith("h") else 60)
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})[t ](\d{1,2}):(\d{2})", low)
    if m:
        y, mo, d, hh, mm = map(int, m.groups())
        try:
            return now.replace(year=y, month=mo, day=d, hour=hh, minute=mm, second=0, microsecond=0).timestamp()
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", low) or re.search(r"\b(\d{1,2}):(\d{2})\b()", low)
    if not m:
        if "noon" in low:
            hh, mm = 12, 0
        elif "midnight" in low:
            hh, mm = 0, 0
        else:
            return None
    else:
        hh, mm = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3) == "pm" and hh < 12:
            hh += 12
        if m.group(3) == "am" and hh == 12:
            hh = 0
        if hh > 23 or mm > 59:
            return None
    at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    day = next((i for i, w in enumerate(_WEEKDAYS) if re.search(r"\b" + w[:3] + r"(?:" + w[3:] + r")?\b", low)), None)
    if "tomorrow" in low:
        at += timedelta(days=1)
    elif day is not None:
        ahead = (day - at.weekday()) % 7
        at += timedelta(days=ahead)
        if at.timestamp() <= now_ts:
            at += timedelta(days=7)
    elif at.timestamp() <= now_ts:
        at += timedelta(days=1)
    return at.timestamp()


def tidy_events(data, by=""):
    """Every event with its time worked out (once) and who set it. Changes `data` in place."""
    now = chat_now(data)
    for e in data["events"]:
        e.setdefault("id", uuid.uuid4().hex[:8])
        if "at" not in e:
            e["at"] = parse_when(f"{e.get('when') or ''} {e.get('title') or ''}", now)
        if by and not e.get("by"):
            e["by"] = by


def due_events(data):
    """Reminders whose time has come (not yet sent)."""
    now = chat_now(data)
    return [e for e in data["events"] if e.get("at") and not e.get("done") and float(e["at"]) <= now]


def send_reminders(user, thread):
    """⏰ Each due reminder: the character texts about it, in their own way. Returns how many went out."""
    data = thread_data(thread)
    tidy_events(data)
    due = due_events(data)
    if not due:
        return 0
    for e in due:
        e["done"] = True
    calls = [e for e in due if e.get("call")]
    for e in calls:  # 📞 a call at this time: they ring (no text, no model call)
        who = next((c for c in thread.characters.all() if c.name == e.get("by") or char_profile(c)["display_name"] == e.get("by")),
                   None) or thread.characters.first()
        if who is not None:
            data["messages"].append({"id": uuid.uuid4().hex[:10], "role": "system", "ts": time.time(),
                                     "time": timezone.localtime().strftime("%H:%M"),
                                     "text": f"📞 {char_profile(who)['display_name']} is calling" + (f": {e.get('title')}" if e.get("title") else ""),
                                     "call_ring": {"slug": who.slug, "about": e.get("notes") or e.get("title") or "", "at": time.time()}})
            data["unread"] = int(data.get("unread") or 0) + 1
    due = [e for e in due if not e.get("call")]
    save_thread_data(thread, data)  # first: a slow or failed reply never sends the same reminder twice
    if not due:
        return len(calls)
    titles = "; ".join(f"{e.get('title')}" + (f" ({e['notes']})" if e.get("notes") else "") for e in due)
    try:
        generate_turn(user, thread, extra_instruction=(
            f"⏰ A reminder is due right now: {titles}. Text about it now, as yourself and in your own way (remind "
            "them, check they're ready, say you're on your way, whatever fits who set it and why). Keep it short."))
    except ai_client.AIError as e:
        log.info("messenger: a reminder couldn't be sent: %s", e)
        return 0
    return len(due)


def use_browser_time_zone(request):
    """🌍 Times follow the browser's time zone (the page puts it in the "na_tz" cookie); remembered on the account
    for when there's no cookie. The server itself runs on UTC."""
    import zoneinfo
    from urllib.parse import unquote
    timezone.deactivate()  # (the worker thread may still hold the previous request's zone)
    name = unquote(request.COOKIES.get("na_tz") or "")[:64]
    try:
        zone = zoneinfo.ZoneInfo(name) if name else None
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        zone = None
    try:
        if zone is not None:
            if user_profile(request.user).get("tz") != name:
                save_user_profile(request.user, {"tz": name})
        else:
            saved = user_profile(request.user).get("tz") or ""
            zone = zoneinfo.ZoneInfo(saved) if saved else None
    except Exception:
        zone = None
    if zone is not None:
        timezone.activate(zone)


def relock_clock(thread):
    """🕰️ "Continue where we left off" stays locked to the last message: after a deletion it follows the new last
    one. Nothing for other clocks."""
    if thread_data(thread).get("clock_mode") == "resume":
        set_clock(thread, "resume")


def set_clock(thread, how):
    """🕰️ The chat's clock: "real", "resume" (just after its last message: a night chat goes on the next day; it
    stays locked to the last message, see relock_clock), or an ISO date and time. Returns the offset in seconds."""
    raw = dict(thread.data or {})
    raw["clock_mode"] = how if how in ("real", "resume") else "set"
    if how == "real":
        offset = 0.0
    elif how == "resume":
        last = [ts_of(m) for m in delivered(thread_data(thread)["messages"]) if ts_of(m)]
        offset = (max(last) + 60 - time.time()) if last else 0.0
    else:
        when = datetime.fromisoformat(str(how))
        when = timezone.make_aware(when) if timezone.is_naive(when) else when
        offset = when.timestamp() - time.time()
    raw["clock_offset"] = offset
    thread.data = raw
    thread.save(update_fields=["data"])
    return offset


@transaction.atomic
def save_thread_data(thread, data):
    # A reply prepared before a lore edit must not overwrite that edit when it finishes.
    baseline = thread.data or {}
    current = MessengerThread.objects.select_for_update().get(pk=thread.pk).data or {}
    for field in ("lorebook", "lore_mode", "lore_pending", "lore_draft"):
        if field not in data or data[field] == baseline.get(field):
            if field in current:
                data[field] = current[field]
            else:
                data.pop(field, None)
    # 💬 messages added meanwhile by someone else (the user texting while a reply was written) aren't lost: they
    # come after what this save adds (the reply didn't see them, so the next turn answers them)
    snap = getattr(thread, "_saved_ids", None)  # (what the last save held: the same dict may be saved again)
    base_ids = snap[1] if snap and snap[0] is baseline else \
        {m.get("id") for m in (baseline.get("messages") or []) if isinstance(m, dict)}
    mine = {m.get("id") for m in (data.get("messages") or []) if isinstance(m, dict)}
    late = [m for m in (current.get("messages") or []) if isinstance(m, dict) and m.get("id")
            and m.get("id") not in base_ids and m.get("id") not in mine]
    if late:
        data["messages"] = list(data.get("messages") or []) + late
    shift = float(data.get("clock_offset") or 0)
    if shift:  # 🕰️ messages made just now carry the chat's time, not the real one
        real = time.time()
        for m in data.get("messages") or []:
            if not m.get("clocked") and abs(ts_of(m) - real) < 300:
                m["ts"] = ts_of(m) + shift
                m["time"] = timezone.localtime(timezone.now() + timezone.timedelta(seconds=shift)).strftime("%H:%M")
                m["clocked"] = True
    thread.data = data
    thread._saved_ids = (data, {m.get("id") for m in (data.get("messages") or []) if isinstance(m, dict)})
    thread.save(update_fields=["data", "updated"])


def _time_of_day_label(hour):
    if 0 <= hour < 5:
        return "late night"
    if 5 <= hour < 9:
        return "early morning"
    if 9 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def _human_elapsed(seconds):
    if seconds is None or seconds < 0:
        return "just now"
    seconds = int(seconds)
    if seconds < 90:
        return "just now (active live conversation)"
    if seconds < 3600:
        mins = seconds // 60
        return f"{mins} minute{'s' if mins != 1 else ''} ago"
    if seconds < 86400:
        hrs = seconds // 3600
        mins = (seconds % 3600) // 60
        return f"{hrs} hour{'s' if hrs != 1 else ''}" + (f" {mins}m" if mins else "") + " ago"
    days = seconds // 86400
    return f"{days} day{'s' if days != 1 else ''} ago"


def real_time_context(thread, now=None):
    """Real-world clock (or the chat's own, when it was set: 🕰️), time elapsed since the last message, and
    scheduled events for the thread."""
    data = thread_data(thread)
    shift = data["clock_offset"]
    now = (now or timezone.now()) + timezone.timedelta(seconds=shift)
    local_now = timezone.localtime(now) if timezone.is_aware(now) else now
    msgs = data["messages"]
    elapsed_sec = None
    last_sender = None
    if msgs:
        last_msg = msgs[-1]
        last_sender = last_msg.get("sender_name") or last_msg.get("role")
        ts = ts_of(last_msg)
        if ts > 0:
            elapsed_sec = max(0, time.time() + shift - ts)
    tod = _time_of_day_label(local_now.hour)
    clock_str = local_now.strftime("%A, %d %B %Y, %H:%M") + f" ({tod})"
    elapsed_str = _human_elapsed(elapsed_sec) if elapsed_sec is not None else "start of conversation"
    active_events = [e for e in data["events"] if not e.get("done")]
    return {
        "clock": clock_str,
        "time_of_day": tod,
        "hour": local_now.hour,
        "elapsed_seconds": elapsed_sec,
        "elapsed_text": elapsed_str,
        "last_sender": last_sender,
        "events": active_events,
    }


def group_scenario(user, thread, hint=""):
    """🪶 A group chat's shared scenario, from its members' texting profiles: how they all know each other and the
    user, and what's going on as the chat begins. The user's directions are binding. Saved as the chat's scenario."""
    from mainapp.cards import user_name
    u_name = (thread_data(thread).get("persona") or {}).get("name") or user_name(user)
    people = []
    for c in thread.characters.all():
        prof = char_profile(c)
        people.append(f"- {c.name} ({prof['handle']}): {prof['modern_persona'] or c.description[:500]}\n  Their own "
                      f"scenario with {u_name}: {prof['scenario'] or '(none)'}")
    hint = str(hint or "").strip()[:1500]
    prompt = (f"You are Penafora, setting up a group chat in NarrativeAI's messenger. Members:\n" + "\n".join(people) +
              f"\n\nWrite the group chat's shared scenario: why these people and {u_name} are in one group chat, how "
              f"they know each other, and what's going on as the chat begins (3-5 sentences, no 'tonight' anchors). "
              f"Keep each member's own setup true; where two disagree, find what makes both true."
              + (f"\n\n=== {u_name}'S DIRECTIONS (binding) ===\n{hint}\nFollow every one of them exactly; only fill in "
                 f"what they left open." if hint else "")
              + '\n\nAnswer with JSON only: {"scenario": "...", "title": "a short group name, the kind people give '
                'group chats"}')
    data = ask_json(user, prompt, need=("scenario",), max_tokens=900)
    raw = dict(thread.data or {})
    raw["scenario_override"] = str(data["scenario"]).strip()[:3000]
    thread.data = raw
    if data.get("title"):
        thread.title = str(data["title"]).strip()[:200]
    thread.save(update_fields=["data", "title", "updated"])
    return raw["scenario_override"]


def card_people(character):
    """The names on a card with several people (an ensemble card), else []."""
    data = card_sections.clean(character.sections) if character.sections else None
    if not data or data["kind"] != "ensemble":
        return []
    names = [p["name"] for p in data["people"] if p["name"]]
    return names if len(names) > 1 else []


def split_card(user, character):
    """✂️ A card with several people as separate characters, one per person (their own sections; the ensemble's
    setting goes into each one's background, what's between them into their relationships), and a group chat
    with all of them. The original card stays as it is. Returns the group chat."""
    from django.utils.text import slugify
    from mainapp.cards import _unique_slug, character_slug
    from mainapp.models import Character
    data = card_sections.clean(character.sections)
    if not card_people(character):
        raise ValueError("That card has one person: nothing to split.")
    setting, between = (data["shared"].get(k, {}).get("text", "") for k in ("setting", "between"))
    made = []
    for p in data["people"]:
        if not p["name"]:
            continue
        person = {**p, "sections": {k: dict(v) for k, v in p["sections"].items()}}
        if setting:
            bg = person["sections"].get("background", {"text": "", "on": True})
            bg["text"] = (bg["text"] + "\n\nSetting: " + setting).strip()
            person["sections"]["background"] = bg
        if between:
            rel = person["sections"].get("relationships", {"text": "", "on": True})
            rel["text"] = (rel["text"] + "\n\nBetween them: " + between).strip()
            person["sections"]["relationships"] = rel
        one = Character(name=p["name"], author=user, initial_message="", scenario=character.scenario or "",
                        slug=character_slug(user, p["name"]))
        card_sections.apply(one, {"kind": "character", "people": [person], "shared": {}})
        one.save()
        made.append(one)
    return create_thread(user, made, title=character.name, is_group=True)


def new_chat_like(user, thread):
    """💬 A fresh chat with the same character(s) (their first text again), named so it can be told apart."""
    chars = list(thread.characters.all())
    if not chars:
        raise ValueError("That chat has no characters.")
    from mainapp.models import MessengerThread
    same = [t for t in MessengerThread.objects.filter(user=user).prefetch_related("characters")
            if {c.id for c in t.characters.all()} == {c.id for c in chars}]
    base = ", ".join(c.name for c in chars[:4]) if thread.is_group else chars[0].name
    new = create_thread(user, chars, title=f"{base} · chat {len(same) + 1}", is_group=thread.is_group,
                        scenario_override=thread_data(thread)["scenario_override"])
    raw = dict(new.data or {})
    raw["linked"] = [thread.id]  # 🔗 it continues from the chat it came from (a chain); unlinked in the settings
    new.data = raw
    new.save(update_fields=["data"])
    return new


LINKED_MAX = 3


def linked_block(user, thread, data):
    """🔗 What this chat remembers from the phone chats linked to it: each one's memory and its last messages."""
    from mainapp.cards import user_name
    from mainapp.models import MessengerThread
    if not data["linked"]:
        return ""
    me = (data.get("persona") or {}).get("name") or user_name(user)
    parts = []
    for other in MessengerThread.objects.filter(user=user, id__in=data["linked"]).exclude(id=thread.id).prefetch_related("characters"):
        od = thread_data(other)
        msgs = [m for m in delivered(od["messages"]) if m.get("role") != "system"][-10:]
        lines = []
        for m in msgs:
            who = me if m.get("role") == "user" else (m.get("sender_name") or other.title)
            what = m.get("text") or (m.get("voice") or {}).get("transcript") or ("[a photo]" if m.get("photo") else "")
            if what:
                lines.append(f"  {who}: {what[:240]}")
        when = _human_elapsed(max(0, chat_now(data) - ts_of(msgs[-1]))) + " ago" if msgs and ts_of(msgs[-1]) else ""
        if msgs and msgs[-1].get("role") == "user":  # the last word there was theirs: it's answered there, not here
            lines.append("  (That last message is still unanswered in that chat. It gets its answer there; don't answer it here.)")
        parts.append(f"From your other chat “{other.title}” (with {', '.join(c.name for c in other.characters.all())}"
                     + (f"; last message {when}" if when else "") + "):"
                     + (f"\n  What happened there: {od['memory'][:1200]}" if od["memory"] else "")
                     + ("\n  How it ended:\n" + "\n".join(lines) if lines else ""))
    if not parts:
        return ""
    return ("OTHER CHATS THIS ONE REMEMBERS (the same people, on the same phones: what was said there happened; "
            "the characters only know what they themselves were part of):\n" + "\n\n".join(parts))


def branch_chat(user, thread, message_id, memory="then", clock="now"):
    """⑂ A new chat that starts as this one up to (and with) one message; the original stays as it is.
    memory "then": what it remembered at that message (the summary is redone up to there); "now": everything it
    remembers now, later events included. clock "then": the chat's time goes back to that message; "now": real time."""
    from mainapp.models import MessengerThread
    data = thread_data(thread)
    idx = next((i for i, m in enumerate(data["messages"]) if m.get("id") == message_id), None)
    if idx is None:
        raise ValueError("That message isn't in this chat.")
    raw = dict(thread.data or {})
    kept = [dict(m) for m in delivered(data["messages"][:idx + 1])]
    for m in kept:
        m.pop("deliver_at", None)
    raw.update({"messages": kept, "unread": 0, "regen_prev": [], "last_auto_at": None, "pending": None,
                "pinned_id": data["pinned_id"] if any(m.get("id") == data["pinned_id"] for m in kept) else None,
                "branch_of": {"thread_id": thread.id, "message_id": message_id, "title": thread.title}})
    if memory != "now" and data["memory_upto"] > len(kept):  # the memory also tells what came after: redone to there
        raw.update({"memory_upto": len(kept), "memory_stale": True})
    if clock == "then" and kept and ts_of(kept[-1]):  # 🕰️ the branch picks up at that message's time
        raw["clock_offset"] = ts_of(kept[-1]) + 60 - time.time()
    branch = MessengerThread.objects.create(user=user, title=f"{thread.title or 'Chat'} · branch", is_group=thread.is_group, data=raw)
    branch.characters.set(list(thread.characters.all()))
    return branch


EXPORT_FORMAT = "narrativeai-screen-chat"
EXPORT_SKIP = ("regen_prev", "lore_pending", "lore_draft")  # working state, not the chat


def known_personas(user, limit=40):
    """🎭 Everyone the user has played: chat personas on the Screen, in their roleplay chats and in stories, newest
    first, each once (by name and description). [{name, description, photo, where}]"""
    from mainapp import chats as chats_mod
    from mainapp.models import Chat, MessengerThread, Story
    out, seen = [], set()

    def add(p, where):
        name = str((p or {}).get("name") or "").strip()[:80]
        about = str((p or {}).get("description") or "").strip()[:2000]
        key = (name.lower(), about[:200].lower())
        if name and key not in seen:
            seen.add(key)
            from mainapp import persona_pictures as PP
            pics = {m: v for m, v in ((p or {}).get("pictures") or {}).items() if m in PP.MOODS and v} \
                if isinstance((p or {}).get("pictures"), dict) else {}
            # 🖼️ a roleplay chat's persona keeps a set of pictures: its neutral one stands for it here
            photo = str((p or {}).get("photo") or "") or (PP.picture(p, "neutral") if pics else "")
            out.append({"name": name, "description": about, "photo": photo, "where": where,
                        "pictures": pics, "avatar": str((p or {}).get("avatar") or "")})

    for t in MessengerThread.objects.filter(user=user).order_by("-updated")[:limit]:
        add((t.data or {}).get("persona"), f"Screen chat “{t.title}”")
    for chat in Chat.objects.filter(character__author=user).select_related("character")[:limit]:
        try:
            add(chats_mod.read(chat).get("persona"), f"chat with {chat.character.name}")
        except Exception:  # noqa: BLE001 - an unreadable chat file just isn't offered
            continue
    for story in Story.objects.filter(author=user)[:limit]:
        if (story.persona or {}).get("mode") == "story":
            add(story.persona, f"story “{story.title}”")
    return out


def persona_picture(user, thread, style="chat"):
    """🖼️ A picture of who the user is in this chat, drawn from the persona's description. style "chat": in the art
    style of the chat's character (their picture as a STYLE reference only); "plain": the description alone."""
    data = thread_data(thread)
    persona = data.get("persona") or {}
    if not persona.get("description") and not persona.get("name"):
        raise ValueError("Write who you are in this chat first (a name and a description).")
    first = thread.characters.first()
    prof = char_profile(first) if first else {}
    art = prof.get("art_style_notes") or ""
    refs = load_character_references(first)[:1] if (first and style == "chat") else []
    prompt = (f"A character portrait of {persona.get('name') or 'this person'}: chest-up three-quarter view, a natural "
              f"in-character expression, a simple background.\nWho they are and how they look: "
              f"{persona.get('description', '')[:1200]}\n"
              + (f"Art style: {art}.\n" if art else "")
              + ("The attached picture is a STYLE REFERENCE ONLY (another person): copy its art style, rendering, line "
                 "and colour, and never its face, hair, body or clothes. This is someone else.\n" if refs else "")
              + "One person, no text, no border.")
    img, _ = make_picture(user, prompt, references=refs or None)
    url = default_storage.url(default_storage.save(f"messenger/personas/{user.id}-{uuid.uuid4().hex[:8]}.png", ContentFile(img)))
    set_persona_photo(thread, url)
    return url


def set_persona_photo(thread, url):
    thread.refresh_from_db(fields=["data"])
    raw = dict(thread.data or {})
    raw["persona"] = {**(raw.get("persona") or {}), "photo": url}
    thread.data = raw
    thread.save(update_fields=["data"])


def export_chat(thread):
    """⬇ A chat as a file of our own: its characters (by slug and name), its title, kind, and everything it holds."""
    data = {k: v for k, v in (thread.data or {}).items() if k not in EXPORT_SKIP}
    return {"format": EXPORT_FORMAT, "version": 1, "exported": timezone.now().isoformat(), "title": thread.title,
            "is_group": thread.is_group,
            "characters": [{"slug": c.slug, "name": c.name} for c in thread.characters.all()], "data": data}


def import_chat(user, payload, characters):
    """⬆ A chat from our own file, as a new chat: its characters are found among the user's (by slug, then name)."""
    from mainapp.models import MessengerThread
    if not isinstance(payload, dict) or payload.get("format") != EXPORT_FORMAT:
        raise ValueError("That isn't a Screen chat file (this app's own export).")
    by_slug = {c.slug: c for c in characters}
    by_name = {c.name.strip().lower(): c for c in characters}
    found, missing = [], []
    for person in payload.get("characters") or []:
        c = by_slug.get(str(person.get("slug") or "")) or by_name.get(str(person.get("name") or "").strip().lower())
        (found if c else missing).append(c or person.get("name") or person.get("slug") or "?")
    if missing:
        raise ValueError("These characters aren't in your library: " + ", ".join(map(str, missing))
                         + ". Add them (or import their cards) first.")
    if not found:
        raise ValueError("The file has no characters.")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    data = {k: v for k, v in data.items() if k not in EXPORT_SKIP}
    data.update(unread=0, linked=[], last_auto_at=None)  # a fresh copy: no links to chats it came from
    thread = MessengerThread.objects.create(user=user, title=str(payload.get("title") or "Imported chat")[:200] + " · imported",
                                            is_group=bool(payload.get("is_group")) and len(found) > 1, data=data)
    thread.characters.set(found)
    thread_data(thread)  # (a malformed file fails here, not later)
    return thread


def ensure_thread_for_character(user, character):
    """Get or create the primary 1-on-1 MessengerThread for a character."""
    existing = (
        MessengerThread.objects.filter(user=user, is_group=False, characters=character)
        .prefetch_related("characters")
        .first()
    )
    if existing:
        return existing
    return create_thread(user, [character])


def create_thread(user, characters, title="", is_group=None, scenario_override=""):
    """Create a 1-on-1 or Group Chat thread with an initial message if available."""
    chars = list(characters)
    if not chars:
        raise ValueError("Pick at least one character.")
    if is_group is None:
        is_group = len(chars) > 1
    if not title:
        title = ", ".join(c.name for c in chars[:4]) if is_group else chars[0].name
    u_prof = user_profile(user)
    init_msgs = []
    now_ts = time.time()
    now_hm = timezone.localtime(timezone.now()).strftime("%H:%M")
    if not is_group:
        c = chars[0]
        prof = char_profile(c)
        first = prof.get("first_text") or ""
        if first:
            from mainapp.cards import fill_names, user_name
            first = fill_names(first, c.name, user_name(user))
            init_msgs.append({
                "id": uuid.uuid4().hex[:10],
                "role": "assistant",
                "sender_slug": c.slug,
                "sender_name": prof["display_name"],
                "text": first,
                "time": now_hm,
                "ts": now_ts,
                "reactions": {},
            })
    thread = MessengerThread.objects.create(
        user=user,
        title=title[:200],
        is_group=bool(is_group),
        data={
            "messages": init_msgs,
            "bg": u_prof.get("default_bg") or "tg-night",
            "custom_bg_url": "",
            "pinned_id": None,
            "unread": 0,
            "events": [],
            "scenario_override": str(scenario_override or "").strip()[:3000],
            "share_memory": True,
        },
    )
    thread.characters.set(chars)
    if any(is_set_up(c) and char_profile(c)["mode"] == "modern_au" for c in chars):
        thread.data.update(lore_mode="off", lore_pending=True)
        thread.save(update_fields=["data"])
    return thread


# ---------------------------------------------------------------------------
# Frankenstein-Style Texting Preset & Safeguards
# ---------------------------------------------------------------------------

TEXTING_SAFEGUARDS = """MESSENGER MEDIUM & FRANKENSTEIN DIALOGUE SAFEGUARDS:
1. METHOD ACTING ENGINE & TRUE NPC AUTONOMY (FRANKENWIRE):
   - [Embody_Before_Typing]: Lock onto the character's immediate self-interest, current activity at this hour, personal boundary, and mood BEFORE generating a single word.
   - [No_People_Pleasing]: Characters prioritize their own agenda, pride, schedule, and flaws over catering to {user}.
   - [No_Hovering]: Commit to concrete opinions, refusals, jokes, or disclosures—never stall with vague half-hints.
   - [Echo_Ban]: NEVER open a reply by repeating, paraphrasing, or summarizing what {user} just texted. Their bubble is right above yours—reply with what comes next.

2. PURE PHONE MESSAGING (NO NARRATION):
   - You are texting on a phone/computer messenger (Telegram style). Write ONLY what goes through the messenger.
   - NEVER write third-person narration, scene descriptions, or stage directions in asterisks (*sighs*, *looks at phone*, *clenches jaw*).
   - Physical actions in the room are invisible over text unless the character explicitly mentions them in words, sends a `[PHOTO: ...]`, or sends a `[VOICE: ...]`.

3. DISTINCT TEXTING FINGERPRINT & BUBBLE PACING:
   - Match each character's vocabulary, rhythm, punctuation, capitalization, and temperament from their profile.
   - Real people rarely send essays in a chat app. Send 1 to 4 short bubbles separated by `|||BUBBLE|||` when a character sends multiple quick texts in a row, OR a single concise bubble when they are dry/busy.
   - Do not give every character the same witty banter voice. A curt character sends terse texts; a formal character uses full punctuation; an impulsive character double-texts.
   - TYPOS ONLY AT SPEED: when a character fires off several quick texts in a row (excited, rattled, angry, rushing), a small natural typo now and then is fine: a swapped, doubled or missing letter, autocorrect gone wrong; sometimes they fix it in the next bubble ("*tomorrow"). Never in slow, careful or formal messages, never more than one per burst, and never in names.

4. ANTI-SLOP & BEHAVIOURAL CONTINUITY (FRANKENSTEIN RULES):
   - NO THERAPY VOICE: Do not diagnose feelings, validate emotions ("That's valid", "I hear you", "hold space", "boundaries"), or sound like a counselor unless the character is literally a therapist.
   - NO OCCUPATION METAPHOR SPAM: Do not force the character's job into every sentence (a scientist does not call dinner "fuel intake" or a text "a data point" in casual chat).
   - NO RECOUNTING / SCORE-KEEPING: Do not chain past events with "and then... and now..." or tally how many times something happened to win an argument.
   - NO CORRECTIVE CONTRAST FORMULAS: Avoid stock "It's not X, it's Y" / "Not a request, a command" constructions.
   - EARNED WARMTH & FRICTION: Keep established goals, flaws, and grudges consequential. A polite text does not reset a rivalry or make a guarded character overshare.
   - STRICT PHONE SCREEN HORIZON: Characters ARE NOT OMNISCIENT. They cannot see {user}'s room, outfit, or expression unless {user} texted it or sent a photo. Never invent a guess or convenient excuse to know an unshared secret.
   - AUTHORSHIP: Never write texts for {user}.

5. RICH TELEGRAM ACTIONS (OPTIONAL — USE WHEN NATURAL):
   - Multiple bubbles: put `|||BUBBLE|||` between separate text bubbles sent one after another.
   - React to {user}'s message: include `[REACT: ❤️]` (or 🔥 👍 😂 😮 😢 👀 😡 🤔) at the start or end. A reaction ALONE, with no text, is a complete answer when nothing needs saying (a 👍 to "ok see you tomorrow", a ❤️ to a goodnight): real people do that.
   - Send a character mood sticker: include `[STICKER: mood_name]` choosing from their available moods ({moods}).
   - Send a voice message: wrap spoken audio in `[VOICE: [sighs] what they say out loud into the mic]` (supports delivery tags like `[laughs]`, `[whispers]`, `[sighs]`, `[sarcastic]`, `[curious]`).
   - Send a casual or tease photo: include `[PHOTO: concrete visual description of the selfie, food, desk, or scenery photo they snap right now, including camera angle]` (or `[TEASE: description]` when flirty/intimate fits the relationship). When they are NOT in the photo (their food, a view, their desk, a thing), begin the description with `No people:`. When {user} asks for a photo without them in it, it has no people.
   - Send a file/document: include `[FILE: filename.txt | text content of the note, document, receipt, or schedule]` (a markdown table is fine for lists, schedules, results).
   - When {user} edited a message (marked "edited"), you may notice it if it matters (they softened something, took something back): real people do.
   - Very rarely (a new haircut, a big change in their life, a mood that lasts), change their profile picture: `[AVATAR: what the new picture shows]`. Most people do this every few months; only when it truly fits.
   - Update their own Telegram bio or post a status story when something changes: `[BIO: new bio text]` or `[STATUS: 🧪 | short status update]`, with a picture if it fits: `[STATUS: 🧪 | short text | PHOTO: what the picture shows]`.
   - Schedule a real-time event/reminder: `[EVENT: Title at HH:MM | short note]`.
   - Call {user} (a voice call, rarely: when talking beats texting, or {user} asked): `[CALL: now | what about]`, or set one for later: `[CALL: 20:00 | what about]`. Their phone rings then.
   - Send {user} a song (rarely: when a song says it better, or it's stuck in their head, or {user} asked): `[SONG: Artist - Title | why, in a few words]`. A real song that exists, one they'd really listen to; it arrives as a song card (say something with it, or not).
   - Send {user} an email (only when something really belongs in an email: details, a list, a long apology, a document, or they said they'd email it): `[EMAIL: subject | what it's about]`. The email itself arrives in Mail a few minutes later; the text bubble can say so ("sending it now", "check your mail") or say nothing."""


def active_model_texting_rules(user):
    """
    Inspect the user's currently selected chat model in real time (`ai_client.main_profile(user)`)
    and return `{model_id, profile_id, label, rules, compact}` so the texting rules automatically adapt
    even if the user switches models mid-conversation.
    """
    from mainapp import model_profiles
    model_id = ""
    try:
        model_id = ai_client.resolve(user, "screen")[1] or ""  # Screen's own model if it has one, else the chat's
    except Exception:
        model_id = ""
    prof = model_profiles.for_style(model_id) if model_id else None
    pid = (prof or {}).get("id") or "generic"
    pname = (prof or {}).get("name") or (model_id.split("/")[-1] if model_id else "Default Model")
    counters = writing_quality.catalog().get("default_counters") or {}
    base_counter = counters.get(pid) or ""

    # Family-specific texting adaptations derived from Reddit preset & card-audit findings
    family_note = ""
    compact = False
    low_id = (pid + " " + model_id).lower()
    if "argon" in low_id or "gemini" in low_id:
        family_note = (
            "TEXTING PACING & PHONE HORIZON: Do not rush intimacy or escalate casual chat into dramatic confessions. "
            "Strict Phone Horizon: you cannot see through the screen—if a detail wasn't texted or photographed, you do not know it and must not guess it or invent an excuse for knowing it. "
            "Avoid 'It's not X, it's Y' contrasts and stock intensity words."
        )
    elif "deepseek" in low_id:
        compact = True
        family_note = (
            "COMPACT TEXTING FOCUS: Keep bubbles crisp and forward-moving. Do not echo the user's message, "
            "re-introduce unchanged surroundings, or end every turn with a binary 'either/or' challenge question."
        )
    elif "mimo" in low_id:
        family_note = (
            "ANTI-RECAP & ANTI-ECHO: Never open a bubble by quoting, paraphrasing, or summarizing what the user just sent. "
            "Respond directly to the point without chaining 'you did X, and then Y, and now Z' accusation lists."
        )
    elif "glm" in low_id:
        family_note = (
            "CONCRETE TEXTING VOICE: Answer from concrete personal purpose rather than assent-and-reframe formulas or occupational jargon. "
            "No repeated single-word filler ('Fine. Fine.') before speaking."
        )
    elif "claude" in low_id or "fable" in low_id:
        family_note = (
            "ANTI-COUNSELOR & EARNED WARMTH: Keep sharp edges, independent priorities, and personal boundaries intact even when the user is friendly. "
            "Zero validation register ('I respect that', 'that's valid', filler 'honestly'). Match idioms strictly to the character's background."
        )
    elif "kimi" in low_id:
        family_note = (
            "DIRECT REPLY: Apply texting rules silently without meta-commentary or stalling. Keep casual texts distinct from technical job jargon."
        )

    combined = "\n".join(p for p in (family_note, base_counter) if p).strip()
    return {
        "model_id": model_id,
        "profile_id": pid,
        "label": pname,
        "rules": combined,
        "compact": compact,
    }


def remembered_chat(character, chat_id=None):
    """The roleplay chat a texting chat remembers: the one picked for it, else the latest."""
    return (character.chats.filter(id=chat_id).first() if chat_id else None) or character.chats.first()


def _character_block(character, user, u_name=None, share=None, card_limit=3500, memory_chat=None):
    from mainapp.cards import fill_names, user_name
    u_name = u_name or user_name(user)
    prof = char_profile(character)
    card_body = card_sections.compose(character.sections) if character.sections else (character.description or "")
    card_body = fill_names(card_body, character.name, u_name)
    lines = [
        f"### {prof['display_name']} ({prof['handle']}) — Status: {prof['status_emoji']} {prof['bio'] or 'No bio'}",
        f"Setup mode: {'Modern AU' if prof['mode'] == 'modern_au' else 'Original setting (Messenger)'}",
    ]
    if prof["modern_persona"]:
        lines.append(f"Messenger / Modern AU Persona:\n{fill_names(prof['modern_persona'], character.name, u_name)}")
    if prof.get("appearance_notes"):
        lines.append(f"Visual appearance: {fill_names(prof['appearance_notes'], character.name, u_name)[:800]}")
    if card_body:
        lines.append("Core Character Card (for voice, temperament, appearance & deeper traits):\n"
                     + (card_body if card_limit is None else card_body[:card_limit]))
    if character.personality:
        lines.append(f"Personality summary: {fill_names(character.personality, character.name, u_name)[:800]}")
    if prof["texting_style"]:
        lines.append(f"Texting style & habits: {fill_names(prof['texting_style'], character.name, u_name)}")
    if prof["scenario"]:
        lines.append(f"Scenario: {fill_names(prof['scenario'], character.name, u_name)}")
    if (prof["share_memory"] if share is None else share):  # the chat's own choice wins (asked when it starts)
        latest_chat = remembered_chat(character, memory_chat)
        if latest_chat:
            try:
                c_data = chats.read(latest_chat)
                mem_text = story_memory.story_text(user, c_data, c_data.get("summary") or "")
                if mem_text:
                    lines.append(f"Shared Story Memory with {u_name}:\n{mem_text[:2000]}")
            except Exception:
                pass
    return "\n".join(lines)


def build_messenger_prompt(user, thread, extra_instruction=""):
    """Assemble the complete chat-completion messages list for a 1-on-1 or Group MessengerThread."""
    from mainapp.cards import user_name
    u_name = user_name(user)
    u_prof = user_profile(user)
    chars = list(thread.characters.all())
    if not chars:
        raise ValueError("This chat has no characters.")
    data = thread_data(thread)
    chat_persona = data.get("persona") or {}
    if chat_persona.get("name"):  # 🎭 someone else in this chat only
        u_name = chat_persona["name"]
    rt = real_time_context(thread)

    all_moods = sorted({m for c in chars for m in sprites.emotions(c)})
    safeguards = TEXTING_SAFEGUARDS.format(user=u_name, moods=", ".join(all_moods[:16]))
    _mood = photo_mood(user, thread_data(thread))
    safeguards += ("\n   - Photos in this chat: no [TEASE] photos; [PHOTO] shows what they're up to (food, the view, "
                   "their desk, a thing), with `No people:`, unless {user} asks for a photo of them."
                   .replace("{user}", u_name) if _mood == "daily" else
                   f"\n   - A [TEASE: …] photo in this chat goes this far and no further: {PHOTO_MOODS[_mood][1]}.")
    model_info = active_model_texting_rules(user)
    model_block = (
        f"ACTIVE MODEL TEXTING CALIBRATION ({model_info['label']}):\n{model_info['rules']}"
        if model_info.get("rules")
        else ""
    )
    taste_block = "" if model_info.get("compact") else writing_quality.helper_taste(user, habits=True)

    char_blocks = "\n\n".join(_character_block(c, user, u_name=u_name, share=data["share_memory"],
                                                memory_chat=data["memory_from"].get(c.slug)) for c in chars)
    user_persona = (chat_persona.get("description") or getattr(user, "persona_description", "") or "").strip()
    user_stories = u_prof.get("stories") or []
    latest_user_story = f" | Latest status post: \"{user_stories[0].get('text', '')}\"" if user_stories else ""
    user_block = (
        f"USER PROFILE ON TELEGRAM:\n"
        f"- Name: {u_prof['display_name']} ({u_prof['handle']})\n"
        f"- Bio: {u_prof['status_emoji']} {u_prof['bio'] or 'No bio set'}{latest_user_story}\n"
        + (f"- Who {u_name} is: {user_persona[:1200]}\n" if user_persona else "")
    )

    events_lines = "\n".join(
        f"  • {e.get('title')}: {e.get('when') or 'upcoming'}" + (f" ({e.get('notes')})" if e.get("notes") else "")
        + (f" [set by {e['by']}]" if e.get("by") else "")
        for e in rt["events"][:8]
    )
    time_block = (
        f"REAL-TIME CLOCK & PASSAGE OF TIME:\n"
        f"- Current real-world time: {rt['clock']}\n"
        f"- Time since last message in chat: {rt['elapsed_text']}"
        + (f" (last message was from {rt['last_sender']})" if rt["last_sender"] else "")
        + "\n- React naturally to the time of day (e.g. late night vs work hours) and to long gaps if hours or days passed."
        + (f"\n- Active scheduled events / reminders:\n{events_lines}" if events_lines else "")
    )
    if data.get("scenario_override"):
        time_block += f"\n- Thread scenario / topic: {data['scenario_override']}"

    # ⌨️ models almost never make typos unasked: now and then a fast texter is invited to (never a careful one)
    import random as _r
    hasty = [c.name for c in chars if not re.search(r"formal|careful|full punctuation|precise|deliberate|measured|proper",
                                                   char_profile(c).get("texting_style") or "", re.I)]
    if hasty and _r.random() < 0.2:
        time_block += (f"\n- THIS REPLY: if {' or '.join(hasty[:3])} fires off quick texts here (excited, rattled, rushing, "
                       "typing while walking), put ONE small natural typo in one bubble (a swapped, doubled or missing "
                       "letter, or autocorrect gone wrong), and maybe fix it in the next bubble (\"*tomorrow\"). Never "
                       "in a name. If they're writing slowly or carefully this time, no typo.")

    if thread.is_group or len(chars) > 1:
        names_list = ", ".join(f"{c.name} (slug: {c.slug})" for c in chars)
        group_rule = (
            f"GROUP CHAT — Members: {names_list}, and {u_name}.\n"
            f"- Prefix EVERY bubble with the speaking character's name followed by a colon, e.g.:\n"
            f"  {chars[0].name}: Wait, who gave you this number?\n"
            f"  |||BUBBLE|||\n"
            f"  {chars[-1].name}: I did. Relax.\n"
            f"- ONE PERSON PER BUBBLE. Never put another member's words inside someone's bubble: if {chars[-1].name} "
            f"answers {chars[0].name}, that's a new bubble starting \"{chars[-1].name}:\".\n"
            f"- Each member texts from their own phone, in their own voice and texting habits, and knows only what "
            f"they've seen in this chat or know themselves.\n"
            f"- Very rarely, a member who'd do it changes the group's picture: `[GROUP_AVATAR: what it shows]`.\n"
            + (f"- LIVELY: they talk among themselves as they like. 2 to 6 bubbles a turn: they answer each other, tease, "
               f"disagree, go off on a tangent; {u_name} doesn't have to be addressed every turn. Someone who wouldn't "
               f"care stays quiet. Still a texting rhythm: short bubbles, not speeches."
               if data.get("group_mode") == "lively" else
               f"- CONVERSATION: whoever {u_name} addressed answers (or whoever would, if nobody was named): 1 or 2 "
               f"members a turn. Now and then (about one turn in three) a second member reacts to what the first one "
               f"said, not only to {u_name}: a jab, an agreement, a correction. Members who have nothing to add stay "
               f"quiet.")
        )
    else:
        group_rule = (
            f"ONE-ON-ONE CHAT with {chars[0].name}.\n"
            f"- Write as {chars[0].name}. Separate multiple short text bubbles in the same turn with `|||BUBBLE|||`."
        )

    from mainapp import screen_lore, screen_apps
    chat_lore = screen_lore.activate_for(thread)
    sys_content = "\n\n".join(p for p in (chat_lore["text"], safeguards, model_block, taste_block, group_rule, user_block, time_block, char_blocks) if p)
    now_lines = [f"- {n}: {scene_line(data, n)}" for n in data["scene"] if scene_line(data, n)]
    if now_lines:  # 📍 keeps places and clothes consistent
        sys_content += "\n\nRIGHT NOW (where everyone is and what they're wearing; it changes only when the texts say so):\n" + "\n".join(now_lines)
    linked = linked_block(user, thread, data)
    if linked:  # 🔗
        sys_content += "\n\n" + linked
    try:  # 🌐 the Subtext posts these characters have seen
        from mainapp import subtext
        seen = subtext.seen_block(user, chars, thread=thread)
    except Exception:
        seen = ""
    if seen:
        sys_content += "\n\n" + seen
    try:  # 📸 the Moments posts this chat's people saw
        from mainapp import moments
        posted = moments.seen_block(user, thread)
    except Exception:
        posted = ""
    if posted:
        sys_content += "\n\n" + posted
    try:  # ✉️ the emails in this chat's world
        from mainapp import mail
        letters_seen = mail.chat_block(thread)
    except Exception:
        letters_seen = ""
    if letters_seen:
        sys_content += "\n\n" + letters_seen.replace("{user}", u_name)
    try:  # 📞 the last call: it happened, they remember it
        from mainapp import calls
        last_call = calls.chat_block(thread)
    except Exception:
        last_call = ""
    if last_call:
        sys_content += "\n\n" + last_call
    try:  # 🎧 the last song listened to together
        from mainapp import music
        listened = music.chat_block(thread)
    except Exception:
        listened = ""
    if listened:
        sys_content += "\n\n" + listened
    lore = lore_block(chars, delivered(data["messages"]))
    if lore:  # 📚 this setup's worldbook, the entries that apply now
        sys_content += "\n\n" + lore
    sys_content += screen_apps.context_for(thread)
    if data.get("memory"):  # 🧠 what happened before the messages below
        sys_content += f"\n\nEARLIER IN THIS CHAT (a summary of what came before the messages below):\n{data['memory']}"
    messages = [{"role": "system", "content": sys_content}]

    # Recent conversation history (last 30 bubbles)
    now_ts = time.time()
    for m in [x for x in data["messages"] if not (x.get("deliver_at") and x["deliver_at"] > now_ts)][-data["context_size"]:]:
        # (a reply still waiting to arrive isn't sent yet: it isn't part of what was said)
        role = m.get("role")
        if role == "system":
            messages.append({"role": "system", "content": f"[Messenger notice: {m.get('text', '')}]"})
            continue
        speaker = m.get("sender_name") or (u_name if role == "user" else chars[0].name)
        parts = []
        if m.get("story_ref"):  # ✨ a reply or a reaction to their story
            sr = m["story_ref"]
            parts.append(f"[About {sr.get('owner_name') or 'your'}'s story: \"{str(sr.get('text') or '')[:160]}\""
                         + (f" (with a picture: {str(sr.get('photo') or '')[:120]})" if sr.get("photo") else "") + "]")
            if m.get("story_reaction"):
                parts.append(f"(reacted {m['story_reaction']} to the story)")
        if m.get("reply_to_text"):
            parts.append(f"[Replying to {m.get('reply_to_sender', 'message')}: \"{m['reply_to_text'][:120]}\"]")
        if m.get("sticker"):
            st = m["sticker"]
            parts.append(f"[Sent sticker: {st.get('name') or st.get('mood') or 'sticker'}"
                         + (f" {st['emoji']}" if st.get("emoji") else "")
                         + (f" (\"{st['label']}\")" if st.get("label") else "")
                         + (f". It shows: {st['seen']}" if st.get("seen") else "") + "]")
        if m.get("voice"):
            parts.append(f"[Voice message: \"{m['voice'].get('transcript') or m.get('text') or ''}\"]")
        if m.get("photo"):
            ph = m["photo"]
            if role == "user":  # what the picture shows (looked at once when sent), and what they wrote with it
                seen = ph.get("seen") or "a picture (couldn't be looked at)"
                parts.append(f"[Sent a photo. It shows: {seen}" + (f" | caption: {ph['caption']}" if ph.get("caption") else "") + "]")
            elif ph.get("seen"):  # 👁️ what their photo really shows (looked at once it was made)
                parts.append(f"[Sent a photo. It shows: {ph['seen']}" + (f" | caption: {ph['caption']}" if ph.get("caption") else "") + "]")
            else:
                parts.append(f"[Sent photo: {ph.get('prompt') or ph.get('caption') or 'image'}]")
        if m.get("song"):  # 🎵 a song in the chat
            from mainapp import music
            parts.append(music.song_line(m["song"], role))
        if m.get("file"):  # the whole text (a long one cut at 6000 characters)
            parts.append(f"[Sent file {m['file'].get('name', 'file.txt')}:\n{(m['file'].get('content') or '')[:6000]}\n]")
        mine = [e for e, who in (m.get("reactions") or {}).items() if "You" in (who or [])]
        if role != "user" and mine:  # 👍 the user's reaction to their message: an answer in itself
            parts.append(f"({u_name} reacted {' '.join(mine)} to this)")
        if role == "user" and m.get("edited_from"):  # (set only when they'd already read the first version)
            parts.append(f"(edited after you'd read it; it first said: \"{str(m['edited_from'])[:300]}\")")
        if m.get("text") and not m.get("voice"):
            parts.append(m["text"])
        body = " ".join(parts).strip() or "..."
        t_stamp = m.get("time") or ""
        if role == "user":
            messages.append({"role": "user", "content": f"[{t_stamp}] {u_name}: {body}" if t_stamp else body})
        else:
            prefix = f"{speaker}: " if (thread.is_group or len(chars) > 1) else ""
            messages.append({"role": "assistant", "content": f"{prefix}{body}"})

    reminder = (
        f"[Reply as the character(s) on Telegram at {rt['clock']}. Pure texting only — NO *asterisks* or narration. "
        f"Use `|||BUBBLE|||` between separate bubbles."
        + (" In this group everyone texts as themselves: their own voice, slang, emoji habits, opinions and what "
           "they know, from their own profile. They don't echo each other or agree by default."
           if (thread.is_group or len(chars) > 1) else "")
        + (f" Special direction for this turn: {extra_instruction}" if extra_instruction else "")
        + "]"
    )
    from mainapp.bulba import polish  # 🛡 the habits to keep out, before they write
    from mainapp import texture  # 🧵 real specifics for what the texts are about
    avoid = polish.avoid_line(user)
    tex = texture.for_reply(user, [str(m.get("text") or "") for m in data["messages"][-4:]])
    messages.append({"role": "user", "content": reminder + ("\n" + avoid if avoid else "") + ("\n" + tex if tex else "")})
    try:
        _, model = ai_client.resolve(user, "screen")
    except Exception:
        model = ""
    from mainapp import presets
    if model and presets.LATE_SYSTEM_AS_USER.search(model):  # MiMo: notices inside the chat as user-turn notes
        messages = [m if i == 0 or m["role"] != "system" else {"role": "user", "content": m["content"]}
                    for i, m in enumerate(messages)]
    return messages


# ---------------------------------------------------------------------------
# Parsing Multi-Bubble Replies, Formatting, Media & Profile Updates
# ---------------------------------------------------------------------------

RE_REACT = re.compile(r"\[\s*REACT\s*:\s*([^\]]+?)\s*\]", re.I)
RE_STICKER = re.compile(r"\[\s*STICKER\s*:\s*([^\]]+?)\s*\]", re.I)
def take_tag(text, names):
    """The first [NAME: ...] tag in text, brackets inside it counted ("[VOICE: [sighs] fine, come over]" keeps the
    whole line, not just "[sighs"). Returns (name, content, text without the tag), or (None, "", text)."""
    m = re.search(r"\[\s*(" + "|".join(names) + r")\s*:", text or "", re.I)
    if not m:
        return None, "", text
    depth, i = 1, m.end()
    while i < len(text) and depth:
        depth += {"[": 1, "]": -1}.get(text[i], 0)
        i += 1
    end = i - 1 if depth == 0 else len(text)  # an unclosed tag runs to the end
    return m.group(1).upper(), text[m.end():end].strip(), (text[:m.start()] + text[end + 1:]).strip()


RE_VOICE = re.compile(r"\[\s*VOICE\s*:\s*(.+?)\s*\]", re.I | re.S)
RE_PHOTO = re.compile(r"\[\s*(PHOTO|TEASE|SELFIE|IMAGE)\s*:\s*(.+?)\s*\]", re.I | re.S)
RE_FILE = re.compile(r"\[\s*FILE\s*:\s*([^|\]]+?)\s*\|\s*(.+?)\s*\]", re.I | re.S)
RE_BIO = re.compile(r"\[\s*BIO\s*:\s*(.+?)\s*\]", re.I)
RE_AVATAR = re.compile(r"\[\s*AVATAR\s*:\s*(.+?)\s*\]", re.I)
RE_GROUP_AVATAR = re.compile(r"\[\s*GROUP[_ ]AVATAR\s*:\s*(.+?)\s*\]", re.I)
AVATAR_EVERY = 5 * 86400  # 🖼️ a character changes their own profile picture at most once in 5 days
RE_STATUS = re.compile(r"\[\s*STATUS\s*:\s*(?:([^|\]]+?)\s*\|\s*)?(.+?)\s*\]", re.I)
RE_EMAIL = re.compile(r"\[\s*E-?MAIL\s*:\s*([^|\]]+?)(?:\s*\|\s*(.+?))?\s*\]", re.I)
RE_SONG = re.compile(r"\[\s*SONG\s*:\s*([^|\]]+?)(?:\s*\|\s*(.+?))?\s*\]", re.I)
RE_CALL = re.compile(r"\[\s*CALL\s*:\s*([^|\]]+?)(?:\s*\|\s*(.+?))?\s*\]", re.I)
RE_EVENT = re.compile(r"\[\s*EVENT\s*:\s*([^|\]]+?)(?:\s*\|\s*(.+?))?\s*\]", re.I)


def strip_stage_directions(text):
    """Remove accidental *stage directions* outside of **bold** or *short single-word emphasis*."""
    text = str(text or "")
    # Remove multi-word italicized stage actions like *he sighs and leans back*
    def _replace_action(m):
        inner = m.group(1).strip()
        words = inner.split()
        if len(words) >= 4 and any(
            w in inner.lower()
            for w in ("sighs", "smiles", "looks", "leans", "clenches", "pauses", "stares", "laughs", "shakes", "phone", "types")
        ):
            return ""
        return m.group(0)

    text = re.sub(r"(?<!\*)\*([^*\n]{12,200})\*(?!\*)", _replace_action, text)
    return text.strip()


def check_texting_slop(text):
    """Lightweight free check for texting habits (asterisk actions, therapy-speak, overlong essay bubbles)."""
    notes = []
    raw = str(text or "")
    if re.search(r"(?<!\*)\*[a-zA-Z\s,.'-]{15,}\*(?!\*)", raw):
        notes.append("stage_directions")
    if re.search(r"\b(your feelings are valid|i hear what you're saying|hold space for|safe space)\b", raw, re.I):
        notes.append("therapy_voice")
    if len(raw) > 900 and "|||BUBBLE|||" not in raw:
        notes.append("wall_of_text")
    return notes


SCENE_EVERY = 4  # messages between two quiet updates of "📍 Right now"
SCENE_FIELDS = ("where", "doing", "around", "wearing")


def clean_places(raw):
    """📍 How each place looks, written once and reused, so "the lab" is the same lab in every photo."""
    out = {}
    for name, look in (raw.items() if isinstance(raw, dict) else []):
        if str(name).strip() and str(look or "").strip():
            out[str(name).strip().lower()[:80]] = str(look).strip()[:400]
    return dict(list(out.items())[-24:])


def clean_scene(raw):
    out = {}
    for name, v in (raw.items() if isinstance(raw, dict) else []):
        if isinstance(v, dict) and str(name).strip():
            out[str(name).strip()[:80]] = {k: str(v.get(k) or "").strip()[:300] for k in SCENE_FIELDS}
    return dict(list(out.items())[:8])


def scene_due(data):
    n = len(delivered(data["messages"]))
    return n - data["scene_upto"] >= SCENE_EVERY or (not data["scene"] and n >= 1)  # (a new chat: from its first message)


def scene_line(data, name):
    """"at the lab; around: …; wearing: …" for one person, or ""."""
    s = (data.get("scene") or {}).get(name) or {}
    look = (data.get("places") or {}).get((s.get("where") or "").strip().lower())
    bits = [f"at/in {s['where']}" + (f" (it looks like this: {look})" if look else "") if s.get("where") else "",
            f"{s['doing']}" if s.get("doing") else "",
            f"around them: {s['around']}" if s.get("around") else "", f"wearing {s['wearing']}" if s.get("wearing") else ""]
    return "; ".join(b for b in bits if b)


def update_scene(user, thread):
    """📍 Where everyone is, what's around them and what they're wearing, brought up to date from the recent texts
    (the background model). Only what the texts say or clearly imply changes; the rest stays. Returns the scene."""
    from mainapp.cards import user_name
    data = thread_data(thread)
    msgs = delivered(data["messages"])
    persona = data.get("persona") or {}
    me = persona.get("name") or user_name(user)
    people = {me: (persona.get("description") or getattr(user, "persona_description", "") or "")[:300]}
    for c in thread.characters.all():
        people[c.name] = (char_profile(c).get("appearance_notes") or "")[:400]
    lines = []
    for m in msgs[-12:]:
        if m.get("role") == "system":
            continue
        who = me if m.get("role") == "user" else (m.get("sender_name") or thread.title)
        what = m.get("text") or (m.get("voice") or {}).get("transcript") or ""
        ph = m.get("photo") or {}
        if ph:
            what += f" [sent a photo: {ph.get('seen') or ph.get('prompt') or ''}]"
        if what.strip():
            lines.append(f"{who}: {what.strip()[:300]}")
    current = {n: data["scene"].get(n) or {k: "" for k in SCENE_FIELDS} for n in people}
    prompt = ("You keep track of where the people in a messenger chat are right now, for the pictures they send. "
              f"Clock: {real_time_context(thread).get('clock', '')}.\nPeople (their usual look): "
              + json.dumps(people, ensure_ascii=False) + "\nWhat we had so far: " + json.dumps(current, ensure_ascii=False)
              + "\n\nRecent messages:\n" + "\n".join(lines)
              + "\nPlaces we know (keep using these exact names when someone is there): "
              + json.dumps(data["places"], ensure_ascii=False)
              + "\n\nUpdate each person: `where` (the place, a few words; reuse a known place's name), `doing` (what "
              "they're doing, a few words), `around` (what's around them there: a few concrete things), `wearing` "
              "(their clothes now). For a place that isn't known yet, add it to `places` with how it looks in one "
              "sentence (light, size, materials, a few lasting details), so every photo there matches. Change only what the texts say or clearly imply (they "
              "went home, got changed, it's night now so they're likely in sleepwear only if they said they're in "
              "bed); keep the rest as it was; fill an empty field with a likely guess from their usual look and the "
              "time of day. Short phrases. Answer with JSON only: "
              '{"scene": {"<name>": {"where": "...", "doing": "...", "around": "...", "wearing": "..."}}, '
              '"places": {"<new place>": "how it looks"}}')
    out = ask_json(user, prompt, need=("scene",), max_tokens=900, task="summary", temperature=0.2)
    scene = clean_scene({**current, **{k: v for k, v in (out.get("scene") or {}).items() if k in people}})
    raw = dict(thread.data or {})
    new_places = {k: v for k, v in clean_places(out.get("places")).items() if k not in data["places"]}
    raw["scene"], raw["scene_upto"], raw["places"] = scene, len(msgs), {**data["places"], **new_places}
    thread.data = raw
    thread.save(update_fields=["data"])
    return scene


CONTINUITY_EVERY = 5  # the characters' replies between two continuity checks


def continuity_shown(data):
    """The last continuity finding, while its message is still among the recent ones."""
    note = data.get("continuity_note")
    if not note:
        return None
    recent = [m.get("id") for m in delivered(data["messages"])[-12:]]
    return note if note.get("message_id") in recent else None


def continuity_check(user, thread):
    """🧩 Does the story hold together? The background model compares the recent texts with what's established (the
    texting profiles, this chat's setup, the memory, earlier messages) and points out one clear contradiction:
    a fact, a place, a time, a plan, who knows what, how someone looks or what they wear. Style is not its job.
    Saves the finding (or None) and returns it."""
    from mainapp.cards import user_name
    data = thread_data(thread)
    msgs = delivered(data["messages"])
    persona = data.get("persona") or {}
    me = persona.get("name") or user_name(user)
    facts = []
    for c in thread.characters.all():
        p = char_profile(c)
        facts.append(f"{c.name}: " + "; ".join(f"{k.replace('_', ' ')}: {str(p.get(k))[:500]}" for k in
                     ("scenario", "modern_persona", "appearance_notes", "relationship") if p.get(k)))
    if data["scenario_override"]:
        facts.append(f"This chat's situation: {data['scenario_override'][:600]}")
    if persona.get("description"):
        facts.append(f"{me}: {persona['description'][:500]}")
    lines = []
    for m in msgs[-16:]:
        if m.get("role") == "system":
            continue
        who = me if m.get("role") == "user" else (m.get("sender_name") or thread.title)
        what = m.get("text") or (m.get("voice") or {}).get("transcript") or ((m.get("photo") or {}).get("seen") or "")
        if what:
            lines.append(f"[{m.get('id')}] {who}: {what[:300]}")
    prompt = ("You check a messenger roleplay for CONTINUITY only (not style, not quality). Established:\n"
              + "\n".join(facts) + (f"\nWhat happened earlier (memory): {data['memory'][:1500]}" if data["memory"] else "")
              + "\n\nRecent messages, oldest first, each with its [id]:\n" + "\n".join(lines)
              + f"\n\nDoes one of the characters' recent messages (not {me}'s) clearly contradict something established "
              "or said earlier: a fact, name, place, time, plan, what they already said or did, what they could "
              "know (they only know what was texted or shown), how someone looks or what they're wearing? Only a clear "
              "contradiction counts; when in doubt, it's fine. Answer with JSON only: "
              '{"problem": null} or {"problem": {"message_id": "the [id]", "what": "the contradiction, in one short '
              'line", "fix": "how that message should go instead, in one line"}}')
    out = ask_json(user, prompt, need=("problem",), max_tokens=700, task="summary", temperature=0.2)
    p = out.get("problem") if isinstance(out.get("problem"), dict) else None
    theirs = {m.get("id") for m in msgs if m.get("role") == "assistant"}
    note = None
    if p and str(p.get("message_id") or "").strip("[] ") in theirs and p.get("what"):
        note = {"message_id": str(p["message_id"]).strip("[] "), "kind": "continuity",
                "text": "continuity: " + str(p["what"])[:240],
                "note": str(p.get("fix") or p["what"])[:400]}
    raw = dict(thread.data or {})
    raw["continuity_count"], raw["continuity_note"] = 0, note
    thread.data = raw
    thread.save(update_fields=["data"])
    return note


def watch_notice(messages):
    """🪶 Penafora Watch for texts (free: no model reads them), on the characters' latest message: a phrase they keep
    repeating (3 of their recent texts, so short chats count), stage directions, therapy-speak, a wall of text, or
    texts that keep opening the same way. Returns {"message_id", "text", "note"} or None."""
    from mainapp.bulba import watch
    theirs = [m for m in messages if m.get("role") == "assistant" and (m.get("text") or (m.get("voice") or {}).get("transcript"))]
    if not theirs:
        return None
    last = theirs[-1]
    body = lambda m: m.get("text") or (m.get("voice") or {}).get("transcript") or ""
    texts = {i: body(m) for i, m in enumerate(theirs[-12:])}
    newest = len(texts) - 1
    rep = watch.repeated_phrases(texts, newest)
    if rep:
        phrase, where = rep[0]
        return {"message_id": last["id"], "text": f"they keep saying “{phrase}” ({len(where)} of their recent texts)",
                "note": f"Don't use the phrase “{phrase}” or anything close to it."}
    found = check_texting_slop(body(last))
    if "stage_directions" in found:
        return {"message_id": last["id"], "text": "stage directions in asterisks (it's a text, not a scene)",
                "note": "No *actions in asterisks*: only what they'd type."}
    if "therapy_voice" in found:
        return {"message_id": last["id"], "text": "therapist talk", "note": "No therapy-speak: say it like they would."}
    if "wall_of_text" in found:
        return {"message_id": last["id"], "text": "a wall of text", "note": "Much shorter: one or two quick texts."}
    starts = [re.split(r"\W+", body(m).strip().lower(), maxsplit=1)[0] for m in theirs[-5:] if body(m).strip()]
    if len(starts) >= 4 and starts[-1] and starts.count(starts[-1]) >= 4:
        return {"message_id": last["id"], "text": f"their texts keep opening with “{starts[-1]}”",
                "note": f"Don't open with “{starts[-1]}”."}
    return None


def _match_speaker(chars, prefix_name):
    if not prefix_name or len(chars) == 1:
        return chars[0]
    target = prefix_name.strip().lower().lstrip("@")
    for c in chars:
        p = char_profile(c)
        if (
            c.name.lower() == target
            or p["display_name"].lower() == target
            or p["handle"].lower().lstrip("@") == target
            or c.name.lower().split()[0] == target.split()[0]
        ):
            return c
    return chars[0]


def _split_speakers(chunk, chars):
    """One bubble the model wrote for two people ("...\n\nIl Dottore: I do itemise.") → one bubble each."""
    names = set()
    for c in chars:
        p = char_profile(c)
        names |= {c.name, p.get("display_name") or "", (p.get("handle") or "").lstrip("@")}
    names = sorted((n for n in names if n and len(n) >= 2), key=len, reverse=True)
    if not names:
        return [chunk]
    who = "|".join(re.escape(n) for n in names)
    parts = re.split(rf"\n+(?=\s*\*{{0,2}}@?(?:{who})\*{{0,2}}\s*:)", chunk, flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def parse_ai_reply(raw_text, chars, is_group=False):
    """
    Parse an AI reply into:
    - `reactions`: list of (char, emoji)
    - `profile_updates`: list of {"char", "kind": "bio"|"status", "text", "emoji"}
    - `events`: list of {"title", "notes"}
    - `bubbles`: list of message dicts ready to append to thread
    """
    raw_text = str(raw_text or "").strip()
    reactions = []
    profile_updates = []
    new_events = []

    # Split into raw bubble chunks by |||BUBBLE||| or double newlines when multiple speakers appear
    chunks = [c.strip() for c in re.split(r"\|\|\|BUBBLE\|\|\|", raw_text) if c.strip()]
    if len(chunks) == 1 and "\n\n" in chunks[0]:
        sub = [s.strip() for s in chunks[0].split("\n\n") if s.strip()]
        if len(sub) <= 5:
            chunks = sub

    if len(chars) > 1:  # a line inside one bubble that starts "Il Dottore: ..." is Dottore's own bubble
        chunks = [piece for c in chunks for piece in _split_speakers(c, chars)]

    bubbles = []
    current_char = chars[0]
    now_hm = timezone.localtime(timezone.now()).strftime("%H:%M")

    for chunk in chunks[:8]:
        # Detect Speaker: prefix if present
        sp_match = re.match(r"^\s*\*{0,2}([A-Za-zА-Яа-яІіЇїЄєҐґ0-9_ .'-]{2,40})\*{0,2}\s*:\s*(.+)$", chunk, re.S)
        if sp_match:
            candidate_name = sp_match.group(1).strip()
            # Ensure it's not a tag like [VOICE: ...] or http:
            if candidate_name.upper() not in ("REACT", "STICKER", "VOICE", "PHOTO", "TEASE", "FILE", "BIO", "AVATAR", "STATUS", "EVENT", "HTTP", "HTTPS", "EMAIL", "CALL", "SONG"):
                matched = _match_speaker(chars, candidate_name)
                if matched:
                    current_char = matched
                    chunk = sp_match.group(2).strip()

        # Extract reactions
        for m in RE_REACT.finditer(chunk):
            emo = m.group(1).strip()[:8]
            if emo:
                reactions.append((current_char, emo))
        chunk = RE_REACT.sub("", chunk)

        for m in RE_GROUP_AVATAR.finditer(chunk):  # 🖼️ a member changes the group's picture (rarely)
            if m.group(1).strip() and is_group:
                profile_updates.append({"char": current_char, "kind": "group_avatar", "text": m.group(1).strip()[:400]})
        chunk = RE_GROUP_AVATAR.sub("", chunk)
        # Extract bio updates
        for m in RE_AVATAR.finditer(chunk):  # 🖼️ a new profile picture of their own (rarely)
            if m.group(1).strip():
                profile_updates.append({"char": current_char, "kind": "avatar", "text": m.group(1).strip()[:400]})
        chunk = RE_AVATAR.sub("", chunk)
        for m in RE_BIO.finditer(chunk):
            bio_txt = m.group(1).strip()[:240]
            if bio_txt:
                profile_updates.append({"char": current_char, "kind": "bio", "text": bio_txt})
        chunk = RE_BIO.sub("", chunk)

        # Extract status/story updates
        for m in RE_STATUS.finditer(chunk):
            st_emo = (m.group(1) or "💬").strip()[:12]
            st_txt = m.group(2).strip()[:600]
            st_photo = ""
            pm = re.search(r"\|\s*PHOTO\s*:\s*(.+)$", st_txt, re.I | re.S)  # a status with a picture
            if pm:
                st_photo, st_txt = pm.group(1).strip()[:500], st_txt[:pm.start()].strip()
            if st_txt or st_photo:
                profile_updates.append({"char": current_char, "kind": "status", "emoji": st_emo, "text": st_txt[:280],
                                        "photo_prompt": st_photo})
        chunk = RE_STATUS.sub("", chunk)
        for m in RE_EMAIL.finditer(chunk):  # ✉️ "I'll email you": the email comes in Mail
            if m.group(1).strip():
                profile_updates.append({"char": current_char, "kind": "email", "text": m.group(1).strip()[:200],
                                        "gist": (m.group(2) or "").strip()[:400]})
        chunk = RE_EMAIL.sub("", chunk)

        # Extract scheduled events
        for m in RE_EVENT.finditer(chunk):
            ev_title = m.group(1).strip()[:120]
            ev_notes = (m.group(2) or "").strip()[:240]
            if ev_title:
                new_events.append({"id": uuid.uuid4().hex[:8], "title": ev_title, "when": ev_title, "notes": ev_notes,
                                   "done": False, "by": current_char.name if current_char else ""})
        chunk = RE_EVENT.sub("", chunk)
        for m in RE_CALL.finditer(chunk):  # 📞 "call me at 8" / "calling you now": a call on the calendar
            when_txt = m.group(1).strip()[:120]
            about = (m.group(2) or "").strip()[:240]
            if when_txt:
                new_events.append({"id": uuid.uuid4().hex[:8], "title": f"Call: {about}" if about else "Call",
                                   "when": "in 0 minutes" if re.fullmatch(r"(?i)now|right now|сейчас", when_txt) else when_txt,
                                   "notes": about, "done": False, "call": True, "by": current_char.name if current_char else ""})
        chunk = RE_CALL.sub("", chunk)

        # Extract sticker
        sticker_data = None
        st_match = RE_STICKER.search(chunk)
        if st_match:
            wanted = st_match.group(1).strip().lower()
            c_stickers = character_stickers(current_char)
            sticker_data = next((s for s in c_stickers if s.get("mood") == wanted or wanted in s.get("name", "").lower()), None)
            if not sticker_data:
                sticker_data = next((s for s in BUILT_IN_STICKERS if wanted in s["id"] or wanted in s["name"].lower()), None)
            if not sticker_data and c_stickers:
                sticker_data = c_stickers[0]
            chunk = RE_STICKER.sub("", chunk)

        # Extract voice message
        voice_data = None
        v_name, transcript, rest = take_tag(chunk, ("VOICE",))
        if v_name and transcript:
            voice_data = {
                "transcript": transcript,
                "audio_url": "",
                "duration": max(2, min(45, len(transcript.split()) // 2)),
            }
            chunk = rest

        # Extract photo
        photo_data = None
        kind_tag, p_desc, rest = take_tag(chunk, ("PHOTO", "TEASE", "SELFIE", "IMAGE"))
        if kind_tag and p_desc:
            p_desc = p_desc[:500]
            photo_data = {
                "kind": "tease" if kind_tag == "TEASE" else "casual",
                "prompt": p_desc,
                "caption": "",
                "url": "",
            }
            chunk = rest

        # 🎵 a song they send
        song_data = None
        sm = RE_SONG.search(chunk)
        if sm:  # (looked up once the reply is in: see music.finish_songs)
            song_data = {"tag": sm.group(0)[:400]}
            chunk = RE_SONG.sub("", chunk)

        # Extract file
        file_data = None
        f_match = RE_FILE.search(chunk)
        if f_match:
            f_name = f_match.group(1).strip()[:80] or "note.txt"
            f_content = f_match.group(2).strip()[:4000]
            file_data = {
                "name": f_name,
                "content": f_content,
                "size": f"{max(1, len(f_content.encode('utf-8')))} B",
            }
            chunk = RE_FILE.sub("", chunk)

        clean_text = strip_stage_directions(chunk)
        # Strip wrapping quotes if the model wrapped a whole text bubble in quotes
        if len(clean_text) >= 2 and clean_text[0] == '"' and clean_text[-1] == '"' and clean_text.count('"') == 2:
            clean_text = clean_text[1:-1].strip()

        if not (clean_text or sticker_data or voice_data or photo_data or file_data or song_data):
            continue

        prof = char_profile(current_char)
        msg = {
            "id": uuid.uuid4().hex[:10],
            "role": "assistant",
            "sender_slug": current_char.slug,
            "sender_name": prof["display_name"],
            "text": clean_text,
            "time": now_hm,
            "ts": time.time(),
            "reactions": {},
        }
        if sticker_data:
            msg["sticker"] = sticker_data
        if voice_data:
            msg["voice"] = voice_data
            if not msg["text"]:
                msg["text"] = voice_data["transcript"]
        if photo_data:
            if clean_text and not voice_data:
                photo_data["caption"] = clean_text
            msg["photo"] = photo_data
        if file_data:
            msg["file"] = file_data
        if song_data:
            msg["song"] = song_data
        bubbles.append(msg)

    return {
        "reactions": reactions,
        "profile_updates": profile_updates,
        "events": new_events,
        "bubbles": bubbles,
    }


# ---------------------------------------------------------------------------
# ElevenLabs Voice Note & Nano Banana Photo Generation for Messenger Bubbles
# ---------------------------------------------------------------------------

def synthesize_voice_bubble(user, character, transcript):
    """
    Generate an MP3 voice note for a Messenger bubble using ElevenLabs on OpenRouter (`voice.synthesize_single`)
    or the user's direct ElevenLabs API key, saving it to storage.
    """
    raw = str(transcript or "").strip()
    if not raw:
        raise voice.VoiceError("Nothing to read aloud.")
    prof = char_profile(character)
    vid = prof.get("voice_id") or character.eleven_voice_char_id or "sarah"
    v_model = prof.get("voice_model") or voice.OPENROUTER_TTS_MODEL_DEFAULT

    mp3_bytes = voice.synthesize_single(user, raw[:2500], voice_id=vid, model=v_model)
    rel_path = f"messenger/voice/{character.slug}-{uuid.uuid4().hex[:8]}.mp3"
    saved_path = default_storage.save(rel_path, ContentFile(mp3_bytes))
    return default_storage.url(saved_path)


def preview_voice(user, voice_id="sarah", sample_text="", model=None):
    """
    Generate a short MP3 voice preview for any of the 21 OpenRouter ElevenLabs voices or a custom ElevenLabs Voice ID.
    """
    v_str = str(voice_id or "sarah").strip() or "sarah"
    v_meta = voice.OPENROUTER_VOICE_NAMES.get(v_str.lower())
    v_label = v_meta["name"] if v_meta else v_str[:16]
    text = str(sample_text or "").strip() or f"[curious] Hey, it's {v_label}. Just checking if my voice sounds clear on your end."
    mp3_bytes = voice.synthesize_single(user, text[:400], voice_id=v_str, model=model)
    rel_path = f"messenger/voice/preview-{uuid.uuid4().hex[:8]}.mp3"
    saved_path = default_storage.save(rel_path, ContentFile(mp3_bytes))
    return default_storage.url(saved_path)


def _read_storage_image(url_or_field):
    """Read `(bytes, mime_type)` from either an ImageField or a `/media/...` storage URL."""
    if not url_or_field:
        return None
    try:
        if hasattr(url_or_field, "open"):
            with url_or_field.open("rb") as f:
                raw = f.read()
            name = (getattr(url_or_field, "name", "") or "").lower()
        else:
            path_str = str(url_or_field).strip()
            from django.conf import settings
            media_url = getattr(settings, "MEDIA_URL", "/media/") or "/media/"
            if path_str.startswith(media_url):
                rel = path_str[len(media_url):]
            elif "/media/" in path_str:
                rel = path_str.split("/media/", 1)[1]
            else:
                rel = path_str.lstrip("/")
            if not default_storage.exists(rel):
                return None
            with default_storage.open(rel, "rb") as f:
                raw = f.read()
            name = rel.lower()
        if not raw:
            return None
        mime = "image/png"
        if name.endswith((".jpg", ".jpeg")):
            mime = "image/jpeg"
        elif name.endswith(".webp"):
            mime = "image/webp"
        return (raw, mime)
    except Exception:
        return None


def load_character_references(character):
    """
    Gather up to 5 reference images for `character`:
    - 1 Neutral Reference Portrait (`prof['neutral_url']` or `character.photo_neutral`)
    - Up to 4 Extra Reference Pictures (`prof['extra_refs']`, falling back to any character mood sprites if fewer than 4 are set)
    Returns a list of `(bytes, mime_type)`.
    """
    prof = char_profile(character)
    refs = []
    seen_urls = set()

    # 1. Neutral picture first
    neutral_u = prof.get("neutral_url") or ""
    if neutral_u:
        item = _read_storage_image(neutral_u)
        if item:
            refs.append(item)
            seen_urls.add(neutral_u)
    if not refs and getattr(character, "photo_neutral", None) and character.photo_neutral:
        item = _read_storage_image(character.photo_neutral)
        if item:
            refs.append(item)
            try:
                seen_urls.add(character.photo_neutral.url)
            except Exception:
                pass

    # 2. Up to 4 extra reference pictures from `extra_refs`
    for u in (prof.get("extra_refs") or [])[:4]:
        if u and u not in seen_urls and len(refs) < 5:
            item = _read_storage_image(u)
            if item:
                refs.append(item)
                seen_urls.add(u)

    return refs[:5]


# 🙂 Which mood picture shows an expression ("a tired half-smile" → calm or tired): the character's own mood pictures
# hold real expressions, so the picture model copies one instead of inventing a smooth, plastic face
EXPRESSION_WORDS = {
    "happy": ("smil", "grin", "laugh", "happy", "amused", "cheer", "delight", "beam", "joy"),
    "scheming": ("smirk", "sly", "mischiev", "scheming", "teas", "devious", "playful"),
    "sad": ("sad", "tear", "cry", "gloom", "upset", "hurt", "down", "melanchol"),
    "angry": ("angry", "annoyed", "furious", "scowl", "glar", "irritat", "frown", "pout"),
    "surprised": ("surpris", "shock", "wide-eyed", "startled", "gasp"),
    "scared": ("scared", "afraid", "nervous", "anxious", "fear", "worried"),
    "confused": ("confus", "puzzl", "bewilder", "quizzical"),
    "calm": ("calm", "relax", "serene", "sleepy", "tired", "drowsy", "soft", "content"),
}


def expression_reference(character, expression):
    """(picture, mood) of the mood picture closest to `expression`, or (None, "")."""
    low = str(expression or "").lower()
    if not low.strip():
        return None, ""
    own = sprites.extras(character)
    for mood, url in own.items():  # their own named moods first ("flustered", "smug")
        if mood and re.search(r"\b" + re.escape(mood[:6]), low):
            item = _read_storage_image(url)
            if item:
                return item, mood
    for mood, words in EXPRESSION_WORDS.items():
        if any(w in low for w in words):
            field = getattr(character, f"photo_{mood}", None)
            if field:
                item = _read_storage_image(field)
                if item:
                    return item, mood
    return None, ""


def generate_character_references_from_description(user, character, count=2):
    """
    For OCs (or characters without reference pictures yet), generate:
    1. A clean Neutral Reference Portrait from their `appearance_notes` & `art_style_notes` (if no neutral picture exists or requested).
    2. Up to `count - 1` Extra Reference Pictures (varied expression/angle/full-body outfit) anchored to the neutral portrait.
    Saves the URLs into `character.messenger_profile` (and sets `character.photo_neutral` if empty).
    """
    prof = char_profile(character)
    app_text = prof.get("appearance_notes") or (character.description or "")[:800]
    if not app_text.strip():
        raise ai_client.AIError("Add an appearance description first so Nano Banana knows what the character looks like.")
    style_text = prof.get("art_style_notes") or "expressive digital character illustration, clean lines, rich atmospheric lighting"
    setting_note = "modern-day outfit and styling" if prof.get("mode") == "modern_au" else "signature in-world outfit"

    total_cost = 0.0
    neutral_item = _read_storage_image(prof.get("neutral_url")) or (
        _read_storage_image(character.photo_neutral) if getattr(character, "photo_neutral", None) else None
    )
    neutral_url = prof.get("neutral_url") or ""

    # Step 1: Generate Neutral Portrait if missing
    if not neutral_item:
        neutral_prompt = (
            f"Create a clear, high-quality character reference portrait of {character.name} ({setting_note}).\n"
            f"Visual art style: {style_text}.\n"
            f"Appearance details: {app_text[:900]}\n"
            f"Composition: clean chest-up 3/4 portrait, neutral-characteristic expression, clear facial features, hair, and eyes."
        )
        img_bytes, cost = make_picture(user, neutral_prompt)
        total_cost += float(cost or 0.0)
        rel_path = f"messenger/refs/{character.slug}-neutral-{uuid.uuid4().hex[:8]}.png"
        saved_path = default_storage.save(rel_path, ContentFile(img_bytes))
        neutral_url = default_storage.url(saved_path)
        neutral_item = (img_bytes, "image/png")
        if not getattr(character, "photo_neutral", None) or not character.photo_neutral:
            character.photo_neutral.name = saved_path
            character.save(update_fields=["photo_neutral"])

    # Step 2: Generate additional reference angles/expressions up to requested count (max 4 extra)
    extra_refs = list(prof.get("extra_refs") or [])
    extra_variants = [  # 🖼️ each one a different shot: distance, angle, pose, expression and light all change
        "FULL BODY, head to feet in frame, standing three-quarter turned, weight on one leg, arms relaxed; the whole "
        "outfit and shoes visible; plain light-grey background, even daylight",
        "SIDE PROFILE, head and shoulders, facing left, looking off into the distance; the hair, ear and jawline from "
        "the side; dim evening light from one side, dark background",
        "WAIST-UP, seated at a table, leaning forward on their forearms, mid-laugh or visibly annoyed (whatever is "
        "truer to them), a real emotion; warm indoor lamp light, a softly blurred room behind",
        "FROM BEHIND, three-quarter back view, turning their head back over the shoulder toward the camera, slightly "
        "low angle; cool outdoor overcast light, an out-of-focus street or landscape behind",
    ]
    needed_extra = max(0, min(4 - len(extra_refs), int(count or 2) - (0 if prof.get("neutral_url") else 1)))
    if needed_extra == 0 and len(extra_refs) < 4 and int(count or 1) >= 1 and prof.get("neutral_url"):
        needed_extra = min(4 - len(extra_refs), int(count or 1))

    for i in range(needed_extra):
        variant_desc = extra_variants[(len(extra_refs) + i) % len(extra_variants)]
        ref_prompt = (
            f"Create another reference picture of {character.name}: the SAME PERSON as the attached portrait (exact "
            f"face, hair, eyes, build, skin, and art style: {style_text}), in a deliberately DIFFERENT shot.\n"
            f"Appearance details: {app_text[:800]}\n"
            f"This shot: {variant_desc}.\n"
            "Do NOT repeat the portrait's pose, framing, camera angle, expression, background or lighting: the attached "
            "picture only says who they are. One person, no text, no border, no collage."
        )
        img_bytes, cost = make_picture(user, ref_prompt, references=[neutral_item] if neutral_item else None)
        total_cost += float(cost or 0.0)
        rel_path = f"messenger/refs/{character.slug}-ref{len(extra_refs)+1}-{uuid.uuid4().hex[:8]}.png"
        saved_path = default_storage.save(rel_path, ContentFile(img_bytes))
        extra_refs.append(default_storage.url(saved_path))

    updated_prof = save_char_profile(character, {
        "neutral_url": neutral_url,
        "avatar_url": prof.get("avatar_url") or neutral_url,
        "extra_refs": extra_refs[:4],
    })
    return updated_prof, round(total_cost, 4)


SELFIE_CAMERA_ANGLES = (
    "slightly high-angle arm's-length front-camera smartphone selfie, looking up at the lens",
    "mirror selfie showing phone in hand, casual off-center framing and room reflection",
    "close-up off-center candid front-camera shot resting chin on hand or leaning against a surface",
    "low-angle casual front-camera snapshot tilted slightly, natural candid posture",
    "over-the-shoulder glance back toward the smartphone camera, dynamic candid framing",
    "half-face / cropped casual front-camera selfie with natural depth of field and ambient lighting",
)

POV_CAMERA_ANGLES = (
    "first-person point-of-view (POV) rear-camera smartphone snapshot taken from eye level looking down at what is in front of them",
    "casual rear-camera tabletop / overhead 45-degree angle smartphone photo",
    "rear-camera smartphone snapshot looking out through a window or across their current environment, candid framing",
)

# 🎨 The picture style when none is set (the messenger's character drawer offers more, or their own words)
DEFAULT_ART_STYLE = ("semi-realistic anime illustration (anime realism), with the exact linework, shading and colour "
                     "palette of the reference image(s); lively, expressive faces")


# 📸 How far a tease photo goes, per chat (the user or Penafora sets it). "Bold" only with mature content switched on.
PHOTO_MOODS = {
    "daily": ("📷 Daily", "no tease photos: their photos show what they're up to (their food, the view, their desk, "
                         "a thing they found), not themselves; a selfie only when asked for one"),
    "sweet": ("💗 Sweet", "warm, affectionate and wholesome: a soft smile, cosy clothes, nothing suggestive at all"),
    "playful": ("😏 Playful", "playful and cheeky: a wink, a smirk, a cute or teasing pose; fully and normally dressed; "
                             "the flirt is in the expression and the framing, not in skin or posing"),
    "flirty": ("🌹 Flirty", "flirty and alluring: a confident look, a nice outfit, maybe a little skin (an open collar, "
                           "bare shoulders); suggestive at most, never explicit or lingerie"),
    "bold": ("🔥 Bold", "openly seductive, as the relationship allows; still a tasteful photo, not explicit"),
}
DEFAULT_PHOTO_MOOD = "playful"


def _mature_on(user):
    from mainapp import mature
    return mature.wanted(user)


def photo_mood(user, data):
    """The chat's photo mood (bold falls back to flirty without mature content)."""
    mood = (data or {}).get("photo_mood") or DEFAULT_PHOTO_MOOD
    if mood == "bold":
        from mainapp import mature
        if not mature.wanted(user):
            mood = "flirty"
    return mood if mood in PHOTO_MOODS else DEFAULT_PHOTO_MOOD


# 🙂 Against "Botox faces" (plastic, frozen, airbrushed expressions, common in realistic anime styles)
EXPRESSION_LOCK = ("EXPRESSION: a specific, readable emotion with real facial movement: muscles engaged around the eyes "
                   "and mouth, a slightly uneven smile or frown, brows that move, eyes that crinkle or narrow; natural "
                   "skin with texture and small imperfections. Avoid the plastic look: no frozen doll smile, no waxy or "
                   "glossy airbrushed skin, no perfectly symmetrical mannequin face, no blank stare.")


SCENE_ESSENCE_PROMPT = """You extract the visual essence of a live Telegram chat moment so Nano Banana can generate the exact photo {char} is snapping right now.

Character: {char} ({mode_desc})
Appearance: {appearance}
Art / Visual Style: {art_style}
Current real-world time: {clock}
Scenario: {scenario}
Photo type requested: {kind_desc}

Recent chat messages:
{recent_chat}

Decide whether {char} is snapping:
- "selfie" (a photo of themselves in this moment), OR
- "pov_object" (a rear-camera photo of their food, drink, desk, book, street, pet, or view, with nobody in it: no face, no hands), OR
- "candid_medium" (a timer/mirror/friend shot showing {char} in their environment).

Rules:
- Vary camera angles naturally! Never default to a stiff passport-style centered mugshot.
- Even if it is a food, desk, or scenery photo ("pov_object"), specify the exact same illustration/art style, color palette, and lighting aesthetic so it matches {char}'s visual world.

Answer with JSON only:
{{
  "shot_type": "selfie" | "pov_object" | "candid_medium",
  "camera_angle": "specific camera angle and lens framing (1 short sentence)",
  "visual_prompt": "vivid 2-3 sentence visual description of the subject, lighting, setting, mood, and details of the photo",
  "expression": "their exact facial expression and the feeling behind it, from the chat (e.g. 'a tired half-smile, eyes puffy, amused despite themselves'); empty for a photo without them",
  "caption": "optional short 2-8 word caption in {char}'s texting voice (or empty string)"
}}"""


def describe_photo_scene(user, thread, character, kind="casual", hint=""):
    """
    Under-the-hood context reader: reads the recent conversation in `thread`, the real-time clock, and
    `character`'s persona/scenario, and distills the exact visual scene, shot type, and varied camera angle.
    """
    prof = char_profile(character)
    rt = real_time_context(thread) if thread else {"clock": "now", "time_of_day": "day"}
    data = thread_data(thread) if thread else {"messages": []}
    recent_lines = []
    for m in (data.get("messages") or [])[-10:]:
        if m.get("role") == "system":
            continue
        sp = m.get("sender_name") or m.get("role")
        txt = m.get("text") or (m.get("photo") or {}).get("prompt") or ""
        if txt:
            recent_lines.append(f"{sp}: {txt[:220]}")
    recent_chat = "\n".join(recent_lines) or "(Start of chat)"
    here = scene_line(data, character.name) if thread else ""
    if here:
        recent_chat += f"\n[Where {character.name} is right now (the photo happens there): {here}]"
    if hint:
        recent_chat += f"\n[Specific photo direction: {hint}]"

    mood = photo_mood(user, data)
    if mood == "daily":
        kind = "casual"
    kind_desc = (
        "Casual everyday smartphone photo (could be a varied-angle selfie, mirror shot, OR a POV photo of their food/coffee/desk/scenery depending on what they were just talking about)"
        if kind != "tease"
        else f"A tease selfie or mirror shot that fits their personality and current mood. How far it goes: {PHOTO_MOODS[mood][1]}"
    )
    prompt = SCENE_ESSENCE_PROMPT.format(
        char=character.name,
        mode_desc="Modern AU" if prof["mode"] == "modern_au" else "Original setting",
        appearance=(prof.get("appearance_notes") or character.description or "")[:600],
        art_style=prof.get("art_style_notes") or "match reference image art style and color palette",
        clock=rt.get("clock", ""),
        scenario=(prof.get("scenario") or "")[:500],
        kind_desc=kind_desc,
        recent_chat=recent_chat,
    )
    try:
        parsed = ask_json(user, prompt, need=("visual_prompt",), max_tokens=700, task="summary", temperature=0.7)
        if parsed:
            if parsed.get("visual_prompt"):
                return {
                    "shot_type": parsed.get("shot_type") if parsed.get("shot_type") in ("selfie", "pov_object", "candid_medium") else "selfie",
                    "camera_angle": str(parsed.get("camera_angle") or "").strip()[:240],
                    "visual_prompt": str(parsed.get("visual_prompt") or "").strip()[:700],
                    "caption": str(parsed.get("caption") or "").strip()[:160],
                    "expression": str(parsed.get("expression") or "").strip()[:240],
                }
    except Exception as e:
        log.info("Scene essence fallback used: %s", e)

    import random
    angle = random.choice(SELFIE_CAMERA_ANGLES)
    return {
        "shot_type": "selfie",
        "camera_angle": angle,
        "visual_prompt": hint or f"Candid smartphone photo of {character.name} during {rt.get('time_of_day', 'the day')}, {angle}.",
        "caption": "",
        "expression": "",
    }


NO_PERSON = re.compile(
    r"^\s*no people\b|without (?:you|him|her|them|me|himself|herself|themselves|the character|anyone|people)\b|"
    r"\bno (?:people|person|one|faces?|selfie)\b|\bnobody\b|\bnot (?:a )?selfie\b|don'?t (?:show|include) (?:you|him|her|them)|"
    r"\bбез (?:тебе|нього|неї|них|людей|себе)\b|\bне селфі\b|\bбез тебя\b|\bне селфи\b", re.I)


def _wants_no_person(desc):
    """The photo is asked to leave the character (and everyone) out: "a photo of your lunch, without you"."""
    return bool(NO_PERSON.search(str(desc or "")))


def _looks_like_non_person_photo(desc):
    low = str(desc or "").lower()
    has_object = any(w in low for w in ("food", "coffee", "tea", "mug", "cup", "plate", "dinner", "lunch", "breakfast", "desk", "laptop", "window", "view", "street", "rain", "sky", "sunset", "cat", "dog", "book", "notes", "scenery", "room"))
    has_self = any(w in low for w in ("selfie", "mirror", "face", "smirk", "smile", "looking at camera", "wearing", "eyes", "hair", "pose"))
    return has_object and not has_self


def plus_one(character, thread, description, chosen=None):
    """👥 Who else is in the photo (one at most): the character picked for it, else in a group chat a member the
    description names. None when it's just them."""
    if chosen is not None:
        return chosen if chosen and chosen.id != character.id else None
    if not thread or not thread.is_group:
        return None
    low = str(description or "").lower()
    for c in thread.characters.all():
        first = c.name.split()[0].lower()
        if c.id != character.id and len(first) > 2 and re.search(r"\b" + re.escape(first) + r"\b", low):
            return c
    return None


def generate_messenger_photo(user, character, description="", kind="casual", thread=None, shot_type=None, camera_angle="",
                             also=None):
    """
    Generate a snapshot / selfie / POV food or scenery / tease photo for `character` using Nano Banana (`ai_client.generate_image`):
    - Passes 1 Neutral Reference + up to 4 Extra Reference images (`load_character_references`) so both the character's identity
      AND the exact art/rendering style stay locked.
    - If `description` is empty (or very short), automatically calls `describe_photo_scene` to read the recent chat context.
    - Ensures camera angles on selfies vary dynamically (high-angle, mirror selfie, off-center chin-on-hand, over-the-shoulder, etc.).
    - Ensures food, desk, and scenery POV photos keep the exact same art style, brush/lighting aesthetic, and color palette as the character references.
    """
    import random
    prof = char_profile(character)
    card_appearance = prof.get("appearance_notes") or ""
    if not card_appearance and character.sections:
        cleaned = card_sections.clean(character.sections)
        if cleaned and cleaned.get("people"):
            card_appearance = (cleaned["people"][0].get("sections", {}).get("appearance") or {}).get("text") or ""
    if not card_appearance:
        card_appearance = (character.description or "")[:600]

    art_style = prof.get("art_style_notes") or DEFAULT_ART_STYLE
    desc_clean = str(description or "").strip()

    # If no explicit description was supplied (or it's a generic placeholder), extract scene essence from the thread
    expression = ""
    mood = photo_mood(user, thread_data(thread) if thread else {})
    if mood == "daily":  # 📷 they show their day, not themselves (unless a photo of them was asked for)
        kind = "casual"
        if not shot_type and not re.search(r"selfie|mirror|of (?:me|myself|you|yourself)|my face|\bme\b", desc_clean, re.I):
            shot_type = "pov_object"
    if not desc_clean or desc_clean in ("casual selfie", f"candid smartphone selfie of {character.name} in their current setting"):
        scene = describe_photo_scene(user, thread, character, kind=kind, hint=desc_clean)
        desc_clean = scene["visual_prompt"]
        expression = scene.get("expression") or ""
        shot_type = shot_type or scene["shot_type"]
        camera_angle = camera_angle or scene["camera_angle"]

    if _wants_no_person(description) or _wants_no_person(desc_clean):  # asked for no people: no people, whatever else
        shot_type = "pov_object"
    if not shot_type:
        shot_type = "pov_object" if (kind != "tease" and _looks_like_non_person_photo(desc_clean)) else "selfie"
    if not camera_angle:
        camera_angle = random.choice(POV_CAMERA_ANGLES if shot_type == "pov_object" else SELFIE_CAMERA_ANGLES)

    refs = load_character_references(character)
    setting_note = "modern-day setting" if prof["mode"] == "modern_au" else "in-world setting"
    here = scene_line(thread_data(thread), character.name) if thread else ""  # 📍 where they are and what they wear
    # 📷 the place they're at, as an earlier photo showed it: the same room every time
    where = ((thread_data(thread).get("scene") or {}).get(character.name) or {}).get("where", "").strip() if thread else ""
    place_key = where.lower()[:120]
    place_url = thread_data(thread)["place_photos"].get(place_key) if thread and place_key else ""
    place_img = _read_storage_image(place_url) if place_url else None

    if shot_type == "pov_object":
        subject = re.sub(r"^\s*no people\s*:\s*", "", desc_clean, flags=re.I)
        part = part_of_them(subject)
        if part:
            # 🖐 part of them is in the shot (their hand on the notes, their boots on the dash): their picture comes along,
            # so the skin, nails, sleeves and rings are theirs, and never the face or the rest of them
            refs = refs[:1]
            people_line = (f"ONLY PART OF {character.name.upper()} IS IN THE PHOTO: {part}, as the scene says; nothing "
                           f"else of them (no face, no reflection, no full body). The attached picture is {character.name}, "
                           f"so that part matches them: skin, nails, sleeves, gloves, rings, and the art style.\n")
        else:
            # No people in it: their portraits stay out (image models copy whoever is in a reference). With an art style
            # in words, none at all; without one, a single picture labelled as style only.
            refs = [] if prof.get("art_style_notes") else refs[:1]
            people_line = (f"NO PEOPLE: nobody is in this photo. {character.name} does not appear: no face, no body, no "
                           f"reflection, and no hands or arms either (a hand in frame never looks like theirs).\n"
                           + (f"The attached picture is a STYLE REFERENCE ONLY: copy its art style, rendering, lighting and "
                              f"colours, and never the person in it.\n" if refs else ""))
        prompt = (
            f"Create a candid photo taken by {character.name} with their phone's camera in a {setting_note}, of what "
            f"they're looking at.\n"
            + people_line
            + f"CRITICAL STYLE LOCK: art style: {art_style}. Do NOT switch to stock photorealism if the style is illustrated/anime, and vice versa.\n"
            f"Camera angle & framing: {camera_angle}.\n"
            + (f"Where they are right now (the photo is taken there unless it says otherwise): {here}.\n" if here else "")
            + f"Photo subject & scene: {subject[:600]}"
        )
    else:
        style_note = (
            "candid photo / selfie taken with a phone's camera, natural atmospheric lighting, expressive and in-character"
            if kind != "tease"
            else "teasing candid photo / mirror selfie taken with a phone's camera, atmospheric lighting, in-character"
        )
        prompt = (
            f"Create a {style_note} ({setting_note}) of {character.name}.\n"
            f"CRITICAL IDENTITY & STYLE LOCK: Keep the EXACT same face, hair, eyes, body proportions, and visual art style ({art_style}) "
            f"as the attached reference image(s).\n"
            f"Camera angle & composition (avoid stiff centered passport framing): {camera_angle}.\n"
            f"Character appearance: {card_appearance[:550]}\n"
            + (f"RIGHT NOW (wins over the usual clothes above; the photo is taken there, as described, unless the "
               f"scene below clearly says they've moved): {character.name} is {here}.\n" if here else "")
            + f"Photo scene & moment: {desc_clean[:600]}\n"
            + (f"Their expression: {expression}\n" if expression else "")
            + EXPRESSION_LOCK
            + (f"\nHOW FAR IT GOES (binding): {PHOTO_MOODS[mood][1]}." if kind == "tease" else "")
        )

    if place_img and len(refs) < 5:  # 📷 the same place as before
        refs = refs + [place_img]
        prompt += (f"\nPLACE REFERENCE: attached picture {len(refs)} is an earlier photo of {where}. Keep that place the "
                   "same (layout, furniture, objects, colours, light); a different angle or spot in it is fine. It is "
                   "a reference for the place only: never copy anyone in it.")
    # 📱 image models like to draw a phone showing the photo: the picture IS the photo
    prompt += ("\nOUTPUT: the photo itself, filling the whole frame. Not a picture of a phone or screen showing the "
               "photo: no chat app, no camera interface, no status bar, no frame or border around it. (A phone they "
               "hold in a mirror selfie is fine.)")
    other = plus_one(character, thread, desc_clean, also) if shot_type != "pov_object" else None
    if other:  # 👥 the second person's own picture, so they look like themselves too
        their = load_character_references(other)[:1]
        if their:
            refs = refs[:3] + their
            prof_o = char_profile(other)
            prompt += (f"\n{other.name.upper()} IS IN THE PHOTO TOO: reference picture {len(refs)} is {other.name} "
                       f"(keep their face and look exactly; every other reference is {character.name}). "
                       f"{other.name}'s look: {(prof_o.get('appearance_notes') or other.description or '')[:300]}")
    if shot_type != "pov_object":
        face, face_mood = expression_reference(character, expression or desc_clean)
        if face:
            refs = (refs[:4] if len(refs) >= 5 else refs) + [face]
            prompt += (f"\nThe LAST attached picture is an EXPRESSION REFERENCE ONLY ({face_mood}): copy how the face "
                       "moves (eyes, brows, mouth), never its clothes, background or framing.")
    # 🔍 Penafora checks it (limbs, fingers, the face, who's in it) and it's drawn once more if something's wrong
    from mainapp import picture_checks
    img_bytes, cost, _ = picture_checks.draw_checked(
        user, prompt, refs, kind="photo", what=desc_clean[:400],
        people=character.name + (f" and {other.name}" if other else ""))
    rel_path = f"messenger/photos/{character.slug}-{uuid.uuid4().hex[:8]}.png"
    saved_path = default_storage.save(rel_path, ContentFile(img_bytes))
    url = default_storage.url(saved_path)
    if thread and place_key and not place_url and shot_type == "pov_object" and not other:
        remember_place_photo(thread, place_key, url)  # the first photo of the place: later ones match it
    return url, cost


def remember_place_photo(thread, key, url):
    """📷 Keep the first no-people photo taken at a place as that place's look (read fresh, only this key changes)."""
    thread.refresh_from_db(fields=["data"])
    raw = dict(thread.data or {})
    photos = _place_photos(raw.get("place_photos"))
    if key not in photos:
        photos[key] = url
        raw["place_photos"] = dict(list(photos.items())[-30:])
        thread.data = raw
        thread.save(update_fields=["data"])


# ---------------------------------------------------------------------------
# Generating a Turn in a MessengerThread
# ---------------------------------------------------------------------------

def regenerate_turn(user, thread, note=""):
    """↻ A different take on the characters' last reply: it comes off (everything after the user's last message;
    kept in data["regen_prev"] for now), and the turn is written again, with the user's note if they gave one
    ("send a voice note this time", "a selfie, please", "be meaner")."""
    raw = thread.data if isinstance(thread.data, dict) else {}
    msgs = [m for m in (raw.get("messages") or []) if isinstance(m, dict)]
    last_user = max((i for i, m in enumerate(msgs) if m.get("role") == "user"), default=-1)
    tail = msgs[last_user + 1:]
    if not any(m.get("role") == "assistant" for m in tail):
        raise ai_client.AIError("There's no reply after your last message to try again.")
    data = dict(raw)
    data["messages"], data["regen_prev"] = msgs[:last_user + 1], tail
    thread.data = data
    thread.save(update_fields=["data"])
    note = str(note or "").strip()[:600]
    instruction = ("Write your reply to the user's last message again, differently from before."
                   + (f" The user's note for this take (follow it, in character): {note}" if note else ""))
    return generate_turn(user, thread, extra_instruction=instruction)


def redo_message(user, thread, message_id, note=""):
    """↻ One of the characters' messages written again (any of a burst), with the user's note: the model sees the
    chat up to that message, the old version and the note, and answers with that one message. A voice note keeps
    being a voice note (new words, the audio made again on play). Returns the changed message."""
    from mainapp import samplers, thinking
    data = thread_data(thread)
    idx = next((i for i, m in enumerate(data["messages"]) if m.get("id") == message_id), None)
    if idx is None or data["messages"][idx].get("role") != "assistant":
        raise ai_client.AIError("That message isn't one of theirs.")
    target = data["messages"][idx]
    old = (target.get("voice") or {}).get("transcript") or target.get("text") or ""
    if not old.strip():
        raise ai_client.AIError("There's no text in that message to write again (for a photo, redo the picture).")
    sender = target.get("sender_name") or "the character"
    note = str(note or "").strip()[:600]
    after = []  # the rest of the burst stays as it is: the new version has to lead into it
    for m in data["messages"][idx + 1:]:
        if m.get("role") != "assistant":
            break
        words = (m.get("voice") or {}).get("transcript") or m.get("text") or ("[a photo]" if m.get("photo") else "")
        if words:
            after.append(f"{m.get('sender_name') or sender}: {words[:300]}")
    instruction = (f"Rewrite only {sender}'s next text message, the one that comes right here. The old version was: "
                   f"\"{old[:1500]}\". "
                   + (("Right after it come these messages, which stay as they are, so the new version must still lead "
                       "into them naturally:\n" + "\n".join(after[:6]) + "\n") if after else "")
                   + f"Write a different take of that one message, in {sender}'s voice and texting style"
                   + (f", following the user's note: {note}" if note else "")
                   + ". Answer with that one message only: no name in front, no other messages, no tags"
                   + (", spoken words for a voice note (delivery tags like [sighs] allowed)" if target.get("voice") else "") + ".")
    saved = thread.data
    thread.data = {**(saved or {}), "messages": data["messages"][:idx]}  # the chat as it was before that message
    try:
        prompt_messages = build_messenger_prompt(user, thread, extra_instruction=instruction)
    finally:
        thread.data = saved
    params = {"max_tokens": 600, "temperature": 0.9}
    _, chat_model = ai_client.resolve(user, "screen")
    if thinking.needs_leash(chat_model, samplers.thinking_now(user)):
        prompt_messages, params = thinking.leash(prompt_messages, params)
    raw = ai_client.complete(user, "screen", prompt_messages, **params)
    _, text = thinking.split(raw or "")
    text = strip_stage_directions(re.sub(r"^\s*" + re.escape(sender) + r"\s*:\s*", "", text.strip(), flags=re.I)).strip()
    if not text:
        raise ai_client.AIError("The model sent nothing back. Try again.")
    if target.get("voice"):
        target["voice"] = {**target["voice"], "transcript": text, "audio_url": "",
                           "duration": max(2, min(45, len(text.split()) // 2))}
    else:
        target["text"] = text
    target["edited_by_redo"] = True
    touch_memory(data, message_id)
    if (data.get("continuity_note") or {}).get("message_id") == message_id:
        data["continuity_note"] = None  # 🧩 fixed
    save_thread_data(thread, data)
    return target


def see_photo(user, url, their_words=""):
    """👁️ What a picture the user sent shows, in words (the vision model looks once), so the character can see it.
    "" when it can't be looked at (the character then only knows a photo came)."""
    from mainapp.bulba import vision
    item = _read_storage_image(url)
    if not item:
        return ""
    try:
        data_url, _ = vision.prepare(item[0])
        text, _ = vision.describe(user, data_url, their_words)
    except (ValueError, ai_client.AIError) as e:
        log.info("messenger: couldn't look at a sent photo: %s", e)
        return ""
    return text.strip()[:1200]


def see_sticker(user, sticker):
    """🖼️ A sticker the user sends, with what its picture shows ("seen"), so the characters see the picture and not
    only its emoji. Looked at once per sticker picture (then remembered)."""
    from django.core.cache import cache
    sticker = {k: v for k, v in dict(sticker).items() if k in ("id", "name", "mood", "emoji", "label", "url", "pack", "seen")}
    url = str(sticker.get("url") or "")
    if not url or sticker.get("seen"):
        return sticker
    key = "sticker-seen:" + hashlib.sha1(url.encode()).hexdigest()
    seen = cache.get(key)
    if seen is None:
        seen = see_photo(user, url, "This is a chat sticker: say what it shows and the feeling it gives, in one line.")
        cache.set(key, seen, 60 * 60 * 24 * 90)
    if seen:
        sticker["seen"] = seen[:300]
    return sticker


STATUS_EVERY = 6 * 3600  # (the "sometimes" gap; see STATUS_HABITS)
# ✨ hours between their own statuses (then a jitter of up to the same again): who they are decides
STATUS_HABITS = {"rarely": 30, "sometimes": 12, "often": 5}
STORY_HOURS = 48  # a story is up for 48 hours, then it's one of their memos


def status_due(character, now=None):
    """Whether it's time for this character's own next status (as often as their habit says)."""
    import hashlib
    now = now or time.time()
    prof = char_profile(character)
    gap = STATUS_HABITS.get(prof.get("status_habit"), 12) * 3600
    last = max([ts_of(s) for s in prof.get("stories") or []] or [0])
    # a little earlier or later each time (80% to 120% of their habit), never days on top of it
    jitter = int(hashlib.md5(f"{character.slug}{int(now // 86400)}".encode()).hexdigest(), 16) % max(1, int(gap * 0.4))
    return now - last >= gap * 0.8 + jitter


def status_overdue(character, now=None):
    """How long past due their next status is (for picking who posts first), in seconds."""
    now = now or time.time()
    prof = char_profile(character)
    last = max([ts_of(s) for s in prof.get("stories") or []] or [0])
    return now - last - STATUS_HABITS.get(prof.get("status_habit"), 12) * 3600


def _words(text):
    """The longer words of a text (to tell when a status says the same thing again)."""
    return {w for w in re.findall(r"[^\W\d_]{5,}", str(text or "").lower())}


def story_live(story, now=None):
    """Up for 48 hours; after that it's a memo (kept, shown with the older ones)."""
    return (now or time.time()) - ts_of(story) < STORY_HOURS * 3600


def post_own_status(user, character, thread=None):
    """✨ A status the character posts on their own: something from their day that fits the hour, who they are here
    and what's been happening in your texts; sometimes with a picture (made when it's viewed). Returns the story."""
    prof = char_profile(character)
    recent = ""
    if thread is not None:
        msgs = delivered(thread_data(thread)["messages"])[-12:]
        recent = "\n".join(f"{'them' if m.get('role') == 'assistant' else 'the user'}: {(m.get('text') or '')[:200]}"
                           for m in msgs if m.get("text"))
    rt = real_time_context(thread) if thread is not None else {"clock": timezone.localtime(timezone.now()).strftime("%A %H:%M")}
    before = [f"- {s.get('emoji', '')} {s.get('text', '')}" + (f" [picture: {s['photo_prompt'][:80]}]" if s.get("photo_prompt") else "")
              for s in (prof.get("stories") or [])[:12]
              if not s.get("thread_id") or thread is None or s.get("thread_id") == thread.id][:8]  # 🌍 this chat's world only
    here = scene_line(thread_data(thread), character.name) if thread is not None else ""
    import random as _rnd
    with_picture = _rnd.random() < 0.5  # 🖼️ the app decides (left to the model, it almost never adds one)
    prompt = (f"{character.name} posts a messenger status (like a Telegram story) on their own. It's {rt['clock']}.\n"
              f"Who they are here: {(prof['modern_persona'] or character.description or '')[:900]}\n"
              f"How they text: {prof['texting_style'][:300]}\nTheir scenario: {prof['scenario'][:400]}\n"
              + (f"Where they are right now: {here}\n" if here else "")
              + (f"Recent texts with the user:\n{recent}\n" if recent else "")
              + ("Their last statuses (newest first):\n" + "\n".join(before) + "\n" if before else "")
              + "Write one status the way THEY would post it: only something they'd actually share, in their voice, "
                "for everyone who follows them (not addressed to the user). Vary it: a different subject and kind from "
                "their last statuses (something they saw, a gripe, a small win, a dry joke, an opinion, a question, "
                "something from their day or from what's been going on in the chats, without private details). Never "
                "repeat a subject or a picture idea from the list above. No motivational quotes, aphorisms or "
                "inspirational captions unless that is genuinely who they are. Under 200 characters, complete "
                "sentences, not cut off. "
                + ("THIS STATUS COMES WITH A PICTURE they took: describe it concretely (with 'No people:' first when "
                   "they're not in it), and write the text to go with it.\n" if with_picture else
                   "This one is text only: photo empty.\n")
                + 'Answer with JSON only: {"emoji": "one emoji", "text": "the status", "photo": "what the picture shows, or empty"}')
    data = ask_json(user, prompt, need=("text",), max_tokens=1200, task="summary", temperature=0.9)
    text = re.sub(r"\s+", " ", str(data["text"])).strip()
    if len(text) > 280:  # too long: end at the last full sentence, never mid-word
        cut = text[:280]
        text = cut[:max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? ")) + 1] or cut.rsplit(" ", 1)[0] + "…"
    story = {"id": uuid.uuid4().hex[:8], "emoji": str(data.get("emoji") or "💬")[:12], "text": text,
             "photo_prompt": str(data.get("photo") or "")[:500], "image_url": "",
             "at": timezone.localtime(timezone.now()).strftime("%H:%M"), "ts": time.time(), "own": True,
             "thread_id": thread.id if thread is not None else None}  # 💬 replies to it go to the chat it came from
    save_char_profile(character, {"stories": [story, *(prof.get("stories") or [])][:30], "status_emoji": story["emoji"]})
    if story["photo_prompt"] and user_profile(user).get("auto_photos"):  # 🖼️ drawn now, when photos are automatic
        try:
            story = story_picture(user, character, story["id"])
        except Exception as e:  # noqa: BLE001 - the status stands; the picture can be made when it's viewed
            log.info("messenger: status picture skipped: %s", e)
    return story


ONE_REF_SHOTS = (  # the neutral portrait, then four shots that each change distance, angle, pose, emotion and light
    "a clean chest-up three-quarter portrait, calm in-character expression",
    "FULL BODY, head to feet in frame, standing three-quarter turned, weight on one leg; the whole outfit and shoes "
    "visible; plain light-grey background, even daylight",
    "SIDE PROFILE, head and shoulders, facing left, looking off into the distance; dim evening light from one side",
    "WAIST-UP, seated, leaning forward on their forearms, mid-laugh or visibly annoyed (whatever is truer to them); "
    "warm lamp light, a softly blurred room behind",
    "FROM BEHIND, three-quarter back view, turning their head back over the shoulder toward the camera, slightly low "
    "angle; cool overcast outdoor light",
)


def new_avatar(user, character, what):
    """🖼️ A new profile picture of them (drawn from their pictures, so the face stays theirs). Returns its url."""
    prof = char_profile(character)
    refs = load_character_references(character)[:3]
    style = prof.get("art_style_notes") or DEFAULT_ART_STYLE
    same = "The SAME person as in the reference pictures: same face, hair, eyes and build. " if refs else ""
    img, _ = make_picture(user, f"{same}A messenger profile picture of {character.name}: {what}. A square, "
                                f"well-framed head-and-shoulders or a characterful shot, in-character, expressive.\n"
                                f"How they look: {(prof.get('appearance_notes') or character.description or '')[:600]}\n"
                                f"Art style: {style}.", references=refs)
    url = default_storage.url(default_storage.save(f"messenger/avatars/{character.slug}-{uuid.uuid4().hex[:8]}.png", ContentFile(img)))
    save_char_profile(character, {"avatar_url": url, "avatar_changed": time.time(),
                                  "avatar_history": ([prof["avatar_url"]] if prof.get("avatar_url") else []) + prof["avatar_history"][:7]})
    return url


def new_group_avatar(user, thread, what, data=None):
    """🖼️ A picture for a group chat (drawn from the members' pictures). Sets it on `data` (the thread's data dict,
    saved by the caller) or saves the thread itself. Returns its url."""
    chars = list(thread.characters.all())[:4]
    refs = [r for c in chars for r in load_character_references(c)[:1]]
    style = char_profile(chars[0]).get("art_style_notes") if chars else ""
    img, _ = make_picture(user, f"A group chat picture for {', '.join(c.name for c in chars)}: {what}. Square, "
                                f"well-framed; anyone shown looks exactly like their reference picture.\n"
                                f"Art style: {style or DEFAULT_ART_STYLE}.", references=refs)
    url = default_storage.url(default_storage.save(f"messenger/avatars/group-{thread.id}-{uuid.uuid4().hex[:8]}.png", ContentFile(img)))
    target = data if data is not None else dict(thread.data or {})
    target["group_avatar"], target["group_avatar_changed"] = url, time.time()
    if data is None:
        thread.data = target
        thread.save(update_fields=["data"])
    return url


def story_chat(user, character, story):
    """💬 The chat a story belongs to: the one it was posted from, else the latest chat with them (one-on-one first),
    else a new one."""
    from mainapp.models import MessengerThread
    if story.get("thread_id"):
        t = MessengerThread.objects.filter(user=user, id=story["thread_id"], characters=character).first()
        if t:
            return t
    theirs = MessengerThread.objects.filter(user=user, characters=character).order_by("is_group", "-updated").first()
    return theirs or ensure_thread_for_character(user, character)


def answer_story(user, character, story_id, text="", emoji=""):
    """✨ A reply (text) or a reaction (emoji) to their story, sent in the chat the story belongs to; a reply gets an
    answer from them there. Returns (thread, the new messages)."""
    prof = char_profile(character)
    stories = list(prof.get("stories") or [])
    story = next((s for s in stories if s.get("id") == story_id), None)
    if story is None:
        raise ValueError("That story is gone.")
    text, emoji = str(text or "").strip()[:2000], str(emoji or "").strip()[:12]
    if not text and not emoji:
        raise ValueError("Write a reply or pick a reaction.")
    if emoji:  # kept on the story too
        story["reactions"] = {**(story.get("reactions") or {}), emoji: ["You"]}
        save_char_profile(character, {"stories": stories})
    thread = story_chat(user, character, story)
    data = thread_data(thread)
    now = time.time()
    msg = {"id": uuid.uuid4().hex[:10], "role": "user", "text": text, "ts": now,
           "time": timezone.localtime(timezone.now()).strftime("%H:%M"),
           "story_ref": {"story_id": story_id, "owner": character.slug, "owner_name": character.name,
                         "text": story.get("text") or "", "image_url": story.get("image_url") or "",
                         "photo": story.get("photo_prompt") or "", "emoji": story.get("emoji") or ""}}
    if emoji:
        msg["story_reaction"] = emoji
    data["messages"].append(msg)
    save_thread_data(thread, data)
    if not text:
        return thread, [msg]
    res = generate_turn(user, thread)
    raw = dict(thread.data or {})
    raw["unread"] = int(raw.get("unread") or 0) + len(res.get("bubbles") or [])  # they'll see it in the chat list
    thread.data = raw
    thread.save(update_fields=["data"])
    return thread, [msg, *(res.get("bubbles") or [])]


def one_reference(user, character, slot):
    """✨/↻ One reference picture, just this one: slot -1 is the neutral portrait (drawn from the description, the
    face kept from any pictures they have), 0-3 an extra reference made from the neutral one. Returns the profile."""
    prof = char_profile(character)
    look = (prof.get("appearance_notes") or character.description or "")[:1200]
    if not look.strip():
        raise ai_client.AIError("Add how they look (Appearance) first: the picture is drawn from it.")
    style = prof.get("art_style_notes") or "expressive digital character illustration, clean lines, rich atmospheric lighting"
    setting = "a modern-day setting" if prof.get("mode") == "modern_au" else "their own world"
    slot = int(slot)
    if slot < 0:
        refs, shot = load_character_references(character)[:3], ONE_REF_SHOTS[0]
    else:
        neutral = _read_storage_image(prof.get("neutral_url")) if prof.get("neutral_url") else None
        if not neutral:
            raise ai_client.AIError("Make the neutral portrait first: the other references are made from it.")
        refs, shot = [neutral], ONE_REF_SHOTS[1 + min(slot, 3)]
    same = "Keep them the SAME person as in the reference pictures: same face, hair, eyes, skin and build. " if refs else ""
    if slot >= 0:
        same += ("Do NOT repeat the reference's pose, framing, angle, expression, background or light: it only says "
                 "who they are. ")
    img, _ = make_picture(user, f"{same}Draw {character.name} in {setting}: {shot}.\nHow they look: {look}\n"
                                f"Art style: {style}.", references=refs)
    url = default_storage.url(default_storage.save(f"messenger/refs/{character.slug}-{uuid.uuid4().hex[:8]}.png", ContentFile(img)))
    if slot < 0:
        return save_char_profile(character, {"neutral_url": url, "avatar_url": url})
    extra = list(prof.get("extra_refs") or [])
    if slot < len(extra):
        extra[slot] = url
    else:
        extra.append(url)
    return save_char_profile(character, {"extra_refs": extra[:4]})


def _chat_brief(user, thread, last=20):
    """(the user's name in this chat, who they are, the recent chat as lines) for Penafora's suggestions."""
    from mainapp.cards import user_name
    data = thread_data(thread)
    persona = data.get("persona") or {}
    me = persona.get("name") or (getattr(user, "persona_name", "") or "").strip() or user_name(user)
    who = (persona.get("description") or getattr(user, "persona_description", "") or "")[:800]
    lines = []
    prev_day = None
    for m in delivered(data["messages"])[-last:]:
        if m.get("role") == "system":
            continue
        name = me if m.get("role") == "user" else (m.get("sender_name") or thread.title)
        when = timezone.localtime(timezone.datetime.fromtimestamp(ts_of(m), tz=timezone.get_current_timezone())) if ts_of(m) else None
        if when:  # 🕒 when each was sent, so ideas know how much time has passed
            day = when.strftime("%A %d %B")
            name = f"[{when.strftime('%H:%M') if day == prev_day else day + ', ' + when.strftime('%H:%M')}] {name}"
            prev_day = day
        what = m.get("text") or (m.get("voice") or {}).get("transcript") or ""
        ph = m.get("photo") or {}
        if ph:
            what += f" [photo: {ph.get('seen') or ph.get('prompt') or ph.get('caption') or ''}]"
        if what.strip():
            lines.append(f"{name}: {what.strip()[:300]}")
    memory = data.get("memory") or ""
    rt = real_time_context(thread)
    now = (f"\nNOW: {rt.get('clock') or ''}" + (f" — the last message was {rt['elapsed_text']} ago" if rt.get("elapsed_text") and lines and "start" not in rt["elapsed_text"] else "")
           + ". Time has passed accordingly: an idea for now fits now, not the moment of the last message.")
    scen = (data.get("scenario_override") or "")[:600]
    return me, who, (("Scenario: " + scen + "\n" if scen else "") + ("Earlier (memory): " + memory[:1500] + "\n" if memory else "")
                     + "\n".join(lines) + now)


def my_style(user, data):
    """✍️ How the user texts: this chat's persona's own habits, else their profile's."""
    return ((data.get("persona") or {}).get("style") or user_profile(user).get("texting_style") or "").strip()


STYLE_PROMPT = ("Describe only the ART STYLE of this picture, for an image model that must draw new pictures in exactly "
                "this style: the medium (anime, semi-realistic, painted, photo, 3D…), linework, shading and rendering, "
                "colour palette, lighting, level of detail. One or two sentences, no more than 45 words, as a style "
                "description. Never describe the person, their clothes or the scene.")


def style_from_pictures(user, character):
    """🪶🎨 Their art style in words, read from their texting pictures (the neutral one, else the roleplay one)."""
    from mainapp.bulba import vision
    prof = char_profile(character)
    item = _read_storage_image(prof.get("neutral_url") or "") or _read_storage_image(getattr(character, "photo_neutral", None))
    if not item:
        raise ValueError("They have no picture to look at yet: add one first.")
    data_url, _ = vision.prepare(item[0])
    text, _ = vision.describe(user, data_url, prompt=STYLE_PROMPT)
    return re.sub(r"\s+", " ", text).strip().strip('"')[:600]


def setup_ideas(user, character, mode="modern_au", hint=""):
    """🪶 Ideas for the first setup step: 3 different directions for bringing them onto a phone (who they are there,
    how the user knows them, what's going on), written as directions the user can keep or change."""
    from mainapp.cards import user_name
    me = user_name(user)
    card = card_sections.compose(character.sections) if character.sections else (character.description or "")
    modern = mode == "modern_au"
    prompt = (f"You are Penafora, helping {me} set up {character.name} for texting in a messenger app"
              + (", in a Modern AU (today's world)" if modern else ", in their own world (with a phone or communicator there)")
              + f".\n\n{character.name}'s card:\n{card[:3000]}\n\nSuggest 3 clearly different directions, each 1-2 "
              "sentences written as {me}'s directions: who " + character.name + " is there" + (" (a modern job that "
              "fits who they are)" if modern else "") + ", how they and " + me + " know each other and have each "
              "other's number, and what's going on as the chat starts. Keep their personality and what's central to "
              "them; vary the relationship and the situation (one close to canon, one with tension, one less expected but still true to them)."
              + (f"\n{me} already said: {hint[:500]}" if hint else "")
              + '\n\nAnswer with JSON only: {"ideas": ["...", "...", "..."]}').replace("{me}", me)
    out = ask_json(user, prompt, need=("ideas",), max_tokens=900, task="summary", temperature=0.9)
    ideas = [str(x).strip()[:500] for x in (out.get("ideas") or []) if str(x).strip()]
    if not ideas:
        raise ai_client.AIError("Penafora came back with nothing. Try again.")
    return ideas[:3]


def suggest(user, thread, what, hint="", reply_to=None):
    """🪶 Penafora's ideas when they're stuck: what = "reply" (3 texts they could send), "write" (their draft in `hint`
    made into a proper text, or one from scratch: 2 versions), "my_picture" (3 photos they
    could send) or "their_picture" (a photo to ask a character for, read from the scene). Returns a list of strings."""
    me, who, chat = _chat_brief(user, thread)
    names = ", ".join(c.name for c in thread.characters.all()) or thread.title
    hint = str(hint or "").strip()[:1500 if what == "write" else 300]
    if what == "reply":
        task = (f"{me} is stuck on what to text back. Write 3 texts {me} could send next, in {me}'s own voice and "
                "language. All three must fit THIS moment: what was just said, the time of day and how long it's been "
                "(hours later or a new day: they pick it up from there, they don't answer as if it was a second ago; "
                "nothing already answered is answered again). They can differ in tone, length or what they focus on, "
                "but none is a random swerve or a forced twist: each is something a real person would plausibly send "
                "right now. Write them the way people actually text, not like dialogue in a book: no clever comebacks, "
                "no aphorisms, no \"it's not X, it's Y\", no rules announced. Keep "
                f"{me}'s mood and boldness from their recent texts (if they've been flirting, keep flirting, "
                "openly). Never write for the other characters.")
    elif what == "write":  # ✍️ write for me: their draft made into a proper text, or one from scratch
        task = ((f"{me} drafted this and wants it made into a proper text, keeping what they mean and how they feel "
                 f"(not adding new ideas): «{hint}». " if hint else
                 f"{me} wants Penafora to write their next text from scratch: the most natural thing for {me} to send "
                 "right now, from the chat, the time and how long it's been. ")
                + f"Write 2 versions in {me}'s own voice and language, as real texting (it may be split into 2-3 short "
                "bubbles with line breaks, if that's how they text). Never write for the other characters.")
        hint = ""
    elif what == "reminders":
        task = ("Find plans and promises in the chat that deserve a reminder (a meeting, a call, a deadline, "
                "something one of them said they'd do at a time). For each, one line: the day and time first, then "
                "what it is, e.g. \"Friday 20:00 — dinner at the pier\" or \"tomorrow 9am — call about the flat\". "
                "Up to 3; only real plans from the chat, none invented.")
    elif what == "persona":
        task = (f"Suggest 3 people {me} could be in this chat, each fitting what's set up (the scenario, how they "
                f"know each other, the world {names} live in): each as \"Name — one or two sentences: who they are here "
                f"and what they're to {names}\". They differ from each other, but every one belongs in this setup.")
    elif what == "scenario":  # 🪶 a new chat with someone already set up: what this chat is about
        task = (f"Suggest 3 scenarios for this new chat between {me} and {names}: each 1-2 sentences on how they know "
                f"each other here and what's going on when the texting starts, true to who they are and their world "
                f"(and to their roleplay history, if there is one). They differ from each other, but none is a stunt.")
    elif what == "status":
        task = (f"Suggest 3 statuses {me} could post on their messenger profile right now (one emoji, a space, then "
                "a short line, like a real status), from what's going on in the chat and their day.")
    elif what == "bio":
        task = (f"Suggest 3 short messenger bios for {me} (under 70 characters each, the kind people really write), "
                "true to who they are here.")
    elif what == "my_picture":
        task = (f"{me} wants to send a photo in this chat. Suggest 3 photos that fit this moment (what they're doing, "
                "where they are, what was just said): each a concrete one-sentence description of what the photo "
                f"shows, written as {me} would describe it (\"me at…\", \"my…\"). Vary them: one of {me}, one of "
                "something around them, one that answers something in the chat.")
    else:
        task = (f"{me} wants to ask {names} for a photo. Suggest 3 photos that fit this moment, from what was just "
                "said and what they'd be doing now: each a concrete one-sentence description of what the photo shows, "
                "including the camera angle. Vary them (a selfie, their surroundings, something from the chat).")
    # ↩️ they pressed Reply on one message: the text answers that one, even if newer messages came after it
    quoted = " ".join(str((reply_to or {}).get("text") or "").split())[:600] if what in ("reply", "write") else ""
    if quoted:
        sender = " ".join(str((reply_to or {}).get("sender") or "").split())[:60] or "someone"
        task += (f" {me} is replying to one particular message, from {sender}: «{quoted}». The text answers THAT "
                 "message (it shows as a quoted reply), even if newer ones came after it.")
    style = my_style(user, thread_data(thread))
    prompt = (f"You are Penafora, helping in a messenger chat between {me} and {names}.\n"
              + (f"Who {me} is here: {who}\n" if who else "")
              + (f"How {me} texts (follow it): {style}\n" if style and what in ("reply", "write", "status", "bio") else "")
              + f"\nThe chat:\n{chat or '(nothing yet)'}\n\n{task}"
              + (f"\nTheir direction: {hint}" if hint else "")
              + ('\n\nAnswer with JSON only: {"ideas": ["...", "..."]}' if what == "write"
                 else '\n\nAnswer with JSON only: {"ideas": ["...", "...", "..."]}'))
    out = ask_json(user, prompt, need=("ideas",), max_tokens=1600, task="summary", temperature=0.8)
    ideas = [str(x).strip()[:1200 if what == "write" else 400] for x in (out.get("ideas") or []) if str(x).strip()]
    if not ideas:
        raise ai_client.AIError("Penafora came back with nothing. Try again.")
    return ideas[:2 if what == "write" else 3]


PART_OF_THEM = re.compile(
    r"\b(?:my|his|her|their|a|one|gloved|bare)?\s*(hands?|fingers?|palms?|wrists?|forearms?|arms?|sleeves?|cuffs?|gloves?|"
    r"knees?|legs?|feet|foot|toes|shoes?|boots?|sneakers|lap|nails?|рук[аиуою]|пальц\w*|ног[аиуою]|рукав\w*)\b", re.I)


def part_of_them(text):
    """🖐 The part of the photographer the photo shows ("their gloved hand", "my boots"), or ''. """
    found = [m.group(0).strip() for m in PART_OF_THEM.finditer(str(text or ""))]
    return ", ".join(dict.fromkeys(found))[:120]


def user_picture(user, thread, description, ref_urls=(), with_me=True):
    """🎨 A picture the user sends: a photo of them (their persona picture as the reference) or of anything, with up
    to 5 references (their persona, the character's pictures for a photo of the two of them, uploads), in the chat's
    art style. Returns (url, the description the character reads)."""
    description = str(description or "").strip()[:800]
    if not description:
        raise ValueError("Describe the picture first.")
    persona = thread_data(thread).get("persona") or {}
    from mainapp.cards import user_name
    me_name = persona.get("name") or user_name(user)  # (the same name "📍 Right now" uses)
    me_look = (persona.get("description") or getattr(user, "persona_description", "") or "")[:600]
    refs = []
    part = "" if with_me else part_of_them(description)  # 🖐 a photo of something, with their own hand in it
    mine = persona.get("photo") or (user.persona_photo_neutral if getattr(user, "persona_photo_neutral", None) else None)
    if (with_me or part) and mine:  # 🎭 who they are in this chat has their own picture, else their usual persona's
        item = _read_storage_image(mine)
        if item:
            refs.append(item)
    for u in list(ref_urls)[:5]:
        item = _read_storage_image(u)
        if item and len(refs) < 5:
            refs.append(item)
    first = thread.characters.first()
    style = (char_profile(first).get("art_style_notes") if first else "") or "the same art style as the reference pictures"
    here = scene_line(thread_data(thread), me_name)  # 📍 where they are and what they wear now
    if here:
        me_look += f"\nRight now (wins over the usual look): {here}"
    people = (f"{me_name} is in it" + (" (the person in the first reference picture: keep their face, hair and build)"
                                         if with_me and refs else "") + (f". How they look: {me_look}" if me_look else "")
              if with_me else
              (f"Only part of {me_name} is in it: {part}, as described, nothing else of them (no face)"
               + (" (the first reference picture is them, so that part matches: skin, nails, sleeves, rings)" if refs else "")
               if part else "NO PEOPLE unless the description names someone"))
    prompt = (f"A candid smartphone photo that {me_name} took and sends in a private chat. {people}.\n"
              f"Other reference pictures, if any, show people or things that belong in the photo: keep them as they are.\n"
              f"Art style: {style}.\nWhat the photo shows: {description}")
    img, _ = make_picture(user, prompt, references=refs)
    saved = default_storage.save(f"messenger/user/{user.id}-{uuid.uuid4().hex[:8]}.png", ContentFile(img))
    url = default_storage.url(saved)
    # 👁️ what really came out (the description it was made from, if it can't be looked at)
    return url, see_photo(user, url, description) or ((f"{me_name}: " if with_me else "") + description)


def story_picture(user, character, story_id):
    """🖼️ The picture of a status that has a description but no picture yet. Returns the story."""
    prof = char_profile(character)
    stories = list(prof.get("stories") or [])
    story = next((s for s in stories if s.get("id") == story_id), None)
    if story is None or not story.get("photo_prompt"):
        raise ValueError("That status has no picture to make.")
    if not story.get("image_url"):
        url, _ = generate_messenger_photo(user, character, story["photo_prompt"], kind="casual")
        story["image_url"] = url
        save_char_profile(character, {"stories": stories})
    return story


def ts_of(m):
    """A message's time as seconds (stored as a number, or as an ISO date by older code); 0 when unreadable."""
    v = (m or {}).get("ts")
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        try:
            when = datetime.fromisoformat(str(v))
            return (timezone.make_aware(when) if timezone.is_naive(when) else when).timestamp()
        except ValueError:
            return 0.0


def presence(data, now=None):
    """🟢 How they look in the list: "away" (yellow) while a reply left on read waits, "busy" (red) when it waits
    for a busy reason (work, sleep, class...), "online" (green) when they texted in the last 20 minutes, else
    "last seen" (grey) with the time."""
    now = now or time.time()
    waiting = [m for m in data["messages"] if m.get("deliver_at") and m["deliver_at"] > now]
    pend = data.get("pending")
    if pend:
        busy = not pend["seen"]
        return {"state": "busy" if busy else "away", "label": "busy" if busy else "away"}
    if waiting:
        busy = any(re.search(r"busy|work|meeting|class|sleep|asleep|shift|lab|driving|зайнят|робот|сплю|зайня",
                             str(m.get("late_reason") or ""), re.I) for m in waiting)
        return {"state": "busy" if busy else "away", "label": "busy" if busy else "away"}
    last = next((m for m in reversed(delivered(data["messages"], now)) if m.get("role") == "assistant"), None)
    if last and now - ts_of(last) < 20 * 60:
        return {"state": "online", "label": "online"}
    return {"state": "seen", "label": f"last seen {last.get('time')}" if last and last.get("time") else "last seen recently"}


def _watch_on(user):
    try:
        from mainapp.bulba import watch
        return watch.is_on(user)
    except Exception:
        return False


CONTEXT_SIZES = (20, 30, 60, 100)
MEMORY_EVERY = 20  # messages out of view before the summary is brought up to date


def memory_due(data):
    """Whether enough messages have fallen out of view since the last summary (or a remembered one changed)."""
    out_of_view = len(delivered(data["messages"])) - data["context_size"]
    if data.get("memory_stale") and data["memory_upto"]:
        return True
    return out_of_view - data["memory_upto"] >= MEMORY_EVERY


def touch_memory(data, message_id, removed=False):
    """🧠 A message was deleted, edited or rewritten: if the memory already covers it, the memory is rebuilt from the
    chat as it is now the next time (like the main chat, which drops the summary pieces a deletion reaches).
    Call before removing it. Changes `data` in place."""
    ids = [m.get("id") for m in delivered(data["messages"])]
    if message_id in ids and ids.index(message_id) < data["memory_upto"]:
        data["memory_stale"] = True
        if removed:
            data["memory_upto"] -= 1


def memory_counts(data):
    """(messages the replies no longer read and the memory doesn't hold yet, messages the memory doesn't hold)."""
    n = len(delivered(data["messages"]))
    start = 0 if data.get("memory_stale") else data["memory_upto"]
    return max(0, n - data["context_size"] - start), max(0, n - start)


def update_memory(user, thread, force=False, everything=False):
    """🧠 The chat's memory brought up to date: the messages that fell out of view since the last time, folded into
    the running summary (on the background model). Returns the summary."""
    data = thread_data(thread)
    msgs = delivered(data["messages"])
    end = max(0, len(msgs) - data["context_size"])
    if everything:  # "all of it": the messages still read as they are too
        end = len(msgs)
    elif force and end <= data["memory_upto"]:
        end = max(end, len(msgs) - 6)  # "update it now" with nothing out of view: everything but the last few
    stale = data.get("memory_stale")
    start = 0 if stale else data["memory_upto"]  # changed in the past: everything is read again, the old summary set aside
    new = msgs[start:end]
    if not new:
        if stale:
            raw = dict(thread.data or {})
            raw["memory"], raw["memory_upto"], raw["memory_stale"] = "", 0, False
            thread.data = raw
            thread.save(update_fields=["data"])
            return ""
        return data["memory"]
    from mainapp.cards import user_name
    u_name = (data.get("persona") or {}).get("name") or user_name(user)
    lines = []
    cap = 400 if len(new) <= 120 else 180  # a rebuild of a long chat: shorter lines so it fits
    for m in new[-400:]:
        who = u_name if m.get("role") == "user" else (m.get("sender_name") or "them")
        what = m.get("text") or (m.get("voice") or {}).get("transcript") or ((m.get("photo") or {}).get("seen") or (m.get("photo") or {}).get("prompt") or "")
        if what:
            lines.append(f"{who}: {what[:cap]}")
    prompt = ("You keep the memory of a messenger chat. Fold the new messages into the summary so far: what happened, "
              "facts that matter later (names, plans, places, what each one shared), promises and when they're due, "
              "and how they feel about each other now. Keep what still matters, drop what doesn't; at most 300 words, "
              "plain sentences, in the language of the chat.\n\n"
              f"Summary so far:\n{('(nothing yet)' if stale else data['memory']) or '(nothing yet)'}\n\nNew messages:\n" + "\n".join(lines) +
              '\n\nAnswer with JSON only: {"summary": "..."}')
    out = ask_json(user, prompt, need=("summary",), max_tokens=900, task="summary", temperature=0.3)
    raw = dict(thread.data or {})
    raw["memory"], raw["memory_upto"], raw["memory_stale"] = str(out["summary"]).strip()[:6000], end, False
    thread.data = raw
    thread.save(update_fields=["data"])
    return raw["memory"]


def gallery(user, limit=400):
    """🖼️ Every photo sent in the user's chats, newest first: read from the chats themselves, so a photo whose
    message was deleted is gone from here too."""
    from mainapp.models import MessengerThread
    out = []
    for thread in MessengerThread.objects.filter(user=user).order_by("-updated"):
        data = thread_data(thread)
        for m in delivered(data["messages"]):
            ph = m.get("photo") if isinstance(m.get("photo"), dict) else None
            if not ph or not ph.get("url"):
                continue
            out.append({"url": ph["url"], "caption": str(ph.get("caption") or "")[:300], "thread_id": thread.id,
                        "chat": thread.title or "Chat", "message_id": m.get("id"), "ts": ts_of(m),
                        "sender": "user" if m.get("role") == "user" else (m.get("sender_slug") or ""),
                        "from": "You" if m.get("role") == "user" else (m.get("sender_name") or thread.title or "")})
    out.sort(key=lambda x: x["ts"], reverse=True)
    return out[:limit]


def translate_message(user, thread, message_id):
    """🌐 A message in the user's reading language (English when they read in English), on the translation model;
    kept on the message so a second look costs nothing. Returns (text, language name)."""
    from mainapp import translation
    target = translation.reading_language(user) or "en"
    name = translation.LANGUAGES.get(target, "English")
    data = thread_data(thread)
    m = next((x for x in data["messages"] if x.get("id") == message_id), None)
    if m is None:
        raise ValueError("That message is gone.")
    text = m.get("text") or (m.get("voice") or {}).get("transcript") or ""
    if not text.strip():
        raise ValueError("There's no text in that message.")
    done = (m.get("translated") or {}).get(target)
    if done:
        return done, name
    raw = ai_client.complete(user, "translation", [
        {"role": "system", "content": f"Translate the chat message the user sends into {name}. Keep its tone, slang, "
                                      "emoji, line breaks and any [tags] exactly; names stay as they are. Answer with "
                                      "the translation only. If it's already in that language, answer with it unchanged."},
        {"role": "user", "content": text}], max_tokens=2000, temperature=0.2)
    from mainapp import thinking
    _, out = thinking.split(raw or "")
    out = out.strip()
    if not out:
        raise ai_client.AIError("The translation came back empty. Try again.")
    m["translated"] = {**(m.get("translated") or {}), target: out[:4000]}
    save_thread_data(thread, data)
    return m["translated"][target], name


def delivered(messages, now=None):
    """The messages the user can see: a reply left on read (deliver_at) shows only once its time has come."""
    now = now or time.time()
    return [m for m in messages if not m.get("deliver_at") or m["deliver_at"] <= now]


BUSY_REASON = re.compile(r"busy|work|meeting|class|sleep|asleep|shift|lab|driving|gym|shower|out|phone died|"
                         r"зайнят|робот|сплю|зайня|за кермом", re.I)




def user_name_for(user, data):
    """What the user is called in this chat (their chat-only persona, else their usual name)."""
    from mainapp.cards import user_name
    return ((data.get("persona") or {}).get("name") or user_name(user)).strip()


def waiting_seen(data, now=None):
    """While a reply waits: did they read the message (left on read on purpose) or haven't they seen it yet (busy)?"""
    now = now or time.time()
    if data.get("pending"):
        return data["pending"]["seen"]
    waiting = [m for m in data["messages"] if m.get("deliver_at") and m["deliver_at"] > now]
    return bool(waiting) and not any(BUSY_REASON.search(str(m.get("late_reason") or "")) for m in waiting)


def late_minutes(reason, rnd):
    """How long a reply waits, chosen by the app (models always pick the longest): mostly a minute or two; someone
    busy or asleep takes longer."""
    busy = bool(BUSY_REASON.search(str(reason or "")))
    return rnd.choices([1, 2, 3, 4, 5], weights=[10, 20, 30, 22, 18] if busy else [34, 30, 18, 11, 7])[0]


def waiting_reply(data, now=None):
    """Seconds until a reply left on read arrives (0: nothing waiting). A pending reply that's due (or being
    written) counts as a few seconds: it's on its way, so nothing else starts meanwhile."""
    now = now or time.time()
    due = [m["deliver_at"] for m in data["messages"] if m.get("deliver_at") and m["deliver_at"] > now]
    pend = data.get("pending")
    if pend:
        due.append(max(pend["at"], now + (5 if pend.get("writing") else 1)))
    return int(max(due) - now) + 1 if due else 0


CUT_SHORT_CHANCE = 0.35  # 🙈 "are you ignoring me??": each new message they get while ignoring you may pull them back


def cut_short(data, chars, now=None, rnd=None):
    """While a reply waits, a new message from the user may bring it sooner (once per new message; a little more
    likely when it asks something, insists, or says their name). True when the wait got shorter."""
    import random as _rnd
    now, rnd, pend = now or time.time(), rnd or _rnd, data.get("pending")
    if not pend or pend["at"] <= now + 45:
        return False
    newest = next((m for m in reversed(data["messages"]) if m.get("role") == "user"), None)
    if not newest or ts_of(newest) < pend["since"] or str(newest.get("id")) == pend["rolled"]:
        return False
    pend["rolled"] = str(newest.get("id"))[:20]
    text = str(newest.get("text") or "")
    chance = CUT_SHORT_CHANCE + (0.15 if re.search(r"\?{2,}|!{2,}|\b(hello|hey|answer|ignor|respond)", text, re.I) else 0) \
        + (0.15 if any(c.name.split()[0].lower() in text.lower() for c in chars if c.name) else 0)
    if rnd.random() >= chance:
        return False
    pend["at"], pend["cut"] = now + rnd.randint(15, 40), True
    return True


GROUP_MODES = {
    "conversation": "💬 Conversation: whoever you talk to answers (others join in when it concerns them)",
    "lively": "🎉 Lively: they talk among themselves as they like, you join in when you want",
}
LEAVE_ON_READ_CHANCE = 0.25  # 🙈 when the user allowed it: how often a reply waits


EVERYONE = re.compile(r"\b(you all|y'?all|guys|everyone|everybody|all of you|both of you|you two|anyone|"
                      r"girls|boys|people|folks|team|ви всі|всі|народ|хлопці|дівчата)\b", re.I)


def pick_speakers(data, chars, rnd):
    """👥 Who answers this turn in a Conversation group (free, no model call): whoever you replied to or named;
    for "guys"/"everyone", two of them; else mostly the one you were talking with. Whether someone else joins in
    depends on what was said, so the reply itself decides that (see JOIN_IN)."""
    msgs = [m for m in data["messages"] if m.get("role") != "system"]
    mine = []
    for m in reversed(msgs):
        if m.get("role") != "user":
            break
        mine.append(m)
    if not mine or len(chars) < 2:
        return None
    text = " ".join(str(m.get("text") or "") for m in mine)
    low = text.lower()
    by_name = {}
    for c in chars:
        prof = char_profile(c)
        words = set(re.findall(r"\w+", f"{c.name} {prof.get('display_name') or ''}".lower())) - {"the", "von", "van", "der", "mrs", "miss"}
        by_name[c.slug] = {w for w in words if len(w) >= 3} | {str(prof.get("handle") or "").lstrip("@").lower()} - {""}
    named = [c for c in chars if any(re.search(rf"(?<![\w@])@?{re.escape(w)}(?!\w)", low) for w in by_name[c.slug])]
    replied = [c for c in chars for m in mine if m.get("reply_to_id")
               and any(x.get("id") == m["reply_to_id"] and x.get("sender_slug") == c.slug for x in msgs)]
    last_speaker = next((m.get("sender_slug") for m in reversed(msgs) if m.get("role") == "assistant"), None)
    chosen = list(dict.fromkeys(replied + named))[:2]
    if not chosen and EVERYONE.search(text):
        chosen = rnd.sample(chars, 2)
    if not chosen:  # mostly the one you were talking with; sometimes someone else picks it up
        talking = next((c for c in chars if c.slug == last_speaker), None)
        others = [c for c in chars if c is not talking]
        chosen = [talking] if talking and rnd.random() < 0.65 else [rnd.choice(others)]
    return chosen


JOIN_IN = ("Another member may answer {them} (not the user) ONLY when this really pulls them in: it's about them or "
           "touches them, they'd strongly disagree or know better, or it's an opening they'd never pass up given who "
           "they are. Then one of them, a bubble or two, true to how they feel about {them}. Most turns, nobody else "
           "writes (a [REACT: ...] at most).")


LIVELY_ROUNDS = 3  # 🎉 rounds among themselves before they wait for the user again


def lively_due(thread, data, now=None):
    """🎉 Whether a lively group should talk among themselves now: quiet for a few minutes (2-9, different each time),
    and fewer than LIVELY_ROUNDS rounds since the user last wrote."""
    now = now or time.time()
    if not thread.is_group or data.get("group_mode") != "lively" or waiting_reply(data):
        return False
    msgs = [m for m in delivered(data["messages"]) if m.get("role") != "system"]
    if not msgs:
        return False
    since_user = []
    for m in reversed(msgs):
        if m.get("role") == "user":
            break
        since_user.append(m)
    rounds = len({m.get("round") for m in since_user if m.get("round")})
    if rounds >= LIVELY_ROUNDS:
        return False
    last = msgs[-1]
    pause = 120 + (int(hashlib.md5(str(last.get("id")).encode()).hexdigest(), 16) % 420)  # 2 to 9 minutes
    return now - ts_of(last) >= pause


def among_themselves(user, thread):
    """🎉 One round of a lively group talking among themselves (the user isn't addressed)."""
    return generate_turn(user, thread, among=True, extra_instruction=(
        "THE MEMBERS TALK AMONG THEMSELVES now; nobody is waiting on the user. 2 to 5 bubbles: someone picks up a "
        "thread from earlier, starts something new from their own day, teases or argues with another member, who "
        "answers. Not everyone has to speak. Don't ask the user anything unless someone really would."))


def _write_turn(user, thread, extra_instruction):
    """The model's raw reply for the next turn (thinking taken out), and the model used."""
    prompt_messages = build_messenger_prompt(user, thread, extra_instruction=extra_instruction)
    from mainapp import samplers, thinking
    params = {"max_tokens": 1200, "temperature": 0.85}
    _, chat_model = ai_client.resolve(user, "screen")
    plain_messages, plain_params = prompt_messages, params
    if thinking.needs_leash(chat_model, samplers.thinking_now(user)):  # MiMo: think briefly, then text (as in the chat)
        prompt_messages, params = thinking.leash(prompt_messages, params)
    raw_reply = ai_client.complete(user, "screen", prompt_messages, **params)
    _, raw_reply = thinking.split(raw_reply or "")  # thinking written inside the reply isn't a text message
    if not raw_reply.strip():  # all thinking, no text: once more, with thinking off (or more room), before giving up
        log.info("messenger: a reply was all thinking; trying once more without it")
        raw_reply = ai_client.complete(user, "screen", plain_messages, **thinking.without_thinking(chat_model, plain_params))
        _, raw_reply = thinking.split(raw_reply or "")
    if not raw_reply.strip():
        raise ai_client.AIError("The model used its whole answer thinking and sent no text. Press ↻ Try again.")
    return raw_reply, chat_model


def generate_turn(user, thread, extra_instruction="", auto_check_in=False, among=False, due_only=False):
    """
    Call the user's chat model to produce the next Messenger turn (1..N bubbles, reactions, profile updates, etc.),
    apply them to `thread`, and return the new items. due_only: write a reply left on read if it's due, else nothing
    (the background poll, with the page closed).
    """
    chars = list(thread.characters.all())
    if not chars:
        raise ai_client.AIError("Add at least one character to this chat first.")
    u_prof = user_profile(user)
    data = thread_data(thread)
    import random as _rnd
    nothing = lambda: {"later": waiting_reply(data), "bubbles": [], "system_notices": [], "reactions": [],
                       "events": data["events"], "warnings": [], "active_model": active_model_texting_rules(user)}
    # 🙈 a reply that comes later is written when it's due, from the chat as it is then (so it answers everything
    # sent meanwhile); until then nothing else is written, though a new message may bring it sooner
    due = data.get("pending")
    if due:
        now = time.time()
        if due["at"] > now or (due["writing"] and now - due["writing"] < 150):
            if not auto_check_in and not among:
                cut_short(data, chars, now, _rnd)
                save_thread_data(thread, data)  # (the roll for this message is used up, cut short or not)
            return nothing()
        due["writing"] = now  # so a second caller (the page and the background poll) doesn't write it twice
        save_thread_data(thread, data)
        auto_check_in = among = False
    elif due_only:
        return nothing()

    if auto_check_in:
        rt = real_time_context(thread)
        extra_instruction = (
            f"{user.username} hasn't texted in {rt['elapsed_text']} (it is now {rt['clock']}) and is currently away/busy. "
            f"Send ONE short, natural check-in: a text, or a voice note ([VOICE: ...]) if that's how they'd do it; "
            f"whatever fits your character and "
            f"what was happening last. Do not be clingy if your character is aloof."
        )

    # 🙈 Left on read: models almost never hold back by themselves, so the app decides (about one reply in four,
    # never twice in a row) and the reply waits 1-5 real minutes. Nothing is written now: only when, and why
    if (not due and data.get("leave_on_read") and not auto_check_in and not among
            and _rnd.random() < LEAVE_ON_READ_CHANCE
            and not any(m.get("late_reason") is not None and m.get("role") == "assistant" for m in data["messages"][-3:])):
        seen = _rnd.random() < 0.5  # read it and chose to wait (petty, teasing), or busy and hasn't seen it
        reason = "left on read" if seen else "busy"
        newest = next((m for m in reversed(data["messages"]) if m.get("role") == "user"), {})
        now = time.time()
        data["pending"] = {"at": now + late_minutes(reason, _rnd) * 60, "reason": reason, "seen": seen, "since": now,
                           "rolled": str(newest.get("id") or "")[:20], "cut": False, "writing": 0}
        save_thread_data(thread, data)
        return nothing()
    speakers = None
    lively = data.get("group_mode") == "lively"
    if len(chars) > 1 and not auto_check_in and not among and not lively:
        # 👥 Conversation: one (sometimes two) answer, picked by who you talked to; the rest stay quiet
        picked = pick_speakers(data, chars, _rnd)
        if picked:
            speakers = {c.slug for c in picked}
            names = " and ".join(c.name for c in picked)
            extra_instruction = (extra_instruction + "\n" if extra_instruction else "") + (
                f"THIS TURN: {names} answer{'s' if len(picked) == 1 else ''} the user. "
                + JOIN_IN.format(them="them" if len(picked) > 1 else picked[0].name))
    elif len(chars) > 1 and not auto_check_in and not among:
        # 👥 models rarely let members answer each other unless asked: the app asks, this turn or not
        if _rnd.random() < 0.75:
            extra_instruction = (extra_instruction + "\n" if extra_instruction else "") + (
                "THIS TURN: after whoever answers, another member replies to THEM (not to the user): agrees, needles, "
                "corrects, or takes it somewhere else. Let it run a few bubbles between them.")
    if due:
        why = ("they saw the messages a while ago and chose not to answer right away (teasing, annoyed, petty, or "
               "needing a minute: whatever fits them and the moment)" if due["seen"] else
               "they were busy (at work, asleep, driving, out: whatever fits them and the time of day) and only now "
               "look at the phone")
        extra_instruction = (extra_instruction + "\n" if extra_instruction else "") + (
            f"THIS REPLY COMES LATER: {why}."
            + (" The user's repeated messages pulled them back sooner than they meant." if due["cut"] else "")
            + " They see everything sent meanwhile: answer ALL of it, the newest message most of all, as one natural "
            "reply. Mention the delay only if they really would. Start it with `[LATER: why]` (why = a word or two).")
    seen_ids = {m.get("id") for m in (thread.data or {}).get("messages") or []}

    def compose():
        raw, model = _write_turn(user, thread, extra_instruction)
        # ✉️ texted again while they were writing: what they write answers that too (once; saving keeps it either way)
        late = [m for m in (MessengerThread.objects.filter(pk=thread.pk).values_list("data", flat=True).first() or {}).get("messages") or []
                if isinstance(m, dict) and m.get("role") == "user" and m.get("id") not in seen_ids]
        if late and not among:
            thread.data = {**(thread.data or {}), "messages": list((thread.data or {}).get("messages") or []) + late}
            data["messages"].extend(late)
            raw, model = _write_turn(user, thread, extra_instruction)
        return raw, model

    if due:
        try:
            raw_reply, chat_model = compose()
        except Exception:
            data["pending"]["writing"] = 0  # failed: it's tried again on the next look
            save_thread_data(thread, data)
            raise
    else:
        raw_reply, chat_model = compose()
    later, late_reason = 0, ""
    if due:  # 🙈 why they were late, in their words (kept, so it isn't used twice in a row)
        m_later = re.search(r"\[\s*LATER\b\s*:?\s*(?:\d+\s*(?:min\w*)?)?\s*,?\s*([^\]]*)\]", raw_reply, re.I)
        late_reason = ((m_later.group(1) if m_later else "") or due["reason"]).strip()[:80] or due["reason"]
        data["pending"] = None
    raw_reply = re.sub(r"\[\s*LATER\b[^\]]*\]", "", raw_reply, flags=re.I)
    parsed = parse_ai_reply(raw_reply, chars, is_group=thread.is_group)
    if any(b.get("song") for b in parsed["bubbles"]):  # 🎵 the songs they sent: found, and on their playlists
        from mainapp import music
        music.finish_songs(user, chars, parsed["bubbles"])
    if speakers and any(b.get("sender_slug") in speakers for b in parsed["bubbles"]):
        # (the ones picked, and at most one more joining in after them, two bubbles at most; the rest stay quiet.
        # If the model voiced only others, it's kept as it is)
        kept, joined, extra = [], None, 0
        for b in parsed["bubbles"]:
            who = b.get("sender_slug")
            if who in speakers:
                kept.append(b)
            elif kept and extra < 2 and joined in (None, who):
                joined, extra = who, extra + 1
                kept.append(b)
        parsed["bubbles"] = kept

    # Apply reactions to the latest user message
    last_user_msg = next((m for m in reversed(data["messages"]) if m.get("role") == "user"), None)
    applied_reactions = []
    if last_user_msg and parsed["reactions"]:
        reacts = dict(last_user_msg.get("reactions") or {})
        for char_obj, emo in parsed["reactions"]:
            users_for_emo = list(reacts.get(emo) or [])
            if char_obj.name not in users_for_emo:
                users_for_emo.append(char_obj.name)
            reacts[emo] = users_for_emo
            applied_reactions.append({"message_id": last_user_msg.get("id"), "emoji": emo, "by": char_obj.name})
        last_user_msg["reactions"] = reacts

    # Apply profile updates (bio or status story)
    system_notices = []
    now_hm = timezone.localtime(timezone.now()).strftime("%H:%M")
    for upd in parsed["profile_updates"]:
        c_obj = upd["char"]
        c_prof = char_profile(c_obj)
        if upd["kind"] == "email":
            try:
                from mainapp import mail
                mail.promise(user, thread, c_obj, upd["text"], upd.get("gist") or "")
            except Exception as e:  # noqa: BLE001 - the chat goes on without it
                log.info("messenger: no email promised: %s", e)
            continue
        if upd["kind"] == "group_avatar":
            if time.time() - float(data.get("group_avatar_changed") or 0) < AVATAR_EVERY:
                continue  # the group's picture changed lately
            try:
                url = new_group_avatar(user, thread, upd["text"], data=data)
            except Exception as e:
                log.info("messenger: no new group picture: %s", e)
                continue
            notice = {"id": uuid.uuid4().hex[:10], "role": "system", "time": now_hm, "ts": time.time(),
                      "text": f"{c_prof['display_name']} changed the group picture", "image_url": url}
            data["messages"].append(notice)
            system_notices.append(notice)
            continue
        if upd["kind"] == "avatar":
            if time.time() - char_profile(c_obj)["avatar_changed"] < AVATAR_EVERY:
                continue  # too soon: they did it lately
            try:
                url = new_avatar(user, c_obj, upd["text"])
            except Exception as e:  # (no picture model, a refusal…): the chat goes on without it
                log.info("messenger: no new avatar for %s: %s", c_obj.name, e)
                continue
            notice = {"id": uuid.uuid4().hex[:10], "role": "system", "time": now_hm, "ts": time.time(),
                      "text": f"{c_prof['display_name']} changed their profile picture", "image_url": url}
            data["messages"].append(notice)
            system_notices.append(notice)
            continue
        if upd["kind"] == "bio":
            save_char_profile(c_obj, {"bio": upd["text"]})
            notice = {
                "id": uuid.uuid4().hex[:10],
                "role": "system",
                "text": f"{c_prof['display_name']} updated their bio: \"{upd['text']}\"",
                "time": now_hm,
                "ts": time.time(),
            }
            data["messages"].append(notice)
            system_notices.append(notice)
        elif upd["kind"] == "status":
            stories = list(c_prof.get("stories") or [])
            # ✨ their posting habit holds in chats too: too soon after the last one (or the same subject again), skipped
            gap = STATUS_HABITS.get(c_prof.get("status_habit"), 12) * 3600 / 2
            last = stories[0] if stories else {}
            same = last and _words(upd["text"]) and len(_words(upd["text"]) & _words(last.get("text") or "")) >= 3
            if last and (time.time() - ts_of(last) < gap or same):
                continue
            stories.insert(0, {
                "id": uuid.uuid4().hex[:8],
                "emoji": upd.get("emoji") or "💬",
                "text": upd["text"],
                "photo_prompt": upd.get("photo_prompt") or "",  # 🖼️ made when it's viewed (or at once with auto photos)
                "image_url": "",
                "at": now_hm,
                "ts": time.time(),
                "thread_id": thread.id,  # 💬 replies to it come back to this chat
            })
            save_char_profile(c_obj, {"stories": stories[:30], "status_emoji": upd.get("emoji") or c_prof["status_emoji"]})
            notice = {
                "id": uuid.uuid4().hex[:10],
                "role": "system",
                "text": f"{c_prof['display_name']} posted a new status: {upd.get('emoji', '💬')} {upd['text']}",
                "time": now_hm,
                "ts": time.time(),
            }
            data["messages"].append(notice)
            system_notices.append(notice)

    # Apply new events
    for ev in parsed["events"]:
        data["events"].append(ev)
    tidy_events(data)

    # Optional auto-synthesis for voice or Nano Banana photos if enabled
    char_by_slug = {c.slug: c for c in chars}
    for b in parsed["bubbles"]:
        c_obj = char_by_slug.get(b.get("sender_slug")) or chars[0]
        if b.get("voice") and u_prof.get("auto_voice"):
            try:
                b["voice"]["audio_url"] = synthesize_voice_bubble(user, c_obj, b["voice"]["transcript"])
            except Exception as e:
                log.info("Auto voice synthesis skipped: %s", e)
        if b.get("photo") and u_prof.get("auto_photos"):
            try:
                url, _ = generate_messenger_photo(user, c_obj, b["photo"]["prompt"], b["photo"].get("kind", "casual"), thread=thread)
                b["photo"]["url"] = url
                b["photo"]["seen"] = see_photo(user, url)  # 👁️ what really came out
            except Exception as e:
                log.info("Auto photo generation skipped: %s", e)

    # If the model produced neither bubbles nor reactions, create a fallback bubble from raw text
    if not parsed["bubbles"] and not applied_reactions and raw_reply and raw_reply.strip():
        c0 = chars[0]
        p0 = char_profile(c0)
        fallback = {
            "id": uuid.uuid4().hex[:10],
            "role": "assistant",
            "sender_slug": c0.slug,
            "sender_name": p0["display_name"],
            "text": strip_stage_directions(raw_reply.strip())[:1000],
            "time": now_hm,
            "ts": time.time(),
            "reactions": {},
        }
        parsed["bubbles"].append(fallback)

    if late_reason:
        for b in parsed["bubbles"]:
            b["late_reason"] = late_reason
    data["messages"].extend(parsed["bubbles"])
    if parsed["bubbles"]:
        data["continuity_count"] = data.get("continuity_count", 0) + 1  # 🧩 a continuity check every few replies
    if auto_check_in or among or due_only:
        data["unread"] = data.get("unread", 0) + len(parsed["bubbles"])
        data["last_auto_at"] = time.time()
    if among:  # 🎉 one round among themselves (counted, so they stop after a few without the user)
        round_id = uuid.uuid4().hex[:6]
        for b in parsed["bubbles"]:
            b["round"] = round_id
    save_thread_data(thread, data)

    slop_warnings = []
    for b in parsed["bubbles"]:
        slop_warnings.extend(check_texting_slop(b.get("text") or ""))
    try:  # 🌐 did anyone find out about a Subtext post just now? (only when the words suggest it)
        from mainapp import subtext
        mine = [m for m in data["messages"][-6:] if m.get("role") == "user"][-1:]
        subtext.check_chat(user, thread, list(thread.characters.all()), mine + parsed["bubbles"])
    except Exception as exc:  # noqa: BLE001 - never in the way of the reply
        log.info("subtext: knowledge check skipped: %s", exc)

    return {
        "later": later,
        "bubbles": [] if later else parsed["bubbles"],
        "system_notices": system_notices,
        "reactions": applied_reactions,
        "events": data["events"],
        "warnings": sorted(set(slop_warnings)),
        "active_model": active_model_texting_rules(user),
    }


def serialize_thread_summary(thread):
    """Compact summary for the left sidebar chat list."""
    chars = list(thread.characters.all())
    data = thread_data(thread)
    msgs = delivered(data["messages"])
    last = msgs[-1] if msgs else None
    preview = "No messages yet"
    last_time = ""
    if last:
        last_time = last.get("time") or ""
        if last.get("sticker"):
            preview = f"🎭 Sticker ({last['sticker'].get('name', 'Sticker')})"
        elif last.get("voice"):
            preview = f"🎤 Voice message: {(last['voice'].get('transcript') or '')[:45]}"
        elif last.get("photo"):
            preview = f"📷 Photo: {(last['photo'].get('caption') or last['photo'].get('prompt') or '')[:45]}"
        elif last.get("file"):
            preview = f"📎 {last['file'].get('name', 'File')}"
        else:
            preview = (last.get("text") or "")[:60]
        if thread.is_group and last.get("sender_name") and last.get("role") != "system":
            preview = f"{last['sender_name']}: {preview}"

    group_pics = []
    if thread.is_group:
        title = thread.title or ", ".join(c.name for c in chars[:3])
        avatar = data["group_avatar"]  # their own group picture, else the page shows the members' side by side
        group_pics = [char_avatar(c) for c in chars[:4]]
        subtitle = f"{len(chars)} members"
        handle = ""
        status_emoji = "👥"
        mode = "group"
    elif chars:
        c = chars[0]
        prof = char_profile(c)
        title = prof["display_name"]
        avatar = prof["avatar_url"]
        subtitle = prof["bio"] or prof["online_status"]
        handle = prof["handle"]
        status_emoji = prof["status_emoji"]
        mode = prof["mode"]
    else:
        title = thread.title or "Chat"
        avatar = ""
        subtitle = ""
        handle = ""
        status_emoji = "💬"
        mode = "canon"

    return {
        "id": thread.id,
        "title": title,
        "is_group": thread.is_group,
        "avatar_urls": group_pics,
        "pinned": thread.pinned,
        "avatar_url": avatar,
        "subtitle": subtitle,
        "handle": handle,
        "status_emoji": status_emoji,
        "mode": mode,
        "unread": data.get("unread", 0),
        "preview": preview,
        "last_time": last_time,
        "presence": presence(data),
        "member_slugs": [c.slug for c in chars],
        "member_names": [c.name for c in chars],
        # 💬 chat files: this chat's own name (several chats with one character), a branch, when it was last used
        "chat_name": thread.title or "",
        "branch": bool((thread.data or {}).get("branch_of")),
        "updated": timezone.localtime(thread.updated).strftime("%d %b, %H:%M") if thread.updated else "",
        "count": len(msgs),
    }


def serialize_thread_full(thread, user):
    """Full thread payload for the active chat pane."""
    from mainapp import screen_lore
    chars = list(thread.characters.all())
    data = thread_data(thread)
    rt = real_time_context(thread)
    members = []
    stickers = list(BUILT_IN_STICKERS)
    from mainapp import tomato_machine
    stickers += tomato_machine.won_stickers(user)  # 💬 packs won at the Sauce-o-Matic
    for idx, c in enumerate(chars):
        prof = char_profile(c)
        members.append({
            "slug": c.slug,
            "name": c.name,
            "color": NAME_COLORS[idx % len(NAME_COLORS)],
            "has_voice": bool(prof.get("voice_id") or c.eleven_voice_char_id),
            "set_up": is_set_up(c),
            "edit_url": reverse("character", args=[c.slug]),  # ✏️ their roleplay card, from the chat's people panel
            "card_people": card_people(c),  # ✂️ several people on one card: offered a split
            "has_lorebook": bool(c.worldbook_id),
            # 🧠 their roleplay chats, to pick which one this chat remembers
            "rp_chats": [{"id": ch.id, "title": ch.title, "when": ch.time_update.strftime("%d %b %Y")}
                         for ch in c.chats.all()[:20]] if c.author_id == user.pk else [],
            **prof,
        })
        stickers.extend(character_stickers(c))
    u_prof = user_profile(user)
    stickers.extend(u_prof.get("custom_stickers") or [])
    return {
        **serialize_thread_summary(thread),
        "lore": screen_lore.describe(thread),
        "messages": delivered(data["messages"]),
        "watch": (continuity_shown(data) or watch_notice(delivered(data["messages"]))) if _watch_on(user) else None,  # 🪶 Penafora noticed…
        "continuity_due": _watch_on(user) and data["continuity_count"] >= CONTINUITY_EVERY,
        "scene": data["scene"], "places": data["places"], "scene_due": scene_due(data),
        "linked": data["linked"],
        "memory": data["memory"], "context_size": data["context_size"], "memory_due": memory_due(data),
        "memory_counts": memory_counts(data),
        "theme": data["theme"],
        "photo_mood": photo_mood(user, data),
        "photo_moods": [[k, v[0]] for k, v in PHOTO_MOODS.items() if k != "bold" or _mature_on(user)],
        "clock_offset": data["clock_offset"],
        "waiting": waiting_reply(data),  # 🙈 seconds until a reply left on read arrives
        "waiting_seen": waiting_seen(data),  # ...and whether they've read the message meanwhile (petty) or not (busy)
        "leave_on_read": data["leave_on_read"],
        "subtext_live": data["subtext_live"],
        "subtext_talk": data["subtext_talk"],
        "group_mode": data["group_mode"],
        "bg": data["bg"],
        "custom_bg_url": data["custom_bg_url"],
        "pinned_id": data["pinned_id"],
        "events": data["events"],
        "scenario_override": data["scenario_override"],
        "share_memory": data["share_memory"],
        "memory_from": data["memory_from"],
        "started": data["started"],
        "persona": data["persona"],
        "usual_persona": (getattr(user, "persona_name", "") or "").strip(),
        "real_time": rt,
        "members": members,
        "stickers": stickers,
        "active_model": active_model_texting_rules(user),
    }
