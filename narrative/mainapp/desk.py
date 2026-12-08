"""
🗂️ Desk: the chat's shared workspace. A calendar (the plans you make in Calendar and the events set in the chats, in
one place), a Drive (documents and every file from the chat, edited together with the characters) and Calls.

Chat events stay where the chat keeps them (thread data "events", on the chat's clock: when one is due the character
texts about it, or rings for a call); plans are ScreenEntry(kind="event") with invitations and reminders (pulse.py).
"""
import datetime
import json
import time
import uuid

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from mainapp import ai_client, messenger, pulse
from mainapp.models import MessengerThread, ScreenEntry


def _names(thread):
    return {c.slug: messenger.char_profile(c)["display_name"] for c in thread.characters.all()}


def calendar(user, threads):
    """Every chat event and plan in these chats, as one list (times are real time, in seconds)."""
    items = []
    for t in threads:
        data = messenger.thread_data(t)
        offset = float(data.get("clock_offset") or 0)
        names = _names(t)
        for e in data["events"]:
            if not e.get("at"):
                continue
            items.append({"key": f"chat:{t.id}:{e.get('id')}", "source": "chat", "id": e.get("id"), "thread_id": t.id,
                          "chat": t.title, "title": e.get("title") or "", "notes": e.get("notes") or "",
                          "at": float(e["at"]) - offset, "story_clock": bool(offset), "minutes": int(e.get("minutes") or 30),
                          "done": bool(e.get("done")), "call": bool(e.get("call")), "by": e.get("by") or "",
                          "with": list(names.values())})
        for p in ScreenEntry.objects.filter(owner=user, thread=t, kind="event"):
            d = p.data or {}
            when = parse_datetime(d.get("when") or "")
            if when is None:
                continue
            at = when.timestamp() - (offset if d.get("clock") == "chat" else 0)
            items.append({"key": f"plan:{p.pk}", "source": "plan", "id": p.pk, "thread_id": t.id, "chat": t.title,
                          "title": p.title, "notes": p.body, "at": at, "story_clock": d.get("clock") == "chat",
                          "minutes": int(d.get("duration_minutes") or 60), "done": bool(d.get("done")),
                          "status": d.get("status") or "planned", "call": bool(d.get("call")), "location": d.get("location") or "",
                          "with": [names.get(s, s) for s in d.get("participants") or names], "revision": p.revision,
                          "reminder_minutes": d.get("reminder_minutes"), "responses": d.get("responses") or []})
    items.sort(key=lambda x: x["at"])
    return items


def _event(data, eid):
    e = next((e for e in data["events"] if e.get("id") == eid), None)
    if e is None:
        raise ValueError("That event isn't in the chat any more.")
    return e


def save_chat_event(user, thread, body):
    """⏰ A chat event, new or changed: what's due, when (real time), and whether it's a call."""
    data = messenger.thread_data(thread)
    offset = float(data.get("clock_offset") or 0)
    title = str(body.get("title") or "").strip()[:120]
    if not title:
        raise ValueError("Give it a title.")
    try:
        at = float(body.get("at"))
    except (TypeError, ValueError):
        raise ValueError("Choose a date and time.")
    e = _event(data, body["id"]) if body.get("id") else None
    if e is None:
        e = {"id": uuid.uuid4().hex[:8], "by": "you"}
        data["events"].append(e)
    e.update(title=title, when=title, notes=str(body.get("notes") or "").strip()[:240], at=at + offset,
             call=bool(body.get("call")), minutes=max(5, min(240, int(body.get("minutes") or 30))))
    if at + offset > messenger.chat_now(data):
        e["done"] = False  # moved later: due again
    messenger.save_thread_data(thread, data)
    return e


def chat_event_to_plan(user, thread, eid):
    """📅 A chat event with more to it (a place, who's coming, an invitation): it becomes a plan."""
    data = messenger.thread_data(thread)
    e = _event(data, eid)
    offset = float(data.get("clock_offset") or 0)
    when = timezone.datetime.fromtimestamp(float(e["at"]) - offset, tz=datetime.timezone.utc)
    raw = {"when": when.isoformat(), "timezone": timezone.get_current_timezone_name(), "status": "confirmed",
           "reminder_minutes": 0, "call": bool(e.get("call"))}
    try:
        details = pulse.normalize(raw)
    except ValueError:
        details = pulse.normalize({**raw, "timezone": "UTC"})
    details = pulse.prepare(details, thread)
    item = ScreenEntry.objects.create(owner=user, thread=thread, kind="event", title=e.get("title") or "Plan",
                                      body=e.get("notes") or "", data=details)
    pulse.sync_event(item)
    data["events"] = [x for x in data["events"] if x.get("id") != eid]  # (one reminder, not two)
    messenger.save_thread_data(thread, data)
    return item


# ---------------------------------------------------------------------------------------------------------------
# Drive
# ---------------------------------------------------------------------------------------------------------------

def files(user, thread):
    """Documents, and every file and photo from the chat (newest first)."""
    from mainapp import screen_apps
    docs = list(ScreenEntry.objects.filter(owner=user, thread=thread, kind="document"))
    imported = {d.data.get("from_message"): d.pk for d in docs if d.data.get("from_message")}
    got, _ = screen_apps.receipts(thread)
    chat = [{"message_id": r["id"], "kind": r["kind"], "sender": r["sender"], "time": r["time"],
             "name": r["payload"].get("name") or r["payload"].get("caption") or r["payload"].get("prompt") or r["kind"],
             "content": r["payload"].get("content") or "", "url": r["payload"].get("url") or r["payload"].get("audio_url") or "",
             "transcript": r["payload"].get("transcript") or "", "doc": imported.get(r["id"])}
            for r in reversed(got) if r["kind"] in ("file", "photo", "voice")]
    from mainapp.models import ScreenDocumentProposal
    proposals = [screen_apps.proposal_payload(p) for p in ScreenDocumentProposal.objects.filter(
        document__owner=user, document__thread=thread, status="pending")[:20]]
    return {"documents": [screen_apps.packed(d) for d in docs], "chat_files": chat, "mail_files": mail_files(user, thread, imported),
            "proposals": proposals}


