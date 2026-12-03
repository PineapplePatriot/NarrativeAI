"""
Subtext: the cast's social feed on the Screen, fed by the same story as the phone chats.

Every person (each character, and you) has a main account and a locked burner. Three kinds of post:
- main: public; everyone on Subtext sees it.
- burner: locked; only its followers (chosen per burner) and its owner see it.
- aita: an anonymous "AITA for…" thread; everyone sees it, but only the author knows who wrote it.

Who has seen what is the point: characters only react to, comment on, or bring up in the phone chats the posts they
could have seen. The user can tick a character as knowing a post "because of the story" (someone showed them, they
found the account): from then on that character counts as having seen it. Forwarding a post into a DM does the same.

The status updates (Moments) show here too, as a strip; they're still edited where they always were.
State lives in the user's ChatSettings.appearance["subtext"]: {"posts": [...], "burners": {key: {"followers": [...]}}}.
"""
import hashlib
import logging
import random
import re
import time
from datetime import datetime
import uuid

from django.utils import timezone

from mainapp import ai_client, messenger
from mainapp.models import ChatSettings, MessengerThread

log = logging.getLogger(__name__)

REACTIONS = ["❤️", "🔥", "💀", "👀", "🤡", "💔"]
SUBTEXT_REACTIONS = REACTIONS  # the old name, still imported elsewhere
ACCOUNTS = ("main", "burner", "aita")
VERDICTS = ("NTA", "YTA", "ESH")
MAX_POSTS = 150
DAILY_CAP = 6  # posts and messages about posts that happen on their own, per day
PACES = ("often", "sometimes", "rarely", "never")
# 📣 How many strangers follow someone: how many of them write under a post (the rest only show up in the counts)
REACHES = ("tiny", "small", "known", "famous")
CROWD = {"tiny": {"write": (0, 1), "more": (0, 2), "likes": (0, 6)},
         "small": {"write": (1, 2), "more": (1, 9), "likes": (3, 40)},
         "known": {"write": (2, 3), "more": (15, 140), "likes": (80, 900)},
         "famous": {"write": (3, 4), "more": (250, 2600), "likes": (2000, 40000)}}
FAMOUS = re.compile(r"(?i)\b(famous|celebrit\w*|influencer|star|idol|singer|actor|actress|streamer|youtuber|model|"
                    r"athlete|pop ?star|rock ?star|band|musician|tv|host|politician|ceo|royal|prince|princess|king|queen|"
                    r"знаменит\w*|звезд\w*|блогер\w*)\b")
# 🗯 What a post can be: a wave asks for a couple of these, so the feed isn't all "about the chat"
KINDS = {
    "hot take": "a hot take: a strong, arguable opinion about something in the world (food, a show, a habit, how people date, work)",
    "vent": "venting: something annoying or hard in their day or life, said the way they'd say it in public",
    "musing": "a musing about society, people or the times they live in, from their own view of the world",
    "observation": "a small funny or strange thing they noticed today",
    "question": "a question to their followers (a recommendation, a poll-like ask, 'is it just me or…')",
    "brag": "showing off something they're proud of (subtle or not, as they would)",
    "recommendation": "something they're into right now (a book, a place, a song, a dish) and why",
    "shitpost": "a joke or an absurd post, in their sense of humour",
    "memory": "a memory or nostalgia that something today brought back",
    "about the chats": "a post that grows out of what's happening in the phone chats (vague or not, as they would)",
}


# ---------------------------------------------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------------------------------------------

def _settings(user):
    obj, _ = ChatSettings.objects.get_or_create(author=user)
    if not isinstance(obj.appearance, dict):
        obj.appearance = {}
    return obj


def _upgrade(p):
    """Posts written by the first version (author_slug/visibility/names baked in) in today's shape."""
    if "author" in p and "account" in p:
        return p
    vis = p.get("visibility")
    p = {**p, "author": p.get("author_slug") or "user",
         "account": {"public": "main", "burner": "burner", "aita": "aita"}.get(vis, "main")}
    votes = p.get("aita_votes") or {}
    p.setdefault("votes", {k: int(votes.get(k) or 0) for k in ("nta", "yta", "esh")})
    p.setdefault("user_vote", votes.get("user_vote") or "")
    p["comments"] = [{**c, "author": c.get("author") or c.get("author_slug") or "user",
                      "account": c.get("account") or ("burner" if c.get("is_burner") else "main")}
                     for c in p.get("comments") or [] if isinstance(c, dict)]
    p.setdefault("knows", {})
    return p


def load(user):
    raw = (_settings(user).appearance or {}).get("subtext")
    raw = raw if isinstance(raw, dict) else {}
    posts = [_upgrade(p) for p in raw.get("posts") or [] if isinstance(p, dict)]
    out = {"posts": posts[:MAX_POSTS]}
    for key in ("burners", "follows", "profiles", "daily"):
        out[key] = raw.get(key) if isinstance(raw.get(key), dict) else {}
    out["notes"] = [n for n in raw.get("notes") or [] if isinstance(n, dict)][:60]
    out["cap"] = int(raw.get("cap") or DAILY_CAP) if str(raw.get("cap") or DAILY_CAP).isdigit() else DAILY_CAP
    return out


def save(user, state):
    obj = _settings(user)
    app = dict(obj.appearance or {})
    app["subtext"] = {"posts": state["posts"][:MAX_POSTS], "notes": (state.get("notes") or [])[:60], "cap": state.get("cap", DAILY_CAP),
                      **{k: state.get(k) or {} for k in ("burners", "follows", "profiles", "daily")}}
    obj.appearance = app
    obj.save(update_fields=["appearance"])


def find(state, post_id):
    post = next((p for p in state["posts"] if p.get("id") == post_id), None)
    if post is None:
        raise ValueError("That post isn't on Subtext any more.")
    return post


# ---------------------------------------------------------------------------------------------------------------
# People and accounts
# ---------------------------------------------------------------------------------------------------------------

def burner_handle_for(character):
    """A character's locked burner handle (e.g. `@dr_zandik_priv`)."""
    custom = str((character.messenger_profile or {}).get("burner_handle") or "").strip()
    if custom:
        return custom if custom.startswith("@") else f"@{custom}"
    return "@" + messenger.char_profile(character).get("handle", "@character").lstrip("@") + "_priv"


