"""
📞 Calls: a short one-on-one voice call with a character, cameras off (like a phone call or Telegram call).

What they say shows as captions (or is voiced, when the call has voice on). You talk by typing or with the mic (your
words are transcribed). You can share your screen: a Drive document both of you see; they can change it as you talk
(their edits arrive as a proposal you accept or undo). Calls are short on purpose: TURNS turns at most.
When it ends, the chat gets the call (a log with the transcript) and remembers what was said.

Stored as ScreenEntry(kind="call"): title = what it's about; data = {slug, status, incoming, started, ended,
lines: [{who, text, ts, audio}], doc, voice}.
"""
import json
import logging
import time
import uuid

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone

from mainapp import ai_client, messenger
from mainapp.models import MessengerThread, ScreenDocumentProposal, ScreenEntry

log = logging.getLogger(__name__)

TURNS = 10            # what the user says, at most, in one call
WRAP_UP = 2           # turns before the end when they start wrapping up
MAX_SECONDS = 15 * 60
DOC_CHARS = 8000

CALL_RULES = """VOICE CALL: {name} and {user} are on a voice call right now, cameras off. This is speech, not texting:
- Only what {name} says out loud: 1 to 3 short spoken sentences per turn (a bit more if they're a talker), the way
  they talk: hesitations, "mm", trailing off, interrupting themselves are fine. No emoji, no tags, no stage directions,
  no narration, no markdown.
- React to what {user} just said, in the moment; the call has its own momentum (they can laugh, go quiet, change topic).
- They know everything from the chat; the call is part of the same story.
{doc_rule}- Calls are short: {left}. {wrap}
Answer with JSON only: {{"say": "what they say", "edits": [{{"find": "exact text from the document", "replace": "the new text"}}], "end": false}}
("edits" only when they change the shared document; "end": true only when they hang up after saying goodbye.)"""

DOC_RULE = """- {user} is sharing their screen: the document "{title}" (below). {name} can read it and work on it with
  {user}: to change it, give exact edits (find = text copied exactly from the document, replace = the new text; to
  add at the end, find = ""). Say out loud what they're doing ("let me fix that line…"). Only edit when it helps.
"""


def _lines_text(entry, names):
    return "\n".join(f"{names.get(l['who'], l['who'])}: {l['text']}" for l in (entry.data or {}).get("lines") or [] if l.get("text"))


def _doc(user, entry):
    did = (entry.data or {}).get("doc")
    return ScreenEntry.objects.filter(owner=user, thread=entry.thread, kind="document", pk=did).first() if did else None


def user_turns(entry):
    return sum(1 for l in (entry.data or {}).get("lines") or [] if l.get("who") == "user")


def _speak(user, entry, character, task):
    """One model turn: what they say, edits to the shared document, whether they hang up."""
    from mainapp import thinking
    thread = entry.thread
    data = messenger.thread_data(thread)
    me = messenger.user_name_for(user, data)
    name = messenger.char_profile(character)["display_name"]
    names = {"user": me, character.slug: name, "system": "(call)"}
    doc = _doc(user, entry)
    left = TURNS - user_turns(entry)
    msgs = messenger.build_messenger_prompt(user, thread)
    msgs.append({"role": "system", "content": CALL_RULES.format(
        name=name, user=me,
        doc_rule=DOC_RULE.format(user=me, name=name, title=doc.title) if doc else "",
        left=f"{left} more turn(s) from {me}" if left > 0 else "this is the last turn",
        wrap=("Start wrapping up: they have to go soon (in their own way and reason)." if left <= WRAP_UP else ""))})
    parts = [f"THE CALL SO FAR ({'they called ' + me if (entry.data or {}).get('incoming') else me + ' called them'}"
             + (f", about: {entry.title}" if entry.title else "") + "):\n" + (_lines_text(entry, names) or "(it just connected)")]
    if doc:
        parts.append(f"THE SHARED DOCUMENT \"{doc.title}\" (as it is right now):\n<<<\n{doc.body[:DOC_CHARS]}\n>>>")
    parts.append(task)
    msgs.append({"role": "user", "content": "\n\n".join(parts)})
    raw = ai_client.complete(user, "chat", msgs, max_tokens=900, temperature=0.85)
    _, answer = thinking.split(raw or "")
    got = messenger._read_json(answer)
    say = str(got.get("say") or "").strip() if got else ""
    if not say and answer and not answer.lstrip().startswith("{"):
        say, got = answer.strip(), {}
    say = messenger.strip_stage_directions(say)[:800]
    if not say:
        raise ai_client.AIError("The line dropped for a second. Say that again?")
    return say, (got.get("edits") if isinstance(got.get("edits"), list) else []), bool(got.get("end"))


