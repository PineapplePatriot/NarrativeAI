"""
Penafora inside a chat: "my replies are too long", "he sounds like a therapist". Penafora sees the recent chat,
what the model thought before its last reply, the active preset and the character card, works out what
causes the problem, and proposes one small change: a preset block edit or a card edit. retry_reply shows
the last reply rewritten with that change before they apply it.

Runs through agent.run_turn (same loop, money limits and proposals as setup); this module supplies the
instructions, the context and the tools for sessions with mode "chat".
"""
import copy
import re
import json
import uuid
from pathlib import Path

from mainapp import ai_client, card_sections, chats, extras, game, presets, thinking
from mainapp.bulba import analyst, compare, control, flow, library, lore, memory, polish, rules, shelf, tune
from mainapp.bulba import watch as watch_mod

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "bulba"
CARD_FIELDS = ("description", "personality", "scenario", "example_dialogue", "initial_message")
RECENT = 6           # messages of the chat Penafora sees
MESSAGE_CHARS = 1500
THOUGHTS_CHARS = 2500


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

def _clip(text, n):
    text = str(text or "")
    return text if len(text) <= n else text[:n] + " […]"


def _settings_section(preset):
    """Their settings as they stand (the form's lines, reply length, who writes their character): read before any
    change, so a fix goes through the setting instead of a second rule that disagrees with it."""
    from mainapp import basics
    from mainapp.bulba import control
    from mainapp.bulba.agent import BASICS
    lines = []
    for key, value in basics.read(preset).items():
        label, options = BASICS.get(key, (key, None))
        if isinstance(value, list):
            shown = ", ".join(str((options or {}).get(v, v)) for v in value)
        else:
            shown = str((options or {}).get(value, value)) if options else str(value)
        lines.append(f"- {label}: {shown}")
    length = next((b["content"] for b in preset["blocks"] if b["name"] == "Reply length" and b["kind"] == "prompt"), "")
    if length.strip():
        lines.append(f"- Reply length: {_clip(length.strip().splitlines()[0], 160)}")
    lines.append(f"- Who writes their character: {control.MODES.get(control.mode_of(preset), '?')}")
    changes = (preset.get("extras") or {}).get(EDIT_LOG) or []
    return ("### Their settings (read these first: change them with propose_basics, never with a new rule that "
            "repeats or fights one)\n" + "\n".join(lines)
            + f"\nYour changes already in this preset: {len(changes)}"
            + (f" (blocks you added: {', '.join(_bulba_blocks(preset))})" if _bulba_blocks(preset) else "")
            + ". They're listed on the Presets page (🪶 Penafora's changes), where they can remove any.")


def _preset_outline(preset):
    lines = []
    for b in preset["blocks"]:
        if b["kind"] == "header":
            lines.append(f"  -- {b['name']} --")
        elif b["kind"] == "marker":
            lines.append(f"  [{'on' if b['enabled'] else 'off'}] slot: {b['name']}")
        else:
            words = len(b["content"].split())
            chance = ", adds chance" if library.CHANCE.search(b["content"]) else ""
            lines.append(f"  [{'on' if b['enabled'] else 'off'}] {b['name']} ({words} words{chance})")
    return "\n".join(lines)


def _lore_line(character):
    if not character.worldbook_id:
        return "None."
    from mainapp import lorebook
    entries = lorebook.load_worldbook(character.worldbook)["entries"]
    titles = [e["comment"] or ", ".join(e["keys"][:2]) for e in entries][:30]
    return f"“{character.worldbook.title}”, {len(entries)} entries: " + "; ".join(titles)


def _favourites_section(data, char_name):
    """⭐ The replies they starred: the clearest sign of their taste there is."""
    favs = [x for x in data.get("favourites") or [] if isinstance(x, dict) and x.get("role", "assistant") != "user"][-5:]
    if not favs:
        return ""
    return ("### Replies they starred ⭐ (their favourites: what they love; when they ask what made one great, "
            "compare it with the other replies here and name concrete things, then offer changes they approve)\n"
            + "\n\n".join(f"[message {x.get('i', 0) + 1}] {x.get('who') or char_name}: {_clip(x.get('text'), 1500)}"
                            for x in favs))


def context(session):
    from mainapp.views import prompt_names
    chat = session.chat
    character = chat.character
    user = session.user
    data = chats.read(chat)
    messages = [m for m in data.get("messages") or [] if isinstance(m, (list, tuple)) and len(m) > 2]
    persona = data.get("persona") if isinstance(data.get("persona"), dict) else {}
    names = prompt_names(user, character, persona)
    active = presets.get_active(user)
    preset = presets.normalize(active.data)

    recent = []
    for m in messages[-RECENT:]:
        who = names["user"] if m[0] == "user" else character.name
        recent.append(f"{who}: {_clip(m[2], MESSAGE_CHARS)}")
    last_ai = next((m for m in reversed(messages) if m[0] == "assistant"), None)
    thoughts = chats.reasoning_of(last_ai) if last_ai else ""
    _, model = ai_client.resolve(user, "chat")

    parts = [
        f"## This chat\nCharacter: {character.name}. The user plays {names['user']}. Chat model: {model}. "
        f"Messages so far: {len(messages)}. Dice and inventory: "
        f"{game.MODE_LABELS[game.mode_for(user, character)].lower()} (Extras page; per character on its Trackers page). "
        f"Story extras: {', '.join(extras.KINDS[k].lower() for k in extras.kinds_for(user)) or 'off'}.",
        "### Character card\n" + "\n\n".join(
            f"{f}: {_clip(getattr(character, f), 2500)}" for f in CARD_FIELDS if getattr(character, f))
        + (f"\n\n{card_sections.outline(character)}" if character.sections else ""),
        "### Lorebook\n" + _lore_line(character),
        "### The user in this chat\n" + _clip(
            (persona.get("description") if persona.get("name") else getattr(user, "persona_description", "")) or
            "(no description)", 800),
        _settings_section(preset),
        f"### Active preset: {active.name}\n{_preset_outline(preset)}\n"
        "Utility prompts (edit with action utility; read_block with the key shows the text): " + "; ".join(
            f"{k} ({presets.UTILITY_LABELS[k][0]}{', empty' if not preset['utility'].get(k, '').strip() else ''})"
            for k in presets.UTILITY_LABELS) + "\n"
        "(read_block shows a block's text; text rules: "
        f"{sum(1 for r in preset['regex'] if r['enabled'])} on)",
        "### The last messages\n" + ("\n\n".join(recent) if recent else "(none yet)"),
        "### What the model thought before its last reply\n" + (_clip(thoughts, THOUGHTS_CHARS) if thoughts
                                                                  else "(nothing: this model didn't send its thinking)"),
        memory.context_section(chat),
        _favourites_section(data, character.name),
        _watch_section(user, chat),
    ]
    return "\n\n".join(filter(None, parts))


