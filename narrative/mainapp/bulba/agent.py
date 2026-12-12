"""Penafora's conversation loop and tools. See mainapp/data/bulba/instructions.md for its instructions."""
import json
import logging
import random
import re
import uuid
from pathlib import Path

from mainapp import ai_client, basics, cards, model_profiles, presets, starters, thinking, writing_quality, experiences
from mainapp.trackers import TRACKERS as TRACKER_LIST
from mainapp import story_direction
from mainapp.bulba import analyst, cardsearch, control, doctor, flow, library, lore, rules, tune, variants

INSTRUCTIONS = Path(__file__).resolve().parent.parent / "data" / "bulba" / "instructions.md"
GUIDES_DIR = Path(__file__).resolve().parent.parent / "data" / "bulba" / "guides"
# Which guides Penafora reads at each stage (keeps the prompt, and the bill, small)
STAGE_GUIDES = {"extras": ["extras"], "taste": ["asking", "presets", "writing", "slop"], "preset": ["presets", "writing", "slop"],
                "character": ["characters", "lore", "writing"], "persona": ["characters", "writing"],
                "story": ["extras", "tuning"], "done": ["characters", "lore", "writing", "tuning", "slop"]}
REWRITABLE = ("Roleplay", "Style")
TEST_CHARACTER = Path(__file__).resolve().parent.parent / "data" / "bulba" / "test-character.json"

STAGES = ["extras", "taste", "preset", "character", "persona", "story", "done"]  # the character first: the persona fits it
MAX_TOOL_ROUNDS = 8
HISTORY_LIMIT = 60      # messages of conversation sent to Penafora's model
SAMPLE_WORDS = 250


class BudgetReached(Exception):
    pass


# ---------------------------------------------------------------------------
# What Penafora knows
# ---------------------------------------------------------------------------

def target_profile(session):
    profile = model_profiles.by_id(session.target_model)
    if profile is None:
        return None
    try:  # a model we have no profile for works from its closest relative's, or the generic one: say so
        _, actual = ai_client.resolve(session.user, "chat")
    except ai_client.AIError:
        return profile
    style = model_profiles.for_style(actual) if actual else None
    if style and style["id"] == profile["id"] and (style.get("_borrowed") or style.get("_generic")):
        return style
    return profile


def shown_name(profile):
    """The model's name for people: the one they actually use when it's borrowed or generic."""
    if not profile:
        return "your model"
    if profile.get("_borrowed") or profile.get("_generic"):
        return profile["_actual"].split("/")[-1]
    return profile["name"]


def model_knowledge(profile):
    """The knowledge section for the one model the user picked."""
    card = profile.get("card", {})
    style = profile.get("style", {})
    lines = [f"## Model knowledge: {profile['name']}", ""]
    if profile.get("_borrowed"):
        lines += [f"They actually use {profile['_actual']}, which we have no notes for. What follows is about "
                  f"{profile['name']}, its closest relative: the ready presets and known habits usually carry over "
                  "within a family, but its exact settings and limits may differ. Say so if they ask; watch the "
                  "replies (Penafora Watch learns this model's own habits as it goes) rather than assuming.", ""]
    elif profile.get("_generic"):
        lines += [f"They use {profile['_actual']}, which we have no notes for and no relative of. Work from the plain "
                  "'Any model' presets below, which rely on no one model's quirks. Its settings and limits are unknown: "
                  "test samples before promising anything, and tell them Penafora Watch will learn its habits as they "
                  "chat. If they have a preset they like for it (a SillyTavern JSON), offer to import that instead.", ""]
    if card:
        lines += [f"Where it shines: {card.get('best_for', '')}", f"Watch out: {card.get('watch_out', '')}",
                  f"Price: {card.get('price', '?')} (from $ cheap to $$$$ expensive)", ""]
    if style.get("notes"):
        lines.append("What is known about how it writes (source, status):")
        lines += [f"- {n['text']} ({n.get('source', '?')}, {n.get('status', '?')})" for n in style["notes"]]
        lines.append("")
    if style.get("watch_for"):
        lines.append("Habits to check for in samples: " + "; ".join(style["watch_for"]))
    if style.get("probes"):
        lines.append("Onboarding probes for this model:")
        lines += [f"- {q}" for q in style["probes"]]
    reasoning = profile.get("reasoning", {})
    if reasoning.get("note"):
        lines += ["", f"Thinking: {reasoning['note']}"]
    fixed = [k for k, r in profile.get("samplers", {}).items() if r.get("status") == "fixed"]
    if fixed:
        lines.append("Settings this model fixes itself (don't promise to change them): " + ", ".join(fixed))
    lines += ["", "Starters for this model (the base for propose_preset):"]
    for feel in starters.READY_FEELS:
        sid = profile.get("starters", {}).get(feel)
        s = starters.get(sid)
        if s:
            lines.append(f"- {s['id']}: {s['title']}. {s['tagline']} {s['description']}")
    base = experiences.base_of(profile["id"])
    lines += ["", f"Its experience presets use the {'story-led' if base == 'narrative' else 'rule-led'} base "
              "(see the preset guide for the blocks and modules)."]
    lines += ["", writing_quality.guidance(profile["id"])]
    return "\n".join(lines)


# Shown in a side panel next to the Quick setup form (they asked about one part of it)
BESIDE_QUICK = ("## Beside the Quick setup form\n"
                "You're in a panel next to the Quick setup form: they asked you about one part of it. Do that part, "
                "then stop; don't walk them through the other stages. If they say they're finished, or everything is "
                "set, call set_stage(\"done\") and write two short lines only: what's ready, and that they press "
                "**Save and start chatting** on the form (this panel closes by itself). No list of where to change "
                "things: they can open 🪶 Penafora from the menu any time and this conversation will still be there.")


def system_prompt(session):
    profile = target_profile(session)
    text = INSTRUCTIONS.read_text(encoding="utf-8").replace("{target_model}", profile["name"] if profile else "?")
    progress = f"Current stage: {session.stage}. Budget: ${session.spent:.2f} of ${session.budget:.2f} spent."
    progress += "\n" + _control_line(session)
    prefs = [f"- {p['id']} [{p['status']}, {p['scope']}] {p['interpretation']} (they said: \"{p['wording']}\")"
             for p in session.preferences if p.get("status") not in ("rejected", "superseded")]
    guides = [(GUIDES_DIR / f"{g}.md").read_text(encoding="utf-8") for g in [*STAGE_GUIDES.get(session.stage, []), "app"]
              if (GUIDES_DIR / f"{g}.md").exists()]
    return "\n\n".join(filter(None, [
        text,
        *guides,
        model_knowledge(profile) if profile else "",
        "## Session\n" + progress,
        BESIDE_QUICK if getattr(session, "beside_quick", False) else "",
        settled_section(session),
        "Preferences so far:\n" + "\n".join(prefs) if prefs else "",
        analyst.RULES,
        flow.ORDER,
        flow.proposals_section(session),
    ]))


def _control_line(session):
    """Who writes their character in the active preset, and how chats look (so a later change gets noticed)."""
    from mainapp.views import _appearance
    try:
        active = presets.get_active(session.user)
        mode = control.mode_of(presets.normalize(active.data))
    except Exception:  # no usable preset yet
        return ""
    layout = _appearance(session.user)["layout"]
    return (f"Active preset: “{active.name}”; who writes their character: {control.MODES[mode].lower()}; "
            f"chats look like: {'a book (replies as chapters)' if layout == 'book' else 'chat bubbles'}.")


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def _fn(name, description, properties, required=()):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": list(required)}}}


