"""
✉️ Mail: the long, considered voice next to the chats' quick bubbles.

Each conversation (a subject) belongs to one phone chat, its world: the characters in that chat write and answer there,
and that chat remembers the letters. Characters answer your letters after a while (the reply is written when it's due,
so it knows what happened since), send the email they promised in the chat (`[EMAIL: subject | what it's about]`), and,
where a chat said yes, write on their own when something in the chat calls for a letter. Letters carry attachments:
photos (yours uploaded, theirs drawn when you open them) and files.

Stored as ScreenEntry(kind="mail"): title = subject; data = {"messages": [letter], "pending": [{slug, at, why}],
"to": [slugs], "starred": bool}. A letter: {id, sender, sender_slug, to, body, at, ts, attachments, read}.
"""
import json
import logging
import random
import re
import time
import uuid

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from mainapp import ai_client, messenger
from mainapp.models import MessengerThread, ScreenEntry

log = logging.getLogger(__name__)

MAX_LETTERS = 100
MAX_ATTACHMENTS = 6
REPLY_DELAY = (12 * 60, 150 * 60)    # a reply to your letter: twelve minutes to two and a half hours
PROMISE_DELAY = (3 * 60, 25 * 60)    # the email they said they'd send in the chat
QUIET_AFTER = 40 * 60                # a chat this long quiet may turn into a letter (where the chat said yes)
NEW_MESSAGES = 8                     # ...if this much happened in it since the last look
DAILY_CAP = 2                        # letters on their own, per day, across all chats

LETTER_RULES = """MAIL, NOT TEXTING: this is an email from {name}, not a chat message.
- Written the way {name} writes when they sit down to write: their own voice and habits, but whole sentences and
  paragraphs, as long as the subject needs (a few lines to a few paragraphs). A greeting and a sign-off only if they'd
  use them, in their own style.
- It's about the subject and the letters so far, knowing everything that happened in the chat up to now; it may say
  what's easier to write than to text (an apology, an explanation, a plan, a confession, details, a list).
- No TeleChat tags, no |||BUBBLE|||, no stage directions or narration: only what they type.
- Attachments only when they'd really attach something: a photo they took ("photo": what it shows, with "No people:"
  first when they're not in it), or a file they wrote ("file": a name and its full text content: a list, a schedule,
  notes, a poem, a draft). Most letters have none. Never claim an attachment that isn't in the list."""

LETTER_JSON = ('Answer with JSON only: {"subject": "the subject line (for a new conversation)", "body": "the letter", '
               '"attachments": [{"kind": "photo", "prompt": "what the photo shows"} | '
               '{"kind": "file", "name": "name.txt", "content": "the full text"}]}')


# ---------------------------------------------------------------------------------------------------------------
# Letters
# ---------------------------------------------------------------------------------------------------------------

def _now_iso():
    return timezone.now().isoformat()


def letters(entry):
    """The delivered letters, each with an id (the first Mail stored them without one)."""
    out = []
    for i, m in enumerate((entry.data or {}).get("messages") or []):
        if isinstance(m, dict) and str(m.get("body") or "").strip():
            out.append({"id": m.get("id") or f"old{i}", "sender": m.get("sender") or "", "sender_slug": m.get("sender_slug") or "user",
                        "to": m.get("to") or [], "body": m.get("body"), "at": m.get("at") or "", "ts": m.get("ts") or 0,
                        "attachments": [a for a in m.get("attachments") or [] if isinstance(a, dict)],
                        "read": m.get("read", True) if m.get("sender_slug", "user") != "user" else True})
    return out


def _photo_url(value):
    value = str(value or "").strip()[:500]
    if value.startswith("/") and not value.startswith("//") or re.match(r"^https?://", value):
        return value
    raise ValueError("That picture can't be attached.")


def clean_attachments(user, thread, raw):
    """What the user attaches: an uploaded or chat photo, a text file, or a Drive document of this chat."""
    out = []
    for a in (raw if isinstance(raw, list) else [])[:MAX_ATTACHMENTS]:
        if not isinstance(a, dict):
            continue
        kind = a.get("kind")
        if kind == "photo":
            out.append({"kind": "photo", "url": _photo_url(a.get("url")), "prompt": str(a.get("caption") or a.get("prompt") or "")[:300]})
        elif kind == "file":
            content = str(a.get("content") or "")[:30000]
            if content.strip():
                out.append({"kind": "file", "name": str(a.get("name") or "note.txt")[:120], "content": content})
        elif kind == "doc":
            doc = ScreenEntry.objects.filter(owner=user, thread=thread, kind="document", pk=int(a.get("id") or 0)
                                             if str(a.get("id") or "").isdigit() else 0).first()
            if doc:
                out.append({"kind": "file", "name": doc.title[:110] + ".txt", "content": doc.body[:30000]})
    return out


