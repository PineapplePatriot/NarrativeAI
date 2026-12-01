"""📥 Cards from JanitorAI, which only shows them to a logged-in browser (so our server can't fetch them itself).

Two ways in, both from the import page (/main/import/janitor/):
- The bookmark button: on a Janitor card page, their own browser asks Janitor for the card (as Janitor's page
  does) and hands it to our page in another tab. Nothing of theirs (no login, no token) is sent to us: only the card.
- Paste the page: they copy the whole card page and paste it; a cheap model picks out the card's parts.

A definition its creator hid stays hidden: neither way gets around that (no "proxy" tricks).
"""
import io
import json
import re

import requests

from mainapp import ai_client, cards
from mainapp.bulba import cardsearch

AVATAR_URL = "https://ella.janitorai.com/bot-avatars/{}"
MAX_PAGE = 60000
MAX_AVATAR = 10 * 1024 * 1024


class ImportError_(Exception):
    pass


def _png(raw):
    """Any picture -> PNG bytes (None if it isn't one)."""
    from PIL import Image, UnidentifiedImageError
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        return None
    out = io.BytesIO()
    img.convert("RGBA").save(out, "PNG")
    return out.getvalue()


def avatar(c):
    """The card's picture from Janitor's picture server (public), or None."""
    name = str((c or {}).get("avatar") or "").strip()
    if not re.fullmatch(r"[\w.-]{1,200}", name):
        return None
    try:
        resp = requests.get(AVATAR_URL.format(name), timeout=20, headers=cardsearch.HEADERS)
    except requests.RequestException:
        return None
    if not resp.ok or len(resp.content) > MAX_AVATAR:
        return None
    return _png(resp.content)


def from_api(user, c):
    """Janitor's answer about a card, read by their browser -> a new Character."""
    import logging
    if isinstance(c, dict):  # which fields Janitor sends (names and kinds only, never the card's text), to keep up
        logging.getLogger(__name__).info("Janitor import fields: %s", ", ".join(
            f"{k}:{type(v).__name__}{'[' + str(len(v)) + ']' if isinstance(v, list) else ''}" for k, v in sorted(c.items())[:80]))
    try:
        raw, name = cardsearch.janitor_card_from(user, c)
    except cardsearch.CardSiteError as e:
        raise ImportError_(str(e))
    card, _ = cards.read(raw, name)
    return cards.create_character(user, card, avatar(c))


EXTRACT_PROMPT = """You get the text of a JanitorAI character page, copied by the user from their own browser. \
Pick out the character card exactly as written (copy the text, don't rewrite or shorten it). Leave out the site's \
menus, buttons, comments, ratings and ads. Answer with JSON only: {"name": "...", "personality": "the character \
definition / personality", "scenarios": ["...", "..."], "first_messages": ["...", "..."], "example_dialogs": "...", \
"creator_notes": "the public description shown to everyone", "definition_hidden": true or false}. A card can have \
several scenarios or several first messages (alternate greetings): list each one, in the page's order. \
"definition_hidden" is true when the page says the definition is hidden or private, or shows only the public \
description and no personality or first message: then leave personality, scenarios, first_messages and \
example_dialogs empty. Never invent any part."""


def from_page(user, text):
    """The pasted text of a card page -> a new Character (a cheap model picks the parts out)."""
    text = str(text or "").strip()[:MAX_PAGE]
    if len(text) < 80:
        raise ImportError_("That's too short to be a card page. On the card's page, select everything (Ctrl+A, or "
                           "long-press → Select all on a phone), copy, and paste it here.")
    answer = ai_client.complete(user, "bulba", [{"role": "system", "content": EXTRACT_PROMPT},
                                                {"role": "user", "content": text}],
                                max_tokens=12000, temperature=0, response_format={"type": "json_object"})
    try:
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", str(answer or "").strip()).strip())
    except ValueError:
        raise ImportError_("I couldn't read the card out of that page. Try copying the page again, or use the "
                           "bookmark button.")
    if not isinstance(data, dict):
        raise ImportError_("I couldn't read the card out of that page.")
    c = {"name": data.get("name"), "personality": data.get("personality") or "",
         "scenario": data.get("scenario") or "", "scenarios": data.get("scenarios") or [],
         "first_message": data.get("first_message") or "", "first_messages": data.get("first_messages") or [],
         "example_dialogs": data.get("example_dialogs") or "", "description": data.get("creator_notes") or ""}
    if data.get("definition_hidden"):
        c["showdefinition"] = False
    return from_api(user, c)