STR = {"type": "string"}
TOOLS = [
    _fn("get_current_setup", "What is already set up: chat model, extras, presets, persona, characters.", {}),
    _fn("get_starter", "The full text of one of this model's starters (its Roleplay and Style sections).",
        {"starter": STR}, ["starter"]),
    _fn("show_basics_form", "Show the basics form: the plain settings (language, point of view, tense, reply "
        "length, how speech and actions look, coloured speech, in-story panels, genres, pacing, narration voice, "
        "an author to write like, things to keep out) answered in "
        "one go. Use it once, at the start of the taste stage. Their answers come back as a message and are "
        "already recorded as preferences.", {}),
    _fn("look_up", "Search the web for facts about a known character, setting or work (canon details, timeline, "
        "personality, how they speak). Costs a little; use it before writing a character from an existing work.",
        {"query": {"type": "string", "description": "What to find, e.g. 'Il Dottore Genshin Impact personality, "
                   "appearance and history (Sumeru era)'"},
         "focus": {"type": "string", "enum": ["character", "world"],
                   "description": "character (default): one person, for a card; world: places, factions, terms and "
                                  "events from the work's wikis, for a lorebook"}}, ["query"]),
    _fn("set_stage", "Move to another stage of the setup.", {"stage": {"type": "string", "enum": STAGES}}, ["stage"]),
    _fn("offer_choices", "Show quick-reply buttons under your message. A choice with a url opens that page instead.",
        {"choices": {"type": "array", "maxItems": 5, "items": {"type": "object", "properties": {
            "label": {"type": "string", "description": "A finished answer of a few words, the user's side only: "
                "a name, an option, 'Yes, go ahead'. Never your own thinking or a half sentence."},
            "url": {"type": "string", "description": "Optional: opens a page instead of answering. "
                "Only /users/extras/ (voices, extras), a link you were given in an [Applied: ...] note, "
                "or https://gemini.google.com/ (Nano Banana, for character pictures)"}},
            "required": ["label"]}}}, ["choices"]),
    _fn("write_samples", "Write one or two short sample replies with the user's chat model, shown as A and B. "
        "Same scene for both; each variant adds its own instructions.",
        {"starter": {"type": "string", "description": "Starter id to build on (from the model knowledge)"},
         "from_proposal": {"type": "string", "description": "Instead of a starter: build on one of your preset proposals (id), to test exactly what they'd get"},
         "from_active": {"type": "boolean", "description": "Instead of a starter: their active preset as it is (a preset they brought themselves)"},
         "scenario": {"type": "string", "description": "The situation, two or three sentences"},
         "user_turn": {"type": "string", "description": "What the user's character just said or did"},
         "character": {"type": "object", "description": "Optional; a neutral test character is used otherwise",
                       "properties": {"name": STR, "description": STR}},
         "variants": {"type": "array", "minItems": 1, "maxItems": 2, "items": {"type": "object", "properties": {
             "label": {"type": "string", "description": "Your private name for the variant"},
             "instructions": {"type": "string", "description": "Extra instructions for this variant ('' for none)"}},
             "required": ["label", "instructions"]}}},
        ["scenario", "user_turn", "variants"]),
    _fn("record_preference", "Remember something about the user's taste.",
        {"wording": {"type": "string", "description": "Their words"},
         "interpretation": {"type": "string", "description": "Your plain reading of it"},
         "scope": {"type": "string", "enum": ["general", "character", "scene", "boundary"]},
         "strength": {"type": "string", "enum": ["firm", "flexible"]},
         "status": {"type": "string", "enum": ["tentative", "confirmed", "rejected"]},
         "replaces": {"type": "string", "description": "Optional id of a preference this one updates"},
         "key": {"type": "string", "enum": ["control:dont", "control:write", "control:director"],
                 "description": "Only for who writes their character, said before the preset is applied: "
                                "propose_preset then uses it (after that, use propose_control)"}},
        ["wording", "interpretation", "scope", "status"]),
    _fn("propose_extras", "Propose the extras settings (they press Apply).",
        {"summary": {"type": "string", "enum": ["auto", "manual"]}, "summary_every": {"type": "integer"},
         "memory": {"type": "boolean", "description": "Story memory (on by default): new chats keep milestones per "
                    "scene, who knows what, who everyone is and relationship progression. false: new chats use "
                    "the manual summary instead"},
         "memory_every": {"type": "integer", "description": "How many messages between story memory updates "
                          "(default 4; more for many short messages, fewer for long ones)"},
         "jobs_context": {"type": "integer", "description": "Tokens the background jobs (story summary, story "
                          "memory, trackers) read at most per request, so long chats don't make them expensive "
                          "(e.g. 16000-32000). 0 = follow the chat's own context size. Not the chat's context: "
                          "that's propose_samplers context_size"},
         "trackers": {"type": "string", "enum": ["auto", "manual"]}, "trackers_every": {"type": "integer"},
         "sprites": {"type": "boolean"},
         "story_extras": {"type": "array", "items": {"type": "string", "enum": ["documents", "messages", "milestones",
                                                                                 "news", "keepsakes", "choices"]},
                          "description": "Story extras drawn by the app: letters/notes/signs, phone screens, "
                                         "relationship milestones, news and rumours, scrapbook keepsakes, suggested "
                                         "actions. [] turns them all off"},
         "ideas": {"type": "boolean", "description": "A 🪶 button by the message box: three ideas for what they "
                                                     "could write next (or, directing, what could happen next)"},
         "game": {"type": "string", "enum": ["off", "dice", "full"],
                  "description": "Dice and inventory: off (no chance in the story), dice only, or dice + inventory "
                                 "and conditions kept by the app"},
         "background": {"type": "string", "description": "'chat', or a cheap model id: mimo-v2-6-pro, gemini-3-8-flash, glm-5-3, deepseek-v4-pro, deepseek-v4-flash"},
         "watch": {"type": "boolean", "description": "Penafora Watch (on by default): include only to switch it off "
                                                     "(false) or back on"},
         "thinking": {"type": "string", "enum": ["default", "off", "light", "full"],
                      "description": "How much the chat model thinks before each story reply: off is fastest and "
                                     "cheapest, full the most careful and slowest; default is the model's own. Some "
                                     "models can't do every level (the app says which)"},
         "background_thinking": {"type": "string", "enum": ["light", "model"],
                                 "description": "Background jobs (trackers, summaries, emotion, Watch): light (think as "
                                                "little as the model allows; the default, faster and cheaper) or model "
                                                "(its own default)"},
         "why": STR}, ["why"]),
    _fn("show_extras_form", "The story stage's extras in one form: dice, story extras, the ideas button. Pre-tick "
        "what fits their story; they change what they like and send it, and it's applied. Write your message first.",
        {"game": {"type": "string", "enum": ["off", "dice", "full"]},
         "story_extras": {"type": "array", "items": {"type": "string", "enum": ["documents", "messages", "milestones",
                                                                                 "news", "keepsakes", "choices"]}},
         "ideas": {"type": "boolean", "description": "Ticked unless you send false; send false only when they "
                                                     "said they don't want it"},
         "trackers": {"type": "array", "description": "The trackers that fit this story and character, all of them "
                      "(World is on unless you leave it out); tuning guide, 'Trackers that fit the story'",
                      "items": {"type": "string", "enum": [t["id"] for t in TRACKER_LIST if t["id"] != "custom"]}},
         "why": {"type": "string", "description": "One line on why these fit their story (shown above the form)"}}),
    _fn("propose_preset", "Propose the finished preset: a starter plus a short 'your taste' section.",
        {"starter": STR, "name": STR, "taste": {"type": "string", "description": "Plain instructions to the model"},
         "reply_length": {"type": "string", "enum": ["short", "medium", "long", "flexible"]},
         "rewrite": {"type": "object", "description": "Only if the starter contradicts them: full replacement text for its Roleplay and/or Style section",
                     "properties": {"Roleplay": STR, "Style": STR}},
         "switch_on": {"type": "array", "maxItems": 10, "items": STR,
                       "description": "Experience modules to switch on (exact block names, e.g. 'Hard mode', "
                                      "'Voice: Camus (wry)', 'Chekhov\'s gun'); see the preset guide"},
         "switch_off": {"type": "array", "maxItems": 10, "items": STR,
                        "description": "Blocks of the starter to switch off (exact names), e.g. a community "
                                       "preset's random-event engines for someone who wants no chance"},
         "borrow": {"type": "array", "maxItems": 6, "items": STR,
                    "description": "Optional verbatim library import (exact names from find_practice), only when requested and permitted. Normally express the relevant principle in taste or rewrite."},
         "extensions": {"type": "array", "items": {"type": "string", "enum": ["adventure", "continuity"]}},
         "why": STR},
        ["starter", "taste", "why"]),
    _fn("propose_persona", "Propose who the user is in the story. Prefer `sections` (the description is made "
        "from them); a plain description works too.",
        {"name": STR, "description": STR, "why": STR,
         "scope": {"type": "string", "enum": ["account", "story", "chat"], "description": "\"chat\": only in the "
                   "chat you were opened from; \"story\": every chat with the character you're working on; "
                   "\"account\": their usual persona, for every story (theirs to keep). Ask them which."},
         "sections": {"type": "object", "description": "{key: text}, the seven core elements: pronouns (name & "
                      "pronouns), appearance, background (background & lore), connection (how they're tied to the "
                      "card's characters or its world), traits (core traits, as behaviour), likes (likes & dislikes), "
                      "temperament (how they act in different situations, and how they change). Leave out what "
                      "they didn't tell you or want you to invent."}},
        ["name"]),
    _fn("propose_character", "Propose a character to chat with. Write the card as sections (preferred: give "
        "`sections`; the description is then made from them): kind 'character' (one person), 'ensemble' (as many "
        "people as they asked for, each with their own sections, plus what they share) or 'simulation' (a world "
        "that makes its own people as the story goes). Without sections, give a plain description. For a card "
        "with several people, second_name is the second one's name (the chat shows two sets of pictures).",
        {"name": STR, "description": STR, "scenario": STR, "greeting": STR,
         "personality": STR, "example_dialogue": STR,
         "second_name": {"type": "string", "description": "Only for a card with several people: the second one's name"},
         "based_on": {"type": "string", "description": "A variant of one of their characters (an AU, another version, "
                      "another scenario): its name. Read it first with read_card. A NEW character is made; the "
                      "original stays as it is"},
         "bring": {"type": "array", "items": {"type": "string", "enum": list(variants.BRING)},
                   "description": "With based_on: what to copy from the original on Apply (ask them which)"},
         "direction": {"type": "object", "description": (
             "The story's direction (ask them, or take it from what they said): {\"main\": one of "
             + ", ".join(["flexible"] + list(story_direction.DIRECTIONS)) + ", \"second\": optional, another "
             "one as a side thread}. flexible = no direction. The chat model reads one line about it, so the "
             "story stays on what matters to it; the card is tagged with it.")},
         "sections": {"type": "object", "description": (
             "The card as sections: {\"kind\": \"character\"|\"ensemble\"|\"simulation\", \"shared\": {key: text}, "
             "\"people\": [{\"name\": \"...\", \"sections\": {key: text}, \"temperament\": {\"pace\": "
             "\"slow|steady|fast\", \"route\": \"basic|romance|enemies|enemies_to_lovers|mentor|rivals|family\", "
             "\"start\": \"where their attitude to {{user}} starts, a few words\", \"matrix\": {axis: 3-20} (optional: "
             "starting feelings toward {{user}} when the story has a history, axes E L Ph Pr Sg Ag M Er Ec St Ad Pt; "
             "3 = none, 20 = the most)}}], \"extra\": [{\"title\", \"text\"}]}. "
             "A person's keys: identity, appearance (never empty), personality, temperament, goals, voice, "
             "background, relationships, knowledge. Shared keys: ensemble: setting, between; simulation: world, "
             "places, factions, tone, start, new_people (how new people are made and introduced). Leave a "
             "section out rather than pad it. \"focus\": what the story is mainly about, any of general, plot, "
             "relationship, slice_of_life, adventure, horror, erotica (it decides where the words go).")},
         "why": STR},
        ["name", "greeting"]),
    *library.tool_defs(_fn, STR),
    *cardsearch.tool_defs(_fn, STR),
    *lore.tool_defs(_fn, STR),
    *tune.tool_defs(_fn, STR),
    *variants.tool_defs(_fn, STR),
    *control.tool_defs(_fn, STR),
    *rules.tool_defs(_fn, STR),
    doctor.CARD_EDIT_TOOL,
    doctor.CLEAN_CARD_TOOL,
    _fn("offer_preset_upload", "Show an upload box for a preset they already have and like (a SillyTavern "
        "chat-completion preset .json, or one exported from this app). Once it's in, it's their active preset; "
        "tailor it with read_block and propose_preset_edit instead of propose_preset.", {}),
    *doctor.PRESET_EDIT_TOOLS,
]


def _proposal(session, kind, title, summary, payload):
    for older in session.proposals:
        if older["kind"] == kind and older["status"] == "pending":
            older["status"] = "replaced"
    p = {"id": uuid.uuid4().hex[:12], "kind": kind, "title": title, "summary": summary,
         "payload": payload, "status": "pending"}
    session.proposals.append(p)
    return p


def tool_get_current_setup(session, args):
    from users.views import _extras_state
    from mainapp.models import Character, Preset
    user = session.user
    extras = _extras_state(user)
    active = presets.get_active(user)
    return {
        "chat_model": extras["chat_model"],
        "extras": {k: extras[k] for k in ("has_eleven_key", "summary", "memory", "trackers", "sprites", "background", "jobs_context")},
        "active_preset": active.name,
        "presets": [p.name for p in Preset.objects.filter(user=user)][:20],
        "persona": {"name": getattr(user, "persona_name", "") or "", "description": getattr(user, "persona_description", "") or ""},
        "characters": [{"name": c.name, "description": (c.description or "")[:200]}
                       for c in Character.objects.filter(author=user, side_story__isnull=True)[:20]],
    }, []


STORY_KEYS = {"game", "story_extras", "ideas"}


def stage_after(p):
    """The stage a proposal shows they've reached (applying a preset means the persona is next, and so on)."""
    payload, applied = p.get("payload") or {}, p.get("status") == "applied"
    if p["kind"] == "extras":
        keys = set(payload) - {"background"}
        if keys and keys <= STORY_KEYS:
            return "story"
        return "taste" if applied else None
    return {"preset": "character", "persona": "story", "character": "character",
            "trackers": "story"}.get(p["kind"]) if applied or p["kind"] == "trackers" else None


def _has_persona(session):
    return bool(getattr(session.user, "persona_name", "")) or any(
        x["kind"] == "persona" and x.get("status") == "applied" for x in session.proposals)


def advance_stage(session, p):
    """Moves the setup's stage forward when a proposal shows they're past it (never back): Penafora doesn't
    always remember to call set_stage, and the panel and the guides it reads follow the stage.
    Returns the page event, or None."""
    target = stage_after(p) if session.mode != "chat" else None
    # A persona made before the character (they asked for it first): the character still comes next
    if p["kind"] == "persona" and p.get("status") == "applied" and not any(
            x["kind"] == "character" and x.get("status") == "applied"
            for x in session.proposals):
        target = "character" if STAGES.index(session.stage) < STAGES.index("character") else None
    if target and STAGES.index(target) > STAGES.index(session.stage):
        session.stage = target
        return {"type": "stage", "stage": target}
    return None


def tool_set_stage(session, args):
    if args.get("stage") in STAGES:
        session.stage = args["stage"]
    return {"stage": session.stage}, [{"type": "stage", "stage": session.stage}]


def tool_offer_choices(session, args):
    choices = []
    for c in (args.get("choices") or [])[:5]:
        if isinstance(c, dict) and str(c.get("label", "")).strip():
            url = c.get("url") if str(c.get("url", "")).startswith("/") else None
            choices.append({"label": str(c["label"])[:80], **({"url": url} if url else {})})
    return {"shown": len(choices)}, [{"type": "choices", "choices": choices}]