def people(user, chars):
    """{key: {name, handle, burner, avatar}} for you and every character."""
    me = messenger.user_profile(user)
    from mainapp.cards import user_name
    handle = me.get("handle") or "@you"
    out = {"user": {"key": "user", "name": me.get("display_name") or user_name(user), "handle": handle,
                    "burner": "@" + handle.lstrip("@") + "_priv", "avatar": me.get("avatar_url") or ""}}
    for c in chars:
        p = messenger.char_profile(c)
        out[c.slug] = {"key": c.slug, "name": p["display_name"], "handle": p.get("handle") or "@" + c.slug,
                       "burner": burner_handle_for(c), "avatar": p.get("avatar_url") or ""}
    return out


def followers(state, owner):
    return [k for k in ((state.get("burners") or {}).get(owner) or {}).get("followers") or [] if isinstance(k, str)]


def main_followers(state, owner):
    """Who follows `owner`'s main account: None means everyone (the default)."""
    row = (state.get("follows") or {}).get(owner)
    return None if not isinstance(row, dict) or row.get("everyone", True) else [k for k in row.get("followers") or [] if isinstance(k, str)]


def profile(state, key):
    """How someone uses Subtext: how often they post, whether they have a locked account, in their own words."""
    row = (state.get("profiles") or {}).get(key) or {}
    return {"pace": row.get("pace") if row.get("pace") in PACES else "sometimes", "burner": row.get("burner") is not False,
            "how": str(row.get("how") or "")[:300], "reach": row.get("reach") if row.get("reach") in REACHES else ""}


def guess_reach(character):
    """📣 How well-known someone probably is, from who they are (until the user says otherwise)."""
    if character is None:
        return "small"
    p = messenger.char_profile(character)
    who = " ".join(str(x or "") for x in (p.get("modern_persona"), p.get("bio"), character.personality, (character.description or "")[:800]))
    if FAMOUS.search(who):
        return "known"
    return ("tiny", "small", "small")[int(hashlib.md5(character.slug.encode()).hexdigest(), 16) % 3]


def reach_of(state, key, character=None):
    return profile(state, key)["reach"] or ("small" if key == "user" else guess_reach(character))


def crowd_numbers(post, reach, rng=random):
    """The strangers' likes and the replies that aren't written out, for a new post (none on a locked account)."""
    if post.get("account") == "burner":
        return
    c = CROWD.get(reach) or CROWD["small"]
    post["likes"] = int(post.get("likes") or 0) + rng.randint(*c["likes"])
    post["crowd_more"] = int(post.get("crowd_more") or 0) + rng.randint(*c["more"])
    if post.get("account") == "aita":  # strangers vote on AITA threads, a lot
        votes = post.setdefault("votes", {"nta": 0, "yta": 0, "esh": 0})
        lean = rng.choice(("nta", "nta", "yta", "esh"))
        n = post["crowd_more"] + rng.randint(*c["likes"]) // 3
        for k in votes:
            share = .6 if k == lean else .2
            votes[k] = int(votes.get(k) or 0) + int(n * share * rng.uniform(.6, 1.2))


def strangers_to_write(post, reach):
    return 0 if post.get("account") == "burner" else random.randint(*(CROWD.get(reach) or CROWD["small"])["write"])


HANDLE = re.compile(r"[^a-z0-9_.]")


def stranger_reply(post, raw):
    """💬 A comment from someone who isn't a character: a random account with a handle."""
    if not isinstance(raw, dict):
        return None
    text = _clean_text(raw.get("text"), 400)
    handle = HANDLE.sub("", str(raw.get("handle") or "").lower().lstrip("@"))[:24]
    if not text or not handle:
        return None
    verdict = str(raw.get("verdict") or "").strip().upper()
    verdict = verdict if post.get("account") == "aita" and verdict in VERDICTS else ""
    return {"id": "stc_" + uuid.uuid4().hex[:8], "author": "crowd", "handle": "@" + handle, "account": "main",
            "verdict": verdict, "text": text, "ts": time.time()}


def pick_kinds(state, n=2, rng=random):
    """🗯 Kinds of post for a wave, avoiding what the feed has had most lately."""
    lately = [p.get("kind") for p in state["posts"][:8] if p.get("kind")]
    pool = [k for k in KINDS if k not in lately[:3]] or list(KINDS)
    weights = [1 if k == "about the chats" and "about the chats" in lately else 2 for k in pool]
    out = []
    while pool and len(out) < n:
        k = rng.choices(pool, weights=weights)[0]
        i = pool.index(k); pool.pop(i); weights.pop(i)
        out.append(k)
    return out


def _sees_directly(state, post, key):
    if post.get("author") == key or key in (post.get("knows") or {}):
        return True
    account = post.get("account")
    if account == "aita":
        return True
    gone = post.get("deleted")
    if gone:  # deleted in the story: its audience is frozen as it was then; nobody new gets to see it
        audience = gone.get("audience")
        return audience is None or key in audience
    if account == "main":
        mains = main_followers(state, post.get("author"))
        return mains is None or key in mains
    return key in followers(state, post.get("author"))


def can_see(state, post, key):
    """Whether `key` (a character slug or "user") has seen this post in the story. A quote shows the quoted post to
    everyone who sees the quote."""
    if _sees_directly(state, post, key):
        return True
    return any(q.get("quote") == post.get("id") and _sees_directly(state, q, key) for q in state["posts"] if q is not post)


def knows_author(state, post, key):
    """For an anonymous AITA thread: whether `key` knows who wrote it."""
    return post.get("account") != "aita" or post.get("author") == key or key in (post.get("knows") or {})


def seen_by(state, post, keys):
    return [k for k in keys if can_see(state, post, k)]


# ---------------------------------------------------------------------------------------------------------------
# Mentions, notifications, who knows (by hand and on its own)
# ---------------------------------------------------------------------------------------------------------------

def mentioned(text, ppl):
    """Keys of the people an @handle in the text points at."""
    handles = {}
    for key, p in ppl.items():
        for h in (p["handle"], p["burner"]):
            handles[h.lower().lstrip("@")] = key
    return list(dict.fromkeys(handles[m.lower()] for m in re.findall(r"@([\w.]+)", str(text or "")) if m.lower() in handles))


def note(state, kind, post, by, text=""):
    """🔔 Something on Subtext for the user: a reply to them, a mention, a reaction, a post that happened on its own."""
    state.setdefault("notes", []).insert(0, {"id": "stn_" + uuid.uuid4().hex[:8], "kind": kind, "post": post.get("id"),
                                             "by": by, "text": str(text or post.get("text") or "")[:140], "ts": time.time(),
                                             "seen": False})
    state["notes"] = state["notes"][:60]


def notify_for(state, post, added, ppl):
    """Notes for the user about new replies: on their post, after their reply, or mentioning them."""
    user_involved = post.get("author") == "user" or any(c.get("author") == "user" for c in post.get("comments") or [])
    for c in added:
        if c.get("author") == "crowd":
            continue  # strangers only add up in the counts
        if "user" in mentioned(c.get("text"), ppl):
            note(state, "mention", post, c["author"], c["text"])
        elif user_involved:
            note(state, "reply", post, c["author"], c["text"])