def _apply_edits(user, entry, character, edits):
    """Their changes to the shared document, as a proposal (accept or undo). Returns the proposal or None."""
    doc = _doc(user, entry)
    if doc is None or not edits:
        return None
    text = doc.body
    for e in edits[:6]:
        if not isinstance(e, dict):
            continue
        find, rep = str(e.get("find") or ""), str(e.get("replace") or "")
        if not find:
            if rep.strip():
                text = text.rstrip("\n") + ("\n" if text.strip() else "") + rep
        elif find in text:
            text = text.replace(find, rep, 1)
    text = text[:30000]
    if text == doc.body:
        return None
    ScreenDocumentProposal.objects.filter(document=doc, status="pending", character_slug=character.slug).update(status="rejected")
    return ScreenDocumentProposal.objects.create(document=doc, base_revision=doc.revision, before=doc.body, after=text,
                                                 character_slug=character.slug, character_name=character.name)


def _voice(user, entry, character, say):
    if not (entry.data or {}).get("voice"):
        return ""
    try:
        return messenger.synthesize_voice_bubble(user, character, say)
    except Exception as exc:  # noqa: BLE001 - captions carry the call
        log.info("calls: no voice for this line: %s", exc)
        return ""


def _add_line(entry, who, text, audio=""):
    data = dict(entry.data or {})
    data["lines"] = [*(data.get("lines") or []), {"who": who, "text": text, "ts": time.time(), **({"audio": audio} if audio else {})}]
    entry.data = data


def _character(entry):
    c = entry.thread.characters.filter(slug=(entry.data or {}).get("slug")).first()
    if c is None:
        raise ValueError("They aren't in this chat any more.")
    return c


def start(user, thread, slug="", about="", doc_id=None, voice=False, incoming=False):
    """☎️ Connect: they pick up (or, when they called, they speak first)."""
    character = thread.characters.filter(slug=slug).first() if slug else thread.characters.first()
    if character is None:
        raise ValueError("There's nobody in this chat to call.")
    doc = ScreenEntry.objects.filter(owner=user, thread=thread, kind="document", pk=doc_id).first() if doc_id else None
    entry = ScreenEntry(owner=user, thread=thread, kind="call", title=str(about or "").strip()[:200], body="",
                        data={"slug": character.slug, "status": "live", "incoming": bool(incoming), "started": time.time(),
                              "lines": [], "doc": doc.pk if doc else None, "voice": bool(voice)})
    say, _, _ = _speak(user, entry, character, (
        f"They called {messenger.user_name_for(user, messenger.thread_data(thread))} and the call just connected: "
        f"say why they called, the way they'd open a call." if incoming else
        "The call just connected: they picked up. How do they answer? (Just the first line, short.)"))
    _add_line(entry, character.slug, say, _voice(user, entry, character, say))
    entry.save()
    return entry


def turn(user, entry, text="", doc_body=None):
    """🗣 What the user says (and their edits on the shared screen); then them."""
    data = entry.data or {}
    if data.get("status") != "live":
        raise ValueError("This call has ended.")
    character = _character(entry)
    doc = _doc(user, entry)
    if doc is not None and doc_body is not None and str(doc_body)[:30000] != doc.body:  # 🖥 typed on the shared screen
        doc.body = str(doc_body)[:30000]
        doc.revision += 1
        doc.save(update_fields=["body", "revision", "updated"])
    text = str(text or "").strip()[:1500]
    if text:
        _add_line(entry, "user", text)
    out_of_time = user_turns(entry) >= TURNS or time.time() - float(data.get("started") or time.time()) > MAX_SECONDS
    task = ("That was the last thing: they say goodbye and hang up now (end: true)." if out_of_time
            else "Their next line." if text else "They're working on the shared document quietly; say what they notice or do.")
    say, edits, ended = _speak(user, entry, character, task)
    proposal = _apply_edits(user, entry, character, edits)
    _add_line(entry, character.slug, say, _voice(user, entry, character, say))
    entry.save()
    if ended or out_of_time:
        end(user, entry, by=character.slug)
    return entry, proposal


def share(user, entry, doc_id):
    """🖥 Share a document on the call (or stop sharing)."""
    doc = ScreenEntry.objects.filter(owner=user, thread=entry.thread, kind="document", pk=doc_id).first() if doc_id else None
    data = dict(entry.data or {})
    data["doc"] = doc.pk if doc else None
    entry.data = data
    _add_line(entry, "system", f"🖥 You shared “{doc.title}”" if doc else "🖥 You stopped sharing")
    entry.save()
    return doc


def minutes(entry):
    d = entry.data or {}
    return max(1, round((float(d.get("ended") or time.time()) - float(d.get("started") or time.time())) / 60))


def transcript(entry):
    names = {"user": "You", (entry.data or {}).get("slug"): (entry.data or {}).get("name") or (entry.data or {}).get("slug"), "system": "—"}
    return _lines_text(entry, names)