def _watch_section(user, chat):
    """What Penafora Watch learned about them (as they corrected it on the Extras page), and the habits it noticed
    in this chat. Nothing when Watch is off."""
    from mainapp.bulba import watch
    if not watch.is_on(user):
        return ""
    memory = watch.memory(user)
    notes = [n for n in watch.chat_data(chat)["notices"] if n["status"] in ("new", "opened")
             and n["kind"] in ("pattern", "user")]
    landed = watch.user_data(user)["polish"]
    if not (memory["taste"] or memory["muted"] or memory["fix"] or notes):
        return ""
    lines = ["### What Penafora Watch knows"]
    if memory["taste"]:
        lines += ["Their taste (learned from replies they rewrote or edited; they checked and can correct it):",
                  *[f"- {t}" for t in memory["taste"]]]
    if memory["muted"]:
        lines.append("Habits they said they don't mind (don't treat as problems): "
                     + "; ".join(m["title"] for m in memory["muted"]))
    if memory["fix"]:
        lines.append("Habits Penafora's polish already rewrites in every new reply (so a preset fix is optional): "
                     + "; ".join(m["title"] for m in memory["fix"]))
    if any(landed.get(k) for k in ("kept", "liked", "rejected")):
        lines.append(f"How the polish lands: kept {landed.get('kept', 0)}, liked {landed.get('liked', 0)}, turned down "
                     f"{landed.get('rejected', 0)} (undone, edited, regenerated or 👎).")
        if landed.get("examples"):
            lines.append("Rewrites they turned down lately (don't fix things this way): " + "; ".join(
                f"“{e['before']}” → “{e['after'] or '(removed)'}”" for e in landed["examples"][-3:]))
    if notes:
        lines.append("Habits it noticed in this chat lately: " + "; ".join(
            f"{n['title']} ({n.get('count')} of the last {n.get('of')} replies)" for n in notes[-3:]))
    return "\n".join(lines)


def system_prompt(session):
    from mainapp.bulba import agent
    text = (DATA_DIR / "doctor.md").read_text(encoding="utf-8")
    profile = agent.target_profile(session)
    guides = [(DATA_DIR / "guides" / f"{g}.md").read_text(encoding="utf-8") for g in ("presets", "characters", "lore", "writing", "slop", "tuning", "app")]
    return "\n\n".join(filter(None, [
        text, *guides,
        agent.model_knowledge(profile) if profile else "",
        context(session),
        f"## Session\nBudget: ${session.spent:.2f} of ${session.budget:.2f} spent.",
        analyst.RULES,
        flow.ORDER,
        flow.proposals_section(session),
    ]))


def opening(session):
    character = session.chat.character.name
    session.events = [{"type": "bulba", "text": (
        f"Hi. Something off in your chat with {character}? Tell me what bugs you, in your own words, "
        "and I'll look at the chat, the preset and the card to find what causes it."),
        "choices": [{"label": "Replies are too long"}, {"label": "Replies are too short"},
                    {"label": f"{character} sounds off"}, {"label": "It writes my actions for me"},
                    {"label": "Nothing happens in the story"}, {"label": "🧹 Clean up the card's writing"}]}]
    session.messages = [{"role": "assistant", "content": session.events[0]["text"]}]
    session.stage = "chat"


# ---------------------------------------------------------------------------
# Edits
# ---------------------------------------------------------------------------

EDIT_ACTIONS = ("replace", "append", "enable", "disable", "add", "remind", "utility")
REMINDER = "Reply reminder"  # the in-chat block right before the model writes: a rule for every reply lands here
REMINDER_LINE = 300


def _remind(preset, line):
    """Puts a one-line reminder at the very end of the prompt (in the chat, right before the reply), where
    models follow it best: added to their "Reply reminder" block, or in a new one."""
    line = " ".join(str(line or "").split())[:REMINDER_LINE]
    if not line:
        raise ValueError("A reminder needs one line of text.")
    block = next((b for b in preset["blocks"] if b["kind"] == "prompt" and b["position"] == "in_chat"
                  and b["name"] == REMINDER), None)
    if block is None:
        block = presets.normalize_block({"name": REMINDER, "kind": "prompt", "role": "system", "content": line,
                                         "position": "in_chat", "depth": 0})
        note = next((i for i, b in enumerate(preset["blocks"]) if b.get("marker") == "director_note"),
                    len(preset["blocks"]))
        preset["blocks"].insert(note, block)
        return
    block["enabled"] = True
    if line not in block["content"]:
        block["content"] = (block["content"].rstrip() + "\n" + line).strip()