def unread(state):
    return sum(1 for n in state.get("notes") or [] if not n.get("seen"))


def learn(state, post, key, how, source):
    """🥔 Bulba noticed someone found out about a post (or who wrote an AITA thread). Adds only: never undoes a tick
    the user set, and never re-adds one they took away."""
    if key in (post.get("knows_no") or []) or key in (post.get("knows") or {}):
        return False
    if post.get("account") != "aita" and can_see(state, post, key):
        return False
    post.setdefault("knows", {})[key] = " ".join(str(how or "").split())[:200]
    post.setdefault("knows_auto", {})[key] = str(source or "")[:120]
    return True


def apply_learned(state, items, valid, source):
    """[{post, who: [slugs], how}] from a model's read of a scene or a chat. Returns how many were added."""
    added = 0
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        post = next((p for p in state["posts"] if p.get("id") == item.get("post")), None)
        if post is None:
            continue
        for key in item.get("who") if isinstance(item.get("who"), list) else []:
            if key in valid and key != post.get("author") and learn(state, post, key, item.get("how"), source):
                added += 1
    return added


def unknown_posts(user, state, chars, limit=8):
    """Recent posts that some of these characters haven't seen, for a model to say whether that changed."""
    ppl = people(user, chars)
    keys = [c.slug for c in chars]
    rows = []
    for p in state["posts"][:30]:
        missing = [k for k in keys if k != p.get("author") and (not can_see(state, p, k) or
                                                                 (p.get("account") == "aita" and not knows_author(state, p, k)))]
        if not missing:
            continue
        a = ppl.get(p.get("author"), {"name": "someone"})
        gap = "hasn't seen it / doesn't know who wrote it" if p.get("account") == "aita" else "hasn't seen it"
        body = (p.get("title") or "") + " " + str(p.get("text"))[:160]
        rows.append(f"- {p['id']}: [{p.get('account')}] by {a['name']}: \"{body}\" ({gap}: {', '.join(missing)})")
        if len(rows) >= limit:
            break
    return "\n".join(rows)


KNOWLEDGE_ASK = """SUBTEXT POSTS some of these people haven't seen (id, what it is, who hasn't seen it):
{posts}
In "subtext_learned", list who found out about one of these posts IN THIS TEXT (someone showed them, told them
what it said, they found the account, or learned who wrote an AITA thread): [{{"post": "id", "who": ["slug"],
"how": "one short line"}}]. Only what the text shows; usually []."""


def knowledge_ask(user, chars):
    """The extra ask for an end-of-scene call, or '' when everyone has seen everything."""
    try:
        posts = unknown_posts(user, load(user), chars)
    except Exception:
        return ""
    return KNOWLEDGE_ASK.format(posts=posts) if posts else ""


def learn_from(user, chars, learned, source):
    """Apply what an end-of-scene call said people found out."""
    if not learned:
        return 0
    state = load(user)
    added = apply_learned(state, learned, {c.slug for c in chars}, source)
    if added:
        save(user, state)
    return added


HINT = re.compile(r"(?i)\b(post(ed|s)?|subtext|account|alt|burner|priv|screenshot|aita|subtweet|tweet|followers?|"
                  r"what (you|he|she|they) wrote|saw (your|his|her|their))\b|@\w")


CHAT_CHECK = """In these new phone messages, did anyone learn about one of these Subtext posts (saw it, was shown it,
was told what it said, found the account, or found out who wrote an anonymous AITA thread)?
People in the chat: {people}
{ask}
MESSAGES:
{messages}
Return ONLY JSON: {{"subtext_learned": [...]}}"""


def check_chat(user, thread, chars, messages):
    """After a chat turn: if the messages mention posts at all (a cheap word check first), one short check of who
    found out about which post. Returns how many were added."""
    text = "\n".join(f"{m.get('sender_name') or ('the user' if m.get('role') == 'user' else '?')}: {m.get('text') or ''}"
                     for m in messages if m.get("text"))
    if not text or not HINT.search(text):
        return 0
    ask = knowledge_ask(user, chars)
    if not ask:
        return 0
    try:
        out = messenger.ask_json(user, CHAT_CHECK.format(people=", ".join(f"{c.name} (`{c.slug}`)" for c in chars),
                                                         ask=ask, messages=text[-3000:]),
                                 need=("subtext_learned",), max_tokens=500)
    except ai_client.AIError:
        return 0
    return learn_from(user, chars, out.get("subtext_learned"), f"your chat “{thread.title}”")


# ---------------------------------------------------------------------------------------------------------------
# For the page
# ---------------------------------------------------------------------------------------------------------------

def _when(ts):
    if not ts:
        return ""
    local = timezone.localtime(datetime.fromtimestamp(ts, tz=timezone.get_current_timezone()))
    now = timezone.localtime(timezone.now())
    return local.strftime("%H:%M") if local.date() == now.date() else local.strftime("%d %b, %H:%M")


def statuses(user, chars):
    """The status updates (Moments), newest first, for the strip at the top of the feed."""
    out = []
    me = messenger.user_profile(user)
    for s in me.get("stories") or []:
        out.append({"key": "user", "text": s.get("text") or "", "emoji": s.get("emoji") or me.get("status_emoji") or "",
                    "image": s.get("image_url") or "", "ts": s.get("ts") or 0})
    for c in chars:
        p = messenger.char_profile(c)
        for s in p.get("stories") or []:
            out.append({"key": c.slug, "text": s.get("text") or "", "emoji": s.get("emoji") or p.get("status_emoji") or "",
                        "image": s.get("image_url") or "", "ts": s.get("ts") or 0, "chat": s.get("thread_id")})
    out.sort(key=lambda s: s["ts"] or 0, reverse=True)
    return [{**s, "when": _when(s["ts"])} for s in out[:24]]


