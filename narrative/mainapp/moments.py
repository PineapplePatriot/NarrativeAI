"""
Moments: the photo app on the Screen. Everyone (each character, and you) has a profile with a grid of posts; the
statuses from the chats are the stories row at the top, and the ones older than two days are their highlights.

A post is a picture with a caption. Characters post from their chat's world: a post grows out of one chat (what
happened there, or just their life), and only that chat's people comment on it and can bring it up there. Your own
posts go to the chats you pick (all of them unless you say otherwise). Strangers like and comment too, as many as
the person's following (the same reach Subtext uses).

The pictures of the characters' posts are drawn the first time someone opens them (until then, a placeholder), so
a post costs only its words until it's looked at. Characters post on their own after a chat has had enough going on
and gone quiet, at the pace the user picks, within a daily cap.

State lives in ChatSettings.appearance["moments"]: {"posts": [...], "notes": [...], "pace": str, "cap": int, "daily": {}}.
"""
import logging
import random
import re
import time
import uuid

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse

from mainapp import ai_client, messenger, subtext
from mainapp.models import Character, ChatSettings, MessengerThread

log = logging.getLogger(__name__)

MAX_POSTS = 200
PACES = {"often": 5, "sometimes": 9, "rarely": 16, "never": 0}  # new messages in a chat before someone may post
QUIET_AFTER = 30 * 60
DAILY_CAP = 2
STORY_HOURS = 48  # a status older than this is a highlight on the profile


# ---------------------------------------------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------------------------------------------

def _settings(user):
    obj, _ = ChatSettings.objects.get_or_create(author=user)
    if not isinstance(obj.appearance, dict):
        obj.appearance = {}
    return obj


def load(user):
    raw = (_settings(user).appearance or {}).get("moments")
    raw = raw if isinstance(raw, dict) else {}
    cap = raw.get("cap")
    return {"posts": [p for p in raw.get("posts") or [] if isinstance(p, dict)][:MAX_POSTS],
            "notes": [n for n in raw.get("notes") or [] if isinstance(n, dict)][:60],
            "pace": raw.get("pace") if raw.get("pace") in PACES else "sometimes",
            "cap": cap if isinstance(cap, int) and 0 <= cap <= 10 else DAILY_CAP,
            "daily": raw.get("daily") if isinstance(raw.get("daily"), dict) else {}}


def save(user, state):
    obj = _settings(user)
    app = dict(obj.appearance or {})
    app["moments"] = {"posts": state["posts"][:MAX_POSTS], "notes": state["notes"][:60], "pace": state["pace"],
                      "cap": state["cap"], "daily": state["daily"]}
    obj.appearance = app
    obj.save(update_fields=["appearance"])


def find(state, post_id):
    post = next((p for p in state["posts"] if p.get("id") == post_id), None)
    if post is None:
        raise ValueError("That post isn't on Moments any more.")
    return post


def characters(user):
    return list(Character.objects.filter(author=user, side_story__isnull=True))


def _today_count(state):
    d = state.get("daily") or {}
    return int(d.get("n") or 0) if d.get("day") == subtext._today() else 0


def _spend(state):
    state["daily"] = {"day": subtext._today(), "n": _today_count(state) + 1}


def note(state, kind, post, by, text=""):
    """🔔 Something for the user: a comment or a like on their post, or a tag."""
    state["notes"].insert(0, {"id": "mn_" + uuid.uuid4().hex[:8], "kind": kind, "post": post["id"], "by": by,
                              "text": str(text or "")[:200], "ts": time.time(), "seen": False})
    del state["notes"][60:]


# ---------------------------------------------------------------------------------------------------------------
# Worlds: who sees what
# ---------------------------------------------------------------------------------------------------------------

def audience(post, threads):
    """The chats (their ids) whose people see `post`."""
    if post.get("author") == "user":
        chosen = post.get("chats")
        return {t.id for t in threads} if not chosen else {t.id for t in threads if t.id in chosen}
    return {post["chat"]} if post.get("chat") else set()


def seers(post, threads):
    """The character slugs who see `post`: the people of the chats it reaches."""
    ids = audience(post, threads)
    return {c.slug for t in threads if t.id in ids for c in t.characters.all()}


def _threads(user):
    return list(MessengerThread.objects.filter(user=user).prefetch_related("characters").order_by("-updated"))