EDIT_LOG = "bulba_edits"  # preset extras: Penafora's applied changes, replayed when the preset is rebuilt
ORIGINAL = "bulba_original"  # preset extras: the preset as it was before Penafora's first change (to go back to)


def _without_logs(data):
    data = copy.deepcopy(data or {})
    data["extras"] = {k: v for k, v in (data.get("extras") or {}).items() if k not in (EDIT_LOG, ORIGINAL)}
    return data


def bulba_changes(data):
    """For the Presets page: Penafora's changes still in this preset, and whether the original is kept."""
    extras = (data or {}).get("extras") or {}
    return {"original": bool(extras.get(ORIGINAL)),
            "changes": [{"title": e.get("title") or "A change", "summary": e.get("summary") or []}
                        for e in extras.get(EDIT_LOG) or [] if isinstance(e, dict)]}


SETTING_BLOCKS = ("Basics", "Reply length")  # written by the app from their settings (the form, Quick setup)


def rebuild(data, drop="all"):
    """The preset from its original with Penafora's changes made again, except `drop` ("all", or a set of positions in
    the log). Their settings (the Basics lines, reply length, who writes their character) stay as they are now.
    Returns (data, kept, skipped). Raises ValueError when there's no original to go back to."""
    from mainapp.bulba import control
    current = presets.normalize(data)
    extras = current.get("extras") or {}
    if not extras.get(ORIGINAL):
        raise ValueError("This preset has no saved original (Penafora changed it before originals were kept). "
                         "Import your preset file again to start clean.")
    new = presets.normalize(copy.deepcopy(extras[ORIGINAL]))
    kept, skipped = [], []
    for i, entry in enumerate(extras.get(EDIT_LOG) or []):
        if not isinstance(entry, dict) or drop == "all" or i in drop:
            continue
        try:
            new = apply_edits(new, entry.get("edits") or [])
            kept.append(entry)
        except (ValueError, KeyError, TypeError):
            skipped.append(entry)
    for name in SETTING_BLOCKS:  # their settings as they are now, not as they were
        now = next((b for b in current["blocks"] if b["name"] == name and b["kind"] == "prompt"), None)
        at = next((i for i, b in enumerate(new["blocks"]) if b["name"] == name and b["kind"] == "prompt"), None)
        if now is not None and at is not None:
            new["blocks"][at] = copy.deepcopy(now)
        elif now is not None:
            history = next((i for i, b in enumerate(new["blocks"]) if b.get("marker") == "chat_history"), len(new["blocks"]))
            new["blocks"].insert(history, copy.deepcopy(now))
    mode = control.mode_of(current)
    if mode != control.mode_of(new):
        new = control.apply_to_preset(new, mode)
    new["extras"] = {**(new.get("extras") or {}), **{k: v for k, v in extras.items() if k not in (EDIT_LOG, ORIGINAL)},
                     EDIT_LOG: kept, ORIGINAL: extras[ORIGINAL]}
    return new, kept, skipped


def replay_edits(old, new):
    """Penafora's changes to `old` made again on `new` (a rebuild for another model). Returns (new, kept, skipped):
    each logged change goes in whole or not at all (a block the new preset doesn't have, say)."""
    kept, skipped = [], []
    base = _without_logs(new)  # the rebuilt preset before Penafora's changes: the original to go back to from now on
    for entry in (old.get("extras") or {}).get(EDIT_LOG) or []:
        if not isinstance(entry, dict) or not entry.get("edits"):
            continue
        try:
            new = apply_edits(copy.deepcopy(new), entry["edits"])
            kept.append(entry)
        except (ValueError, KeyError, TypeError):
            skipped.append(entry)
    new["extras"] = {**(new.get("extras") or {}), EDIT_LOG: kept, **({ORIGINAL: base} if kept else {})}
    return new, kept, skipped


def apply_edits(preset, edits):
    """A copy of the normalized preset with block edits applied. Raises ValueError on a bad edit."""
    preset = copy.deepcopy(preset)
    for e in edits:
        action, name = e.get("action"), str(e.get("block") or "").strip()
        if action not in EDIT_ACTIONS:
            raise ValueError(f"Unknown edit action: {action}")
        if action == "remind":
            _remind(preset, e.get("content"))
            continue
        if action == "utility":  # a utility prompt (Write for me, Continue, prefills): block is its key
            if name not in presets.UTILITY_LABELS:
                raise ValueError(f"No utility prompt “{name}”; use one of: {', '.join(presets.UTILITY_LABELS)}.")
            text = str(e.get("content") or "").strip()
            if not text and name in ("continue_nudge", "impersonation"):
                raise ValueError(f"“{presets.UTILITY_LABELS[name][0]}” can't be empty.")
            preset["utility"][name] = text
            continue
        if action == "add":
            if any(b["name"] == name for b in preset["blocks"]):
                raise ValueError(f"“{name}” is already in the preset; switch it on or edit it instead.")
            if not str(e.get("content") or "").strip():
                raise ValueError("A new block needs content.")
            block = presets.normalize_block({"name": name or "Penafora's fix", "kind": "prompt",
                                             "content": e["content"]})
            history = next((i for i, b in enumerate(preset["blocks"]) if b.get("marker") == "chat_history"),
                           len(preset["blocks"]))
            preset["blocks"].insert(history, block)
            continue
        block = next((b for b in preset["blocks"] if b["name"] == name and b["kind"] != "header"), None)
        if block is None:
            raise ValueError(f"No block called “{name}” in the active preset.")
        if action in ("enable", "disable"):
            block["enabled"] = action == "enable"
        else:
            if block["kind"] != "prompt":
                raise ValueError(f"“{name}” is a slot, not text; it can only be switched on or off.")
            text = str(e.get("content") or "")
            if not text.strip():
                raise ValueError("The edit needs text.")
            for macro in ("{{char}}", "{{user}}"):
                if action == "replace" and macro in block["content"] and macro not in text:
                    raise ValueError(f"Your replacement for “{name}” dropped {macro}; keep it.")
            block["content"] = text if action == "replace" else (block["content"].rstrip() + "\n" + text.strip())
    return preset