def _test_character():
    try:
        data = json.loads(TEST_CHARACTER.read_text(encoding="utf-8"))["data"]
        return {"name": data["name"], "description": data["description"] + "\n\n" + data.get("personality", "")}
    except (OSError, ValueError, KeyError):
        return {"name": "Mara", "description": "A practical museum restorer with a dry sense of humour."}


def _starter_for(session, starter_id):
    profile = target_profile(session) or {}
    allowed = set(profile.get("starters", {}).values())
    if starter_id in allowed:
        return starters.get(starter_id)
    default = profile.get("starters", {}).get("storytelling") or profile.get("starters", {}).get("rich_scene")
    return starters.get(default) if default else None


def _add_block(preset, name, text):
    """Insert a prompt block right after the Style block (or first) of a normalized preset."""
    block = presets.normalize_block({"name": name, "kind": "prompt", "content": text})
    idx = next((i + 1 for i, b in enumerate(preset["blocks"]) if b["name"] == "Style"), 1)
    preset["blocks"].insert(idx, block)
    return preset


def build_preset(payload):
    """A normalized preset from a preset proposal's payload: starter, rewritten sections, taste."""
    starter = starters.get(payload["starter"])
    preset = presets.normalize(starter["preset"])
    if preset["extras"].get("original_experience"):
        preset = experiences.configure(preset, payload.get("control") or "dont", payload.get("extensions") or [])
    for block in preset["blocks"]:
        if block["kind"] == "prompt" and block["name"] in (payload.get("rewrite") or {}):
            block["content"] = payload["rewrite"][block["name"]]
    length = LENGTHS.get(payload.get("reply_length"))
    if length and experiences.set_length(preset, payload["reply_length"]):  # an experience preset: its Reply length block
        length = ""
    if length and not _replace_length_line(preset, length):
        payload = {**payload, "taste": (payload.get("taste", "") + "\n" + length).strip()}
    for block in preset["blocks"]:
        if block["name"] in (payload.get("switch_off") or []):
            block["enabled"] = False
        elif block["name"] in (payload.get("switch_on") or []):
            block["enabled"] = True
    for name in reversed(payload.get("borrow") or []):
        block = library.get(name)
        if block and not any(b["name"] == name for b in preset["blocks"]):
            _add_block(preset, name, block["content"])
        elif block:  # already in this preset (a community one): just switch it on
            next(b for b in preset["blocks"] if b["name"] == name)["enabled"] = True
    if payload.get("taste"):
        _add_block(preset, "Your taste", payload["taste"])
    if payload.get("basics"):
        basics.set_answers(preset, payload["basics"])
    if payload.get("control") in ("write", "director"):
        from mainapp.bulba import control
        preset = control.apply_to_preset(preset, payload["control"])
    return preset


LENGTH_LINE = re.compile(r"^- (?:Usually|Length:|Short replies:)[^\n]*?(?:paragraph|words)[^\n]*$", re.M | re.I)


def _replace_length_line(preset, length):
    """Swap the starter's own length rule for theirs, so the model never gets two. False if none found."""
    for block in preset["blocks"]:
        if block["kind"] == "prompt" and block["name"] == "Style":
            m = LENGTH_LINE.search(block["content"])
            if m:
                tail = re.search(r"\. (End where .*)$", m.group(0))  # keep "End where {{user}} ..." clauses
                line = "- " + length + (" " + tail.group(1) if tail else "")
                block["content"] = block["content"][:m.start()] + line + block["content"][m.end():]
                return True
    return False


def generate_sample(session, preset, scenario, user_turn, character, instructions):
    """One reply from the user's chat model, using a preset (+ instructions). Returns (text, cost)."""
    user = session.user
    preset = presets.normalize(preset)
    extra = (instructions or "").strip()
    unknown = "" if (getattr(user, "persona_description", "") or "").strip() else (
        "\n\nNothing is known about {{user}} yet: don't give them a gender (no he or she), a look or a past.")
    _add_block(preset, "Sample instructions",
               (extra + "\n\n" if extra else "") + f"Keep this reply under {SAMPLE_WORDS} words." + unknown)
    _, chat_model = ai_client.resolve(user, "chat")
    slots = {"char_description": character["description"], "scenario": scenario,
             "persona": getattr(user, "persona_description", "") or ""}
    names = {"char": character["name"], "user": cards.user_name(user)}
    built = presets.assemble(preset, slots, [{"role": "user", "content": user_turn}], names, chat_model)
    message, cost = ai_client.complete_message(user, "chat", built["messages"], **built["params"])
    return thinking.split(message.get("content") or "")[1].strip(), cost  # samples show the reply, not its thinking


def tool_get_starter(session, args):
    starter = _starter_for(session, args.get("starter"))
    if starter is None:
        return {"error": "No starter for this model."}, []
    sections = {b["name"]: b["content"] for b in starter["preset"]["blocks"]
                if b.get("kind") == "prompt" and b.get("name") in REWRITABLE}
    result = {"id": starter["id"], "title": starter["title"], "sections": sections,
              "writing_quality": "\n\n".join(b["content"] for b in starter["preset"]["blocks"]
                                       if b.get("id") in (writing_quality.BLOCK_ID, writing_quality.COUNTER_ID))}
    if (starter["preset"].get("extras") or {}).get("original_experience"):
        result["components"] = [{"name": b.get("name"), "enabled": b.get("enabled", True), "content": b.get("content", "")}
                                for b in starter["preset"]["blocks"] if b.get("kind") == "prompt"]
        result["status"] = "Research-informed original configuration; live effectiveness unverified."
    if not sections:  # a community preset: its switched-on blocks, and which of them add chance
        result["blocks_on"] = [b["name"] + (" (adds chance)" if library.CHANCE.search(b.get("content") or "") else "")
                               for b in starter["preset"]["blocks"]
                               if b.get("kind") == "prompt" and b.get("enabled") and (b.get("content") or "").strip()]
    return result, []


def tool_write_samples(session, args):
    proposal = next((p for p in session.proposals if p["id"] == args.get("from_proposal")
                     and p["kind"] in ("preset", "preset_edit")), None)
    if args.get("from_proposal") and proposal is None:
        return {"error": "No preset proposal with that id."}, []
    if proposal and proposal["kind"] == "preset_edit":  # a change to the preset they brought: as if applied
        active = presets.normalize(presets.get_active(session.user).data)
        preset = active if proposal.get("status") == "applied" else doctor.apply_edits(active, proposal["payload"]["edits"])
    elif proposal:
        preset = build_preset(proposal["payload"])
    elif args.get("from_active"):  # their active preset as it is (one they brought themselves)
        preset = presets.normalize(presets.get_active(session.user).data)
    else:
        starter = _starter_for(session, args.get("starter"))
        if starter is None:
            return {"error": "No starter for this model."}, []
        preset = starter["preset"]
    character = args.get("character") if isinstance(args.get("character"), dict) and args["character"].get("name") else _test_character()
    character = {"name": str(character["name"])[:80], "description": str(character.get("description", ""))[:3000]}
    variants = [v for v in (args.get("variants") or []) if isinstance(v, dict)][:2]
    if not variants:
        return {"error": "Give at least one variant."}, []
    random.shuffle(variants)  # the user sees A and B in random order
    samples, private = [], {}
    model_name = (target_profile(session) or {}).get("name", "your model")
    for letter, v in zip("AB", variants):
        set_activity(session, f"Writing sample {letter} with {model_name}…" if len(variants) > 1
                     else f"Writing a test reply with {model_name}…")
        _check_budget(session)
        text, cost = generate_sample(session, preset, str(args.get("scenario", "")), str(args.get("user_turn", "")),
                                     character, str(v.get("instructions", "")))
        session.spent += cost or 0
        samples.append({"label": letter, "text": text})
        private[letter] = {"variant": v.get("label"), "text": text}
    profile = target_profile(session) or {}
    shown = lambda text: cards.fill_names(str(text or ""), character["name"], cards.user_name(session.user))
    return ({"shown_to_user_as": private, "note": "They see only the letters, not your variant names."},
            [{"type": "samples", "model": profile.get("name", ""), "character": character["name"],
              "scenario": shown(args.get("scenario")), "user_turn": shown(args.get("user_turn")),
              "samples": samples}])


LOOKUP_PROMPT = ("You research fiction for someone writing a roleplay character card. Using the web results, "
                 "answer factually and concisely: who they are, appearance, personality and how it shows, how they "
                 "speak, key relationships and history, and which version or timeline the facts belong to. Say "
                 "plainly when sources disagree or something isn't known. No speculation, no fan theories as fact.")
LOOKUP_WORLD_PROMPT = ("You research a fictional world for someone writing a roleplay lorebook. Prefer the work's wikis "
                       "(Fandom and other fan wikis, Wikipedia, official sites). Using the web results, list the places, "
                       "factions and groups, important people other than the main character, terms, rules of magic or "
                       "technology, and key events, each with two or three factual lines and the names or nicknames people "
                       "use for it. Say which point in the story each fact belongs to, and mark spoilers. Say plainly when "
                       "sources disagree or something isn't known. No speculation, no fan theories as fact.")


def tool_look_up(session, args):
    from users.models import ConnectionProfile
    query = str(args.get("query") or "").strip()[:300]
    if not query:
        return {"error": "Say what to look up."}, []
    profile, _ = ai_client.resolve(session.user, "bulba")
    if profile.provider not in ConnectionProfile.HOSTED:
        return {"error": "Web search only works through OpenRouter or NanoGPT. Rely on what you know, and say so."}, []
    _check_budget(session)
    set_activity(session, f"Looking up {query[:60]} on the web…")
    message, cost = ai_client.complete_message(
        session.user, "bulba", [{"role": "system", "content": LOOKUP_WORLD_PROMPT if args.get("focus") == "world"
                                 else LOOKUP_PROMPT}, {"role": "user", "content": query}],
        plugins=[{"id": "web", "max_results": 5}], max_tokens=1500)
    session.spent += cost or 0
    notes = [a.get("url_citation", {}) for a in message.get("annotations") or [] if isinstance(a, dict)]
    sources = [{"title": n.get("title", ""), "url": n.get("url", "")} for n in notes if n.get("url")][:5]
    return {"findings": (message.get("content") or "").strip()[:6000], "sources": sources}, [
        {"type": "lookup", "query": query, "sources": sources}]