def _mail_attachments(user, thread):
    """📧 Every photo and file sent in this chat's emails, either way: (id, entry, letter, attachment)."""
    from mainapp import mail
    for e in ScreenEntry.objects.filter(owner=user, thread=thread, kind="mail"):
        for letter in mail.letters(e):
            for i, a in enumerate(letter["attachments"]):
                if a.get("kind") in ("photo", "file"):
                    yield f"mail:{e.pk}:{letter['id']}:{i}", e, letter, a


def mail_files(user, thread, imported=None):
    """The attachments from Mail, newest first, with the subject they came with."""
    out = []
    for mid, e, letter, a in _mail_attachments(user, thread):
        out.append({"message_id": mid, "kind": a["kind"], "source": "mail", "mail_id": e.pk, "subject": e.title,
                    "sender": "user" if letter["sender_slug"] == "user" else letter["sender"], "ts": letter["ts"] or 0,
                    "name": a.get("name") or a.get("prompt") or a["kind"], "content": a.get("content") or "",
                    "url": a.get("url") or "", "doc": (imported or {}).get(mid)})
    out.sort(key=lambda f: -f["ts"])
    return out


def import_file(user, thread, message_id):
    """📝 A file from the chat, opened to work on together: a shared document (once per file)."""
    existing = ScreenEntry.objects.filter(owner=user, thread=thread, kind="document", data__from_message=message_id).first()
    if existing:
        return existing
    if message_id.startswith("mail:"):  # 📧 a file attached to an email
        found = next(((e, letter, a) for mid, e, letter, a in _mail_attachments(user, thread)
                      if mid == message_id and a["kind"] == "file"), None)
        if found is None:
            raise ValueError("That file isn't in Mail any more.")
        e, letter, a = found
        name, content, sender = str(a.get("name") or "Shared file"), a.get("content"), letter["sender"] or "user"
        extra = {"from_mail": e.pk}
    else:
        from mainapp import screen_apps
        got, _ = screen_apps.receipts(thread)
        r = next((r for r in got if r["id"] == message_id and r["kind"] == "file"), None)
        if r is None:
            raise ValueError("That file isn't in the chat any more.")
        name, content, sender, extra = str(r["payload"].get("name") or "Shared file"), r["payload"].get("content"), r["sender"], {}
    return ScreenEntry.objects.create(owner=user, thread=thread, kind="document", title=name.rsplit(".", 1)[0][:200] or name[:200],
                                      body=str(content or "")[:30000],
                                      data={"scope": "shared", "from_message": message_id, "from": sender, **extra})


# ---------------------------------------------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------------------------------------------

def chats(user):
    out = []
    for t in MessengerThread.objects.filter(user=user).prefetch_related("characters").order_by("-updated"):
        people = []
        for c in t.characters.all():
            prof = messenger.char_profile(c)
            people.append({"slug": c.slug, "name": prof["display_name"], "avatar": prof.get("avatar_url") or ""})
        out.append({"id": t.id, "title": t.title, "members": people, "group": len(people) > 1})
    return out


def _thread(user, value):
    if isinstance(value, bool) or not str(value or "").isdigit():
        raise ValueError("Choose a chat.")
    t = MessengerThread.objects.filter(user=user, pk=int(value)).prefetch_related("characters").first()
    if t is None:
        raise LookupError("Chat not found.")
    return t


@login_required
def api(request):
    user = request.user
    try:
        if request.method == "GET":
            what = request.GET.get("what") or "calendar"
            if what == "chats":
                return JsonResponse({"chats": chats(user)})
            if what == "calendar":
                tid = request.GET.get("thread_id")
                threads = [_thread(user, tid)] if tid else list(MessengerThread.objects.filter(user=user).prefetch_related("characters"))
                return JsonResponse({"events": calendar(user, threads), "now": time.time()})
            if what == "files":
                return JsonResponse(files(user, _thread(user, request.GET.get("thread_id"))))
            if what == "calls":
                from mainapp import calls
                return JsonResponse({"calls": calls.history(user, _thread(user, request.GET.get("thread_id")))})
            raise ValueError("Unknown view.")
        if request.method != "POST":
            return JsonResponse({"error": "GET or POST required."}, status=405)
        body = json.loads(request.body or b"{}")
        if not isinstance(body, dict):
            raise ValueError("Expected an object.")
        action, thread = body.get("action"), _thread(user, body.get("thread_id"))
        if action == "event_save":
            e = save_chat_event(user, thread, body)
            return JsonResponse({"event": e, "events": calendar(user, [thread])})
        if action in ("event_done", "event_delete"):
            data = messenger.thread_data(thread)
            e = _event(data, body.get("id"))
            if action == "event_done":
                e["done"] = bool(body.get("done", True))
            else:
                data["events"] = [x for x in data["events"] if x is not e]
            messenger.save_thread_data(thread, data)
            return JsonResponse({"events": calendar(user, [thread])})
        if action == "event_to_plan":
            item = chat_event_to_plan(user, thread, body.get("id"))
            return JsonResponse({"plan": item.pk, "events": calendar(user, [thread])})
        if action == "import_file":
            doc = import_file(user, thread, str(body.get("message_id") or ""))
            return JsonResponse({"document": doc.pk, **files(user, thread)})
        raise ValueError("Unknown action.")
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except ai_client.AIError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