def _edit_line(e):
    action, name = e.get("action"), e.get("block") or "Penafora's fix"
    if action in ("enable", "disable"):
        return f"Switch {'on' if action == 'enable' else 'off'}: {name}"
    if action == "remind":
        return f"Reminder right before each reply:\n  {_clip(e.get('content'), 300)}"
    if action == "utility":
        label = presets.UTILITY_LABELS.get(name, (name,))[0]
        return f"Utility prompt: {label}\n  {_clip(e.get('content'), 600) or '(empty)'}"
    verb = {"replace": "Rewrite", "append": "Add to", "add": "New block"}[action]
    return f"{verb}: {name}\n  {_clip(e.get('content'), 600)}"


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def tool_read_block(session, args):
    preset = presets.normalize(presets.get_active(session.user).data)
    name = str(args.get("block") or "").strip()
    if name in presets.UTILITY_LABELS:
        return {"utility": name, "label": presets.UTILITY_LABELS[name][0], "used_for": presets.UTILITY_LABELS[name][1],
                "content": preset["utility"].get(name, "")}, []
    block = next((b for b in preset["blocks"] if b["name"] == name), None)
    if block is None:
        return {"error": f"No block called “{name}”. The outline lists the names."}, []
    return {"block": name, "on": block["enabled"], "kind": block["kind"],
            "content": block["content"][:8000] if block["kind"] == "prompt" else "(a slot filled by the app)"}, []


# 🧭 Settings first: a rule that only restates (or fights) one of their settings goes through the setting instead
SETTING_RULES = (
    (re.compile(r"\b(paragraphs?|words? long|shorter|longer|reply length|length of (the )?repl)", re.I),
     "reply length", "propose_basics with length"),
    (re.compile(r"(\{\{user\}\}(['’]s)? (actions?|decisions?|choices?|dialogue|lines|thoughts|feelings)|"
                r"\b(decides?|speaks?|acts?|writes?) for \{\{user\}\}|\bgod-?mod|\bpuppet)", re.I),
     "who writes their character", "propose_basics with control"),
    (re.compile(r"\b(first|second|third)[- ]person\b|\b(past|present) tense\b", re.I),
     "point of view and tense", "propose_basics with pov / tense"),
)
CYRILLIC = re.compile(r"[\u0400-\u04ff]")


def blocks_read(session):
    """The block names Penafora read with read_block in this conversation (its recent part)."""
    names = set()
    for m in (session.messages or [])[-80:]:
        for call in (m.get("tool_calls") or []) if isinstance(m, dict) else []:
            fn = (call or {}).get("function") or {}
            if fn.get("name") == "read_block":
                try:
                    names.add(str(json.loads(fn.get("arguments") or "{}").get("block") or "").strip())
                except ValueError:
                    pass
    return names


def _bulba_blocks(preset):
    """Blocks Penafora added to this preset that are still in it."""
    added = {b for e in (preset.get("extras") or {}).get(EDIT_LOG) or [] if isinstance(e, dict) for b in e.get("added") or []}
    return [b["name"] for b in preset["blocks"] if b["name"] in added]


def check_edit(session, preset, edits, settings_checked=""):
    """What must be fixed before an edit is proposed (one plain sentence for Penafora), or "". Read before rewriting;
    settings before rules; the preset's own language; one block of Penafora's at a time."""
    read = blocks_read(session)
    text = " ".join(b["content"] for b in preset["blocks"] if b["kind"] == "prompt")
    english = len(CYRILLIC.findall(text)) < 0.05 * max(1, len(re.findall(r"[^\W\d_]", text)))
    mine = _bulba_blocks(preset)
    for e in edits:
        action, name, content = e.get("action"), str(e.get("block") or "").strip(), str(e.get("content") or "")
        exists = any(b["name"] == name for b in preset["blocks"])
        if action in ("replace", "append") and name and exists and name not in read and not e.get("from_preset"):
            return (f"Read “{name}” with read_block first: a change to a block you haven't read can repeat or fight "
                    "what it already says.")
        if content and english and CYRILLIC.search(content):
            return ("The preset is written in English: write the change in English too (put their words into a clear "
                    "instruction). Mixed languages in one preset confuse the model, and can pull its replies into the "
                    "other language.")
        if action == "add" and mine and not e.get("from_preset") and not e.get("from_library"):
            return (f"This preset already has your block “{mine[0]}”: rewrite that (read_block, then replace) "
                    "instead of adding another. Stacked fixes start contradicting each other.")
        if action in ("add", "append", "remind") and content and not settings_checked:
            for pattern, setting, how in SETTING_RULES:
                if pattern.search(content):
                    return (f"That reads like {setting}, which is one of their settings: change it with {how}, so "
                            "the preset doesn't end up with two rules that disagree. If the setting really can't do "
                            "it, send settings_checked with one line on why.")
    return ""