# The basics form: plain settings, no interpretation needed. key -> (question, {answer: preference text})
BASICS = {
    "language": ("Story language", None),  # free text, default English
    "pov": ("Point of view", {
        "second": "Narrate in second person for {{user}} (\"you step inside\").",
        "third": "Narrate in third person (\"she steps inside\").",
        "first": "Narrate in first person from {{char}}'s point of view (\"I step inside\")."}),
    "tense": ("Tense", {"present": "Write in present tense.", "past": "Write in past tense."}),
    "length": ("Reply length", {"short": "short", "medium": "medium", "long": "long", "flexible": "flexible"}),
    "control": ("Your character", {  # handled by propose_preset itself (bulba/control.py), not the taste text
        "dont": "dont", "write": "write", "director": "director"}),
    "format": ("Speech and actions", {
        "quotes": "Put speech in double quotes; write actions as plain prose.",
        "asterisks": "Put speech in double quotes and actions in *asterisks*.",
        "any": ""}),
    "panels": ("In-story panels", {
        "on": "When a text message, note, letter, sign or screen appears in the story, show it as a small "
              "self-contained HTML panel with inline styles (for example a phone chat as message bubbles), "
              "then carry on with the prose.",
        "off": ""}),
    "modules": ("Story modules", {k: m["title"] for k, m in experiences.catalog()["modules"].items()
                                   if not m["default"] and not k.startswith("voice_")}),
    "genres": ("Genres", {  # several may be picked (wording after Celia's genre toggles)
        "fluff": "light-hearted warmth, affectionate exchanges and cozy moments",
        "slice_of_life": "the quiet charm of everyday life, routine and small connections",
        "comedy": "humour, banter and absurd or exaggerated situations",
        "romance": "real emotional connection, chances to bond and slowly growing intimacy",
        "heartwarming": "kindness, hope and joy in simple gestures, even through hard times",
        "melancholy": "bittersweet moments where wonder and gentle sorrow sit together",
        "healing": "hurt and comfort: emotional wounds, tender support and trust slowly rebuilt",
        "angst": "emotional tension, hard decisions, heartbreak and painful realisations",
        "tragedy": "devastating turns and heart-rending scenes, delivered rawly",
        "adventure": "journeys, discovery and danger met head-on, with momentum",
        "mystery": "clues, secrets and questions that pay off when the truth comes out",
        "suspense": "rising tension, threats closing in and narrow escapes",
        "horror": "dread, the uncanny and fear that builds slowly rather than shocks",
        "drama": "weighty conflicts between people, with consequences that last",
        "action": "fights, chases and physical stakes written with clear, punchy movement",
        "intrigue": "schemes, alliances and power plays where words are weapons",
        "survival": "scarce resources, harsh conditions and hard choices to stay alive",
        "found_family": "strangers becoming each other's people, with loyalty earned over time",
        "whimsical": "playful wonder, odd logic and fairy-tale charm",
        "psychological": "inner conflict, shaken perceptions and minds under pressure",
        "grimdark": "a harsh, morally grey world where every victory costs something and nobody is clean",
        "dark_romance": "dangerous attraction, obsession and love that isn't safe",
        "smut": "explicit sexual content when the story leads there",
        "dead_dove": "dark, cruel and taboo material, morally complex and unsettling, without softening",
    }),
    "pacing": ("Pacing", {
        "quick": "Keep the story moving: skip or summarise the dull stretches with time skips and head for the "
                 "important scenes and events.",
        "slow": "Slow burn: let things develop in small, earned steps, with quiet everyday moments between the "
                "ones that move the story.",
        "any": ""}),
    # Asked apart from pacing: a slow story can still have characters who act, and a fast one passive ones
    # (Writer's Block V2's separate controls; the Argon research's "pace and autonomy are separate questions")
    "initiative": ("Who moves the story", {
        "react": "Characters respond to what {{user}} says and does; new events come from {{user}}, not from the "
                 "world. Develop the exchange in progress and hand it back.",
        "continue": "Characters keep the current scene alive with their own wants and small moves; bigger events "
                    "and complications wait for {{user}}.",
        "drive": "Characters and the world may start events and complications on their own, as long as {{user}} "
                 "keeps a meaningful choice in what happens next.",
        "any": ""}),
    # Ancient Access 2.2.3: "the card is a floor, not a ceiling", which can fight fandom canon: they choose
    "invention": ("Making things up", {
        "canon": "Keep to what the card and the source material establish. Leave gaps open rather than inventing "
                 "backstory, people or canon details.",
        "plausible": "Keep established card and world facts fixed; small plausible details (a habit, a minor "
                     "person, a place) may be added where nothing is established.",
        "free": "Treat the card as a starting point: invent backstory, people and places freely, without "
                "contradicting anything already established.",
        "any": ""}),
    "interior": ("Inner thoughts", {  # Voyage 6's "reasons left unspoken" vs. a reflective narrator
        "observe": "Inner thoughts: show them only through action, speech and consequences, never state them "
                   "(\"Their relationship came to a halt after his decision.\"); leave motives and feelings for the "
                   "reader to infer.",
        "infer": "Inner thoughts: the narrator may report them briefly in its own words (\"He thought he had "
                 "messed up.\"), never as a character's inner voice. Most feeling still shows through behaviour.",
        "woven": "Inner thoughts: write characters' thoughts directly, in their own words, as an ordinary part of "
                 "the prose (\"I messed up, he thought.\"), with no special marking or formatting. Keep them short "
                 "and selective: motives, doubts, quiet conflicts that behaviour alone can't show. {{user}}'s "
                 "thoughts follow the Your character rules.",
        "enter": "Inner thoughts: write characters' thoughts directly, in their own words, wrapped in "
                 "<thought>...</thought> so the chat shows them apart (\"<thought>I messed up.</thought> he "
                 "thought.\"). Keep them short and selective: motives, doubts, quiet conflicts that behaviour alone "
                 "can't show. {{user}}'s thoughts follow the Your character rules.",
        "any": ""}),
    "voice": ("Narration voice", {  # after Pura's narration voices and Celia's narrative styles
        "hemingway": "Narrate in the manner of Ernest Hemingway: short, plain, loaded sentences; feelings left under the surface.",
        "mccarthy": "Narrate in the manner of Cormac McCarthy: heavy, rhythmic, solemn prose; a harsh, beautiful world.",
        "camus": "Narrate in the manner of Albert Camus: an intimate, mischievous voice with dry amusement and controlled irony.",
        "kafka": "Narrate in the manner of Franz Kafka: dry, bureaucratic irony; the absurd treated as routine.",
        "ligotti": "Narrate in the manner of Thomas Ligotti: chilling metaphysical dread, delivered with quiet relish.",
        "maupassant": "Narrate in the manner of Guy de Maupassant: cruel, clear-eyed realism about pride and fragile dignity.",
        "dickens": "Narrate in the manner of Charles Dickens: a bustling, theatrical world of eccentrics and gentle satire.",
        "ellis": "Narrate in the manner of Bret Easton Ellis: gossipy, cold, hyper-detailed attention to status and things.",
        "anime": "Tell it like an anime: larger-than-life characters, rivalries, familiar character archetypes and big moments.",
        "realism": "Tell it with grounded realism: unexaggerated people and feelings; good and bad happen within reason.",
        "fanfic": "Tell it like a well-loved fanfic: true to the characters' voices, building smartly on canon.",
        "webnovel": "Format it like a web novel: a chapter heading at the top of every reply, web-novel conventions.",
        "any": ""}),
    "author": ("Write like", None),  # free text: an author they love
    "keep_out": ("Keep out", None),  # free text
}
LENGTH_WORDS = {"short": "short (two to four paragraphs)", "medium": "medium (five to eight paragraphs)",
                "long": "long (a full sequence of events)", "flexible": "flexible (brief in talk, fuller in big moments)"}


def tool_show_basics_form(session, args):
    return {"shown": True, "note": "They'll answer with the form; wait."}, [{"type": "form", "form": "basics"}]


def apply_basics(session, answers):
    """Records the form's answers as confirmed preferences; returns the message Penafora reads."""
    answers = answers if isinstance(answers, dict) else {}
    lines = []
    if answers.get("mature") in ("on", "off"):  # no AI: the preset's mature rule, now and for presets made later
        from mainapp import mature
        error = mature.switch(session.user, answers["mature"] == "on", adult_confirmed=answers["mature"] == "on")
        lines.append("Adult scenes: " + (error or ("allowed (the mature-content rule is on in every preset they "
                                                    "get from now on)" if answers["mature"] == "on" else "kept out")))
        if not error:
            tool_record_preference(session, {"wording": "Basics form: adult scenes",
                                             "interpretation": "Adult scenes allowed (18+ confirmed)" if answers["mature"] == "on"
                                             else "Keep it clean: no adult scenes",
                                             "scope": "general", "strength": "firm", "status": "confirmed"})
    for key, (label, options) in BASICS.items():
        if key == "genres":
            picked = [g for g in (answers.get(key) or []) if isinstance(g, str) and g in options][:6]
            if picked:
                text = "Lean the story toward " + "; ".join(options[g] for g in picked) + "."
                lines.append(f"{label}: {text}{IN_BASICS}")
                tool_record_preference(session, {"wording": "Basics form: genres", "interpretation": text,
                                                 "scope": "general", "strength": "firm", "status": "confirmed",
                                                 "key": "basics:genres=" + ",".join(picked)})
                implied = [m for g, m in GENRE_MODULES.items() if g in picked]
                if implied:
                    _record_modules(session, implied, "Basics form: genres")
            continue
        if key == "modules":
            cat = experiences.catalog()["modules"]
            picked = [m for m in (answers.get(key) or []) if isinstance(m, str) and m in options][:12]
            if picked:
                lines.append(f"{label}: " + ", ".join(cat[m]["title"] for m in picked)
                             + " (propose_preset switches these on itself; don't repeat them in taste)")
                _record_modules(session, picked, "Basics form: story modules")
            continue
        raw = str(answers.get(key) or "").strip()[:300]
        if not raw:
            continue
        if key == "author":
            text = f"Write in the style of {raw}: their diction, rhythm and conventions, not their plots."
            lines.append(f"{label}: {text}{IN_BASICS}")
            tool_record_preference(session, {"wording": f"Basics form: write like {raw}", "interpretation": text,
                                             "scope": "general", "strength": "flexible", "status": "confirmed",
                                             "key": f"basics:author={raw}"})
            continue
        if options is None:
            if key == "language" and raw.lower() in ("english", "en"):
                lines.append(f"{label}: English")
                _record_language(session, "English")
                continue
            if key == "language":
                from mainapp import translation
                code = translation.language_code(raw)
                if code:  # written in English, translated for them (profile → Story language), not a preset rule
                    session.user.display_language = code
                    session.user.save(update_fields=["display_language"])
                    lines.append(f"{label}: {translation.LANGUAGES[code]}. Set on their profile: replies are written in "
                                 "English and translated for them, so write no language rule into the preset")
                    _record_language(session, translation.LANGUAGES[code] + " (written in English, translated for them)")
                    continue
            text = (f"Write the whole story in {raw}." if key == "language" else f"Keep out: {raw}.")
            scope = "boundary" if key == "keep_out" else "general"
        elif key == "panels" and raw == "off":
            text = "No in-story panels (letters, notes, phone screens): they said no on the form."
            lines.append(f"{label}: {text}")
            tool_record_preference(session, {"wording": "Basics form: in-story panels", "interpretation": text,
                                             "scope": "general", "strength": "firm", "status": "confirmed"})
            continue
        elif key == "panels" and raw == "on":  # drawn by the app (mainapp/extras.py), not written as HTML
            from mainapp import extras
            extras.set_kinds(session.user, sorted(set(extras.kinds_for(session.user)) | {"documents", "messages"}))
            text = "Letters, notes, signs and phone screens are drawn by the app (story extras, now on)."
            lines.append(f"{label}: {text} Nothing to add to taste.")
            tool_record_preference(session, {"wording": "Basics form: in-story panels", "interpretation": text,
                                             "scope": "general", "strength": "firm", "status": "confirmed"})
            continue
        elif key == "control":
            if raw not in options:
                continue
            from mainapp.bulba import control
            text = control.MODES[raw]
            lines.append(f"{label}: {text} (propose_preset applies this itself, with Pura's wording"
                         + ("; it also switches the chat to the book layout" if raw == "director" else "")
                         + "; don't add it to taste)")
            tool_record_preference(session, {"wording": "Basics form: your character", "interpretation": text,
                                             "scope": "general", "strength": "firm", "status": "confirmed",
                                             "key": f"control:{raw}"})
            continue
        else:
            if raw not in options:
                continue
            text, scope = options[raw], "general"
            if key == "length":
                text = f"Reply length: {LENGTH_WORDS[raw]} (reply_length {raw})."
            if not text:
                lines.append(f"{label}: no preference")
                continue
        if key == "voice" and f"voice_{raw}" in experiences.catalog()["modules"]:
            _record_modules(session, [f"voice_{raw}"], "Basics form: narration voice")
            title = experiences.catalog()["modules"][f"voice_{raw}"]["title"]
            lines.append(f"{label}: the {title} module (propose_preset switches it on itself; not taste)")
            continue
        in_block = key in basics.LINE_KEYS and key != "language"
        lines.append(f"{label}: {text}" + (IN_BASICS if in_block else ""))
        tool_record_preference(session, {"wording": f"Basics form: {label.lower()}", "interpretation": text,
                                         "scope": scope, "strength": "firm", "status": "confirmed",
                                         **({"key": f"basics:{key}={raw}"} if in_block else {})})
    return "Basics form answers (already recorded as preferences):\n" + ("\n".join(lines) if lines else "(left empty)")