# ---------------------------------------------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------------------------------------------

def _count(n):
    n = int(n or 0)
    return f"{n / 1_000_000:.1f}M".replace(".0M", "M") if n >= 1_000_000 else f"{n / 1000:.1f}k".replace(".0k", "k") if n >= 10_000 else f"{n:,}"


FOLLOWING = {"tiny": (40, 180), "small": (150, 900), "known": (8_000, 90_000), "famous": (400_000, 6_000_000)}


def followers_of(key, reach):
    lo, hi = FOLLOWING.get(reach) or FOLLOWING["small"]
    return lo + int(uuid.uuid5(uuid.NAMESPACE_OID, "moments:" + key).int % max(1, hi - lo))


def stories(user, chars):
    """{key: [status]} with the live ones (last 48 hours) and the older ones as highlights."""
    out = {}
    cut = time.time() - STORY_HOURS * 3600
    me = messenger.user_profile(user)
    rows = [("user", s, me) for s in me.get("stories") or []]
    for c in chars:
        p = messenger.char_profile(c)
        rows += [(c.slug, s, p) for s in p.get("stories") or []]
    for key, s, prof in rows:
        if not isinstance(s, dict):
            continue
        out.setdefault(key, {"live": [], "highlights": []})
        item = {"id": s.get("id"), "text": s.get("text") or "", "emoji": s.get("emoji") or prof.get("status_emoji") or "",
                "image": s.get("image_url") or "", "prompt": s.get("photo_prompt") or "", "ts": s.get("ts") or 0,
                "when": subtext._when(s.get("ts"))}
        out[key]["live" if (s.get("ts") or 0) >= cut else "highlights"].append(item)
    for v in out.values():
        v["live"].sort(key=lambda s: s["ts"])
        v["highlights"].sort(key=lambda s: -s["ts"])
    return out


def payload(user, state=None):
    state = state or load(user)
    chars = characters(user)
    threads = _threads(user)
    ppl = subtext.people(user, chars)
    sub = subtext.load(user)
    for key, p in ppl.items():
        c = next((c for c in chars if c.slug == key), None)
        reach = subtext.reach_of(sub, key, c)
        prof = messenger.char_profile(c) if c else messenger.user_profile(user)
        p.update(bio=str(prof.get("bio") or "")[:300], reach=reach,
                 followers=_count(followers_of(key, reach)), following=_count(80 + followers_of(key + ":f", "tiny") % 400))
    titles = {t.id: t.title for t in threads}
    posts = []
    for p in state["posts"]:
        p = {**p, "when": subtext._when(p.get("ts")), "likes_label": _count(p.get("likes") or 0)}
        p["chat_titles"] = [titles[i] for i in sorted(audience(p, threads)) if i in titles]
        posts.append(p)
    return {"posts": posts, "people": ppl, "stories": stories(user, chars),
            "chats": [{"id": t.id, "title": t.title, "members": [c.slug for c in t.characters.all()]} for t in threads],
            "notes": state["notes"], "unread": sum(1 for n in state["notes"] if not n.get("seen")),
            "settings": {"pace": state["pace"], "cap": state["cap"], "today": _today_count(state)}}


# ---------------------------------------------------------------------------------------------------------------
# Writing posts and comments
# ---------------------------------------------------------------------------------------------------------------

RULES = """HOW MOMENTS IS WRITTEN (a photo app, like the one everyone has on their phone):
- A post is ONE photo and a caption. The caption is how this person captions photos: often short (a few words, an
  emoji, a lowercase line, a lyric, an in-joke), sometimes a little paragraph. Never a description of the photo.
- The photo is something they'd actually post: a selfie, a mirror pic, food, a view, their desk, a pet, an outfit,
  a night out, a book with coffee. Write "photo" as what the picture shows, plainly (who's in it, where, the light),
  in one or two sentences.
- Comments are short, the way people comment: "obsessed", "who took this", an emoji, a joke only they'd get.
- Nobody knows what they couldn't: a post that grows out of the chat says only what its author would share in
  public; secrets stay secret, and private things stay vague if they're posted at all.
- Strangers (followers who aren't in the chats) write as the internet does: handles, short reactions."""