def tool_propose_preset_edit(session, args):
    from mainapp.bulba.agent import _proposal
    edits = [e for e in (args.get("edits") or []) if isinstance(e, dict)][:6]
    if not edits:
        return {"error": "No edits."}, []
    problem = check_edit(session, presets.normalize(presets.get_active(session.user).data), edits,
                         str(args.get("settings_checked") or "").strip())
    if problem:
        return {"error": problem}, []
    active = presets.normalize(presets.get_active(session.user).data)
    for e in edits:  # 📚 a block from another of their presets, word for word
        if e.get("from_preset"):
            try:
                name, text = shelf.block_from(session.user, e["from_preset"], e.get("from_block") or e.get("block"))
            except ValueError as err:
                return {"error": str(err)}, []
            mine = str(e.get("block") or name).strip()
            exists = any(b["name"] == mine for b in active["blocks"])
            e.update(action="replace" if exists else "add", block=mine, content=text)
    for e in edits:  # a library block goes in word for word
        if e.get("from_library"):
            block = library.get(e["from_library"])
            if block is None:
                return {"error": f"No library block “{e['from_library']}”; use find_practice for the exact name."}, []
            if library.needs_filling(block):
                return {"error": "That wording has [bracketed] parts: fill them in and add it as content instead."}, []
            e.update(action="add", block=block["name"], content=block["content"])
            e.pop("from_library")
    active = presets.get_active(session.user)
    try:
        apply_edits(presets.normalize(active.data), edits)
    except ValueError as e:
        return {"error": str(e)}, []
    from mainapp.bulba import watch
    learned = watch.user_data(session.user)["taste"]
    from_taste = [t for t in (args.get("from_taste") or []) if t in learned]  # lines Penafora Watch learned
    p = _proposal(session, "preset_edit", f"Preset change: {active.name}",
                  [*(_edit_line(e) for e in edits), "Why:", str(args.get("why") or "")[:400]],
                  {"preset_id": active.id, "edits": edits, **({"from_taste": from_taste} if from_taste else {})})
    so_far = len((presets.normalize(active.data).get("extras") or {}).get(EDIT_LOG) or [])
    note = ({"note": f"This preset already has {so_far} of your changes. Mention it in one line and offer to look "
                     "at them together (Presets page → 🪶 Penafora's changes): fixes stacked on fixes start disagreeing."}
            if so_far >= 3 else {})
    return {"proposal": p["id"], "status": "waiting for Apply", **note}, [{"type": "proposal", "id": p["id"]}]


BASICS_KEYS = ("pov", "tense", "format", "interior", "pacing", "initiative", "invention", "genres", "voice", "author",
               "keep_out", "length", "control")


def basics_tool():
    """propose_basics: the onboarding form's own settings (point of view, tense, reply length...), changed in place."""
    from mainapp.bulba.agent import BASICS
    props = {}
    for k in BASICS_KEYS:
        title, options = BASICS[k]
        if k == "genres":
            props[k] = {"type": "array", "items": {"type": "string", "enum": list(options)}, "description": title}
        elif options is None:
            props[k] = {"type": "string", "description": f"{title} (free text; empty removes it)"}
        else:
            props[k] = {"type": "string", "enum": [*options, ""], "description": f"{title}" + (
                "" if k in ("length", "control") else " (\"\" = no preference: the line goes)")}
    props["why"] = STR
    return _fn("propose_basics", "Change the story's basic settings, the ones the onboarding form and Quick setup set: "
               "point of view, tense, speech format, inner thoughts, pacing, who moves the story, making things up, "
               "genres, narration voice, write like, keep out, reply length, and how much of their character the AI "
               "writes. ALWAYS use this (not propose_preset_edit) for these: each setting has its own line in the "
               "preset, and this replaces that line instead of adding a second rule that contradicts it. Only the "
               "settings you give change.", props, ["why"])


def tool_propose_basics(session, args):
    from mainapp.bulba.agent import BASICS, _proposal
    picks = {k: args[k] for k in BASICS_KEYS if k in args}
    if not picks:
        return {"error": "Nothing to change."}, []
    lines = []
    for k, v in picks.items():
        title, options = BASICS[k]
        shown = ", ".join(v) if isinstance(v, list) else (v or "no preference")
        lines.append(f"{title}: {shown}")
    active = presets.get_active(session.user)
    p = _proposal(session, "preset_edit", f"Story basics: {active.name}",
                  [*lines, "Why:", str(args.get("why") or "")[:400]],
                  {"preset_id": active.id, "edits": [], "basics": picks})
    return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]


def tool_clean_card_writing(session, args):
    """🧹 Once, on request: the card's own writing without the known AI habits and the 'witty writing' patterns
    (theme-squeezed motives, 'goes quiet', absolutes, epigrams, catchphrase lists). Proposed as a card change."""
    from mainapp.bulba import polish
    character = lore.target_character(session)
    if character is None:
        return {"error": "There's no character to clean up yet."}, []
    texts, where = {}, {}
    if character.sections:
        from mainapp import card_sections
        data = card_sections.clean(character.sections)
        for key, s in data["shared"].items():
            if s.get("on") and s.get("text", "").strip():
                texts[f"shared_{key}"], where[f"shared_{key}"] = s["text"], {"section": key}
        for i, p in enumerate(data["people"]):
            for key, s in p["sections"].items():
                if s.get("on") and s.get("text", "").strip():
                    texts[f"p{i}_{key}"], where[f"p{i}_{key}"] = s["text"], {"section": key, "person": p["name"]}
        for j, e in enumerate(data["extra"]):
            if e.get("on") and e.get("text", "").strip():
                texts[f"x{j}"], where[f"x{j}"] = e["text"], {"section": e["title"]}
    for f in CARD_FIELDS:
        if f == "description" and character.sections:
            continue
        value = getattr(character, f, "") or ""
        if isinstance(value, str) and value.strip():
            texts[f], where[f] = value, None
    if not texts:
        return {"error": "The card is empty."}, []
    cleaned = polish.clean_written(session.user, texts, "character card", force=True)
    changed = {k: v for k, v in cleaned.items() if v.strip() != texts[k].strip()}
    if not changed:
        return {"result": "Nothing in the card matches those patterns: it's fine as it is."}, []
    edit = {"why": str(args.get("why") or "The card's writing without the AI habits and the witty-writing patterns"),
            "_cleaned": True,
            "section_edits": [{**where[k], "text": v} for k, v in changed.items() if where[k] is not None]}
    edit.update({k: v for k, v in changed.items() if where[k] is None})
    if not edit["section_edits"]:
        edit.pop("section_edits")
    return tool_propose_card_edit(session, edit)