def tool_record_preference(session, args):
    pref = {"id": uuid.uuid4().hex[:8], "wording": str(args.get("wording", ""))[:300],
            "interpretation": str(args.get("interpretation", ""))[:300],
            "scope": args.get("scope") if args.get("scope") in ("general", "character", "scene", "boundary") else "general",
            "strength": args.get("strength") if args.get("strength") in ("firm", "flexible") else "flexible",
            "status": args.get("status") if args.get("status") in ("tentative", "confirmed", "rejected") else "tentative"}
    if args.get("key") in ("control:dont", "control:write", "control:director"):  # the basics form, or said later
        pref["key"] = args["key"]
    elif str(args.get("key") or "").startswith(("modules:", "basics:")):  # picked on the basics form
        pref["key"] = str(args["key"])[:400]
    replaced = next((p for p in session.preferences if p["id"] == args.get("replaces")), None)
    if replaced:
        replaced["status"] = "superseded"
    session.preferences.append(pref)
    return {"id": pref["id"]}, [{"type": "preference", "id": pref["id"]}]


def tool_propose_extras(session, args):
    from users.views import _cheap_models
    payload, summary = {}, []
    if isinstance(args.get("memory"), bool) or args.get("memory_every"):
        item = {}
        if isinstance(args.get("memory"), bool):
            item["on"] = args["memory"]
        if args.get("memory_every"):
            item["interval"] = max(1, min(100, int(args["memory_every"])))
        payload["memory"] = item
        summary.append("Story memory: " + ("off (new chats use the manual summary)" if item.get("on") is False else
                       "on" + (f", updated every {item['interval']} messages" if item.get("interval") else "")))
    if args.get("jobs_context") is not None:
        try:
            jobs = int(args["jobs_context"])
        except (TypeError, ValueError):
            jobs = None
        if jobs is not None:
            payload["jobs_context"] = 0 if jobs <= 0 else max(4096, min(2_000_000, jobs))
            summary.append("Background jobs read: " + (f"at most about {payload['jobs_context']:,} tokens per request"
                                                       if payload["jobs_context"] else "as much as the chat's context"))
    if args.get("summary") in ("auto", "manual"):
        every = max(1, min(200, int(args.get("summary_every") or 10)))
        payload["summary"] = {"mode": args["summary"], "interval": every}
        summary.append(f"Story summary: {'every ' + str(every) + ' messages' if args['summary'] == 'auto' else 'only when you ask'}")
    if args.get("trackers") in ("auto", "manual"):
        every = max(1, min(200, int(args.get("trackers_every") or 2)))
        payload["trackers"] = {"mode": args["trackers"], "interval": every}
        summary.append(f"Story trackers: {'every ' + str(every) + ' messages' if args['trackers'] == 'auto' else 'only when you ask'}")
    if isinstance(args.get("sprites"), bool):
        payload["sprites"] = args["sprites"]
        summary.append("Character pictures that match the mood: " + ("on" if args["sprites"] else "off"))
    if isinstance(args.get("story_extras"), list):
        from mainapp import extras
        kinds = [k for k in extras.KINDS if k in args["story_extras"]]
        payload["story_extras"] = kinds
        summary.append("Story extras: " + (", ".join(extras.KINDS[k].lower() for k in kinds) or "off"))
    if isinstance(args.get("ideas"), bool):
        payload["ideas"] = args["ideas"]
        summary.append("Penafora's ideas button in chats: " + ("on" if args["ideas"] else "off"))
    if isinstance(args.get("watch"), bool):
        payload["watch"] = args["watch"]
        summary.append("Penafora Watch: " + ("on" if args["watch"] else "off"))
    if args.get("game") in ("off", "dice", "full"):
        from mainapp import game
        payload["game"] = args["game"]
        summary.append("Dice and inventory: " + game.MODE_LABELS[args["game"]].lower())
    if args.get("thinking") in ("default", "off", "light", "full"):
        from mainapp import samplers
        _, chat_model = ai_client.resolve(session.user, "chat")
        levels = {o["id"]: o for o in samplers.thinking_options(chat_model)}
        if args["thinking"] not in levels:
            return {"error": f"The chat model can't think at that level; it can do: {', '.join(levels)}."}, []
        payload["thinking"] = args["thinking"]
        o = levels[args["thinking"]]
        summary.append(f"Thinking before story replies: {o['label'].lower()} ({o['help']})")
    if args.get("background_thinking") in ("light", "model"):
        payload["background_thinking"] = args["background_thinking"]
        summary.append("Thinking for background jobs: " + ("light (faster, cheaper)" if args["background_thinking"] == "light"
                                                            else "the model's own default"))
    bg = args.get("background")
    cheap = {m["id"]: m["name"] for m in _cheap_models()}
    if bg == "chat" or bg in cheap:
        payload["background"] = bg
        summary.append("Background jobs: " + ("your chat model" if bg == "chat" else cheap[bg]))
    if not payload:
        return {"error": "Nothing to propose."}, []
    p = _proposal(session, "extras", "Extras", summary, payload)
    return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]


LENGTHS = {"short": "Keep replies short: two to four paragraphs.",
           "medium": "Keep replies to about five to eight paragraphs.",
           "long": "Longer replies are welcome: a full sequence of events when the moment allows.",
           "flexible": "Let the scene set the length: brief in conversation, fuller for big moments."}


GENRE_MODULES = {"smut": "explicit_intimacy", "dead_dove": "dark_themes"}  # genre picks that come with a module


def _record_language(session, name):
    tool_record_preference(session, {"wording": "Basics form: story language", "interpretation": f"Story language: {name}",
                                     "scope": "general", "strength": "firm", "status": "confirmed"})


# The setup form's answers, set apart in the prompt so later steps confirm them instead of asking again
SETTLED_RULES = (
    "These were answered on the setup form. Never ask about them again as if they were new, and never offer them "
    "again as open choices (genre, pacing, who writes their character, adult scenes, language, story extras). "
    "When a step touches one, name the choice and confirm it in one short offer_choices question, e.g. \"You chose "
    "slice of life on the form. Should this character's story be slice of life too?\" (\"Yes\", \"Something else "
    "for this one\"). Use them as the starting point for the character, the persona and the story step.")


def settled_section(session):
    """What the setup form settled, as a prompt section (empty if they never filled it in)."""
    seen, lines = set(), []
    for p in reversed(session.preferences):
        wording = str(p.get("wording") or "")
        if not wording.startswith("Basics form") or p.get("status") in ("rejected", "superseded"):
            continue
        if wording in seen:
            continue  # the latest answer wins
        seen.add(wording)
        lines.append(f"- {wording[len('Basics form: '):] or 'form'}: {p.get('interpretation')}")
    if not lines:
        return ""
    return "## What the setup form settled\n" + SETTLED_RULES + "\n" + "\n".join(reversed(lines))


def _record_modules(session, keys, wording):
    cat = experiences.catalog()["modules"]
    tool_record_preference(session, {"wording": wording, "key": "modules:" + ",".join(keys),
                                     "interpretation": "Switch on: " + ", ".join(cat[k]["title"] for k in keys),
                                     "scope": "general", "strength": "firm", "status": "confirmed"})


IN_BASICS = " (propose_preset writes this into the Basics block itself; don't repeat it in taste)"


def form_basics(session):
    """The basics form's answers that become Basics lines ({"pov": "third", "genres": [...]}), latest wins."""
    out = {}
    for p in session.preferences:
        key = str(p.get("key") or "")
        if p.get("status") != "confirmed" or not key.startswith("basics:") or "=" not in key:
            continue
        name, value = key[7:].split("=", 1)
        if name in basics.LINE_KEYS:
            out[name] = [g for g in value.split(",") if g] if name == "genres" else value
    return out


def form_modules(session):
    """Module block names the basics form asked for (modules, a voice, genres that imply one), for a new preset."""
    cat = experiences.catalog()["modules"]
    titles = []
    for p in session.preferences:
        if p.get("status") != "confirmed":
            continue
        key = str(p.get("key") or "")
        if key.startswith("modules:"):
            titles += [cat[k]["title"] for k in key[8:].split(",") if k in cat]
    return list(dict.fromkeys(titles))


def tool_propose_preset(session, args):
    starter = _starter_for(session, args.get("starter"))
    if starter is None:
        return {"error": "No starter for this model."}, []
    taste = str(args.get("taste", "")).strip()
    reply_length = args.get("reply_length") if args.get("reply_length") in LENGTHS else ""
    rewrite = {}
    originals = {b["name"]: b["content"] for b in starter["preset"]["blocks"] if b.get("kind") == "prompt"}
    for section, text in (args.get("rewrite") or {}).items():
        text = str(text or "").strip()
        if section not in REWRITABLE or not text or text == originals.get(section):
            continue
        # A rewrite must keep the placeholders the starter relies on
        missing = [m for m in ("{{char}}", "{{user}}") if m in originals.get(section, "") and m not in text]
        if missing:
            return {"error": f"Your {section} rewrite dropped {', '.join(missing)}; keep them."}, []
        rewrite[section] = text[:6000]
    control_pref = next((p for p in reversed(session.preferences)
                         if str(p.get("key", "")).startswith("control:") and p["status"] == "confirmed"), None)
    control_mode = control_pref["key"].split(":", 1)[1] if control_pref else "dont"
    switch_off = [str(n).strip() for n in (args.get("switch_off") or [])][:10]
    switch_on = [str(n).strip() for n in (args.get("switch_on") or [])][:10]
    if (starter["preset"].get("extras") or {}).get("original_experience"):  # what the basics form asked for, too
        asked_voice = any(n.startswith("Voice:") for n in switch_on)
        switch_on += [n for n in form_modules(session) if n not in switch_on and n not in (args.get("switch_off") or [])
                      and not (asked_voice and n.startswith("Voice:"))]
    voices = [n for n in switch_on if n.startswith("Voice:")]
    if len(voices) > 1:
        return {"error": "One narration voice at a time."}, []
    missing = [n for n in switch_off + switch_on if n not in originals]
    if missing:
        return {"error": f"The starter has no block called: {', '.join(missing)}."}, []
    borrow = [str(n).strip() for n in (args.get("borrow") or [])][:6]
    unknown = [n for n in borrow if library.get(n) is None]
    if unknown:
        return {"error": f"Not in the library: {', '.join(unknown)}. Use the exact names from find_practice."}, []
    unfilled = [n for n in borrow if library.needs_filling(library.get(n))]
    if unfilled:
        return {"error": f"{', '.join(unfilled)} has [bracketed] parts: fill them in and put it in taste instead."}, []
    extensions = args.get("extensions") or []
    if not isinstance(extensions, list) or any(not isinstance(e, str) or e not in experiences.catalog()["extensions"] for e in extensions):
        return {"error": "Unknown experience extension."}, []
    profile = target_profile(session) or {}
    name = str(args.get("name") or f"My setup · {profile.get('name', '')}").strip()[:120]
    summary = [f"Built on the {starter['title']} starter for {profile.get('name', '')}"]
    if rewrite:
        summary.append("Adjusted from the starter: " + " and ".join(rewrite) + " section")
    if control_mode != "dont":
        from mainapp.bulba import control
        summary += ["Your character:", f"  {control.MODES[control_mode]}"
                    + (" (and the book layout: replies as chapters)" if control_mode == "director" else "")]
    if switch_on:
        summary += ["Switched on:", *[f"  {n}" for n in switch_on]]
    if switch_off:
        summary += ["Switched off:", *[f"  {n}" for n in switch_off]]
    if borrow:
        summary += ["Library blocks added:", *[f"  {n}" for n in borrow]]
    summary += ["Your taste:", *[f"  {line}" for line in taste.splitlines() if line.strip()]]
    if reply_length:
        summary += ["Reply length:", f"  {LENGTHS[reply_length]}"]
    picked = form_basics(session)  # the basics form's fixed lines, as Quick setup writes them
    shown = [basics.line_for(k, v) for k, v in picked.items()]
    if any(shown):
        summary += ["Basics:", *[f"  {cards.fill_names(l, 'the character', cards.user_name(session.user))}"
                                 for l in shown if l]]
    p = _proposal(session, "preset", f"Preset: {name}", summary,
                  {"starter": starter["id"], "name": name, "taste": taste, "rewrite": rewrite,
                   "reply_length": reply_length, "borrow": borrow, "switch_off": switch_off, "switch_on": switch_on,
                   "control": control_mode, "extensions": extensions, "basics": picked})
    return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]