def end(user, entry, by="user"):
    """☎️ Hang up: the chat gets the call (and remembers it)."""
    data = dict(entry.data or {})
    if data.get("status") != "live":
        return entry
    character = entry.thread.characters.filter(slug=data.get("slug")).first()
    name = messenger.char_profile(character)["display_name"] if character else "them"
    data.update(status="ended", ended=time.time(), ended_by=by, name=name)
    entry.data = data
    entry.save()
    chat = messenger.thread_data(entry.thread)
    chat["messages"].append({"id": uuid.uuid4().hex[:10], "role": "system", "ts": time.time(),
                             "time": timezone.localtime().strftime("%H:%M"),
                             "text": f"📞 Call with {name} · {minutes(entry)} min" + (f" · {entry.title}" if entry.title else ""),
                             "call_log": {"id": entry.pk, "minutes": minutes(entry)},
                             "file": {"name": f"call-{name}.txt", "content": transcript(entry)[:30000]}})
    messenger.save_thread_data(entry.thread, chat)
    return entry


def decline(user, thread, slug, about=""):
    """🔕 Their call, not answered."""
    character = thread.characters.filter(slug=slug).first()
    name = messenger.char_profile(character)["display_name"] if character else "them"
    chat = messenger.thread_data(thread)
    chat["messages"].append({"id": uuid.uuid4().hex[:10], "role": "system", "ts": time.time(),
                             "time": timezone.localtime().strftime("%H:%M"), "text": f"📵 You declined {name}'s call"})
    messenger.save_thread_data(thread, chat)


def chat_block(thread):
    """The latest call (within three days), for the chat's prompt: they remember what was said."""
    entry = ScreenEntry.objects.filter(owner_id=thread.user_id, thread=thread, kind="call", data__status="ended").first()
    if entry is None or time.time() - float((entry.data or {}).get("ended") or 0) > 3 * 86400:
        return ""
    when = timezone.localtime(timezone.datetime.fromtimestamp(entry.data["ended"], tz=timezone.get_current_timezone())).strftime("%a %H:%M")
    return (f"THE LAST PHONE CALL ({when}, {minutes(entry)} min{', about ' + entry.title if entry.title else ''}; "
            "it happened, they remember it):\n" + transcript(entry)[-1800:])


def packed(entry):
    d = entry.data or {}
    return {"id": entry.pk, "thread_id": entry.thread_id, "about": entry.title, "slug": d.get("slug"), "status": d.get("status"),
            "incoming": bool(d.get("incoming")), "started": d.get("started"), "ended": d.get("ended"), "lines": d.get("lines") or [],
            "doc": d.get("doc"), "voice": bool(d.get("voice")), "turns_left": max(0, TURNS - user_turns(entry)),
            "minutes": minutes(entry) if d.get("ended") else None}


def history(user, thread):
    return [packed(e) for e in ScreenEntry.objects.filter(owner=user, thread=thread, kind="call")[:30]]


@login_required
def api(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required."}, status=405)
    from mainapp import screen_apps
    user = request.user
    try:
        body = json.loads(request.body or b"{}")
        if not isinstance(body, dict):
            raise ValueError("Expected an object.")
        action = body.get("action")
        if action in ("start", "decline"):
            thread = MessengerThread.objects.filter(user=user, pk=int(body.get("thread_id") or 0)).first()
            if thread is None:
                return JsonResponse({"error": "Chat not found."}, status=404)
            if action == "decline":
                decline(user, thread, str(body.get("slug") or ""), str(body.get("about") or ""))
                return JsonResponse({"declined": True})
            live = ScreenEntry.objects.filter(owner=user, kind="call", data__status="live")
            for old in live:  # one call at a time
                end(user, old)
            entry = start(user, thread, str(body.get("slug") or ""), str(body.get("about") or ""),
                          int(body["doc"]) if str(body.get("doc") or "").isdigit() else None,
                          bool(body.get("voice")), bool(body.get("incoming")))
            return JsonResponse({"call": packed(entry)})
        entry = ScreenEntry.objects.filter(owner=user, kind="call", pk=int(body.get("id") or 0)).select_related("thread").first()
        if entry is None:
            return JsonResponse({"error": "That call isn't here any more."}, status=404)
        proposal = None
        if action == "turn":
            entry, proposal = turn(user, entry, body.get("text") or "", body.get("doc_body"))
        elif action == "share":
            share(user, entry, int(body["doc"]) if str(body.get("doc") or "").isdigit() else None)
        elif action == "voice":
            entry.data = {**(entry.data or {}), "voice": bool(body.get("on"))}
            entry.save(update_fields=["data"])
        elif action == "end":
            end(user, entry)
        else:
            raise ValueError("Unknown call action.")
        doc = _doc(user, entry)
        return JsonResponse({"call": packed(entry), "doc": screen_apps.packed(doc) if doc else None,
                             "proposal": screen_apps.proposal_payload(proposal) if proposal else None})
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except ai_client.AIError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