def tool_propose_card_edit(session, args):
    from mainapp.bulba.agent import _proposal
    fields = {f: str(args.get(f)).strip()[:40000] for f in CARD_FIELDS if isinstance(args.get(f), str) and args.get(f).strip()}
    if fields and not args.get("_cleaned"):
        from mainapp.bulba import polish
        fields = polish.clean_written(session.user, fields)  # the known AI habits out of Penafora's own draft
    if args.get("section_edits") and not args.get("_cleaned"):  # (sections are Penafora's draft too)
        from mainapp.bulba import polish
        texts = {f"s{i}": str(e.get("text") or "") for i, e in enumerate(args["section_edits"])
                 if isinstance(e, dict) and str(e.get("text") or "").strip()}
        done = polish.clean_written(session.user, texts) if texts else {}
        args = {**args, "section_edits": [{**e, "text": done.get(f"s{i}", e.get("text"))} if isinstance(e, dict) else e
                                          for i, e in enumerate(args["section_edits"])]}
    character = lore.target_character(session)
    if character is None:
        return {"error": "There's no character to change yet."}, []
    if character.sections:  # a card kept as sections: changed section by section, the description made from them
        from mainapp import card_sections
        if "description" in fields and not args.get("section_edits"):
            return {"error": f"{character.name}'s card is kept as sections: change them with section_edits "
                             "(the description is made from them), not the description."}, []
        fields.pop("description", None)
        if args.get("section_edits"):
            try:
                changed = card_sections.edit(character.sections, args["section_edits"])
            except ValueError as e:
                return {"error": str(e)}, []
            from mainapp.bulba import polish
            fields["description"] = card_sections.compose(changed)
            fields["sections"] = changed
    from mainapp import story_direction
    direction = story_direction.normalize(args["direction"]) if isinstance(args.get("direction"), (dict, str)) else None
    if not fields and direction is None:
        return {"error": "Change at least one field (description, personality, scenario, example_dialogue, direction)."}, []
    first = (character.name or "").split()[0].lower() if (character.name or "").split() else ""
    new_text = " ".join(fields.get(f, "") for f in ("description", "personality", "initial_message")).lower()
    if first and len(fields.get("description", "")) > 200 and first not in new_text and not args.get("same_character"):
        # A whole new description that never names them: almost always meant for a new character
        return {"error": f"This edit would replace {character.name}'s card with someone who isn't {character.name}. "
                         "For a new character use propose_character; only if they asked to turn "
                         f"{character.name} into someone else, call again with same_character true."}, []
    summary = []
    for e in (args.get("section_edits") or []) if fields.get("sections") else []:
        if isinstance(e, dict):
            who = f"{e.get('person')}: " if e.get("person") else ""
            summary += [f"{who}{str(e.get('section') or '').replace('_', ' ').capitalize()}"
                        + (" (switched off)" if e.get("on") is False else "") + ":", str(e.get("text") or "")]
    for f, text in fields.items():
        if f in ("sections",) or (f == "description" and fields.get("sections")):
            continue
        summary += [f"{f.replace('_', ' ').capitalize()}:", text]
    if direction is not None:
        summary += [f"Story direction: {story_direction.label_of(story_direction.of_card(character))} → "
                    f"{story_direction.label_of(direction)} (the card's; a chat can still pick its own)"]
    summary += ["Why:", str(args.get("why") or "")[:400]]
    p = _proposal(session, "card_edit", f"Card change: {character.name}", summary,
                  {"character_id": character.id, "fields": fields,
                   **({"direction": direction} if direction is not None else {})})
    return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]


def tool_retry_reply(session, args):
    """The last reply again, with a proposal's change applied only for this try."""
    from mainapp.bulba import agent
    from mainapp.views import build_chat_request
    chat = session.chat
    preset, character = None, None
    proposal = next((p for p in session.proposals if p["id"] == args.get("from_proposal")), None)
    if args.get("from_proposal") and proposal is None:
        return {"error": "No proposal with that id."}, []
    if proposal and proposal.get("status") == "applied":
        proposal = None  # already saved: the preset and card as they are now carry it (applying again would double it)
    if proposal and proposal["kind"] == "preset_edit":
        try:
            preset = apply_edits(presets.normalize(presets.get_active(session.user).data), proposal["payload"]["edits"])
        except ValueError as e:
            return {"error": str(e)}, []
    elif proposal and proposal["kind"] == "card_edit":
        character = copy.copy(chat.character)
        for f, text in proposal["payload"]["fields"].items():
            setattr(character, f, text)
    agent._check_budget(session)
    model_name = (agent.target_profile(session) or {}).get("name", "your model")
    agent.set_activity(session, f"Rewriting the last reply with {model_name}…")
    try:
        built = build_chat_request(session.user, chat, preset=preset, character=character)
        message, cost = ai_client.complete_message(session.user, "chat", built["messages"],
                                                    _diagnostic_operation="rewrite", **built["params"])
    except ai_client.AIError as e:
        return {"error": str(e)}, [{"type": "error", "text": str(e)}]
    session.spent += cost or 0
    text = thinking.split(message.get("content") or "")[1].strip()
    label = "With the change" if proposal else "Again, as it is"
    # They can put it into the chat as a new version of the last reply (views: "use_retry")
    count = len(chats.read(chat).get("messages") or [])
    return ({"rewritten_reply": text, "note": "They see it as a single sample with Like / Not quite buttons and a "
             "'Use this in the chat' button that adds it as a new version (swipe) of the last reply."},
            [{"type": "samples", "model": model_name, "character": chat.character.name, "scenario": "",
              "user_turn": "", "samples": [{"label": label, "text": text}],
              "retry_id": uuid.uuid4().hex[:12], "at": count, "reasoning": thinking.split(message.get("content") or "")[0]
              or str(message.get("reasoning") or "")}])


