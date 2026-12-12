"""Apply and Undo for Penafora's proposals. Nothing Penafora suggests changes anything until the user applies it."""
from django.utils.text import slugify

from mainapp import presets, starters
from mainapp.bulba import tune


class ProposalError(Exception):
    pass


def _find(session, pid):
    p = next((p for p in session.proposals if p["id"] == pid), None)
    if p is None:
        raise ProposalError("No such proposal.")
    return p


def _unique_slug(user, name):
    from mainapp.models import Character
    base = f"{slugify(user.username)}-{slugify(name) or 'character'}"[:240]
    slug, n = base, 2
    while Character.objects.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def apply(session, pid):
    """Carries out a pending proposal. Returns a short note for the page."""
    from users.views import _extras_state, apply_extras
    from mainapp.models import Character, Preset
    p = _find(session, pid)
    if p["status"] != "pending":
        raise ProposalError("This proposal was already handled.")
    user, data = session.user, p["payload"]

    if p["kind"] in ("extras", "memory"):  # memory: the Fast route's chat memory step, an extras change too
        before = _extras_state(user)
        error = apply_extras(user, data)
        if error:
            raise ProposalError(error)
        p["undo"] = {"summary": before["summary"], "trackers": before["trackers"], "memory": before["memory"],
                     "jobs_context": before["jobs_context"],
                     "sprites": before["sprites"], "background": before["background"], "game": before["game"],
                     "story_extras": before["story_extras"], "ideas": before["ideas"], "watch": before["watch"],
                     "fix_model": before["fix_model"], "chat_context_restore": before["chat_context_restore"],
                     "thinking": before["thinking"], "background_thinking": before["background_thinking"]}
        note = "Extras saved."
    elif p["kind"] == "preset":
        from mainapp.bulba.agent import build_preset
        previous = presets.get_active(user)
        obj = starters.apply(user, data["starter"])
        preset = build_preset(data)
        extras = presets.normalize(obj.data)["extras"]  # keeps the starter's credit
        from mainapp import mature
        obj.data = mature.keep(user, {**preset, "extras": {**extras, "bulba": {"session": session.id}}})
        obj.name = presets.unique_name(user, data.get("name") or obj.name, exclude_id=obj.id)
        obj.save()
        p["undo"] = {"created": obj.id, "previous": previous.id}
        note = f"“{obj.name}” is now your active preset."
        if data.get("control") == "director":  # directing reads best as a book: replies as chapters
            from mainapp.views import _appearance, set_layout
            p["undo"]["layout"] = _appearance(user)["layout"]
            set_layout(user, "book")
            note += " Chats now read as a book (Book/Chat switch in the pen menu)."
    elif p["kind"] == "persona" and data.get("chat_id"):  # 🎭 just this chat
        from mainapp import chats
        from mainapp.models import Chat
        chat = Chat.objects.filter(id=data["chat_id"], character__author=user).first()
        if chat is None:
            raise ValueError("That chat is gone.")
        d = chats.read(chat)
        p["undo"] = {"chat_id": chat.id, "persona": d.get("persona") or {}}
        d["persona"] = {"name": data["name"], "description": data["description"]}
        chats.write(chat, d)
        note = "Your persona for this chat is saved (your usual persona stays). The page reloads with it."
    elif p["kind"] == "persona" and data.get("character_id"):  # 🎭 just for this story
        from mainapp import chats
        character = Character.objects.filter(author=user, id=data["character_id"]).first()
        if character is None:
            raise ValueError("That character is gone.")
        persona = {"name": data["name"], "description": data["description"]}
        p["undo"] = {"character_id": character.id, "theme_persona": (character.theme or {}).get("story_persona"),
                     "chats": {}}
        character.theme = {**(character.theme or {}), "story_persona": persona}  # new chats with them start with it
        character.save(update_fields=["theme"])
        for chat in character.chats.all():  # and the chats they already have
            d = chats.read(chat)
            p["undo"]["chats"][str(chat.id)] = d.get("persona") or {}
            d["persona"] = persona
            chats.write(chat, d)
        note = f"Your persona for {character.name}'s story is saved (only there; your usual persona stays)."
    elif p["kind"] == "persona":
        p["undo"] = {"name": user.persona_name, "description": user.persona_description}
        user.persona_name, user.persona_description = data["name"], data["description"]
        user.save(update_fields=["persona_name", "persona_description"])
        note = "Your persona is saved."
    elif p["kind"] == "character":
        character = Character.objects.create(
            name=data["name"], slug=_unique_slug(user, data["name"]), author=user,
            description=data.get("description", ""), scenario=data.get("scenario", ""),
            initial_message=data.get("greeting", ""), personality=data.get("personality", ""),
            example_dialogue=data.get("example_dialogue", ""),
            second_name=data.get("second_name", ""), is_mult=bool(data.get("second_name")))
        if data.get("sections"):  # written as sections: kept, so the card can be edited section by section
            from mainapp import card_sections
            card_sections.apply(character, data["sections"])
            character.save()
        if data.get("direction"):  # 🧭 the story's direction (and its tags)
            from mainapp import story_direction
            story_direction.set_card(character, data["direction"])
        p["undo"] = {"created": character.id}
        p["result"] = {"slug": character.slug}
        copied = []
        if data.get("based_on_id"):  # 🪞 a variant: the chosen parts of the original come along
            from mainapp.bulba import variants
            source = Character.objects.filter(author=user, id=data["based_on_id"]).first()
            if source is not None:
                copied, new_wb = variants.copy_from(source, character, data.get("bring") or [])
                if new_wb:
                    p["undo"]["worldbook"] = new_wb
        if session.mode == "setup":  # the new character is the one Penafora works on now (not one it looked at before)
            session.focus = character
        note = f"{character.name} is ready to chat." + (f" Copied from the original: {', '.join(copied)}." if copied else "")
    elif p["kind"] == "outfit":  # 👗 the same character, other pictures
        from mainapp.bulba import variants
        try:
            note = variants.apply_outfit(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "theme":
        from mainapp.bulba import lore
        try:
            note = lore.apply_theme(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "lore_edit":
        from mainapp.bulba import lore
        try:
            note = lore.apply_lore_edit(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "control":
        from mainapp.bulba import control
        try:
            note = control.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "lorebook":
        from mainapp.bulba import lore
        try:
            note = lore.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] in tune.KINDS:
        try:
            note = tune.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] in ("preset_edit", "card_edit"):  # from Penafora inside a chat
        from mainapp.bulba import doctor
        try:
            note = doctor.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] in ("texting_profile", "texting_chat", "texting_look"):  # from Penafora inside the messenger
        from mainapp.bulba import texting
        try:
            note = texting.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "text_rules":  # the preset's or their own text rules
        from mainapp.bulba import rules
        try:
            note = rules.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "memory_edit":  # the chat's summary or pinned note, from Penafora in a chat
        from mainapp.bulba import memory
        try:
            note = memory.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "preset_switch":  # 📚 another of their presets becomes the active one
        from mainapp.bulba import shelf
        try:
            note = shelf.apply_switch(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] in ("message_fix", "auto_fix"):  # Penafora's polish, asked for in a chat
        from mainapp.bulba import polish
        try:
            note = polish.apply(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    else:
        raise ProposalError("Unknown proposal.")
    p["status"] = "applied"
    return note


def undo(session, pid):
    """Reverses an applied proposal."""
    from users.views import apply_extras
    from mainapp.models import Character, Preset
    from mainapp import chats
    p = _find(session, pid)
    if p["status"] != "applied":
        raise ProposalError("Only applied proposals can be undone.")
    user, before = session.user, p.get("undo") or {}

    if p["kind"] in ("extras", "memory"):  # memory: the Fast route's chat memory step, an extras change too
        apply_extras(user, before)
    elif p["kind"] == "preset":
        Preset.objects.filter(user=user, id=before.get("created")).delete()
        previous = Preset.objects.filter(user=user, id=before.get("previous")).first() or Preset.objects.filter(user=user).first()
        if previous:
            presets.activate(previous)
        if before.get("layout"):
            from mainapp.views import set_layout
            set_layout(user, before["layout"])
    elif p["kind"] == "persona" and before.get("chat_id"):
        from mainapp import chats
        from mainapp.models import Chat
        chat = Chat.objects.filter(id=before["chat_id"], character__author=user).first()
        if chat:
            d = chats.read(chat)
            d["persona"] = before.get("persona") or {}
            chats.write(chat, d)
    elif p["kind"] == "persona" and before.get("character_id"):
        from mainapp import chats
        character = Character.objects.filter(author=user, id=before["character_id"]).first()
        if character:
            theme = dict(character.theme or {})
            if before.get("theme_persona"):
                theme["story_persona"] = before["theme_persona"]
            else:
                theme.pop("story_persona", None)
            character.theme = theme
            character.save(update_fields=["theme"])
            for chat in character.chats.filter(id__in=[int(i) for i in (before.get("chats") or {})]):
                d = chats.read(chat)
                d["persona"] = before["chats"][str(chat.id)]
                chats.write(chat, d)
    elif p["kind"] == "persona":
        user.persona_name, user.persona_description = before.get("name"), before.get("description")
        user.save(update_fields=["persona_name", "persona_description"])
    elif p["kind"] == "character":
        character = Character.objects.filter(author=user, id=before.get("created")).first()
        if character:
            if session.focus_id == character.id:  # Penafora was working on it: on to nothing in particular
                session.focus = None
            for chat in character.chats.all():
                chats.delete(chat)
            character.delete()
        if before.get("worldbook"):  # an imported card's own lore goes with it
            from mainapp.models import Worldbook
            Worldbook.objects.filter(author=user, id=before["worldbook"], characters__isnull=True).delete()
    elif p["kind"] == "outfit":
        from mainapp.bulba import variants
        variants.undo_outfit(session, before)
    elif p["kind"] == "theme":
        from mainapp.bulba import lore
        lore.undo_theme(session, p)
    elif p["kind"] == "picture":
        from mainapp.models import Character
        character = Character.objects.filter(author=user, id=before.get("character_id")).first()
        if character:
            setattr(character, before["field"], before.get("old") or None)
            character.save(update_fields=[before["field"]])
    elif p["kind"] in ("lorebook", "lore_edit"):
        from mainapp.bulba import lore
        lore.undo(session, p)
    elif p["kind"] == "control":
        from mainapp.bulba import control
        control.undo(session, p)
    elif p["kind"] in tune.KINDS:
        tune.undo(session, p)
    elif p["kind"] in ("preset_edit", "card_edit"):
        from mainapp.bulba import doctor
        doctor.undo(session, p)
    elif p["kind"] in ("texting_profile", "texting_chat", "texting_look"):
        from mainapp.bulba import texting
        texting.undo(session, p)
    elif p["kind"] == "preset_switch":
        from mainapp.bulba import shelf
        shelf.undo_switch(session, p)
    elif p["kind"] in ("message_fix", "auto_fix"):
        from mainapp.bulba import polish
        polish.undo(session, p)
    elif p["kind"] == "text_rules":
        from mainapp.bulba import rules
        try:
            rules.undo(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    elif p["kind"] == "memory_edit":
        from mainapp.bulba import memory
        try:
            memory.undo(session, p)
        except ValueError as e:
            raise ProposalError(str(e))
    p["status"] = "undone"
    return "Undone."


def dismiss(session, pid):
    p = _find(session, pid)
    if p["status"] != "pending":
        raise ProposalError("This proposal was already handled.")
    p["status"] = "dismissed"
    return "Dismissed."