def payload(user, chars, state=None):
    state = state or load(user)
    keys = [c.slug for c in chars]
    posts = []
    for p in state["posts"]:
        p = dict(p)
        p["when"] = _when(p.get("ts"))
        p["seen_by"] = seen_by(state, p, keys)
        p["followers"] = followers(state, p.get("author")) if p.get("account") == "burner" else []
        if p.get("account") == "main" and main_followers(state, p.get("author")) is not None:
            p["followers"] = main_followers(state, p.get("author"))
        p["you_see"] = can_see(state, p, "user")
        posts.append(p)
    everyone = ["user", *keys]
    titles = {t.id: t.title for t in MessengerThread.objects.filter(user=user, characters__slug__in=keys).distinct()
              .prefetch_related("characters")}
    for p in posts:
        if p.get("chat"):
            p["chat_title"] = titles.get(p["chat"]) or "a chat that's gone"
    homes = home_chats(user, chars, state)
    chats = [{"id": t.id, "title": t.title, "members": [c.slug for c in t.characters.all()]}
             for t in MessengerThread.objects.filter(user=user, id__in=titles).prefetch_related("characters").order_by("-updated")]
    return {"posts": posts, "chats": chats, "homes": {k: (t.id if t else None) for k, t in homes.items()}, "people": people(user, chars), "statuses": statuses(user, chars),
            "burners": {k: {"followers": followers(state, k)} for k in everyone},
            "follows": {k: main_followers(state, k) for k in everyone},
            "profiles": {k: {**profile(state, k), "reach": reach_of(state, k, next((c for c in chars if c.slug == k), None))} for k in everyone},
            "bios": {c.slug: messenger.char_profile(c).get("bio") or "" for c in chars},
            "notes": state.get("notes") or [], "unread": unread(state),
            "daily": {"cap": state.get("cap", DAILY_CAP), "today": _today_count(state)}, "reactions": REACTIONS}


def get_subtext_state(user, characters=None):
    """The whole feed for the page (the Screen's first load reads it too)."""
    return payload(user, list(characters or []))


# ---------------------------------------------------------------------------------------------------------------
# What the cast has seen, for the phone chats
# ---------------------------------------------------------------------------------------------------------------

def seen_block(user, chars, limit=8, thread=None):
    """SUBTEXT lately, for a phone chat: the recent posts its characters could have seen, each marked with who saw it,
    so nobody brings up a post they never saw."""
    if not chars:
        return ""
    state = load(user)
    ppl = people(user, chars)
    keys = [c.slug for c in chars]
    lines = []
    for p in state["posts"][:40]:
        if not post_fits(p, getattr(thread, "id", None)):
            continue  # 🌍 another chat's world
        who = seen_by(state, p, keys)
        if not who:
            continue
        author = ppl.get(p.get("author"), {"name": "someone", "handle": "@someone", "burner": "@someone_priv"})
        where = {"main": f"{author['name']} ({author['handle']}) posted",
                 "burner": f"{author['name']} posted on their LOCKED account {author['burner']}",
                 "aita": "an anonymous AITA thread was posted"}[p.get("account", "main")]
        if p.get("account") == "aita":
            in_on = [ppl[k]["name"] for k in who if knows_author(state, p, k) and k in ppl]
            if in_on:
                where += f" (written by {author['name']}; only {', '.join(in_on)} know that)"
        text = (p.get("title") + ": " if p.get("title") else "") + str(p.get("text") or "")
        replies = "; ".join(f"{c.get('handle') or ppl.get(c.get('author'), {}).get('name', 'someone')}: {str(c.get('text'))[:120]}"
                            for c in [c for c in (p.get("comments") or []) if c.get("author") != "crowd"][-3:])
        if p.get("likes") or p.get("crowd_more"):
            replies += f" (strangers: {p.get('likes') or 0} likes, {len(p.get('comments') or []) + (p.get('crowd_more') or 0)} replies)"
        gone = " (later deleted; whoever saw it before still remembers it)" if p.get("deleted") else ""
        lines.append(f"- {_when(p.get('ts'))}, {where}: \"{text[:280]}\"{gone}" + (f" Replies: {replies}" if replies else "")
                     + f" [seen by: {', '.join(ppl[k]['name'] for k in who if k in ppl)}]")
        if len(lines) >= limit:
            break
    if not lines:
        return ""
    return ("ON SUBTEXT LATELY (the social app; a character knows only the posts marked as seen by them, and brings "
            "them up only if it would come up naturally):\n" + "\n".join(lines))


# ---------------------------------------------------------------------------------------------------------------
# Writing posts and replies
# ---------------------------------------------------------------------------------------------------------------

VOICE_RULES = """HOW SUBTEXT IS WRITTEN:
- Each person posts the way THEY would: their own pride, humour, habits and what they want people to think of them.
  Posting is a different voice from texting, but it's still them.
- No hashtag slop, motivational lines, therapy-speak or influencer voice. No asterisk actions or narration: only
  what they actually type.
- main: what they're willing to say in public. burner: what they'd only say to the few who follow it (venting,
  subtweets without names, things they'd deny). aita: an "AITA for…" written to sound anonymous and reasonable.
- People only react to and know about what they have seen (marked below). An anonymous AITA author is unknown to
  everyone who isn't marked as knowing; they may guess, they don't know."""

WAVE_PROMPT = """You write new posts on Subtext, the social app on {user}'s phone, where the people below post.
Story time: {clock}

{rules}

PEOPLE:
{roster}

WHAT HAPPENED IN THE PHONE CHATS LATELY (each person knows only the chats they're in):
{chats}

RECENT POSTS (with who has seen each):
{recent}

What to write: {mode}
{topic}
Kinds of post this time (one post each, in its author's own voice and world): {kinds}.
A post is NOT a vague reference to a chat plus an opinion: unless its kind is "about the chats", it's about their own
life, opinions and the world they live in, and could stand on its own for a stranger reading it.

Write 1 or 2 new posts, each with 0 to 3 replies. Replies come only from people who can see the post: for a
burner post, only its followers ({followers_note}). Respect how often each person posts ("never": they don't;
"rarely": only if something really got to them) and only use a locked account someone has. A post may quote one of
the recent posts its author has seen ("quote": its id), or @mention someone by handle. Someone may delete one of
their own recent posts they regret ("deletions"); people who saw it still remember it.
Strangers (not the people above: random accounts who follow them) also comment on main and aita posts: as many
as listed after each person ("strangers"), each with a believable handle and a short, real-internet comment
(agreeing, arguing, joking, off-topic, a fan, a hater). Strangers know ONLY the post, nothing from the chats.
Return ONLY JSON:
{{"posts": [{{"author": "slug", "kind": "which kind it is", "account": "main" | "burner" | "aita", "title": "'AITA for …' for aita, else ''",
             "text": "the post, 1 to 4 sentences", "photo": "if they'd attach a photo they took: what's in it, else ''",
             "quote": "id of a recent post they quote, else ''",
             "replies": [{{"author": "slug", "verdict": "NTA|YTA|ESH for aita, else ''", "text": "1-2 sentences"}}],
             "strangers": [{{"handle": "@something", "verdict": "for aita", "text": "one line"}}]}}],
 "deletions": [{{"post": "id of their own recent post", "why": "one line"}}]}}
{steer}"""