STR = {"type": "string"}


def _fn(name, description, properties, required=()):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(required)}}}


CLEAN_CARD_TOOL = _fn("clean_card_writing", "Once, when they ask (or agree when you offer it for a card that reads "
    "witty, epigrammatic or job-obsessed): go over the whole card and propose it without the AI writing habits "
    "and the witty-writing patterns (theme-squeezed motives, 'goes quiet', absolutes, epigrams, catchphrase lists). "
    "Facts and names stay. It comes back as a card change to Apply.", {"why": STR})

CARD_EDIT_TOOL = _fn("propose_card_edit", "Propose changes to the card of the character you're working on (only the "
            "fields you change). Never for a new or different character: that is propose_character.",
            {"description": STR, "personality": STR, "scenario": STR, "example_dialogue": STR,
             "section_edits": {"type": "array", "description": (
                 "For a card kept as sections (the setup says so): the sections to change, each "
                 "{\"person\": name (leave out for the only person, or for a shared/world section), \"section\": "
                 "identity|appearance|personality|temperament|goals|voice|background|relationships|knowledge, a "
                 "shared one (setting, between, world, places, factions, tone, start, new_people) or the title of "
                 "their own section, \"text\": the section's whole new text, \"on\": false to switch it off}. "
                 "To add a person to an ensemble, give their name and their sections, plus one item {\"person\": name, "
                 "\"temperament\": {\"pace\": \"slow|steady|fast\", \"route\": \"basic|romance|enemies|"
                 "enemies_to_lovers|mentor|rivals|family\", \"start\": \"a few words\", \"matrix\": {axis: 3-20} "
                 "(optional starting feelings toward {{user}})}} (always for someone new; the same item changes "
                 "anyone's starting point)."),
                 "items": {"type": "object"}},
             "initial_message": {"type": "string", "description": "The first message (only new chats start with it)"},
             "direction": {"type": "object", "description": "The card's story direction: {\"main\": flexible|romance|"
                           "adventure|mystery|horror|drama|slice_of_life|comedy|dark_romance|found_family|angst|fluff|"
                           "hurt_comfort|thriller, \"second\": optional}. For this chat only, use set_chat_direction."},
             "same_character": {"type": "boolean", "description": "Only when they asked to turn this character into "
                                "someone with another name: the edit is meant to replace who they are"},
             "why": STR}, ["why"])


# Reading and changing the active preset: in a chat, and in the setup for a preset they brought themselves
PRESET_EDIT_TOOLS = [
    _fn("read_block", "The full text of one block of the active preset (names are in the outline).",
        {"block": STR}, ["block"]),
    _fn("propose_preset_edit", "Propose changes to the active preset (they press Apply; Undo puts it back). "
        "Smallest change that fixes the problem; read a block before rewriting it. Point of view, tense, reply length, pacing and the other story basics go through propose_basics instead.",
        {"edits": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
            "action": {"type": "string", "enum": list(EDIT_ACTIONS),
                       "description": "replace a block's text, append to it, switch it on/off, add a new "
                       "block, remind: one short line put right before each reply (no block name needed), or "
                       "utility: rewrite a utility prompt (block = its key, e.g. impersonation)"},
            "block": {"type": "string", "description": "The block's name (for add: the new block's name; for "
                      "utility: the key)"},
            "content": {"type": "string", "description": "New text (replace/append/add)"},
            "from_library": {"type": "string", "description": "Instead of content: add this library block "
                             "word for word when requested and permitted (exact name from find_practice). Normally use content to express the relevant principle."},
            "from_preset": {"type": "string", "description": "Mixing: another of their presets (list_presets) to take "
                            "a block from, word for word, with from_block. Added as a new block, or replacing the "
                            "active preset's block of the same name"},
            "from_block": {"type": "string", "description": "With from_preset: that preset's block name"}},
            "required": ["action"]}},
         "from_taste": {"type": "array", "items": STR, "description": "When this puts what Penafora Watch learned "
                        "about their taste into the preset: the exact learned lines it covers"},
         "settings_checked": {"type": "string", "description": "Only when the app sent this back saying a setting "
                              "covers it: one line on why that setting can't do it"},
         "why": STR}, ["edits", "why"]),
]
PRESET_EDIT_TOOLS += shelf.tool_defs(_fn)  # 📚 their other presets: list, read, switch (mixing: from_preset above)