def _their_attachments(raw):
    out = []
    for a in (raw if isinstance(raw, list) else [])[:3]:
        if not isinstance(a, dict):
            continue
        if a.get("kind") == "photo" and str(a.get("prompt") or "").strip():
            out.append({"kind": "photo", "prompt": str(a["prompt"]).strip()[:500], "url": ""})
        elif a.get("kind") == "file" and str(a.get("content") or "").strip():
            out.append({"kind": "file", "name": str(a.get("name") or "note.txt").strip()[:120], "content": str(a["content"])[:30000]})
    return out


def describe(letter):
    """A letter for a prompt: who, when, the text and what was attached."""
    att = "; ".join(f"photo: {a.get('prompt') or 'a photo'}" if a.get("kind") == "photo"
                    else f"file {a.get('name')}: {str(a.get('content') or '')[:600]}" for a in letter.get("attachments") or [])
    when = ""
    if letter.get("ts"):
        when = timezone.localtime(timezone.datetime.fromtimestamp(letter["ts"], tz=timezone.get_current_timezone())).strftime("%a %d %b %H:%M")
    return f"[{when}] {letter['sender']}: {letter['body'][:3000]}" + (f"\n(attached: {att})" if att else "")


def _append(entry, letter):
    data = dict(entry.data or {})
    history = [m for m in data.get("messages") or [] if isinstance(m, dict)]
    if len(history) >= MAX_LETTERS:
        raise ValueError("This conversation has 100 letters; start a new subject.")
    history.append(letter)
    data["messages"] = history
    entry.data = data


def _letter(sender, slug, to, body, attachments, read):
    return {"id": uuid.uuid4().hex[:10], "sender": sender, "sender_slug": slug, "to": to, "body": body,
            "at": _now_iso(), "ts": time.time(), "attachments": attachments, "read": read}


def recipients(thread, slugs):
    chars = list(thread.characters.all())
    picked = [c for c in chars if c.slug in (slugs or [])]
    return picked or chars[:1]


def schedule(entry, characters, delay=REPLY_DELAY, why="reply"):
    """Their answer comes later; it's written when it's due (so it knows what happened since)."""
    data = dict(entry.data or {})
    pending = [p for p in data.get("pending") or [] if isinstance(p, dict) and p.get("slug") not in {c.slug for c in characters}]
    for i, c in enumerate(characters[:2]):
        pending.append({"slug": c.slug, "at": time.time() + random.randint(*delay) + i * 600, "why": why})
    data["pending"] = pending
    entry.data = data


# ---------------------------------------------------------------------------------------------------------------
# What the characters write
# ---------------------------------------------------------------------------------------------------------------

def _ask_letter(user, thread, character, task_text):
    from mainapp import thinking
    msgs = messenger.build_messenger_prompt(user, thread)
    msgs.append({"role": "system", "content": LETTER_RULES.format(name=character.name)})
    msgs.append({"role": "user", "content": task_text + "\n\n" + LETTER_JSON})
    raw = ai_client.complete(user, "chat", msgs, max_tokens=2600, temperature=0.85)
    _, answer = thinking.split(raw or "")
    data = messenger._read_json(answer)
    if not str(data.get("body") or "").strip():
        body = messenger.strip_stage_directions(str(answer or "").strip())
        if body.startswith("{"):
            raise ai_client.AIError("The letter came back unreadable. Try again.")
        data = {"body": body}
    data["body"] = str(data["body"]).strip()[:30000]
    if not data["body"]:
        raise ai_client.AIError("The letter came back empty. Try again.")
    return data