WAVE_PROMPT = """You write new posts on Moments, the photo app on {user}'s phone. It's {clock}.

THE PEOPLE WHO MAY POST (all in the same chat, "{chat}"):
{roster}

WHAT'S BEEN HAPPENING IN THE CHAT:
{digest}

THEIR RECENT POSTS (don't repeat them):
{recent}

{rules}
{topic}{steer}
Write {n} new post(s), each by someone above who would post right now, about their life or (vaguely, as they would)
what just happened. Under each: comments from the others in the chat who'd comment (0-2), and {strangers} stranger
comment(s). "tags_user": true only if {user} is in the photo or the post is clearly about them and they'd tag them.

Answer with JSON only: {{"posts": [{{"author": "slug", "caption": "...", "photo": "what the picture shows",
"location": "a place name or empty", "tags_user": false,
"comments": [{{"author": "slug", "text": "..."}}], "strangers": [{{"handle": "name", "text": "..."}}]}}]}}"""

REPLY_PROMPT = """Comments on a post on Moments, the photo app on {user}'s phone. It's {clock}.

THE POST, by {author}: [photo: {photo}] {caption}
THE COMMENTS SO FAR:
{thread}

WHO MAY ANSWER (they see the post):
{roster}

WHAT'S BEEN HAPPENING IN THEIR CHAT:
{digest}

{rules}{steer}
Write 1-3 new comments from the people above who'd answer{to_user}. The post's author answers comments on their own
post when they would. "likes": the slugs of those above who'd like the post (if they haven't).

Answer with JSON only: {{"comments": [{{"author": "slug", "text": "..."}}], "likes": ["slug"], "strangers": [{{"handle": "name", "text": "..."}}]}}"""


def _roster(user, chars):
    lines = []
    for c in chars:
        p = messenger.char_profile(c)
        who = p.get("modern_persona") or c.personality or (c.description or "")[:300]
        lines.append(f"- {p['display_name']} (slug `{c.slug}`, {p.get('handle') or '@' + c.slug}): {str(who)[:300]}\n"
                     f"  How they write: {str(p.get('texting_style') or 'their own voice')[:200]}")
    return "\n".join(lines)


def _recent(state, keys):
    lines = [f"- {p.get('author')}: {p.get('caption')} [photo: {(p.get('photo') or {}).get('prompt', '')[:120]}]"
             for p in state["posts"] if p.get("author") in keys][:6]
    return "\n".join(lines) or "(none yet)"


def _comment(raw, by_slug, names):
    if not isinstance(raw, dict):
        return None
    c = by_slug.get(str(raw.get("author") or "").strip())
    if c is None:
        return None
    text = subtext._strip_name(subtext._clean_text(raw.get("text"), 400), names.get(c.slug, []))
    return {"id": "mc_" + uuid.uuid4().hex[:8], "author": c.slug, "text": text, "ts": time.time()} if text else None


def _stranger(raw):
    s = subtext.stranger_reply({"account": "main"}, raw)
    return {"id": "mc_" + uuid.uuid4().hex[:8], "author": "crowd", "handle": s["handle"], "text": s["text"], "ts": s["ts"]} if s else None


def _names(chars):
    return {c.slug: [messenger.char_profile(c)["display_name"], c.name] for c in chars}