def tool_propose_persona(session, args):
    from mainapp import card_sections
    name = str(args.get("name", "")).strip()[:100]
    desc = (card_sections.compose_persona(args.get("sections")) if isinstance(args.get("sections"), dict) else "") \
        or str(args.get("description", "")).strip()[:8000]
    if not name or not desc:
        return {"error": "Need a name and the persona (sections, or a description)."}, []
    if args.get("scope") == "chat":  # 🎭 just this chat (Penafora opened from a chat page)
        if not session.chat_id:
            return {"error": "There's no chat open here: use scope \"story\" or \"account\"."}, []
        p = _proposal(session, "persona", f"You in this chat: {name}", [desc, "Only in this chat; your usual persona stays as it is."],
                      {"name": name, "description": desc, "chat_id": session.chat_id})
        return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]
    story = args.get("scope") == "story"
    character = None
    if story:  # 🎭 just for this story: the character Penafora is working on
        from mainapp.bulba import lore
        character = lore.target_character(session)
        if character is None:
            return {"error": "No character to tie it to yet: make or pick the character first, or use scope \"account\"."}, []
    p = _proposal(session, "persona", f"You in {character.name}'s story: {name}" if story else f"You: {name}",
                  [desc, f"Only in chats with {character.name}; your usual persona stays as it is." if story
                   else "Your usual persona, for every story."],
                  {"name": name, "description": desc, **({"character_id": character.id} if story else {})})
    return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]


def tool_propose_character(session, args):
    from mainapp import card_sections
    name = str(args.get("name", "")).strip()[:100]
    raw_people = (args.get("sections") or {}).get("people") if isinstance(args.get("sections"), dict) else None
    missing = [str(p.get("name") or "?") for p in raw_people or [] if isinstance(p, dict)
               and not (isinstance(p.get("temperament"), dict) and p["temperament"].get("route") and p["temperament"].get("pace"))]
    if not isinstance(args.get("direction"), (dict, str)):
        return {"error": "Set the story's direction before proposing the card (direction: main, and an optional "
                         "second; flexible if they want none). Ask them if you can't tell: romance, adventure, "
                         "mystery, slice of life…"}, []
    if missing and (args.get("sections") or {}).get("kind") != "simulation":
        return {"error": "Set each person's temperament before proposing the card (pace, route, start, and the "
                         "starting feelings toward {{user}} as matrix when the story has a history): it's where the "
                         "relationship and story memory start. Missing for: " + ", ".join(missing[:6]) + "."}, []
    sections = card_sections.clean(args.get("sections")) if isinstance(args.get("sections"), dict) else None
    if sections and sections["people"] and not sections["people"][0]["name"] and sections["kind"] != "simulation":
        sections["people"][0]["name"] = name
    if sections and not card_sections.compose(sections):
        sections = None
    if not name or not (sections or str(args.get("description", "")).strip()):
        return {"error": "Need a name and the card (sections, or a description)."}, []
    payload = {k: str(args.get(k, "")).strip()[:40000]
               for k in ("description", "scenario", "greeting", "personality", "example_dialogue")}
    if sections:
        payload["description"] = card_sections.compose(sections)
    from mainapp.bulba import card_check
    sent_back = card_check.review(session, name, payload["description"], sections)  # no appearance, or types
    if sent_back:
        return {"error": sent_back}, []
    from mainapp.bulba import polish
    payload = polish.clean_written(session.user, payload)  # the known AI habits out of the draft (the greeting most)
    payload["name"] = name
    payload["second_name"] = str(args.get("second_name") or "").strip()[:100]
    source = variants.find(session.user, args.get("based_on")) if args.get("based_on") else None
    if args.get("based_on") and source is None:
        return {"error": f"No character called “{args.get('based_on')}” to base it on.",
                "characters": variants._names(session.user)}, []
    payload["direction"] = story_direction.normalize(args.get("direction"))
    if source is not None:
        payload["based_on_id"] = source.id
        payload["bring"] = [b for b in args.get("bring") or [] if b in variants.BRING]
    if sections:
        payload["sections"] = sections
        others = [p["name"] for p in sections["people"][1:] if p["name"]]
        if sections["kind"] == "ensemble" and others and not payload["second_name"]:
            payload["second_name"] = others[0]
    if sections and sections["kind"] != "character":
        who = [p["name"] for p in sections["people"] if p["name"]]
        lead = (["A world that makes its own people as the story goes"] if sections["kind"] == "simulation"
                else [f"{len(who)} people in one card: {', '.join(who)}"])
    else:
        lead = [f"Two characters in one card: {name} and {payload['second_name']}"] if payload["second_name"] else []
    lead = lead + [f"Story direction: {story_direction.label_of(payload['direction'])}"]
    summary = lead + ["Description (made from sections):" if sections else "Description:", payload["description"]]
    if payload["personality"]:
        summary += ["In short:", payload["personality"]]
    if payload["scenario"]:
        summary += ["Scenario:", payload["scenario"]]
    summary += ["First message:", payload["greeting"]]
    if payload["example_dialogue"]:
        summary += ["Example dialogue:", payload["example_dialogue"]]
    if source is not None:  # 🪞 a variant: say what comes along, and that the original stays
        brought = [variants.BRING[b] for b in payload["bring"]]
        summary = [f"A new character based on {source.name} (who stays as they are)."
                   + (" Copied over on Apply: " + "; ".join(brought) + "." if brought else "")] + summary
    p = _proposal(session, "character", f"Character: {name}", summary, payload)
    return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]


HANDLERS = {
    "get_current_setup": tool_get_current_setup, "get_starter": tool_get_starter, "look_up": tool_look_up,
    "show_basics_form": tool_show_basics_form, "set_stage": tool_set_stage, "offer_choices": tool_offer_choices,
    "write_samples": tool_write_samples, "record_preference": tool_record_preference,
    "propose_extras": tool_propose_extras, "propose_preset": tool_propose_preset,
    "propose_persona": tool_propose_persona, "propose_character": tool_propose_character,
    **library.HANDLERS, **cardsearch.HANDLERS, **lore.HANDLERS, **tune.HANDLERS, **variants.HANDLERS, **control.HANDLERS, **rules.HANDLERS,
    "propose_card_edit": doctor.tool_propose_card_edit,
    "clean_card_writing": doctor.tool_clean_card_writing,
    **analyst.HANDLERS,
    "offer_preset_upload": lambda session, args: ({"status": "upload box shown; they'll send the file or answer"},
                                                  [{"type": "preset_upload"}]),
    "read_block": doctor.tool_read_block, "propose_preset_edit": doctor.tool_propose_preset_edit,
    **__import__("mainapp.bulba.shelf", fromlist=["HANDLERS"]).HANDLERS,
    "propose_basics": doctor.tool_propose_basics,
}


# ---------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------

def set_activity(session, text):
    """What the page shows while a turn runs ("Writing sample A with MiMo..."). Saved at once, on its own."""
    from mainapp.models import BulbaSession
    if session.pk:
        BulbaSession.objects.filter(pk=session.pk).update(activity=str(text or "")[:200])


def _check_budget(session):
    if session.spent >= session.budget:
        raise BudgetReached(f"This session reached its ${session.budget:.2f} limit.")


HISTORY_CHARS = 120_000   # and at most this much text of it (long Ukrainian sessions, card texts in tool results)
TOOL_CLIP = 6000          # a tool result's text kept in the history (the newest round keeps it whole)