def write_reply(user, entry, character, why="reply"):
    """✍️ Their letter in this conversation, now. Appends it to `entry` (not saved)."""
    thread = entry.thread
    so_far = "\n\n".join(describe(m) for m in letters(entry)[-8:]) or "(no letters yet)"
    if why == "reply":
        task = f"Write {character.name}'s reply to the latest letter."
    elif why.startswith("promise:"):
        task = (f"In the chat, {character.name} said they'd email about this: {why[8:]}. Write that email now, "
                "exactly what they promised (and only what fits it).")
    else:
        task = f"Write {character.name}'s next letter in this conversation: {why}"
    data = _ask_letter(user, thread, character,
                       f"EMAIL CONVERSATION \"{entry.title}\" (between {messenger.user_name_for(user, messenger.thread_data(thread))} and "
                       f"{', '.join(c.name for c in thread.characters.all())}):\n{so_far}\n\n{task}")
    prof = messenger.char_profile(character)
    letter = _letter(prof["display_name"], character.slug, ["user"], data["body"], _their_attachments(data.get("attachments")), False)
    _append(entry, letter)
    return letter


def chat_notice(user, thread, entry, sender):
    """📧 The chat shows that an email came (a tap away in Mail)."""
    data = messenger.thread_data(thread)
    data["messages"].append({"id": uuid.uuid4().hex[:10], "role": "system", "ts": time.time(),
                             "time": timezone.localtime().strftime("%H:%M"), "mail_id": entry.pk,
                             "text": f"📧 {sender} emailed you: “{entry.title}”"})
    messenger.save_thread_data(thread, data)


def deliver_due(user, limit=1):
    """Replies whose time has come are written and delivered (one per call by default: each is a model call)."""
    now = time.time()
    done = 0
    for entry in ScreenEntry.objects.filter(owner=user, kind="mail").select_related("thread"):
        due = [p for p in (entry.data or {}).get("pending") or [] if isinstance(p, dict) and float(p.get("at") or 0) <= now]
        for p in due:
            if done >= limit:
                return done
            character = entry.thread.characters.filter(slug=p.get("slug")).first()
            data = dict(entry.data or {})
            data["pending"] = [q for q in data.get("pending") or [] if q is not p and q != p]
            entry.data = data
            if character is not None:
                try:
                    letter = write_reply(user, entry, character, why=p.get("why") or "reply")
                except ai_client.AIError as exc:  # tried again on a later check
                    log.info("mail: no reply from %s yet: %s", character.name, exc)
                    p["at"] = now + 600
                    p["tries"] = int(p.get("tries") or 0) + 1
                    if p["tries"] < 4:
                        entry.data["pending"].append(p)
                    entry.save(update_fields=["data", "updated"])
                    return done
                entry.save()
                chat_notice(user, entry.thread, entry, letter["sender"])
            else:
                entry.save(update_fields=["data", "updated"])
            done += 1
    return done


def promise(user, thread, character, subject, gist=""):
    """📩 In the chat they said they'd email you: the email comes a few minutes later, as promised."""
    subject = re.sub(r"\s+", " ", str(subject or "")).strip()[:200] or "(no subject)"
    entry = ScreenEntry(owner=user, thread=thread, kind="mail", title=subject, body="", data={"messages": [], "to": [character.slug]})
    schedule(entry, [character], delay=PROMISE_DELAY, why="promise:" + (str(gist or subject).strip()[:400]))
    entry.save()
    return entry


def _settings(user):
    from mainapp.models import ChatSettings
    obj, _ = ChatSettings.objects.get_or_create(author=user)
    return obj


def today_count(user):
    day = (_settings(user).appearance or {}).get("mail_day") or {}
    return int(day.get(timezone.localdate().isoformat()) or 0) if isinstance(day, dict) else 0


def _spend(user):
    obj = _settings(user)
    app = dict(obj.appearance or {})
    app["mail_day"] = {timezone.localdate().isoformat(): today_count(user) + 1}
    obj.appearance = app
    obj.save(update_fields=["appearance"])


ON_ITS_OWN = """Something happened in the chat lately. Would one of them write {user} an EMAIL about it now, instead of
texting? Only when a letter is what a real person would send: an apology or explanation that's easier to write than
to say, a confession, a plan or details someone asked for, something they wrote (a list, a draft, a poem), news that
needs room, a work or formal matter. Usually the answer is no.
If no: {{"send": false}}. If yes, from whom (one of: {slugs}) and the letter:
{{"send": true, "from": "slug", "subject": "...", "body": "...", "attachments": []}}"""


