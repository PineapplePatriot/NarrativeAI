import logging
from mainapp.models import Character, Worldbook
import json
from users.models import ApiConfig
from mainapp import ai_client
from mainapp.lorebook import load_worldbook, activate, format_for_prompt
from mainapp.trackers import (normalize_config as normalize_tracker_config,
                              normalize_state as normalize_tracker_state,
                              format_for_prompt as format_trackers)


# The newest director's note (or a Redo instruction). presets.assemble always sends it last, inside their turn, so it
# outranks the reply reminder and the momentum of the chat (a message from "Write my message" pulling the old scene
# along, many turns of plain roleplay before it).
DIRECTOR_NOTE = (
    "[Director's note for this reply, from the person you write with. It comes first: follow it even where it changes "
    "the direction the last message, the scene or the chat so far were going. If it moves the story on (a time skip, a "
    "new place, a cut to someone else), make that move at the start of the reply and write the new scene there, "
    "carrying over only what matters from the last message in a line or two at most. Otherwise, make the reply do what "
    "the note asks.\nThe note: {note}]")


def build_ai_request(user, character: Character, chat=None, worldbook_slug=None, message: str = None,
                     guidance=None, persistent_guides=None, summary=None, story_values=None):
    """
    Collects the per-message context that fills a preset's slots: lore matches,
    story trackers, summary, the manual World State notes and the director's note.
    `message` is the user's new message; without it (regenerate) the last user
    message from the chat file is used.
    Returns {"SystemPrompts": {slot texts}, "LoreReport": {...} or None}.
    """
    system_prompts = {}

    # Recent chat from the chat's file (the new message is not saved yet)
    from mainapp import chats
    chat_file_data = chats.read(chat) if chat is not None else {}
    all_messages = chat_file_data.get("messages", [])

    last_user_message_text = message
    if message:
        chat_history = all_messages[-10:]
    else:
        user_messages = [msg for msg in all_messages if msg[0] == "user"]
        chat_history = []
        if user_messages:
            last_user_message_text = user_messages[-1][2]
            last_idx = all_messages.index(user_messages[-1])
            chat_history = all_messages[max(0, last_idx - 10):last_idx]

    # Lorebook (worldbook) activation
    lore_report = None
    if worldbook_slug:
        try:
            wb = Worldbook.objects.get(slug=worldbook_slug)
            # chat_history never contains the message being answered, so add it
            scan_messages = list(chat_history)
            if last_user_message_text:
                scan_messages.append(last_user_message_text)
            # The director's notes always count; the persona and the card only with the book's scan_card on
            from mainapp.views import pinned_note
            notes_text = "\n".join(t for t in (pinned_note(persistent_guides) if isinstance(persistent_guides, dict)
                                                else "", guidance or "") if t)
            persona = chat_file_data.get("persona") if isinstance(chat_file_data.get("persona"), dict) else {}
            persona_text = (persona.get("description") if persona.get("name")
                            else getattr(user, "persona_description", "")) or ""
            card_text = "\n".join(t for t in (persona_text, character.description or "", character.scenario or "") if t)
            lore = activate(load_worldbook(wb), scan_messages, notes_text=notes_text, card_text=card_text)
            # Text rules placed on lore entries (SillyTavern's "World Info" placement)
            from mainapp import presets, regex_rules
            rules = [r for r in regex_rules.for_chat(presets.normalize(presets.get_active(user).data), character, user)
                     if r["mode"] in ("saved", "prompt")]
            if any(regex_rules.LORE in r["placement"] for r in rules):
                names = {"char": character.name, "user": getattr(user, "persona_name", "") or user.username}
                lore["entries"] = [{**e, "content": regex_rules.run(rules, "saved", regex_rules.run(
                    rules, "prompt", e["content"], "lore", names), "lore", names)} for e in lore["entries"]]
            world_info_text = format_for_prompt(lore["entries"])
            if world_info_text:
                system_prompts["WorldInfo"] = world_info_text
            lore_report = {"book": wb.title, "report": lore["report"],
                           "notes": lore["notes"], "tokens_used": lore["tokens_used"]}
        except Exception as e:
            logging.getLogger(__name__).warning("Lorebook activation error: %s", e)
            lore_report = {"book": worldbook_slug, "report": [], "notes": [f"Lorebook error: {e}"]}

    # Story trackers the user chose to add to the prompt
    from mainapp import game
    from mainapp import extras
    kinds = extras.kinds_for(user)
    tracker_config = normalize_tracker_config(character.tracker_config, game.mode_for(user, character),
                                              "milestones" in kinds, "keepsakes" in kinds)
    story_state = format_trackers(tracker_config, normalize_tracker_state(chat_file_data.get("trackers"), tracker_config))
    # Story systems (meters, story time, events happening now; see mainapp/story.py)
    from mainapp import story
    systems = story.systems_of(character)
    if systems:
        st = story.state_of(chat_file_data.get("story") if story_values is None else story_values, systems)
        story_text = story.format_for_prompt(systems, st)
        if story_text:
            story_state = (story_state + "\n\n" if story_state else "") + story_text
    # 💞 The relationship matrix: how the card's people feel about whoever is here, in words (never the user's own)
    from mainapp import relations
    rel = relations.settings_of(user)
    if rel["scope"] != "off" and chat_file_data.get("relations"):
        cast = list(relations.cast_of(character))
        persona = chat_file_data.get("persona") if isinstance(chat_file_data.get("persona"), dict) else {}
        you = persona.get("name") or getattr(user, "persona_name", None) or user.name or user.username or "Stranger"
        present = [you] + (cast if rel["scope"] == "all" else [])
        rel_state = relations.normalize(chat_file_data["relations"])
        relations.follow_user(rel_state, you, cast)  # a renamed persona keeps its relationships (saved on the next update)
        feelings = relations.for_prompt(rel_state, cast, present)
        if feelings:
            story_state = (story_state + "\n\n" if story_state else "") + feelings
    # 🧭 Story direction (the chat's own, else the card's): one line that keeps scenes on what the story is about
    from mainapp import story_direction
    persona_now = chat_file_data.get("persona") if isinstance(chat_file_data.get("persona"), dict) else {}
    direction = story_direction.line_for(
        story_direction.of_chat(chat_file_data, character),
        persona_now.get("name") or getattr(user, "persona_name", None) or user.name or user.username)
    if direction:
        story_state = (story_state + "\n\n" if story_state else "") + direction
    from mainapp import html_objects, speaker_colors
    colours = speaker_colors.for_prompt(speaker_colors.settings(character))
    if colours:
        story_state = (story_state + "\n\n" if story_state else "") + colours
    designs = html_objects.designs_for_prompt(chat_file_data.get("designs") or {})
    if designs:
        story_state = (story_state + "\n\n" if story_state else "") + designs
    if story_state:
        system_prompts["StoryState"] = story_state

    if summary:
        system_prompts["StorySummary"] = f"PREVIOUS STORY SUMMARY: {summary}\n(Older messages are omitted. Rely on this context.)"
    if persistent_guides and isinstance(persistent_guides, dict):
        from mainapp.views import pinned_note
        note = pinned_note(persistent_guides)
        if note:
            system_prompts["WorldContext"] = f"Pinned note from the user, for every reply:\n{note}"

    if guidance:
        system_prompts["DirectorNote"] = DIRECTOR_NOTE.format(note=guidance.strip())
        try:  # director mode: the note says the scene is written in full, their own character included
            from mainapp import presets
            from mainapp.bulba import control
            if control.mode_of(presets.normalize(presets.get_active(user).data)) == "director":
                from mainapp.views import prompt_names
                persona = chat_file_data.get("persona") if isinstance(chat_file_data.get("persona"), dict) else {}
                system_prompts["DirectorNote"] += control.note_tail(prompt_names(user, character, persona)["user"])
        except Exception as e:  # never lose the note itself
            logging.getLogger(__name__).warning("Director mode check failed: %s", e)

    # LoreReport is not sent to the model; it's shown in the chat tools menu
    return {"SystemPrompts": system_prompts, "LoreReport": lore_report}



def get_elevenlabs_key(user):
    """ElevenLabs API key for the user, or None if they have not set one."""
    api_config = ApiConfig.objects.filter(user=user).first()
    return api_config.eleven_key if api_config and api_config.eleven_key else None