REPLY_PROMPT = """You write replies on Subtext, the social app on {user}'s phone.
Story time: {clock}

{rules}

WHO MAY REPLY (they can all see this post):
{roster}

WHAT HAPPENED IN THE PHONE CHATS LATELY (each person knows only the chats they're in):
{chats}

THE POST ({kind}) by {author}{anon}:
{title}{text}
Replies so far:
{thread}

Write 1 to 3 new replies{to_user}. For an aita thread each reply has a verdict.
{strangers}
Return ONLY JSON: {{"replies": [{{"author": "slug", "verdict": "NTA|YTA|ESH or ''", "text": "1-2 sentences"}}],
                    "strangers": [{{"handle": "@something", "verdict": "for aita", "text": "one line"}}],
                    "reactions": [{{"author": "slug", "emoji": "one of {reactions}"}}]}}
{steer}"""


def _steer(user):
    from mainapp.bulba import polish
    try:
        return polish.avoid_line(user)
    except Exception:
        return ""


def _clock():
    return timezone.localtime(timezone.now()).strftime("%A %H:%M")


def _roster(user, chars, state):
    lines = []
    for c in chars:
        p = messenger.char_profile(c)
        who = p.get("modern_persona") or c.personality or (c.description or "")[:400]
        fol = followers(state, c.slug)
        habit = profile(state, c.slug)
        locked = (f"locked account {burner_handle_for(c)}, followed by: {', '.join(fol) or 'nobody yet'}" if habit["burner"]
                  else "no locked account")
        reach = reach_of(state, c.slug, c)
        lines.append(f"- {p['display_name']} (slug `{c.slug}`; main {p.get('handle')}; {locked}; posts {habit['pace']}; "
                     f"{reach} following, strangers per post: {CROWD[reach]['write'][1]})\n"
                     f"  Who they are: {str(who)[:400]}\n"
                     f"  How they write: {str(p.get('texting_style') or 'their own voice')[:250]}"
                     + (f"\n  How they use Subtext: {habit['how']}" if habit["how"] else ""))
    return "\n".join(lines)


EVERGREEN = {k for k in KINDS if k != "about the chats"}  # 🌍 posts that fit every chat's world


def home_chats(user, chars, state=None):
    """🌍 {slug: thread}: the chat each character's posts follow. Several chats with the same character are separate
    worlds; their public posts follow one (picked on their profile, else the chat with them most recently active)."""
    state = state or load(user)
    slugs = [c.slug for c in chars]
    threads = list(MessengerThread.objects.filter(user=user, characters__slug__in=slugs).distinct()
                   .order_by("-updated").prefetch_related("characters"))
    out = {}
    for slug in slugs:
        theirs = [t for t in threads if slug in {c.slug for c in t.characters.all()}]
        picked = (state.get("profiles") or {}).get(slug, {}).get("home")
        out[slug] = next((t for t in theirs if t.id == picked), None) or (theirs[0] if theirs else None)
    return out


def post_fits(post, thread_id):
    """A post tied to one chat's world (it grew out of that chat) belongs to that chat only."""
    return not post.get("chat") or not thread_id or post.get("chat") == thread_id


def chats_digest(user, chars, only=None, state=None):
    """The last messages of the phone chats these characters' posts follow (one chat per character: other chats with
    them are other worlds), each chat with who's in it. `only`: just that chat."""
    homes = [only] if only is not None else list(dict.fromkeys(t for t in home_chats(user, chars, state).values() if t))
    parts = []
    for t in homes:
        members = list(t.characters.all())
        data = messenger.thread_data(t)
        lines = []
        for m in messenger.delivered(data.get("messages") or [])[-6:]:
            if m.get("role") == "system":
                continue
            text = (m.get("text") or "").strip()
            if m.get("photo"):
                text += f" [photo: {m['photo'].get('caption') or m['photo'].get('prompt') or 'a photo'}]"
            if text:
                lines.append(f"  {m.get('sender_name') or ('the user' if m.get('role') == 'user' else '?')}: {text[:160]}")
        if lines:
            parts.append(f"Chat \"{t.title}\" (in it: {', '.join(c.name for c in members)}):\n" + "\n".join(lines))
        if len(parts) == 4:
            break
    return "\n\n".join(parts) or "(no recent chats)"


def _recent(user, state, chars, worlds=None):
    ppl = people(user, chars)
    keys = [c.slug for c in chars]
    lines = []
    for p in [p for p in state["posts"][:20] if not p.get("chat") or worlds is None or p["chat"] in worlds][:10]:
        a = ppl.get(p.get("author"), {"name": "someone"})
        lines.append(f"- {p['id']} [{p.get('account')}{', deleted' if p.get('deleted') else ''}] {a['name']}: {(p.get('title') or '')} {str(p.get('text'))[:200]} "
                     f"(seen by: {', '.join(ppl[k]['name'] for k in seen_by(state, p, keys) if k in ppl) or 'nobody'})")
    return "\n".join(lines) or "(none yet)"


def _clean_text(v, n):
    return messenger.strip_stage_directions(" ".join(str(v or "").split()))[:n]


def _strip_name(text, names):
    """'Mira: so anyway' -> 'so anyway' (models like to label their lines)."""
    for name in names:
        for prefix in (f"{name}:", f"**{name}:**", f"{name} :"):
            if text.lower().startswith(prefix.lower()):
                return text[len(prefix):].strip()
    return text


def _reply(state, post, raw, by_slug, ppl):
    """A reply from the model, or None when its author couldn't have seen the post."""
    if not isinstance(raw, dict):
        return None
    c = by_slug.get(str(raw.get("author") or "").strip())
    if c is None or not can_see(state, post, c.slug):
        return None
    text = _strip_name(_clean_text(raw.get("text"), 600), [ppl[c.slug]["name"], c.name])
    if not text:
        return None
    verdict = str(raw.get("verdict") or "").strip().upper()
    verdict = verdict if post.get("account") == "aita" and verdict in VERDICTS else ""
    if verdict:
        post.setdefault("votes", {"nta": 0, "yta": 0, "esh": 0})[verdict.lower()] = int(post["votes"].get(verdict.lower()) or 0) + 1
    return {"id": "stc_" + uuid.uuid4().hex[:8], "author": c.slug,
            "account": "burner" if post.get("account") == "burner" else "main", "verdict": verdict, "text": text,
            "ts": time.time()}


def _new_post(author, account, title, text, photo=None):
    return {"id": "st_" + uuid.uuid4().hex[:8], "author": author, "account": account,
            "title": title if account == "aita" else "", "text": text, "photo": photo,
            "votes": {"nta": 0, "yta": 0, "esh": 0}, "user_vote": "", "reactions": {}, "comments": [], "knows": {},
            "ts": time.time()}