def live_tick(user, threads):
    """✉️ From the phone's background check: at most one letter on its own, from a chat that said yes, gone quiet
    after enough happened (or after an episode). Returns the entry or None."""
    from django.core.cache import cache
    if today_count(user) >= DAILY_CAP:
        return None
    now = time.time()
    for t in threads:
        raw = t.data or {}
        if not raw.get("mail_live"):
            continue
        data = messenger.thread_data(t)
        msgs = messenger.delivered(data.get("messages") or [])
        last = messenger.ts_of(msgs[-1]) if msgs else 0
        fresh = len(msgs) - int(raw.get("mail_mark") or 0)
        episode = raw.get("mail_after_episode") or ""
        if not (episode or (fresh >= NEW_MESSAGES and last and now - last >= QUIET_AFTER)):
            continue
        if not cache.add(f"mail-live:{user.pk}", 1, 900):
            return None
        chars = list(t.characters.all())
        entry = None
        try:
            from mainapp import thinking
            msgs_p = messenger.build_messenger_prompt(user, t)
            msgs_p.append({"role": "system", "content": LETTER_RULES.format(name=" / ".join(c.name for c in chars))})
            msgs_p.append({"role": "user", "content": (f"(After the episode: {episode})\n" if episode else "") + ON_ITS_OWN.format(
                user=messenger.user_name_for(user, data), slugs=", ".join(c.slug for c in chars))})
            raw_answer = ai_client.complete(user, "chat", msgs_p, max_tokens=2600, temperature=0.85)
            _, answer = thinking.split(raw_answer or "")
            got = messenger._read_json(answer)
            sender = next((c for c in chars if c.slug == got.get("from")), chars[0] if chars else None)
            body = str(got.get("body") or "").strip()[:30000]
            if got.get("send") and sender is not None and body:
                prof = messenger.char_profile(sender)
                entry = ScreenEntry(owner=user, thread=t, kind="mail", body="", data={"messages": [], "to": [sender.slug]},
                                    title=re.sub(r"\s+", " ", str(got.get("subject") or "")).strip()[:200] or "(no subject)")
                _append(entry, _letter(prof["display_name"], sender.slug, ["user"], body, _their_attachments(got.get("attachments")), False))
                entry.save()
                _spend(user)
                chat_notice(user, t, entry, prof["display_name"])
        except ai_client.AIError as exc:
            log.info("mail: no letter on its own: %s", exc)
        t.refresh_from_db(fields=["data"])
        t.data = {**(t.data or {}), "mail_mark": len(msgs), "mail_after_episode": ""}
        t.save(update_fields=["data"])
        return entry
    return None


def tick(user, threads):
    """The background check's share: due replies first, then (maybe) a letter on its own."""
    from django.core.cache import cache
    if not cache.add(f"mail-tick:{user.pk}", 1, 45):
        return
    if not deliver_due(user):
        live_tick(user, threads)


# ---------------------------------------------------------------------------------------------------------------
# What the chat knows
# ---------------------------------------------------------------------------------------------------------------

def chat_block(thread, limit=3):
    """EMAIL in this chat's prompt: the latest conversations' last letters (they wrote them; they remember)."""
    lines = []
    for entry in ScreenEntry.objects.filter(owner_id=thread.user_id, thread=thread, kind="mail")[:limit]:
        ls = letters(entry)
        if not ls:
            continue
        lines.append(f"- “{entry.title}”: " + " / ".join(describe(m)[:500] for m in ls[-2:]))
    if not lines:
        return ""
    return ("EMAIL between {user} and them (in Mail; they remember what they wrote and read; bring it up only when it "
            "would come up):\n" + "\n".join(lines))


# ---------------------------------------------------------------------------------------------------------------
# Write for me
# ---------------------------------------------------------------------------------------------------------------

def write_for_me(user, thread, entry=None, hint=""):
    """✍️ Penafora writes the user's letter: their draft made proper, or one from scratch, in how they write."""
    data = messenger.thread_data(thread)
    me = messenger.user_name_for(user, data)
    _, who, chat = messenger._chat_brief(user, thread)
    style = messenger.my_style(user, data)
    so_far = "\n\n".join(describe(m) for m in letters(entry)[-6:]) if entry else ""
    names = ", ".join(c.name for c in thread.characters.all())
    prompt = (f"You are Penafora, helping {me} write an email to {names}.\n"
              + (f"Who {me} is here: {who}\n" if who else "")
              + (f"How {me} writes (follow it, in the written register of an email): {style}\n" if style else "")
              + f"\nTheir chat lately:\n{chat or '(nothing yet)'}\n"
              + (f"\nThe email conversation “{entry.title}” so far:\n{so_far}\n" if so_far else "")
              + ((f"\n{me}'s draft or direction, to make into a proper email (keep what they mean, add nothing new): «{hint}»\n")
                 if hint else f"\nWrite the email {me} would most naturally send now.\n")
              + "Write it as a real email in their own voice: paragraphs, as long as it needs, a greeting and sign-off "
                "only if they'd use them. Never write for the others.\n"
                'Answer with JSON only: {"subject": "a subject line", "body": "the email"}')
    out = messenger.ask_json(user, prompt, need=("body",), max_tokens=1800, task="summary", temperature=0.8)
    return str(out.get("subject") or "").strip()[:200], str(out["body"]).strip()[:30000]


