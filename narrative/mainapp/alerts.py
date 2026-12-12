"""🔔 Alerts: one list of what's waiting for you across the Screen.

Read-only: it only gathers what the apps already keep (unread chats, calls that rang, unread mail, Subtext
notifications, plans coming up). Opening an item opens the app it came from, and that app marks it read as usual.
"""
import time

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse

from mainapp import messenger
from mainapp.models import MessengerThread, ScreenEntry

CALLS_FOR = 2 * 86400     # a call that rang stays here two days
RINGING_FOR = 600         # ...and counts as ringing (not missed) for ten minutes, as in the chat
PLANS_AHEAD = 86400       # plans in the next day
PLANS_BEHIND = 3600       # ...and ones that started within the hour


def _avatar(c):
    return messenger.char_profile(c).get("avatar_url") or ""


def _people(thread):
    return {c.slug: c for c in thread.characters.all()}


def _chat_items(user, threads, now):
    items = []
    for t in threads:
        data = messenger.thread_data(t)
        msgs = [m for m in data.get("messages") or [] if isinstance(m, dict)]
        people = _people(t)
        unread = int(data.get("unread") or 0)
        if unread > 0:
            last = next((m for m in reversed(msgs) if m.get("role") == "assistant"), msgs[-1] if msgs else {})
            who = people.get(last.get("sender_slug") or "") or next(iter(people.values()), None)
            text = (last.get("text") or "").strip() or ("📷 A photo" if last.get("image_url") else "🎵 A song" if last.get("song") else "New message")
            items.append({"kind": "chat", "key": f"chat:{t.id}:{last.get('id') or ''}", "thread_id": t.id,
                          "title": t.title, "text": text[:160], "count": unread, "at": float(last.get("ts") or 0),
                          "avatar": _avatar(who) if who else ""})
        rings = [m for m in msgs[-60:] if isinstance(m.get("call_ring"), dict) and now - float(m["call_ring"].get("at") or 0) < CALLS_FOR]
        if rings:
            answered = [e.created.timestamp() for e in ScreenEntry.objects.filter(owner=user, thread=t, kind="call", data__incoming=True)]
            for m in rings:
                ring = m["call_ring"]
                at = float(ring.get("at") or 0)
                if any(at - 5 <= a <= at + RINGING_FOR + 60 for a in answered):
                    continue  # (picked up)
                who = people.get(ring.get("slug") or "")
                name = messenger.char_profile(who)["display_name"] if who else t.title
                items.append({"kind": "call", "key": f"call:{t.id}:{m.get('id') or at}", "thread_id": t.id, "slug": ring.get("slug") or "",
                              "title": name, "text": (ring.get("about") or "").strip()[:160], "at": at,
                              "ringing": now - at < RINGING_FOR, "avatar": _avatar(who) if who else ""})
    return items


def _mail_items(user, now):
    from mainapp import mail
    items = []
    for e in ScreenEntry.objects.filter(owner=user, kind="mail").select_related("thread")[:200]:
        letters = mail.letters(e)
        new = [m for m in letters if not m["read"]]
        if not new:
            continue
        last = new[-1]
        who = None
        if e.thread_id:
            who = _people(e.thread).get(last["sender_slug"])
        name = messenger.char_profile(who)["display_name"] if who else (last["sender"] or "Mail")
        items.append({"kind": "mail", "key": f"mail:{e.pk}:{last['id']}", "id": e.pk, "thread_id": e.thread_id,
                      "title": name, "subject": e.title, "text": " ".join(str(last["body"]).split())[:160],
                      "count": len(new), "at": float(last["ts"] or e.updated.timestamp()), "avatar": _avatar(who) if who else ""})
    return items


def _subtext_items(user, threads):
    from mainapp import subtext
    state = subtext.load(user)
    chars = {c.slug: c for t in threads for c in t.characters.all()}
    ppl = subtext.people(user, list(chars.values()))
    labels = {"reply": "replied to you", "mention": "mentioned you", "reaction": "reacted to your post", "post": "posted"}
    return [{"kind": "subtext", "key": f"subtext:{n.get('id')}", "id": n.get("id"), "post": n.get("post"),
             "title": (ppl.get(n.get("by")) or {}).get("name") or str(n.get("by") or "Someone"),
             "avatar": (ppl.get(n.get("by")) or {}).get("avatar") or "", "what": labels.get(n.get("kind"), "something new"),
             "text": str(n.get("text") or "")[:160], "at": float(n.get("ts") or 0)}
            for n in (state.get("notes") or []) if isinstance(n, dict) and not n.get("seen")][:20]


def _moments_items(user, threads):
    from mainapp import moments, subtext
    state = moments.load(user)
    chars = {c.slug: c for t in threads for c in t.characters.all()}
    ppl = subtext.people(user, list(chars.values()))
    labels = {"comment": "commented on your post", "like": "liked your post", "tag": "tagged you in a post"}
    return [{"kind": "moments", "key": f"moments:{n.get('id')}", "id": n.get("id"), "post": n.get("post"),
             "title": (ppl.get(n.get("by")) or {}).get("name") or str(n.get("by") or "Someone"),
             "avatar": (ppl.get(n.get("by")) or {}).get("avatar") or "", "what": labels.get(n.get("kind"), "something new"),
             "text": str(n.get("text") or "")[:160], "at": float(n.get("ts") or 0)}
            for n in state["notes"] if not n.get("seen")][:20]


def _plan_items(user, threads, now):
    from mainapp import desk
    return [{"kind": "plan", "key": f"plan:{e['key']}", "thread_id": e["thread_id"], "title": e["title"] or "A plan",
             "text": e["chat"], "at": e["at"], "call": bool(e.get("call")), "story_clock": bool(e.get("story_clock"))}
            for e in desk.calendar(user, threads)
            if not e.get("done") and e.get("status") != "cancelled" and now - PLANS_BEHIND <= e["at"] <= now + PLANS_AHEAD]


def feed(user):
    now = time.time()
    threads = list(MessengerThread.objects.filter(user=user).prefetch_related("characters"))
    items, failed = [], []
    for name, fn in (("chats", lambda: _chat_items(user, threads, now)), ("mail", lambda: _mail_items(user, now)),
                     ("subtext", lambda: _subtext_items(user, threads)), ("moments", lambda: _moments_items(user, threads)), ("plans", lambda: _plan_items(user, threads, now))):
        try:
            items += fn()
        except Exception:  # noqa: BLE001 - one app failing still shows the rest
            failed.append(name)
    soon = sorted([i for i in items if i["kind"] == "plan" or (i["kind"] == "call" and i.get("ringing"))], key=lambda i: i["at"])
    rest = sorted([i for i in items if i not in soon], key=lambda i: -i["at"])
    return {"now": soon, "items": rest, "count": sum(i.get("count", 1) for i in items if i["kind"] != "plan"),
            "failed": failed, "server_time": now}


@login_required
def api(request):
    if request.method != "GET":
        return JsonResponse({"error": "GET only."}, status=405)
    return JsonResponse(feed(request.user))