def _clean_calls(calls):
    """Tool calls as providers check them: an id, type "function", a name, and arguments that are a JSON object
    (a model's broken or cut-off arguments, kept in the history, would get every later request refused)."""
    out = []
    for i, c in enumerate(calls or []):
        if not isinstance(c, dict):
            continue
        fn = c.get("function") if isinstance(c.get("function"), dict) else {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except (ValueError, TypeError):
            args = None
        out.append({"id": str(c.get("id") or f"call_{i}"), "type": "function",
                    "function": {"name": str(fn.get("name") or "unknown"),
                                 "arguments": json.dumps(args if isinstance(args, dict) else {}, ensure_ascii=False)}})
    return out


def _tidy(messages):
    """Penafora's history in a shape every provider takes: no two user messages in a row (a message sent again after
    failed turns), no empty assistant turns, no tool result without the call it answers."""
    out, open_calls = [], set()
    for m in messages:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role == "assistant":
            if not str(m.get("content") or "").strip() and not m.get("tool_calls"):
                continue
            if m.get("tool_calls"):
                m = {**m, "tool_calls": _clean_calls(m["tool_calls"])}
            open_calls = {c.get("id") for c in m.get("tool_calls") or []}
            out.append(m)
        elif role == "tool":
            if m.get("tool_call_id") in open_calls:
                out.append(m)
        elif role == "user":
            if out and out[-1].get("role") == "user" and isinstance(out[-1].get("content"), str) \
                    and isinstance(m.get("content"), str):
                out[-1] = {**out[-1], "content": out[-1]["content"] + "\n\n" + m["content"]}
            else:
                out.append(m)
            open_calls = set()
        else:
            out.append(m)
    return out


def _trimmed(messages, limit=None, chars=None, clip=None):
    """The recent conversation, starting at a user message so tool calls and results stay paired: at most `limit`
    messages and about `chars` of text, older tool results clipped to `clip` characters."""
    limit, chars = limit or HISTORY_LIMIT, chars or HISTORY_CHARS
    tail = list(messages[-limit:])
    if clip:
        last_user = max((i for i, m in enumerate(tail) if m.get("role") == "user"), default=0)
        tail = [{**m, "content": m["content"][:clip] + " …(cut)"}
                if m.get("role") == "tool" and i < last_user and len(str(m.get("content") or "")) > clip else m
                for i, m in enumerate(tail)]
    while len(tail) > 2 and sum(len(str(m.get("content") or "")) for m in tail) > chars:
        tail = tail[1:]
    first_user = next((i for i, m in enumerate(tail) if m.get("role") == "user"), 0)
    return _tidy(tail[first_user:])


# A provider that turns the request itself away ("Invalid request parameters", too long for its window): once
# more with a short, plain history before the error reaches them
REJECTED = re.compile(r"\(400\)|\(413\)|invalid request|context length|too long|maximum context|token limit", re.I)


def opening(session):
    """Penafora's first message (canned, so starting costs nothing): the full setup or the fast route."""
    name = shown_name(target_profile(session))
    text = (f"Hi. I'm Penafora. Yes, a quill. You picked {name}, which is a choice.\n\n"
            "Two ways to do this:\n\n"
            "**Full setup** (about twenty minutes): I find out how you like stories told, show you samples written by "
            "your own model, and build everything around that.\n\n"
            f"**Quick setup** (a few minutes): a short form. Pick a ready writing style for {name}, say who you "
            "are in the story, pick or import your character. Every part has a 🪶 button if you'd rather I did it.\n\n"
            "In the full setup you can skip any step (press **Skip** in the panel, or just tell me), or switch to "
            "the quick setup halfway. Just know that every step you skip is one less thing tuned to you.")
    choices = [{"label": "Full setup", "route": "full"}, {"label": "Quick setup: a short form", "route": "fast"}]
    session.messages = [{"role": "assistant", "content": text}]
    session.events = [{"type": "bulba", "text": text, "choices": choices}]


FAST_FEELS = starters.READY_FEELS


def _canned(session, picked, text, choices=None, extra_events=(), after=()):
    """A step that needs no AI: what they picked, then Penafora's prepared answer (kept in its history too)."""
    session.messages += [{"role": "user", "content": f"[{picked}]"}, {"role": "assistant", "content": text}]
    bulba = {"type": "bulba", "text": text, **({"choices": choices} if choices else {})}
    events = [{"type": "action", "text": picked}, *extra_events, bulba, *after]
    session.events.extend(events)
    return events


def take_route(session, route):
    """The opening's two ways in (no AI needed): "full", "fast", then "fast:<starter id>". Returns page events."""
    from mainapp.bulba import actions
    profile = target_profile(session) or {}
    feels = {k: v for k, v in (profile.get("starters") or {}).items() if k in FAST_FEELS}
    if route == "full":
        return _canned(session, "Full setup",
                       "Good. Boring bits first, all in one go: how much of the chat your model remembers (the "
                       "slider shows roughly what a message costs at that size), summaries, trackers and the rest. "
                       "Change anything later on the Extras page.", after=[extras_form_event(session, "setup")])
    if route == "fast":
        choices = []
        for feel in FAST_FEELS:
            s = starters.get(feels.get(feel, ""))
            if s:
                choices.append({"label": starters.EXPERIENCES[feel]["label"], "hint": s.get("tagline", ""),
                                "route": f"fast:{s['id']}"})
        if not choices:
            raise ValueError("There's no ready setup for this model yet. Try the full setup.")
        return _canned(session, "Fast route",
                       "Pick the feel. You can change it any time on the Presets page, or ask me in a chat.", choices)
    starter_id = route.partition(":")[2]
    # Honor old saved quick-setup links without offering legacy categories to new users.
    for key in ("back_and_forth", "rich_scene", "director"):
        if profile.get("starters", {}).get(key) == starter_id:
            feels[key] = starter_id
    feel = next((k for k, v in feels.items() if v == starter_id), None)
    s = starters.get(starter_id) if route.startswith("fast:") and feel else None
    if s is None:
        raise ValueError("No such ready setup.")
    name = f"{s['title']} · {profile.get('name', '')}"
    p = _proposal(session, "preset", f"Preset: {name}", [f"The ready {s['title']} setup for {profile.get('name', '')}"],
                  {"starter": s["id"], "name": name, "taste": "", "rewrite": {}, "reply_length": "", "borrow": [],
                   "switch_on": form_modules(session), "switch_off": [], "control": "director" if feel == "director" else next((p["key"].split(":", 1)[1] for p in session.preferences
                                    if p.get("key", "").startswith("control:") and p.get("status") == "confirmed"), "dont")})
    note = actions.apply(session, p["id"])
    p["status"] = "applied"
    session.stage = "character"
    return _canned(session, f"Fast route: {starters.EXPERIENCES[feel]['label']}",
                   f"Done: {note}\n\nThree quick things and you're chatting. First, how much of the chat your model "
                   "remembers: more remembers more and costs more, and the slider shows roughly what a message costs.",
                   extra_events=[{"type": "proposal", "id": p["id"]}, {"type": "stage", "stage": "character"}],
                   after=[extras_form_event(session, "memory")])


PERSONA_CHOICES = [{"label": "Keep me light: just a name"}, {"label": "Someone who lives in that world"},
                   {"label": "You make someone up"}, {"label": "Skip for now"}]
CHARACTER_CHOICES = [{"label": "I have a card to import"}, {"label": "One from a game, book or show"},
                     {"label": "Let's make someone new"}]


def after_memory_form(session, shown):
    """The Fast route's memory form is sent: on to the character (no AI needed); who they are comes after."""
    return _canned(session, "Sent: chat memory", "Saved. Next, who do you want to talk to?", CHARACTER_CHOICES,
                   extra_events=shown)


# ---------------------------------------------------------------------------
# The extras in one form (setup: the app's extras; story: dice, story extras, ideas)
# ---------------------------------------------------------------------------

SETUP_FORM_KEYS = ("memory", "summary", "trackers", "sprites", "watch", "fix_model", "background")
STORY_FORM_KEYS = ("game", "story_extras", "ideas")


# Not offered as tracker chips in the story form: Milestones and Scrapbook come with their story extras
FORM_HIDDEN_TRACKERS = {"custom", "milestones", "scrapbook"}


def extras_form_event(session, part, suggest=None, why=""):
    """The form's page event, filled with what's set now (or, for the story part, Penafora's suggestions)."""
    from users.views import _extras_state
    from mainapp import extras as extras_mod
    state = _extras_state(session.user)
    values = {k: state.get(k) for k in (SETUP_FORM_KEYS if part == "setup" else () if part == "memory" else STORY_FORM_KEYS)}
    for k, v in (suggest or {}).items():
        if k in values and v is not None:
            values[k] = v
    event = {"type": "extras_form", "part": part, "values": values, "why": str(why or "")[:300]}
    if part in ("setup", "memory"):
        event.update(memory_and_prices(session.user, state))
        values["chat_context"] = event["window"]["value"]
    if part == "memory":
        return event
    if part == "setup":
        event["has_voice_key"] = state["has_eleven_key"]
        event["cheap_models"] = ([{"id": m["id"], "name": m["name"]} for m in state["cheap_models"]]
                                 if state["openrouter"] else [])
    else:
        event["kinds"] = [{"id": k, "label": label} for k, label in extras_mod.KINDS.items()]
        from mainapp import trackers as tracker_mod
        from mainapp.bulba import lore
        character = lore.target_character(session)
        if character:  # its trackers, pre-ticked with Penafora's picks (or what it has now)
            config = tracker_mod.normalize_config(character.tracker_config)
            on_now = [t for t, c in config["trackers"].items() if c["on"] and t != "custom"]
            picks = [t for t in (suggest or {}).get("trackers") or [] if t in config["trackers"] and t != "custom"]
            event["character"] = character.name
            event["trackers"] = [{"id": t["id"], "label": t["label"], "icon": t["icon"], "help": t["help"]}
                                 for t in tracker_mod.TRACKERS if t["id"] not in FORM_HIDDEN_TRACKERS]
            values["trackers"] = [t for t in picks or on_now if t not in FORM_HIDDEN_TRACKERS]
    if part == "story" and "ideas" not in (suggest or {}):
        values["ideas"] = True  # on unless Penafora (or they) said otherwise
    return event


def chat_window(user):
    """(the chat's context size now, the chat model's whole window, the chat model id)."""
    from mainapp import samplers as sampler_mod
    try:
        _, model = ai_client.resolve(user, "chat")
    except ai_client.NoConnection:
        model = ""
    limit = ((model_profiles.for_model(model) or {}).get("limits") or {}).get("context") or 1_000_000
    ctx = sampler_mod.for_user(user).get("context_size", {})
    now = ai_client.get_task_setting(user, "chat").context or (ctx.get("value") if ctx.get("on") else None)
    return min(now or sampler_mod.DEFAULT_WINDOW, limit), limit, model


def memory_and_prices(user, state):
    """The setup form's chat memory slider and the prices its cost estimates use (OpenRouter's list; none
    when it can't be read or they use another provider)."""
    from mainapp import pricing
    value, limit, model = chat_window(user)
    price = lambda m: list(pricing.per_token(m)) if state["openrouter"] and pricing.per_token(m) else None
    return {"window": {"value": value, "max": limit, "model": state["chat_model"]},
            "prices": {"chat": price(model), "bg": {m["id"]: price(m["openrouter"]) for m in state["cheap_models"]}}}


def form_payload(part, answers):
    """Their answers as a propose_extras payload, and the lines the proposal card shows."""
    answers = answers if isinstance(answers, dict) else {}
    payload, summary = {}, []
    if part in ("setup", "memory"):
        try:
            context = int(answers.get("chat_context") or 0)
        except (TypeError, ValueError):
            context = 0
        if context:
            payload["chat_context"] = max(4096, min(2_000_000, context))
            summary.append(f"Chat memory: about {payload['chat_context']:,} tokens")
    if part == "memory":
        return payload, summary
    if part == "setup":
        for task, label in (("summary", "Story summary"), ("trackers", "Trackers")):
            item = answers.get(task) if isinstance(answers.get(task), dict) else {}
            if item.get("mode") in ("auto", "manual"):
                try:
                    every = max(1, min(200, int(item.get("interval") or (10 if task == "summary" else 2))))
                except (TypeError, ValueError):
                    every = 10 if task == "summary" else 2
                payload[task] = {"mode": item["mode"], "interval": every}
                summary.append(f"{label}: " + (f"every {every} messages" if item["mode"] == "auto" else "only when you ask"))
        item = answers.get("memory") if isinstance(answers.get("memory"), dict) else {}
        if isinstance(item.get("on"), bool):
            try:
                every = max(1, min(100, int(item.get("interval") or 4)))
            except (TypeError, ValueError):
                every = 4
            payload["memory"] = {"on": item["on"], "interval": every}
            summary.append("Story memory: " + (f"on for new chats, updated every {every} messages" if item["on"]
                                               else "off (new chats use the story summary)"))
        for key, label in (("sprites", "Character pictures that change with the mood"), ("watch", "Penafora Watch")):
            if isinstance(answers.get(key), bool):
                payload[key] = answers[key]
                summary.append(f"{label}: {'on' if answers[key] else 'off'}")
        if answers.get("fix_model") in ("bulba", "chat"):
            payload["fix_model"] = answers["fix_model"]
            summary.append("Fixing habits you approve: " + ("your chat model" if answers["fix_model"] == "chat"
                                                             else "Penafora's model (cheaper)"))
        if isinstance(answers.get("background"), str) and answers["background"]:
            payload["background"] = answers["background"][:64]
            summary.append("Background jobs: " + ("your chat model" if answers["background"] == "chat" else answers["background"]))
    else:
        from mainapp import extras as extras_mod
        if answers.get("game") in ("off", "dice", "full"):
            payload["game"] = answers["game"]
            summary.append("Dice: " + {"off": "off", "dice": "dice only", "full": "dice, inventory and conditions"}[answers["game"]])
        if isinstance(answers.get("story_extras"), list):
            payload["story_extras"] = [k for k in answers["story_extras"] if k in extras_mod.KINDS]
            summary.append("Story extras: " + (", ".join(extras_mod.KINDS[k].lower() for k in payload["story_extras"]) or "none"))
        if isinstance(answers.get("ideas"), bool):
            payload["ideas"] = answers["ideas"]
            summary.append(f"Penafora's ideas button: {'on' if answers['ideas'] else 'off'}")
    return payload, summary


def form_trackers(session, answers):
    """The story form's tracker chips as an applied-on-send trackers proposal: (proposal id, summary lines),
    or None when the form had no trackers row or nothing changes."""
    picked = answers.get("trackers")
    character = lore.target_character(session)
    if not isinstance(picked, list) or character is None:
        return None
    from mainapp import trackers as tracker_mod
    config = tracker_mod.normalize_config(character.tracker_config)
    picked = [t for t in picked if t in config["trackers"] and t not in FORM_HIDDEN_TRACKERS]
    on_now = [t for t, c in config["trackers"].items() if c["on"] and t not in FORM_HIDDEN_TRACKERS]
    turn_on, turn_off = [t for t in picked if t not in on_now], [t for t in on_now if t not in picked]
    if not (turn_on or turn_off):
        return None
    result, _ = tune.tool_propose_trackers(session, {"turn_on": turn_on, "turn_off": turn_off,
                                                     "why": "Picked in the story extras form."})
    p = next(x for x in session.proposals if x["id"] == result["proposal"])
    return p["id"], [line for line in p["summary"] if line not in ("Why:", "Picked in the story extras form.")]


def tool_show_extras_form(session, args):
    suggest = {k: args.get(k) for k in (*STORY_FORM_KEYS, "trackers") if k in args}
    return ({"shown": True, "note": "They'll answer with the form; their answers are applied directly. Wait."},
            [extras_form_event(session, "story", suggest, args.get("why"))])


HANDLERS["show_extras_form"] = tool_show_extras_form


def skip_stage(session):
    """The Skip button: on to the next stage. Returns (the skipped stage, the page event)."""
    i = STAGES.index(session.stage) if session.stage in STAGES else 0
    if session.stage == "done":
        raise ValueError("Nothing left to skip.")
    skipped, session.stage = session.stage, STAGES[i + 1]
    return skipped, {"type": "stage", "stage": session.stage}


# Tools after which Penafora waits for the user (see instructions.md, "Tools, briefly")
TURN_ENDING = {"offer_choices", "write_samples", "show_basics_form", "show_extras_form", "retry_reply",
               "propose_preset_edit", "propose_card_edit", "propose_lorebook", "propose_lore_edit", "propose_theme", "propose_control", "offer_card_upload", "propose_extras", "propose_preset", "propose_persona", "propose_character",
               "polish_message", "fix_automatically", "propose_memory_edit", "propose_text_rules",
               *tune.TURN_ENDING, *variants.TURN_ENDING, "propose_texting_lore", "propose_texting_profile", "propose_texting_chat", "propose_texting_look",
               "retry_texting_reply"}


# What a provider's content filter sends back instead of Penafora's answer. The app first retries on a backup model
# (ai_client.BULBA_FALLBACK); this is for when both refuse: a way forward instead of the filter's words
MODERATION = ai_client.MODERATION


def refused(session):
    if session.mode == "chat":
        return ("My models' safety filters blocked that one (it isn't me being prudish, it's the providers). For "
                "adult scenes there's a switch that needs no AI: open the pen menu (✏️, bottom left) → the "
                "**⚙ This chat** tab → **🔞 Mature content** → *Allow adult scenes*. It switches your preset's "
                "mature-content rule on and adds a reminder before each reply. For anything else, try saying it "
                "another way.")
    return ("My models' safety filters blocked that step (the providers', not mine). Try saying it a bit "
            "differently, or press **Skip this step** above and fill that part in yourself later (characters and "
            "your persona can be edited any time). Adult content in the chat itself is a switch: once you're in a "
            "chat, pen menu (✏️) → **⚙ This chat** → **🔞 Mature content**.")


def failed_tail(session):
    """The index of their last message when nothing but errors came after it (a turn that failed), else None."""
    idx = next((i for i in range(len(session.events) - 1, -1, -1) if session.events[i].get("type") == "user"), None)
    if idx is None or idx == len(session.events) - 1:
        return None
    return idx if all(e.get("type") == "error" for e in session.events[idx + 1:]) else None



def _cut_to_last_user(session, keep_it):
    """Penafora's conversation back to their last message (kept, or removed too)."""
    i = next((i for i in range(len(session.messages) - 1, -1, -1) if session.messages[i].get("role") == "user"), None)
    if i is not None:
        session.messages = session.messages[:i + 1] if keep_it else session.messages[:i]


def stopped_on_error(session):
    """The turn ended on an error (a rate limit, a dropped provider), whatever came before it in that turn."""
    return bool(session.events) and session.events[-1].get("type") == "error"


CARRY_ON = "[The last request failed on the provider's side (not your fault). Carry on from where you stopped.]"


def retry_failed(session):
    """Their last message again, after a turn that failed (no second copy of it); or, when the turn failed midway
    (after a proposal, a tool, an Apply), Penafora carries on from there. Returns the new events."""
    idx = failed_tail(session)
    if idx is not None:
        del session.events[idx + 1:]
        _cut_to_last_user(session, keep_it=True)
        return run_turn(session, "")
    if not stopped_on_error(session):
        raise ValueError("There's nothing to try again.")
    while session.events and session.events[-1].get("type") == "error":
        session.events.pop()
    last = session.messages[-1] if session.messages else None
    if last and last.get("role") == "assistant" and not last.get("tool_calls"):
        session.messages.append({"role": "user", "content": CARRY_ON})  # never end on Penafora's own words
    return run_turn(session, "")


def remove_failed(session):
    """Their last message and the error after it, gone (Penafora never answered it)."""
    idx = failed_tail(session)
    if idx is None:
        raise ValueError("Only a message Penafora couldn't answer can be removed.")
    del session.events[idx:]
    _cut_to_last_user(session, keep_it=False)


# Penafora said "press Apply" without making the card (the model only wrote about it): one more round to make it
APPLY_WORDS = re.compile(r"\bApply\b|«Застосувати»|\bЗастосувати\b")  # the button's name, not the verb
NO_CARD_NOTE = ("[App note, not from them: you told them to press Apply, but no card with an Apply button was made "
                "this turn and none is waiting on the page. Make the proposal now with its tool (one card), or, if "
                "you meant something else, say so in one line.]")


def promised_apply(session, content, new_events):
    """Its words point to an Apply button, but no proposal card came this turn and none is waiting on the page."""
    if not content or not APPLY_WORDS.search(content):
        return False
    if any(e.get("type") == "proposal" for e in new_events):
        return False
    shown = {e.get("id") for e in session.events or [] if isinstance(e, dict) and e.get("type") == "proposal"}
    return not any(isinstance(p, dict) and p.get("status") == "pending" and p.get("id") in shown
                   for p in session.proposals or [])


def run_turn(session, user_text, action_note=None, model_note=None):
    """
    Adds the user's message (or a note about something they did, like pressing Apply), lets Penafora
    think and use tools, and returns the new page events.
    """
    user_text = str(user_text or "").strip()[:12000]  # room for a pasted piece of writing they like
    new_events = []
    if action_note:
        session.messages.append({"role": "user", "content": f"[{model_note or action_note}]"})
        new_events.append({"type": "action", "text": action_note})
    elif user_text:
        session.messages.append({"role": "user", "content": user_text})
        new_events.append({"type": "user", "text": user_text})

    pending_choices, nudged, emptied = None, False, False
    try:
        for _ in range(MAX_TOOL_ROUNDS):
            _check_budget(session)
            set_activity(session, "Penafora is thinking…")
            in_chat = session.mode in ("chat", "texting")
            if in_chat:  # Penafora in a chat (the doctor) or in a messenger chat (texting): their own prompt and tools
                from mainapp.bulba import doctor, texting
                helper = texting if session.mode == "texting" else doctor
            system = {"role": "system", "content": helper.system_prompt(session) if in_chat else system_prompt(session)}
            tools = helper.tools() if in_chat else TOOLS
            try:
                message, cost = ai_client.complete_message(session.user, "bulba", [system] + _trimmed(session.messages, clip=TOOL_CLIP),
                                                           tools=tools, tool_choice="auto", max_tokens=16000)
            except ai_client.AIError as e:
                if not REJECTED.search(str(e)):
                    raise
                logging.getLogger(__name__).warning("Penafora's request was turned away (%s): again with a short history", e)
                message, cost = ai_client.complete_message(session.user, "bulba",
                                                           [system] + _trimmed(session.messages, limit=16, chars=30_000, clip=1500),
                                                           tools=tools, tool_choice="auto", max_tokens=6000)
            session.spent += cost or 0
            calls = message.get("tool_calls") or []
            content = (message.get("content") or "").strip()
            if not calls and MODERATION.search(content) and len(content) < 400:  # the provider's filter, not Penafora
                content = refused(session)
            if not content and not calls:
                said = any(e.get("type") not in ("user", "action") for e in new_events)
                if not said and not emptied:
                    # Nothing at all on the first try: usually a thinking model that spent its whole answer on
                    # thinking. Once more with thinking off, before anything reaches them
                    emptied = True
                    logging.getLogger(__name__).warning(
                        "Penafora's model answered with nothing (keys %s, thinking %s characters): again without thinking",
                        sorted(message), len(str(message.get("reasoning") or "")))
                    message, cost = ai_client.complete_message(session.user, "bulba", [system] + _trimmed(session.messages, clip=TOOL_CLIP),
                                                               tools=tools, tool_choice="auto", max_tokens=16000,
                                                               reasoning={"enabled": False})
                    session.spent += cost or 0
                    calls = message.get("tool_calls") or []
                    content = (message.get("content") or "").strip()
                if not content and not calls:
                    if not said:  # never silence: a note with Try again, like any failed turn
                        new_events.append({"type": "error", "text": "Penafora came back empty (the model wrote nothing). "
                                                                    "Press Try again; if it keeps happening, "
                                                                    "say it in fewer words or press Start over."})
                    break  # nothing more to say; an empty assistant turn would only confuse some providers
            entry = {"role": "assistant", "content": content}
            if calls:
                entry["tool_calls"] = _clean_calls(calls)  # kept as providers will accept them on the next turn
            session.messages.append(entry)
            if content:
                new_events.append({"type": "bulba", "text": content})
            if not calls:
                if not nudged and promised_apply(session, content, new_events):
                    nudged = True  # it told them to press Apply on a card that isn't there: make the card now
                    session.messages.append({"role": "user", "content": NO_CARD_NOTE})
                    continue
                break
            waiting_for_user = False
            for call in calls:
                fn = (call.get("function") or {})
                name = fn.get("name")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = None
                handlers = {**HANDLERS, **helper.HANDLERS} if in_chat else HANDLERS
                if name not in handlers or not isinstance(args, dict):
                    result, events = {"error": f"Unknown tool or bad arguments: {name}"}, []
                else:
                    try:
                        result, events = handlers[name](session, args)
                    except BudgetReached:
                        raise
                    except ai_client.AIError as e:
                        result, events = {"error": str(e)}, [{"type": "error", "text": str(e)}]
                for ev in events:
                    if ev["type"] == "choices":
                        pending_choices = ev["choices"]
                    else:
                        new_events.append(ev)
                    if ev["type"] == "proposal":
                        made = next((p for p in session.proposals if p["id"] == ev.get("id")), None)
                        moved = advance_stage(session, made) if made else None
                        if moved:
                            new_events.append(moved)
                session.messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                         "content": json.dumps(result, ensure_ascii=False)})
                if name in TURN_ENDING and "error" not in result:
                    waiting_for_user = True
            # Buttons, samples or a proposal mean "your move": no extra (paid) round just to hear nothing
            # new. A tool that failed doesn't count, so Penafora still sees the error and can fix it.
            if waiting_for_user:
                break
    except BudgetReached as e:
        new_events.append({"type": "error", "text": f"{e} Raise it in the panel if you want to continue."})
    except ai_client.AIError as e:
        new_events.append({"type": "error", "text": str(e)})

    # A rewrite of the last reply that arrived without a word from Penafora (it called the tool straight away, and
    # the turn ends on the sample): a short line, so it never looks like Penafora went quiet
    if any(e.get("type") == "samples" and e.get("retry_id") for e in new_events) \
            and not any(e.get("type") == "bulba" and e.get("text") for e in new_events):
        line = ("Here's the rewrite. If you like it, “Use this in the chat” adds it as a new version of the last "
                "reply; if something's still off, tell me what.")
        new_events.append({"type": "bulba", "text": line})
        session.messages.append({"role": "assistant", "content": line})

    if pending_choices:
        last = next((ev for ev in reversed(new_events) if ev["type"] == "bulba"), None)
        if last is None:
            last = {"type": "bulba", "text": ""}
            new_events.append(last)
        last["choices"] = pending_choices
    session.events.extend(new_events)
    return new_events

TOOLS.append(doctor.basics_tool())  # (here: it reads BASICS, defined above)
TOOLS.extend(analyst.tool_defs(_fn, STR))  # 🧵 the texture library