# ---------------------------------------------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------------------------------------------

def packed(entry, members):
    ls = letters(entry)
    pend = [p for p in (entry.data or {}).get("pending") or [] if isinstance(p, dict)]
    return {"id": entry.pk, "thread_id": entry.thread_id, "subject": entry.title, "letters": ls,
            "to": (entry.data or {}).get("to") or [], "starred": bool((entry.data or {}).get("starred")),
            "unread": sum(1 for m in ls if not m["read"]),
            "writing": [members.get(p.get("slug"), {}).get("name", "") for p in pend],
            "updated": entry.updated.isoformat()}


def unread_count(user):
    return sum(packed(e, {})["unread"] for e in ScreenEntry.objects.filter(owner=user, kind="mail"))


def inbox(user):
    threads = list(MessengerThread.objects.filter(user=user).prefetch_related("characters").order_by("-updated"))
    members, chats = {}, []
    for t in threads:
        people = []
        for c in t.characters.all():
            prof = messenger.char_profile(c)
            members[c.slug] = {"slug": c.slug, "name": prof["display_name"], "avatar": prof.get("avatar_url") or "",
                               "handle": prof.get("handle") or ""}
            people.append(members[c.slug])
        chats.append({"id": t.id, "title": t.title, "members": people, "live": bool((t.data or {}).get("mail_live"))})
    me = messenger.user_profile(user)
    entries = [packed(e, members) for e in ScreenEntry.objects.filter(owner=user, kind="mail")[:200]]
    return {"mail": [e for e in entries if e["letters"] or e["writing"]], "chats": chats,
            "me": {"name": me.get("display_name") or "You", "avatar": me.get("avatar_url") or "", "handle": me.get("handle") or ""},
            "unread": sum(e["unread"] for e in entries), "cap": DAILY_CAP, "today": today_count(user)}


def _int(v):
    if isinstance(v, bool) or not str(v).isdigit():
        raise ValueError("Unknown mail or chat.")
    return int(v)


def _text(v, n, required=False, what="text"):
    v = str(v or "").strip()
    if required and not v:
        raise ValueError(f"Write the {what} first.")
    return v[:n]