def tools():
    from mainapp.bulba import agent
    keep = {"offer_choices", "record_preference", "get_starter", "find_practice", "read_practice", "look_up",
            "find_card", "bring_in_card",
            "propose_lorebook", "propose_extras", "read_lorebook", "propose_lore_edit", "propose_theme",
            "offer_downloads", "propose_persona", "propose_character", "offer_card_upload", *tune.HANDLERS,
            "read_card", "propose_outfit"}  # 🎭 their other characters: read one, make a variant or an outfit
    base = [t for t in agent.TOOLS if t["function"]["name"] in keep]
    return base + [
        *PRESET_EDIT_TOOLS,
        basics_tool(),
        CARD_EDIT_TOOL,
        CLEAN_CARD_TOOL,
        *compare.tool_defs(_fn, STR),
        *analyst.tool_defs(_fn, STR),
        *polish.tool_defs(_fn, STR),
        *watch_mod.tool_defs(_fn, STR),
        *memory.tool_defs(_fn, STR),
        *rules.tool_defs(_fn, STR),
        *control.tool_defs(_fn, STR),
        _fn("set_chat_direction", "Set this chat's own story direction (an AU, a detour), or go back to the card's "
            "(reset). Takes effect at once; they can change it in ⚙ This chat. For the card itself, propose_card_edit "
            "with direction.",
            {"main": {"type": "string", "enum": ["flexible", *__import__("mainapp.story_direction",
                                                                       fromlist=["x"]).DIRECTIONS]},
             "second": STR, "reset": {"type": "boolean", "description": "Back to the card's direction"}}),
        _fn("retry_reply", "Rewrite the last AI reply of this chat with their chat model: with a proposal's change "
            "applied just for this try (from_proposal), or as things are now. Costs one reply.",
            {"from_proposal": {"type": "string", "description": "A preset or card proposal id; leave out to retry as is"}}),
    ]


def tool_set_chat_direction(session, args):
    from mainapp import chats, story_direction
    chat = session.chat
    if chat is None:
        return {"error": "Only from a chat."}, []
    data = chats.read(chat)
    if args.get("reset"):
        story_direction.set_chat(data, None)
    else:
        story_direction.set_chat(data, {"main": args.get("main"), "second": args.get("second")})
    chats.write(chat, data)
    now = story_direction.of_chat(data, chat.character)
    return {"done": True, "direction": story_direction.label_of(now),
            "whose": "this chat's own" if now["from_chat"] else "the card's",
            "note": "Tell them in a line; they can change it in ⚙ This chat."}, []


HANDLERS = {"read_block": tool_read_block, "set_chat_direction": tool_set_chat_direction, "propose_preset_edit": tool_propose_preset_edit, **shelf.HANDLERS,
            "propose_basics": tool_propose_basics, **lore.HANDLERS,
            **tune.HANDLERS,
            **control.HANDLERS, **polish.HANDLERS, **memory.HANDLERS, **rules.HANDLERS, **watch_mod.HANDLERS,
            "propose_card_edit": tool_propose_card_edit, "retry_reply": tool_retry_reply,
            "clean_card_writing": tool_clean_card_writing, **compare.HANDLERS, **analyst.HANDLERS}


# ---------------------------------------------------------------------------
# Apply / undo
# ---------------------------------------------------------------------------

def apply(session, p):
    from mainapp.models import Character, Preset
    user, data = session.user, p["payload"]
    if p["kind"] == "preset_edit":
        obj = Preset.objects.filter(user=user, id=data["preset_id"]).first()
        if obj is None:
            raise ValueError("That preset is gone.")
        before = copy.deepcopy(obj.data)
        if data["edits"]:
            new = apply_edits(presets.normalize(obj.data), data["edits"])
            # 🔁 kept with the preset, so a rebuild for another model can make the same changes again
            log = list((new.get("extras") or {}).get(EDIT_LOG) or [])[-39:] + [
                {"title": p.get("title") or "", "summary": [l for l in (p.get("summary") or []) if l != "Why:"][:4],
                 "edits": data["edits"], "from_taste": data.get("from_taste") or [],
                 "added": [e.get("block") for e in data["edits"] if e.get("action") == "add"]}]
            original = (new.get("extras") or {}).get(ORIGINAL) or _without_logs(before)  # 🧷 to go back to
            new["extras"] = {**(new.get("extras") or {}), EDIT_LOG: log, ORIGINAL: original}
            obj.data = new
            obj.save(update_fields=["data", "time_update"])
        p["undo"] = {"preset_id": obj.id, "data": before}
        if data.get("basics"):  # the form's own lines, written the way the form writes them
            if presets.get_active(user).id != obj.id:
                raise ValueError("Another preset is active now: switch back to it first.")
            from mainapp.views import _save_quick_basics
            _save_quick_basics(user, data["basics"])
        if data.get("from_taste"):  # these learned lines are in the preset now: not offered again
            from mainapp.bulba import watch
            watch.mark_taste_in_preset(user, data["from_taste"])
        return f"“{obj.name}” changed. The next reply uses it."
    if p["kind"] == "card_edit":
        character = Character.objects.filter(author=user, id=data["character_id"]).first()
        if character is None:
            raise ValueError("That character is gone.")
        p["undo"] = {"character_id": character.id, "fields": {f: getattr(character, f) for f in data["fields"]}}
        for f, text in data["fields"].items():
            setattr(character, f, text)
        character.save()
        if data.get("direction") is not None:  # 🧭 after the save, so the fields above can't overwrite it
            from mainapp import story_direction
            p["undo"]["direction"] = story_direction.of_card(character)
            story_direction.set_card(character, data["direction"])
        return f"{character.name}'s card changed. The next reply uses it."
    raise ValueError("Unknown proposal.")


def undo(session, p):
    from mainapp.models import Character, Preset
    before = p.get("undo") or {}
    if p["kind"] == "preset_edit":
        Preset.objects.filter(user=session.user, id=before.get("preset_id")).update(data=before.get("data"))
        if (p.get("payload") or {}).get("from_taste"):
            from mainapp.bulba import watch
            watch.mark_taste_in_preset(session.user, p["payload"]["from_taste"], undo=True)
    elif p["kind"] == "card_edit":
        character = Character.objects.filter(author=session.user, id=before.get("character_id")).first()
        if character:
            for f, text in (before.get("fields") or {}).items():
                setattr(character, f, text)
            character.save()
            if before.get("direction") is not None:
                from mainapp import story_direction
                story_direction.set_card(character, before["direction"])