def generate_posts(user, thread, topic="", state=None, n=1):
    """New posts by the people of `thread` (its world), with their comments. Returns the new posts."""
    state = state or load(user)
    chars = list(thread.characters.all())
    if not chars:
        raise ai_client.AIError("That chat has nobody in it to post.")
    from mainapp.cards import user_name
    sub = subtext.load(user)
    reach = {c.slug: subtext.reach_of(sub, c.slug, c) for c in chars}
    strangers = max(subtext.CROWD[r]["write"][1] for r in reach.values())
    raw = messenger.ask_json(user, WAVE_PROMPT.format(
        user=user_name(user), clock=subtext._clock(), chat=thread.title, roster=_roster(user, chars),
        digest=subtext.chats_digest(user, chars, only=thread), recent=_recent(state, {c.slug for c in chars}),
        rules=RULES, topic=f"What the user would like to see: {str(topic)[:300]}\n" if str(topic or "").strip() else "",
        steer=subtext._steer(user), n=n, strangers=f"0-{strangers}"),
        need=("posts",), max_tokens=1800, task="chat", temperature=0.9)
    by_slug, names = {c.slug: c for c in chars}, _names(chars)
    made = []
    for rp in (raw.get("posts") if isinstance(raw.get("posts"), list) else [])[:max(1, n)]:
        if not isinstance(rp, dict) or str(rp.get("author") or "").strip() not in by_slug:
            continue
        author = by_slug[rp["author"].strip()]
        photo = subtext._clean_text(rp.get("photo"), 500)
        if not photo:
            continue
        post = {"id": "mp_" + uuid.uuid4().hex[:8], "author": author.slug, "chat": thread.id, "ts": time.time(),
                "caption": subtext._strip_name(subtext._clean_text(rp.get("caption"), 600), names[author.slug]),
                "photo": {"prompt": photo, "url": ""}, "location": subtext._clean_text(rp.get("location"), 80),
                "liked_by": [], "user_liked": False, "comments": [], "tags_user": bool(rp.get("tags_user"))}
        for r in (rp.get("comments") or [])[:3] if isinstance(rp.get("comments"), list) else []:
            c = _comment(r, {k: v for k, v in by_slug.items() if k != author.slug}, names)
            if c:
                post["comments"].append(c)
                if c["author"] not in post["liked_by"]:
                    post["liked_by"].append(c["author"])
        for r in (rp.get("strangers") or [])[:strangers] if isinstance(rp.get("strangers"), list) else []:
            s = _stranger(r)
            if s:
                post["comments"].append(s)
        lo, hi = subtext.CROWD[reach[author.slug]]["likes"]
        post["likes"] = random.randint(lo, hi) + len(post["liked_by"])
        state["posts"].insert(0, post)
        if post["tags_user"]:
            note(state, "tag", post, author.slug)
        made.append(post)
    if not made:
        raise ai_client.AIError("The model wrote no usable posts. Try again.")
    save(user, state)
    return made


def generate_comments(user, post, state, threads=None):
    """1-3 comments on `post` from the people who see it (the author first when the user just commented)."""
    threads = threads if threads is not None else _threads(user)
    keys = seers(post, threads)
    chars = [c for c in characters(user) if c.slug in keys]
    if not chars:
        raise ai_client.AIError("Nobody in your chats sees this post: pick a chat for it to go to.")
    from mainapp.cards import user_name
    ppl = subtext.people(user, chars)
    author = ppl.get(post.get("author"), {"name": "someone"})["name"]
    thread_lines = "\n".join(f"  {c.get('handle') or ppl.get(c.get('author'), {}).get('name', 'someone')}: {c.get('text')}"
                             for c in post.get("comments", [])[-10:]) or "  (none yet)"
    last = (post.get("comments") or [{}])[-1]
    home = next((t for t in threads if t.id == post.get("chat")), None)
    sub = subtext.load(user)
    reach = subtext.reach_of(sub, post.get("author"), next((c for c in chars if c.slug == post.get("author")), None))
    n_strangers = 0 if post.get("comments") and last.get("author") == "user" else random.randint(*subtext.CROWD[reach]["write"])
    raw = messenger.ask_json(user, REPLY_PROMPT.format(
        user=user_name(user), clock=subtext._clock(), author=author, photo=(post.get("photo") or {}).get("prompt") or "a photo",
        caption=post.get("caption") or "", thread=thread_lines, roster=_roster(user, chars),
        digest=subtext.chats_digest(user, chars, only=home), rules=RULES, steer=subtext._steer(user),
        to_user=f", answering {ppl['user']['name']}'s comment first" if last.get("author") == "user" else ""),
        need=("comments",), max_tokens=1000, task="chat", temperature=0.85)
    by_slug, names = {c.slug: c for c in chars}, _names(chars)
    added = []
    for r in (raw.get("comments") if isinstance(raw.get("comments"), list) else [])[:3]:
        c = _comment(r, by_slug, names)
        if c:
            post.setdefault("comments", []).append(c)
            added.append(c)
            if post.get("author") == "user":
                note(state, "comment", post, c["author"], c["text"])
    for r in (raw.get("strangers") if isinstance(raw.get("strangers"), list) else [])[:n_strangers]:
        s = _stranger(r)
        if s:
            post.setdefault("comments", []).append(s)
            added.append(s)
    for slug in (raw.get("likes") if isinstance(raw.get("likes"), list) else [])[:4]:
        if slug in by_slug and slug not in post.setdefault("liked_by", []):
            post["liked_by"].append(slug)
            post["likes"] = int(post.get("likes") or 0) + 1
            if post.get("author") == "user":
                note(state, "like", post, slug)
    if post.get("author") == "user" and not post.get("crowd_done"):  # 📣 your followers find it
        post["crowd_done"] = True
        post["likes"] = int(post.get("likes") or 0) + random.randint(*subtext.CROWD[reach]["likes"])
    return added