MODES = {"any": "whatever these people would post right now: mostly main posts, a burner post if someone has "
                "something they'd only tell their followers",
         "main": "main (public) posts only", "burner": "burner (locked) posts only",
         "aita": "one anonymous aita thread"}


def generate_wave(user, chars, mode="any", topic="", state=None, on_its_own=False, chat=None):
    """1-2 new posts from these characters, with replies from people who can see them. Returns the new posts."""
    state = state or load(user)
    chars = [c for c in chars if profile(state, c.slug)["pace"] != "never"] if on_its_own else list(chars)
    if not chars:
        raise ai_client.AIError("Pick at least one character first (someone who posts).")
    from mainapp.cards import user_name
    ppl = people(user, chars)
    homes = home_chats(user, chars, state) if chat is None else {}
    worlds = {chat.id} if chat is not None else {t.id for t in homes.values() if t}  # 🌍 other chats are other worlds
    raw = messenger.ask_json(user, WAVE_PROMPT.format(
        user=user_name(user), clock=_clock(), rules=VOICE_RULES, roster=_roster(user, chars, state),
        chats=chats_digest(user, chars, only=chat, state=state), recent=_recent(user, state, chars, worlds), mode=MODES.get(mode, MODES["any"]),
        topic=f"The user would like: {str(topic)[:400]}" if str(topic or "").strip() else "",
        followers_note="listed after each person's burner", kinds=", ".join(f"«{k}» ({KINDS[k]})" for k in pick_kinds(state)),
        steer=_steer(user)),
        need=("posts",), max_tokens=2400, task="chat", temperature=0.9)
    by_slug = {c.slug: c for c in chars}
    allp = everyone(user)
    made = []
    for rp in (raw.get("posts") if isinstance(raw.get("posts"), list) else [])[:3]:
        if not isinstance(rp, dict):
            continue
        author = by_slug.get(str(rp.get("author") or "").strip())
        if author is None:
            continue
        account = rp.get("account") if rp.get("account") in ACCOUNTS else "main"
        if mode in ("main", "burner", "aita"):
            account = mode
        if account == "burner" and not profile(state, author.slug)["burner"]:
            account = "main"  # they have no locked account
        text = _strip_name(_clean_text(rp.get("text"), 1200), [ppl[author.slug]["name"], author.name])
        if not text:
            continue
        title = _clean_text(rp.get("title"), 220) or ("AITA for how I handled today?" if account == "aita" else "")
        photo = {"prompt": _clean_text(rp.get("photo"), 400), "url": ""} if _clean_text(rp.get("photo"), 10) else None
        post = _new_post(author.slug, account, title, text, photo)
        kind = str(rp.get("kind") or "").strip().lower()
        if kind in KINDS:
            post["kind"] = kind
        if kind not in EVERGREEN:  # 🌍 it grew out of a chat: it belongs to that chat's world
            home = chat or homes.get(author.slug)
            if home is not None:
                post["chat"] = home.id
        reach = reach_of(state, author.slug, author)
        quoted = next((q for q in state["posts"] if q.get("id") == rp.get("quote") and can_see(state, q, author.slug)), None)
        if quoted:
            post["quote"] = quoted["id"]
        state["posts"].insert(0, post)  # replies are checked against the state that has it
        _mentions(state, post, post["text"], allp, author.slug)
        for r in (rp.get("replies") or [])[:4] if isinstance(rp.get("replies"), list) else []:
            reply = _reply(state, post, r, by_slug, ppl)
            if reply:
                post["comments"].append(reply)
                _mentions(state, post, reply["text"], allp, reply["author"], reply=True)
        if account != "burner":
            want = CROWD[reach]["write"][1]
            crowd = [x for x in (stranger_reply(post, r) for r in (rp.get("strangers") or [])[:want]
                                 if isinstance(rp.get("strangers"), list)) if x]
            post["comments"].extend(crowd)
            crowd_numbers(post, reach)
        notify_for(state, post, post["comments"], ppl)
        if on_its_own:
            note(state, "post", post, author.slug)
        made.append(post)
    for d in (raw.get("deletions") if isinstance(raw.get("deletions"), list) else [])[:1]:
        gone = next((p for p in state["posts"] if isinstance(d, dict) and p.get("id") == d.get("post")), None)
        if gone and gone.get("author") in by_slug and not gone.get("deleted") and gone not in made:
            delete_in_story(state, gone, _clean_text(d.get("why"), 200))
    if not made:
        raise ai_client.AIError("The model wrote no usable posts. Try again.")
    save(user, state)
    return made


def everyone(user):
    """You and all your characters (not stories' own people): who an @handle can point at."""
    from mainapp.models import Character
    return people(user, list(Character.objects.filter(author=user, side_story__isnull=True)))


def _mentions(state, post, text, ppl, by, reply=False):
    """@someone: they see it (a mention reaches them), and it's a note when it's the user (replies get their note
    from notify_for)."""
    if "@" not in str(text or ""):
        return
    for key in mentioned(text, ppl):
        if key == "user" and by != "user" and not reply:
            note(state, "mention", post, by, text)
        elif key != by and key != "user":
            learn(state, post, key, "They were @mentioned in it", "a mention")