@login_required
def api(request):
    if request.method == "GET":
        return JsonResponse(inbox(request.user))
    if request.method != "POST":
        return JsonResponse({"error": "POST required."}, status=405)
    try:
        body = json.loads(request.body or b"{}")
        if not isinstance(body, dict):
            raise ValueError("Expected an object.")
        user, action = request.user, body.get("action")
        if action in ("compose", "write_for_me", "live", "sources") and not body.get("id"):
            thread = MessengerThread.objects.filter(user=user, pk=_int(body.get("thread_id"))).first()
            if thread is None:
                return JsonResponse({"error": "Chat not found."}, status=404)
            entry = None
        else:
            entry = ScreenEntry.objects.filter(owner=user, kind="mail", pk=_int(body.get("id"))).select_related("thread").first()
            if entry is None:
                return JsonResponse({"error": "That mail isn't here any more."}, status=404)
            thread = entry.thread
        me = messenger.user_profile(user).get("display_name") or "You"

        if action == "compose":  # ✉️ a new conversation: to someone in this chat
            to = recipients(thread, body.get("to"))
            entry = ScreenEntry(owner=user, thread=thread, kind="mail", body="", title=_text(body.get("subject"), 200, True, "subject"),
                                data={"messages": [], "to": [c.slug for c in to]})
            _append(entry, _letter(me, "user", [c.slug for c in to], _text(body.get("body"), 30000, True, "letter"),
                                   clean_attachments(user, thread, body.get("attachments")), True))
            if body.get("ask_reply", True):
                schedule(entry, to)
            entry.save()
        elif action == "reply":
            with transaction.atomic():
                entry = ScreenEntry.objects.select_for_update().get(pk=entry.pk)
                to = recipients(thread, body.get("to") or (entry.data or {}).get("to"))
                _append(entry, _letter(me, "user", [c.slug for c in to], _text(body.get("body"), 30000, True, "letter"),
                                       clean_attachments(user, thread, body.get("attachments")), True))
                if body.get("ask_reply", True):
                    schedule(entry, to)
                entry.save()
        elif action == "reply_now":  # ⏩ don't wait: their answer, written now
            to = recipients(thread, [body.get("slug")] if body.get("slug") else (entry.data or {}).get("to"))
            data = dict(entry.data or {})
            data["pending"] = [p for p in data.get("pending") or [] if p.get("slug") != to[0].slug]
            entry.data = data
            write_reply(user, entry, to[0])
            entry.save()
            _mark_read(entry)
        elif action == "read":
            _mark_read(entry)
        elif action == "star":
            entry.data = {**(entry.data or {}), "starred": bool(body.get("on", True))}
            entry.save(update_fields=["data"])
        elif action == "delete":
            entry.delete()
            return JsonResponse({"deleted": True, **inbox(user)})
        elif action == "draw":  # 🖼️ the photo they attached, drawn when it's opened
            letter = next((m for m in (entry.data or {}).get("messages") or [] if m.get("id") == body.get("letter")), None)
            idx = int(body.get("index") or 0)
            att = (letter or {}).get("attachments") or []
            if not letter or not 0 <= idx < len(att) or att[idx].get("kind") != "photo" or att[idx].get("url"):
                raise ValueError("Nothing to draw there.")
            character = thread.characters.filter(slug=letter.get("sender_slug")).first()
            if character is None:
                raise ValueError("Whoever sent it isn't in this chat any more.")
            url, _ = messenger.generate_messenger_photo(user, character, att[idx]["prompt"], thread=thread)
            att[idx]["url"] = url
            entry.save(update_fields=["data"])
        elif action == "write_for_me":
            subject, text = write_for_me(user, thread, entry, _text(body.get("hint"), 2000))
            return JsonResponse({"subject": subject, "body": text})
        elif action == "forward":  # 💬 a letter (or the whole conversation) into the chat, as a file
            ls = [m for m in letters(entry) if not body.get("letter") or m["id"] == body.get("letter")]
            if not ls:
                raise ValueError("Nothing to forward.")
            data = messenger.thread_data(thread)
            data["messages"].append({"id": uuid.uuid4().hex[:12], "role": "user", "ts": time.time(),
                                     "time": timezone.localtime().strftime("%H:%M"), "text": f"Forwarded email: {entry.title}",
                                     "file": {"name": entry.title[:100] + ".txt",
                                              "content": "\n\n".join(describe(m) for m in ls)[:30000]}})
            messenger.save_thread_data(thread, data)
            return JsonResponse({"forwarded": True, "thread_id": thread.pk})
        elif action == "live":  # letters on their own from this chat
            thread.data = {**(thread.data or {}), "mail_live": bool(body.get("on"))}
            if body.get("on"):  # counted from now: what happened before doesn't all arrive at once
                thread.data["mail_mark"] = len(messenger.delivered(messenger.thread_data(thread).get("messages") or []))
            thread.save(update_fields=["data"])
        elif action == "sources":  # 📎 what can be attached from this chat: its photos and files, its Drive documents
            from mainapp import screen_apps
            got, _ = screen_apps.receipts(thread)
            items = [{"kind": "photo", "url": r["payload"].get("url"), "caption": r["payload"].get("caption") or r["payload"].get("prompt") or "",
                      "sender": r["sender"]} for r in got if r["kind"] == "photo" and r["payload"].get("url")]
            items += [{"kind": "file", "name": r["payload"].get("name") or "file.txt", "content": r["payload"].get("content") or "",
                       "sender": r["sender"]} for r in got if r["kind"] == "file" and r["payload"].get("content")]
            docs = [{"kind": "doc", "id": d.pk, "name": d.title} for d in ScreenEntry.objects.filter(owner=user, thread=thread, kind="document")[:30]]
            return JsonResponse({"sources": items[-40:][::-1] + docs})
        else:
            raise ValueError("Unknown mail action.")
        out = inbox(user)
        out["open"] = entry.pk if entry is not None and entry.pk else None
        return JsonResponse(out)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except ai_client.AIError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


def _mark_read(entry):
    data = dict(entry.data or {})
    changed = False
    for m in data.get("messages") or []:
        if isinstance(m, dict) and m.get("sender_slug", "user") != "user" and not m.get("read"):
            m["read"] = True
            changed = True
    if changed:
        entry.data = data
        entry.save(update_fields=["data"])