def post_as_user(user, photo_url, caption, chats=None, location=""):
    state = load(user)
    url = str(photo_url or "").strip()[:500]
    if not (url.startswith("/") and not url.startswith("//") or re.match(r"^https?://", url)):
        raise ValueError("Pick a photo for the post.")
    threads = _threads(user)
    ids = {t.id for t in threads}
    picked = [int(i) for i in (chats or []) if str(i).isdigit() and int(i) in ids]
    post = {"id": "mp_" + uuid.uuid4().hex[:8], "author": "user", "chats": picked, "ts": time.time(),
            "caption": str(caption or "").strip()[:1000], "photo": {"prompt": "", "url": url},
            "location": str(location or "").strip()[:80], "liked_by": [], "user_liked": False, "comments": [], "likes": 0}
    state["posts"].insert(0, post)
    save(user, state)
    return state, post


def comment_as_user(user, state, post, text):
    text = str(text or "").strip()[:600]
    if not text:
        raise ValueError("Write a comment first.")
    c = {"id": "mc_" + uuid.uuid4().hex[:8], "author": "user", "text": text, "ts": time.time()}
    post.setdefault("comments", []).append(c)
    return c


def draw(user, state, post):
    """🖼️ A character's post's picture, drawn the first time it's opened."""
    photo = post.get("photo") or {}
    if photo.get("url"):
        return post
    character = Character.objects.filter(author=user, slug=post.get("author")).first()
    if character is None or not photo.get("prompt"):
        raise ValueError("That picture can't be drawn.")
    thread = MessengerThread.objects.filter(user=user, id=post.get("chat")).first()
    url, _ = messenger.generate_messenger_photo(user, character, photo["prompt"], kind="casual", thread=thread)
    post["photo"] = {**photo, "url": url}
    return post


# ---------------------------------------------------------------------------------------------------------------
# On its own, and what the chats know
# ---------------------------------------------------------------------------------------------------------------

def live_tick(user, threads):
    """From the phone's background check: at most one post, from a chat where enough happened and then it went
    quiet (the pace says how much is enough), within the daily cap. Returns the new post or None."""
    from django.core.cache import cache
    state = load(user)
    need = PACES[state["pace"]]
    if not need or _today_count(state) >= state["cap"]:
        return None
    now = time.time()
    for t in threads:
        msgs = messenger.delivered(messenger.thread_data(t).get("messages") or [])
        fresh = len(msgs) - int((t.data or {}).get("moments_mark") or 0)
        last = messenger.ts_of(msgs[-1]) if msgs else 0
        if fresh < need or not last or now - last < QUIET_AFTER:
            continue
        if not cache.add(f"moments-live:{user.pk}", 1, 900):
            return None
        try:
            made = generate_posts(user, t, state=state)
        except ai_client.AIError as exc:
            log.info("moments: no post on its own: %s", exc)
            made = []
        t.refresh_from_db(fields=["data"])
        t.data = {**(t.data or {}), "moments_mark": len(msgs)}
        t.save(update_fields=["data"])
        if made:
            state = load(user)
            _spend(state)
            save(user, state)
            return made[0]
        return None
    return None