def generate_replies(user, post, chars, state):
    """1-3 replies on `post` from those of `chars` who can see it. Mutates post; returns the new replies."""
    ppl_all = people(user, chars)
    tagged = set(mentioned(post.get("text"), ppl_all)) | set(mentioned(((post.get("comments") or [{}])[-1]).get("text"), ppl_all))
    chars = sorted(chars, key=lambda c: c.slug not in tagged)  # whoever was @mentioned answers first
    eligible = [c for c in chars if can_see(state, post, c.slug)]
    if not eligible:
        raise ai_client.AIError("None of them can see this post: a locked post needs followers, or someone who knows.")
    from mainapp.cards import user_name
    ppl = people(user, chars)
    author = ppl.get(post.get("author"), {"name": "someone"})
    thread = "\n".join(f"  {c.get('handle') or ppl.get(c.get('author'), {}).get('name', 'someone')}"
                       + (f" [{c['verdict']}]" if c.get("verdict") else "") + f": {c.get('text')}"
                       for c in (post.get("comments") or [])[-10:]) or "  (none)"
    last = (post.get("comments") or [{}])[-1]
    by_char = next((c for c in chars if c.slug == post.get("author")), None)
    reach = reach_of(state, post.get("author"), by_char)
    n_strangers = strangers_to_write(post, reach)
    raw = messenger.ask_json(user, REPLY_PROMPT.format(
        user=user_name(user), clock=_clock(), rules=VOICE_RULES, roster=_roster(user, eligible, state),
        chats=chats_digest(user, eligible, only=MessengerThread.objects.filter(user=user, id=post["chat"]).first() if post.get("chat") else None,
                           state=state), kind=post.get("account"), author=author["name"],
        anon=" (anonymous: only the author and those marked as knowing know who wrote it)" if post.get("account") == "aita" else "",
        title=(post.get("title") + "\n") if post.get("title") else "", text=post.get("text"), thread=thread,
        to_user=f", answering {ppl['user']['name']}'s latest reply first" if last.get("author") == "user" else "",
        reactions=" ".join(REACTIONS), steer=_steer(user),
        strangers=(f"Also {n_strangers} stranger comment(s): random accounts (not the people above) with believable handles, "
                   "one line each, real-internet voices; they know ONLY the post." if n_strangers else "No strangers this time: \"strangers\": [].")),
        need=("replies",), max_tokens=1300, task="chat", temperature=0.85)
    by_slug = {c.slug: c for c in eligible}
    added = []
    for r in (raw.get("replies") if isinstance(raw.get("replies"), list) else [])[:3]:
        reply = _reply(state, post, r, by_slug, ppl)
        if reply:
            post.setdefault("comments", []).append(reply)
            added.append(reply)
            _mentions(state, post, reply["text"], everyone(user), reply["author"], reply=True)
    for r in (raw.get("strangers") if isinstance(raw.get("strangers"), list) else [])[:n_strangers]:
        reply = stranger_reply(post, r)
        if reply:
            post.setdefault("comments", []).append(reply)
            added.append(reply)
    if n_strangers and not post.get("likes"):  # 📣 a post (yours too) gets its audience the first time replies come
        crowd_numbers(post, reach)
    notify_for(state, post, added, ppl)
    for r in (raw.get("reactions") if isinstance(raw.get("reactions"), list) else [])[:3]:
        if isinstance(r, dict) and r.get("emoji") in REACTIONS and r.get("author") in by_slug:
            who = post.setdefault("reactions", {}).setdefault(r["emoji"], [])
            if r["author"] not in who:
                who.append(r["author"])
                if post.get("author") == "user":
                    note(state, "reaction", post, r["author"], r["emoji"])
    return added


# ---------------------------------------------------------------------------------------------------------------
# What the user does
# ---------------------------------------------------------------------------------------------------------------

def post_as_user(user, text, account="main", title="", quote=None, chars=()):
    state = load(user)
    account = account if account in ACCOUNTS else "main"
    text = str(text or "").strip()[:1200]
    if not text:
        raise ValueError("Write something to post first.")
    post = _new_post("user", account, str(title or "").strip()[:220] or ("AITA?" if account == "aita" else ""), text)
    if quote:
        quoted = find(state, quote)
        if not can_see(state, quoted, "user"):
            raise ValueError("Your character can't see that post, so they can't quote it.")
        post["quote"] = quoted["id"]
    state["posts"].insert(0, post)
    _mentions(state, post, text, everyone(user), "user")
    save(user, state)
    return post, state


def comment_as_user(user, state, post, text, verdict="", chars=()):
    if not can_see(state, post, "user"):
        raise ValueError("You don't follow this locked account, so your character can't see it to reply.")
    text = str(text or "").strip()[:600]
    if not text:
        raise ValueError("The reply is empty.")
    verdict = str(verdict or "").upper()
    verdict = verdict if post.get("account") == "aita" and verdict in VERDICTS else ""
    if verdict:
        vote(post, verdict)
    reply = {"id": "stc_" + uuid.uuid4().hex[:8], "author": "user",
             "account": "burner" if post.get("account") == "burner" and post.get("author") == "user" else "main",
             "verdict": verdict, "text": text, "ts": time.time()}
    post.setdefault("comments", []).append(reply)
    _mentions(state, post, text, everyone(user), "user")
    return reply


def react(post, emoji, key="user"):
    if emoji not in REACTIONS:
        raise ValueError("Pick one of the reactions.")
    who = post.setdefault("reactions", {}).setdefault(emoji, [])
    if key in who:
        who.remove(key)
    else:
        who.append(key)
    if not who:
        post["reactions"].pop(emoji, None)


def vote(post, verdict):
    votes = post.setdefault("votes", {"nta": 0, "yta": 0, "esh": 0})
    before = post.get("user_vote") or ""
    if before.lower() in votes:
        votes[before.lower()] = max(0, int(votes[before.lower()]) - 1)
    votes[verdict.lower()] = int(votes.get(verdict.lower()) or 0) + 1
    post["user_vote"] = verdict


def set_followers(state, owner, keys, valid):
    """Who follows `owner`'s burner (characters and/or "user")."""
    state.setdefault("burners", {})[owner] = {"followers": [k for k in dict.fromkeys(keys or []) if k in valid and k != owner]}


def set_knows(state, post, key, knows=True, how=""):
    """✓ knows: this character has seen the post because of the story (or, for aita, knows who wrote it). Set by
    hand it's the user's: Bulba won't undo it, and one they take away isn't added back on its own."""
    knows_map = dict(post.get("knows") or {})
    auto = dict(post.get("knows_auto") or {})
    no = [k for k in post.get("knows_no") or [] if k != key]
    if knows:
        knows_map[key] = " ".join(str(how or "").split())[:200]
    else:
        knows_map.pop(key, None)
        no.append(key)
    auto.pop(key, None)
    post.update(knows=knows_map, knows_auto=auto, knows_no=no)


def delete_in_story(state, post, why=""):
    """Deleted in the story: gone from the feed, but whoever saw it still remembers (and can bring it up). Who could
    see it is frozen as it was at that moment (None: everyone)."""
    author = post.get("author")
    audience = followers(state, author) if post.get("account") == "burner" else main_followers(state, author)
    post["deleted"] = {"ts": time.time(), "why": str(why or "")[:200],
                       "audience": None if audience is None else list(audience)}


def set_main_followers(state, owner, everyone, keys, valid):
    state.setdefault("follows", {})[owner] = {"everyone": bool(everyone),
                                              "followers": [k for k in dict.fromkeys(keys or []) if k in valid and k != owner]}


def set_profile(state, key, pace=None, burner=None, how=None, reach=None, home=None):
    row = dict((state.get("profiles") or {}).get(key) or {})
    if home is not None:
        row["home"] = int(home) if str(home).isdigit() else None
    if reach in REACHES:
        row["reach"] = reach
    if pace in PACES:
        row["pace"] = pace
    if burner is not None:
        row["burner"] = bool(burner)
    if how is not None:
        row["how"] = " ".join(str(how).split())[:300]
    state.setdefault("profiles", {})[key] = row