def seen_block(user, thread, limit=5):
    """MOMENTS lately, for a phone chat: the recent posts its people saw (from this chat's world, and yours)."""
    state = load(user)
    if not state["posts"]:
        return ""
    chars = list(thread.characters.all())
    ppl = subtext.people(user, chars)
    lines = []
    cut = time.time() - 4 * 86400
    for p in state["posts"]:
        if (p.get("ts") or 0) < cut or thread.id not in audience(p, [thread]):
            continue
        who = ppl.get(p.get("author"), {"name": "someone"})["name"]
        said = "; ".join(f"{ppl.get(c.get('author'), {}).get('name', c.get('handle') or 'someone')}: {str(c.get('text'))[:100]}"
                         for c in [c for c in p.get("comments") or [] if c.get("author") != "crowd"][-3:])
        pic = (p.get("photo") or {}).get("prompt") or "a photo"
        lines.append(f"- {subtext._when(p.get('ts'))}, {who} posted a photo ({pic[:160]})"
                     + (f" captioned \"{str(p.get('caption'))[:200]}\"" if p.get("caption") else "")
                     + (f" at {p['location']}" if p.get("location") else "")
                     + (f". Comments: {said}" if said else "")
                     + (f". {ppl['user']['name']} liked it" if p.get("user_liked") else ""))
        if len(lines) >= limit:
            break
    if not lines:
        return ""
    return ("ON MOMENTS LATELY (the photo app; everyone in this chat saw these; bring one up only if it would come up "
            "naturally):\n" + "\n".join(lines))


# ---------------------------------------------------------------------------------------------------------------
# The endpoint
# ---------------------------------------------------------------------------------------------------------------

def _int(v):
    return int(v) if str(v or "").lstrip("-").isdigit() else 0


@login_required
def api(request):
    import json
    user = request.user
    if request.method == "GET":
        return JsonResponse(payload(user))
    if request.method != "POST":
        return JsonResponse({"error": "POST required."}, status=405)
    try:
        body = json.loads(request.body or b"{}")
        if not isinstance(body, dict):
            raise ValueError("Expected an object.")
        action = body.get("action")
        state = load(user)
        extra = {}
        if action == "generate":  # ✨ new posts from a chat's people (one chat, or the most recent)
            thread = MessengerThread.objects.filter(user=user, id=_int(body.get("thread_id"))).first() \
                or next((t for t in _threads(user) if t.characters.exists()), None)
            if thread is None:
                raise ValueError("Start a chat first: posts come from the people in your chats.")
            made = generate_posts(user, thread, topic=body.get("topic") or "", state=state, n=min(2, max(1, _int(body.get("n")) or 1)))
            extra["made"] = [p["id"] for p in made]
            return JsonResponse({**payload(user), **extra})
        if action == "post":
            state, post = post_as_user(user, body.get("photo_url"), body.get("caption"), body.get("chats"), body.get("location"))
            extra["made"] = [post["id"]]
            if body.get("ask_comments", True):
                try:
                    generate_comments(user, post, state)
                except ai_client.AIError as exc:
                    extra["warning"] = f"Posted. Nobody commented yet: {exc}"
        elif action == "comment":
            post = find(state, body.get("id"))
            comment_as_user(user, state, post, body.get("text"))
            if body.get("ask_reply", True):
                try:
                    generate_comments(user, post, state)
                except ai_client.AIError as exc:
                    extra["warning"] = f"Commented. No answer yet: {exc}"
        elif action == "more_comments":
            generate_comments(user, find(state, body.get("id")), state)
        elif action == "like":
            post = find(state, body.get("id"))
            on = bool(body.get("on", not post.get("user_liked")))
            if on != bool(post.get("user_liked")):
                post["user_liked"] = on
                post["likes"] = max(0, int(post.get("likes") or 0) + (1 if on else -1))
        elif action == "draw":
            draw(user, state, find(state, body.get("id")))
        elif action == "delete":
            post = find(state, body.get("id"))
            if post.get("author") != "user" and not body.get("confirm_theirs"):
                raise ValueError("That's their post.")
            state["posts"] = [p for p in state["posts"] if p is not post]
            state["notes"] = [n for n in state["notes"] if n.get("post") != post["id"]]
        elif action == "delete_comment":
            post = find(state, body.get("id"))
            post["comments"] = [c for c in post.get("comments") or [] if not (c.get("id") == body.get("comment") and c.get("author") == "user")]
        elif action == "settings":
            if body.get("pace") in PACES:
                state["pace"] = body["pace"]
            if "cap" in body:
                state["cap"] = max(0, min(10, _int(body.get("cap"))))
        elif action == "seen":
            for n in state["notes"]:
                n["seen"] = True
        else:
            raise ValueError("Unknown action.")
        save(user, state)
        return JsonResponse({**payload(user, state), **extra})
    except ai_client.AIError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