def _today():
    return timezone.localtime(timezone.now()).strftime("%Y-%m-%d")


def _today_count(state):
    d = state.get("daily") or {}
    return int(d.get("n") or 0) if d.get("day") == _today() else 0


def _spend(state):
    state["daily"] = {"day": _today(), "n": _today_count(state) + 1}


def _room(state):
    return _today_count(state) < int(state.get("cap", DAILY_CAP) or 0)


def forward(user, state, post, char_obj, chars, comment=""):
    """Send a post into the DM with `char_obj` and get their reply. Seeing it there, they now know it."""
    author_name = people(user, chars).get(post.get("author"), {}).get("name") or "someone"
    had_seen = can_see(state, post, char_obj.slug)
    if not had_seen or (post.get("account") == "aita" and not knows_author(state, post, char_obj.slug)):
        set_knows(state, post, char_obj.slug, True, "The user sent it to them in a DM")
    save(user, state)
    label = {"main": "Subtext post", "burner": "post from a locked Subtext account", "aita": "anonymous AITA thread"}[post.get("account", "main")]
    quoted = (post.get("title") + " — " if post.get("title") else "") + str(post.get("text") or "")
    thread = messenger.ensure_thread_for_character(user, char_obj)
    data = messenger.thread_data(thread)
    me = messenger.user_profile(user)
    text = f"> {label}" + (f" by {author_name}" if post.get("account") != "aita" else "") + f"\n> \"{quoted[:300]}\"\n\n" \
        + (comment.strip() or "Saw this.")
    msg = {"id": uuid.uuid4().hex[:10], "role": "user", "sender_slug": "user",
           "sender_name": me.get("display_name") or user.username, "text": text,
           "time": timezone.localtime(timezone.now()).strftime("%H:%M"), "ts": time.time(), "reactions": {}}
    data["messages"].append(msg)
    messenger.save_thread_data(thread, data)
    mine = post.get("author") == char_obj.slug
    note = (f"The user just sent you a {label}" + (" that YOU wrote" if mine else f" by {author_name}" if post.get("account") != "aita" else "")
            + f": \"{quoted[:220]}\"." + ("" if had_seen else " You hadn't seen it before.")
            + (" It was posted on your locked account: they shouldn't have been able to see it, unless they follow it."
               if mine and post.get("account") == "burner" and not can_see(state, post, "user") else "")
            + " React as yourself.")
    turn = messenger.generate_turn(user, thread, extra_instruction=note)
    return thread, msg, turn


# ---------------------------------------------------------------------------------------------------------------
# On its own (each chat opts in when it starts; a shared daily cap)
# ---------------------------------------------------------------------------------------------------------------

QUIET_AFTER = 15 * 60  # a chat this long quiet may turn into a post
NEW_MESSAGES = 6       # ...if this much happened in it since the last one
TALK_AFTER = 20 * 60   # a chat this long quiet may get a text about a post


def live_tick(user, threads):
    """From the phone's background check: at most one post, from a chat that opted in and went quiet after enough
    happened (or just had an episode). Returns the new post or None."""
    from django.core.cache import cache
    state = load(user)
    if not _room(state):
        return None
    now = time.time()
    for t in threads:
        data = messenger.thread_data(t)
        if not (t.data or {}).get("subtext_live"):
            continue
        msgs = messenger.delivered(data.get("messages") or [])
        last = messenger.ts_of(msgs[-1]) if msgs else 0
        episode = (t.data or {}).get("subtext_after_episode") or ""
        fresh = len(msgs) - int((t.data or {}).get("subtext_mark") or 0)
        if not (episode or (fresh >= NEW_MESSAGES and last and now - last >= QUIET_AFTER)):
            continue
        if not cache.add(f"subtext-live:{user.pk}", 1, 600):
            return None
        chars = list(t.characters.all())
        topic = (f"what just happened in person: {episode}" if episode else f"what just happened in the chat “{t.title}”")
        try:
            made = generate_wave(user, chars, mode="any", topic=topic, state=state, on_its_own=True, chat=t)
        except ai_client.AIError as exc:
            log.info("subtext: no post on its own: %s", exc)
            made = []
        t.refresh_from_db(fields=["data"])  # the chat may have moved on while the post was written
        t.data = {**(t.data or {}), "subtext_mark": len(msgs), "subtext_after_episode": ""}
        t.save(update_fields=["data"])
        if made:
            state = load(user)
            _spend(state)
            save(user, state)
            return made[0]
        return None
    return None


def talk_tick(user, threads):
    """From the phone's background check, while the user is away: a character who opted in texts about a recent
    post they've seen (once per post per chat). Returns the turn or None."""
    from django.core.cache import cache
    state = load(user)
    if not _room(state):
        return None
    now = time.time()
    for t in threads:
        raw = t.data or {}
        if not raw.get("subtext_talk"):
            continue
        data = messenger.thread_data(t)
        msgs = messenger.delivered(data.get("messages") or [])
        if msgs and (now - messenger.ts_of(msgs[-1]) < TALK_AFTER or msgs[-1].get("role") != "user" and data.get("last_auto_at")):
            continue
        chars = list(t.characters.all())
        keys = {c.slug for c in chars}
        post = next((p for p in state["posts"][:15] if now - float(p.get("ts") or 0) < 86400
                     and t.id not in (p.get("talked") or []) and not p.get("deleted")
                     and any(can_see(state, p, k) for k in keys)), None)
        if post is None or not cache.add(f"subtext-talk:{user.pk}", 1, 1800):
            continue
        ppl = people(user, chars)
        who = [ppl[k]["name"] for k in keys if can_see(state, post, k) and k in ppl]
        author = ppl.get(post.get("author"), {}).get("name") or "someone"
        what = {"main": f"{author}'s post", "burner": f"{author}'s post on their locked account",
                "aita": "an anonymous AITA thread"}[post.get("account", "main")]
        post.setdefault("talked", []).append(t.id)
        _spend(state)
        save(user, state)
        try:
            return messenger.generate_turn(user, t, auto_check_in=True, extra_instruction=(
                f"Subtext: {', '.join(who)} saw {what}: \"{(post.get('title') or '')} {str(post.get('text'))[:240]}\". "
                "If it's something they'd text about, bring it up now, as themselves (only someone who saw it can). "
                "If they wouldn't, just check in as usual."))
        except Exception as exc:  # noqa: BLE001 - a missed text is fine
            log.info("subtext: no text about a post: %s", exc)
            return None
    return None
