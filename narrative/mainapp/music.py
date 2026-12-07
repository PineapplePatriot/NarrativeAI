"""
🎵 Wave: music with the characters. Your playlist, each character's own playlist (what they'd really listen to, in
their words), songs sent in the chat (you show them one with a comment; they send you one with [SONG: ...]), and
listening together: the song plays and they react as it goes.

Songs are real songs. Where they play from:
- a YouTube link you paste plays in full (YouTube's embedded player; title from YouTube's oEmbed, no key needed);
- with a YouTube Data API key (saved in Wave's settings), songs are found on YouTube by artist and title;
- without one, songs are found on iTunes (no key): a 30-second preview, and a link to the whole song.
Lookups are cached, and a character's playlist is looked up only when a song is played (searches cost quota).

Stored on ChatSettings.appearance["wave"] = {"mine": [track], "chars": {slug: {"tracks": [track], "taste", "made"}}};
a listening session is ScreenEntry(kind="listen").
A track: {id, title, artist, yt, preview, art, link, why, by, at}.
"""
import hashlib
import json
import logging
import re
import time
import uuid
from urllib.parse import urlparse

import requests
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone

from mainapp import ai_client, messenger
from mainapp.models import Character, MessengerThread, ScreenEntry

log = logging.getLogger(__name__)

MINE_MAX = 200
PLAYLIST_SIZE = 8
TIMEOUT = 6
YT_ID = re.compile(r"(?:youtube\.com/(?:watch\?(?:[^#\s]*&)?v=|shorts/|embed/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})")
YT_BARE = re.compile(r"^[A-Za-z0-9_-]{11}$")
RE_SONG = re.compile(r"\[\s*SONG\s*:\s*([^|\]]+?)(?:\s*\|\s*(.+?))?\s*\]", re.I)


# ---------------------------------------------------------------------------------------------------------------
# Tracks
# ---------------------------------------------------------------------------------------------------------------

def _https(url):
    url = str(url or "").strip()[:500]
    try:
        return url if urlparse(url).scheme == "https" and urlparse(url).netloc else ""
    except ValueError:
        return ""


def clean_track(raw, by="user"):
    """A track from the browser or the model, with only what's safe to keep."""
    if not isinstance(raw, dict):
        raise ValueError("That isn't a song.")
    yt = str(raw.get("yt") or "")
    track = {"id": str(raw.get("id") or uuid.uuid4().hex[:8])[:16], "title": str(raw.get("title") or "").strip()[:200],
             "artist": str(raw.get("artist") or "").strip()[:200], "yt": yt if YT_BARE.match(yt) else "",
             "preview": _https(raw.get("preview")), "art": _https(raw.get("art")), "link": _https(raw.get("link")),
             "why": str(raw.get("why") or "").strip()[:300], "by": str(raw.get("by") or by)[:120], "at": float(raw.get("at") or time.time())}
    if not track["title"]:
        raise ValueError("A song needs a title.")
    return track


def youtube_id(text):
    m = YT_ID.search(str(text or ""))
    return m.group(1) if m else ""


def _split_title(title, fallback_artist=""):
    """YouTube titles are often "Artist - Song (Official Video)"."""
    t = re.sub(r"\s*[\(\[](official|lyric|lyrics|audio|video|music video|hd|4k|visualizer)[^\)\]]*[\)\]]", "", title, flags=re.I).strip()
    if " - " in t:
        artist, song = t.split(" - ", 1)
        return artist.strip(), song.strip()
    return re.sub(r"\s*-\s*Topic$", "", fallback_artist or "").strip(), t


def from_link(url):
    """🔗 A pasted YouTube link: the song, with its title (oEmbed, no key)."""
    vid = youtube_id(url)
    if not vid:
        raise ValueError("Paste a YouTube link (youtube.com/watch?v=… or youtu.be/…).")
    key = f"wave:yt:{vid}"
    got = cache.get(key)
    if got is None:
        got = {}
        try:
            r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"},
                             timeout=TIMEOUT)
            if r.ok:
                got = r.json()
        except (requests.RequestException, ValueError) as exc:
            log.info("wave: no oEmbed for %s: %s", vid, exc)
        cache.set(key, got, 30 * 86400)
    artist, title = _split_title(str(got.get("title") or ""), str(got.get("author_name") or ""))
    return clean_track({"title": title or "YouTube video", "artist": artist, "yt": vid,
                        "art": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", "link": f"https://www.youtube.com/watch?v={vid}"})


def youtube_key(user):
    from users.models import ApiConfig
    cfg = ApiConfig.objects.filter(user=user).first()
    return (cfg.youtube_key or "") if cfg else ""


def search_youtube(key, q, limit=6):
    r = requests.get("https://www.googleapis.com/youtube/v3/search", timeout=TIMEOUT, params={
        "part": "snippet", "type": "video", "videoEmbeddable": "true", "maxResults": limit, "q": q, "key": key})
    if r.status_code in (400, 403):
        raise ValueError("YouTube refused the search: check the API key in Wave's settings (or its daily quota).")
    r.raise_for_status()
    out = []
    for it in r.json().get("items") or []:
        vid, sn = (it.get("id") or {}).get("videoId") or "", it.get("snippet") or {}
        if not YT_BARE.match(vid):
            continue
        import html
        artist, title = _split_title(html.unescape(sn.get("title") or ""), html.unescape(sn.get("channelTitle") or ""))
        thumb = ((sn.get("thumbnails") or {}).get("high") or (sn.get("thumbnails") or {}).get("default") or {}).get("url")
        out.append(clean_track({"title": title, "artist": artist, "yt": vid, "art": thumb or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                                "link": f"https://www.youtube.com/watch?v={vid}"}))
    return out


def search_itunes(q, limit=6):
    r = requests.get("https://itunes.apple.com/search", timeout=TIMEOUT,
                     params={"term": q, "media": "music", "entity": "song", "limit": limit})
    r.raise_for_status()
    out = []
    for it in r.json().get("results") or []:
        if not it.get("trackName"):
            continue
        out.append(clean_track({"title": it["trackName"], "artist": it.get("artistName") or "", "preview": it.get("previewUrl"),
                                "art": str(it.get("artworkUrl100") or "").replace("100x100", "300x300"), "link": it.get("trackViewUrl")}))
    return out


def search(user, q, limit=6):
    """🔎 Songs for a search: YouTube with a key, iTunes previews without (cached a week)."""
    q = " ".join(str(q or "").split())[:200]
    if not q:
        return []
    if youtube_id(q):
        return [from_link(q)]
    key = youtube_key(user)
    ck = "wave:q:" + hashlib.sha1(f"{bool(key)}|{q.lower()}|{limit}".encode()).hexdigest()
    got = cache.get(ck)
    if got is not None:
        return [clean_track(t) for t in got]
    try:
        got = search_youtube(key, q, limit) if key else search_itunes(q, limit)
    except requests.RequestException as exc:
        log.info("wave: search failed: %s", exc)
        raise ValueError("Couldn't reach the music search. Try again, or paste a YouTube link.")
    cache.set(ck, got, 7 * 86400)
    return got


def resolve(user, track):
    """▶ Where a song plays from (found once, then kept on the track). Returns the track (maybe still unplayable)."""
    if track.get("yt") or track.get("preview"):
        return track
    try:
        found = search(user, f"{track.get('artist') or ''} {track.get('title') or ''}", limit=1)
    except ValueError:
        found = []
    if found:
        f = found[0]
        track.update(yt=f["yt"], preview=f["preview"], art=track.get("art") or f["art"], link=track.get("link") or f["link"])
    return track


# ---------------------------------------------------------------------------------------------------------------
# Playlists
# ---------------------------------------------------------------------------------------------------------------

def _settings(user):
    from mainapp.models import ChatSettings
    obj, _ = ChatSettings.objects.get_or_create(author=user)
    return obj


def load(user):
    w = (_settings(user).appearance or {}).get("wave")
    w = w if isinstance(w, dict) else {}
    return {"mine": [t for t in w.get("mine") or [] if isinstance(t, dict)],
            "chars": {k: v for k, v in (w.get("chars") or {}).items() if isinstance(v, dict)}, "imported": bool(w.get("imported"))}


def save(user, wave):
    obj = _settings(user)
    app = dict(obj.appearance or {})
    app["wave"] = wave
    obj.appearance = app
    obj.save(update_fields=["appearance"])


def _same(a, b):
    if a.get("yt") and a.get("yt") == b.get("yt"):
        return True
    return (a.get("artist") or "").lower() == (b.get("artist") or "").lower() and (a.get("title") or "").lower() == (b.get("title") or "").lower()


def add_mine(user, track):
    wave = load(user)
    track = clean_track(track, by="user")
    old = next((t for t in wave["mine"] if _same(t, track)), None)
    if old:
        if track["why"]:
            old["why"] = track["why"]
        save(user, wave)
        return old
    wave["mine"] = [track, *wave["mine"]][:MINE_MAX]
    save(user, wave)
    return track


def add_theirs(user, character, track):
    """A song they sent: it's on their playlist now (if it wasn't)."""
    wave = load(user)
    mine = wave["chars"].setdefault(character.slug, {"tracks": [], "taste": "", "made": 0})
    if not any(_same(t, track) for t in mine["tracks"]):
        mine["tracks"] = [track, *mine["tracks"]][:40]
        save(user, wave)


def brief(character):
    prof = messenger.char_profile(character)
    parts = [f"Name: {prof['display_name']}"]
    if prof.get("mode") == "modern_au" and prof.get("modern_persona"):
        parts.append(f"Who they are now (modern day): {str(prof['modern_persona'])[:900]}")
    parts.append(f"About them: {(character.description or '')[:1200]}")
    if character.personality:
        parts.append(f"Personality: {character.personality[:500]}")
    if prof.get("bio"):
        parts.append(f"Their bio: {prof['bio']}")
    if prof.get("texting_style"):
        parts.append(f"How they write: {str(prof['texting_style'])[:300]}")
    return "\n".join(parts)


PLAYLIST_PROMPT = """You know this character well:
{brief}

What's on {name}'s playlist? Pick {n} REAL songs that exist (real artists, real titles; no invented ones) that
{name} would actually listen to: their taste, era, mood, guilty pleasures and contradictions, not a list of generic
hits unless that's who they are. If their world has no recorded music, pick what they'd love if they found it.
For each, why it's there, in {name}'s own voice, under 20 words (the way they'd say it to a friend).
{already}Answer with JSON only: {{"taste": "their taste in music, a few words", "tracks": [{{"artist": "...", "title": "...", "why": "..."}}]}}"""


def make_playlist(user, character, again=False):
    """🎧 Their playlist, from who they are (one model call; songs are looked up only when played)."""
    wave = load(user)
    have = wave["chars"].get(character.slug) or {}
    if have.get("tracks") and not again:
        return have
    name = messenger.char_profile(character)["display_name"]
    keep = [t for t in have.get("tracks") or [] if t.get("by") == "chat"]  # (songs they sent stay)
    already = ""
    if have.get("tracks"):
        already = "They already have these; pick different ones: " + "; ".join(f"{t['artist']} - {t['title']}" for t in have["tracks"][:20]) + "\n"
    got = messenger.ask_json(user, PLAYLIST_PROMPT.format(brief=brief(character), name=name, n=PLAYLIST_SIZE, already=already),
                             need=("tracks",), task="chat", temperature=0.9)
    tracks = []
    for t in (got.get("tracks") or [])[:PLAYLIST_SIZE] if isinstance(got.get("tracks"), list) else []:
        try:
            tracks.append(clean_track({**t, "by": "playlist"}))
        except ValueError:
            continue
    if not tracks:
        raise ai_client.AIError(f"{name} couldn't decide. Try again.")
    entry = {"tracks": keep + tracks, "taste": str(got.get("taste") or "")[:160], "made": time.time()}
    wave["chars"][character.slug] = entry
    save(user, wave)
    return entry


def find_track(user, owner, tid):
    wave = load(user)
    pool = wave["mine"] if owner == "mine" else (wave["chars"].get(owner) or {}).get("tracks") or []
    t = next((t for t in pool if t.get("id") == tid), None)
    if t is None:
        raise LookupError("That song isn't on the playlist any more.")
    return wave, t


# ---------------------------------------------------------------------------------------------------------------
# Songs in the chat
# ---------------------------------------------------------------------------------------------------------------

def song_line(song, role):
    """How a song in the chat reads to the model."""
    who = "Sent" if role != "user" else "Shared"
    return (f"[{who} a song: {song.get('artist') or 'unknown artist'} - \"{song.get('title')}\""
            + (" (you know it, or imagine it: what it sounds like, what it says)" if role == "user" else "") + "]")


def song_from_tag(user, character, text):
    """🎵 [SONG: Artist - Title | why] from a character: the song, found (best effort), on their playlist."""
    m = RE_SONG.search(text or "")
    if not m:
        return None
    raw = m.group(1).strip()
    artist, title = (raw.split(" - ", 1) if " - " in raw else ("", raw))
    try:
        track = clean_track({"artist": artist.strip(), "title": title.strip().strip('"“”'), "why": (m.group(2) or "").strip(), "by": "chat"})
    except ValueError:
        return None
    resolve(user, track)
    if character is not None:
        add_theirs(user, character, track)
    return track


def finish_songs(user, chars, bubbles):
    """The [SONG: ...] tags of a reply, as songs (a lookup each; a song not found still shows, by name)."""
    by_slug = {c.slug: c for c in chars}
    for b in bubbles:
        tag = (b.get("song") or {}).get("tag")
        if not tag:
            continue
        try:
            b["song"] = song_from_tag(user, by_slug.get(b.get("sender_slug")), tag)
        except Exception as exc:  # noqa: BLE001 - the text still goes out
            log.info("wave: a song couldn't be looked up: %s", exc)
            b["song"] = None
        if not b["song"]:
            b.pop("song", None)


# ---------------------------------------------------------------------------------------------------------------
# Listening together
# ---------------------------------------------------------------------------------------------------------------

LISTEN_RULES = """LISTENING TOGETHER: {name} and {user} are listening to "{title}"{by_artist} together right now
({picked}). Write what {name} says while it plays: 3 to 5 short remarks (under 15 words each), each at a moment of the
song (at = how far into the song, 0.0 to 1.0), the way {name} would react: singing along, a memory, teasing
{user}'s taste, going quiet, an opinion on a line. They know it if it's well known; if not, they react to what they
hear (the sound, the mood, the words). Then one line for when it ends. No emoji spam, no stage directions, no
narration: only what they say.
Answer with JSON only: {{"comments": [{{"at": 0.1, "text": "..."}}], "after": "..."}}"""

SAY_RULES = """LISTENING TOGETHER: {name} and {user} are listening to "{title}"{by_artist} together, {where} into it.
{user} just said something. Answer as {name}, in the moment: one or two short lines (under 25 words), the song still
playing. Only what they say. Answer with JSON only: {{"say": "..."}}"""


def _names(user, thread):
    return messenger.user_name_for(user, messenger.thread_data(thread))


def _ask(user, thread, rules, task):
    from mainapp import thinking
    msgs = messenger.build_messenger_prompt(user, thread)
    msgs.append({"role": "system", "content": rules})
    msgs.append({"role": "user", "content": task})
    raw = ai_client.complete(user, "chat", msgs, max_tokens=700, temperature=0.85)
    _, answer = thinking.split(raw or "")
    got = messenger._read_json(answer) or {}
    if not got:
        raise ai_client.AIError("They didn't catch that. Try again?")
    return got


def listen(user, thread, character, track, picked_by="user", comment=""):
    """🎧 Play it together: what they say while it plays (one model call)."""
    track = resolve(user, clean_track(track))
    name, me = messenger.char_profile(character)["display_name"], _names(user, thread)
    picked = (f"{me} picked it" + (f" and said: \"{comment[:200]}\"" if comment else "")) if picked_by == "user" \
        else f"{name} picked it from their own playlist" + (f" ({track['why']})" if track.get("why") else "")
    rules = LISTEN_RULES.format(name=name, user=me, title=track["title"], by_artist=f" by {track['artist']}" if track["artist"] else "",
                                picked=picked)
    got = _ask(user, thread, rules, "It starts now.")
    comments = []
    for c in (got.get("comments") or [])[:6] if isinstance(got.get("comments"), list) else []:
        if isinstance(c, dict) and str(c.get("text") or "").strip():
            try:
                at = max(0.02, min(0.97, float(c.get("at") or 0)))
            except (TypeError, ValueError):
                at = 0.5
            comments.append({"at": at, "text": messenger.strip_stage_directions(str(c["text"]).strip())[:200]})
    comments.sort(key=lambda c: c["at"])
    entry = ScreenEntry.objects.create(owner=user, thread=thread, kind="listen", title=track["title"][:200], body="", data={
        "slug": character.slug, "track": track, "picked_by": picked_by, "comment": comment[:300], "comments": comments,
        "after": messenger.strip_stage_directions(str(got.get("after") or "").strip())[:200], "lines": [], "started": time.time(),
        "status": "live"})
    return entry


def say(user, entry, text, at=0.5):
    """💬 Something said while it plays: their answer."""
    d = entry.data or {}
    if d.get("status") != "live":
        raise ValueError("The song's over.")
    character = entry.thread.characters.filter(slug=d.get("slug")).first()
    if character is None:
        raise ValueError("They aren't in this chat any more.")
    text = str(text or "").strip()[:500]
    if not text:
        raise ValueError("Say something first.")
    name, me, track = messenger.char_profile(character)["display_name"], _names(user, entry.thread), d["track"]
    try:
        where = f"{round(max(0, min(1, float(at))) * 100)}%"
    except (TypeError, ValueError):
        where = "partway"
    so_far = "\n".join(f"{me if l['who'] == 'user' else name}: {l['text']}" for l in d.get("lines") or [])
    got = _ask(user, entry.thread, SAY_RULES.format(name=name, user=me, title=track["title"], where=where,
                                                     by_artist=f" by {track['artist']}" if track["artist"] else ""),
               (f"Said so far:\n{so_far}\n\n" if so_far else "") + f"{me}: {text}")
    answer = messenger.strip_stage_directions(str(got.get("say") or "").strip())[:300]
    if not answer:
        raise ai_client.AIError("They didn't catch that. Try again?")
    entry.data = {**d, "lines": [*(d.get("lines") or []), {"who": "user", "text": text, "at": at}, {"who": character.slug, "text": answer, "at": at}]}
    entry.save(update_fields=["data", "updated"])
    return answer


def end(user, entry, heard=1.0):
    """⏹ The song ended (or was stopped): the chat gets it, and remembers what was said."""
    d = dict(entry.data or {})
    if d.get("status") != "live":
        return entry
    character = entry.thread.characters.filter(slug=d.get("slug")).first()
    name = messenger.char_profile(character)["display_name"] if character else "them"
    try:
        heard = max(0.0, min(1.0, float(heard)))
    except (TypeError, ValueError):
        heard = 1.0
    d.update(status="ended", ended=time.time(), heard=heard)
    entry.data = d
    entry.save(update_fields=["data", "updated"])
    track = d["track"]
    chat = messenger.thread_data(entry.thread)
    chat["messages"].append({"id": uuid.uuid4().hex[:10], "role": "system", "ts": time.time(), "time": timezone.localtime().strftime("%H:%M"),
                             "text": f"🎧 You listened to “{track['title']}”" + (f" by {track['artist']}" if track["artist"] else "")
                             + f" with {name}" + ("" if heard > 0.8 else " (stopped partway)"),
                             "listen_log": {"id": entry.pk}, "song": track})
    messenger.save_thread_data(entry.thread, chat)
    return entry


def transcript(entry):
    d = entry.data or {}
    said = [c for c in d.get("comments") or [] if c["at"] <= float(d.get("heard") or 1)]
    out = [f"(them) {c['text']}" for c in said]
    out += [f"({'you' if l['who'] == 'user' else 'them'}) {l['text']}" for l in d.get("lines") or []]
    if d.get("after") and float(d.get("heard") or 1) > 0.8:
        out.append(f"(them, when it ended) {d['after']}")
    return out


def chat_block(thread):
    """The last song listened to together (within two days), for the chat's prompt."""
    entry = ScreenEntry.objects.filter(owner_id=thread.user_id, thread=thread, kind="listen", data__status="ended").first()
    if entry is None or time.time() - float((entry.data or {}).get("ended") or 0) > 2 * 86400:
        return ""
    t = entry.data["track"]
    lines = transcript(entry)
    return (f"LISTENED TO A SONG TOGETHER: \"{t['title']}\"" + (f" by {t['artist']}" if t["artist"] else "")
            + " (it happened; 'them' is you, the character):\n" + "\n".join(lines[-10:]))


def packed_listen(entry):
    d = entry.data or {}
    return {"id": entry.pk, "thread_id": entry.thread_id, "slug": d.get("slug"), "track": d.get("track"), "comments": d.get("comments") or [],
            "after": d.get("after") or "", "lines": d.get("lines") or [], "status": d.get("status"), "picked_by": d.get("picked_by")}


# ---------------------------------------------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------------------------------------------

def people(user):
    """Everyone you text, each once, with the chat you last talked in (where songs go)."""
    out, seen = [], set()
    for t in MessengerThread.objects.filter(user=user).prefetch_related("characters").order_by("-updated"):
        for c in t.characters.all():
            if c.slug in seen:
                continue
            seen.add(c.slug)
            prof = messenger.char_profile(c)
            out.append({"slug": c.slug, "name": prof["display_name"], "avatar": prof.get("avatar_url") or "", "thread_id": t.id,
                        "chat": t.title})
    return out


def import_old(user, wave):
    """The tracks saved in the earlier Wave (one per chat), on your playlist, once."""
    if wave.get("imported"):
        return wave
    for e in ScreenEntry.objects.filter(owner=user, kind="track").order_by("created"):
        d = e.data or {}
        vid = youtube_id(d.get("url"))
        try:
            t = clean_track({"title": e.title, "artist": d.get("artist") or "", "yt": vid, "link": d.get("url") or "",
                             "art": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else "", "why": (e.body or "")[:300]})
        except ValueError:
            continue
        if not any(_same(x, t) for x in wave["mine"]):
            wave["mine"].insert(0, t)
    wave["imported"] = True
    save(user, wave)
    return wave


def state(user):
    wave = import_old(user, load(user))
    folks = people(user)
    for p in folks:
        mine = wave["chars"].get(p["slug"]) or {}
        p.update(tracks=mine.get("tracks") or [], taste=mine.get("taste") or "", made=mine.get("made") or 0)
    recent = [packed_listen(e) for e in ScreenEntry.objects.filter(owner=user, kind="listen")[:10]]
    return {"mine": wave["mine"], "people": folks, "has_key": bool(youtube_key(user)), "recent": recent,
            "me": messenger.user_profile(user).get("display_name") or user.username}


def _character(user, slug):
    c = Character.objects.filter(slug=str(slug or ""), messenger_threads__user=user).distinct().first()
    if c is None:
        raise LookupError("They aren't in any of your chats.")
    return c


def _thread_for(user, character, tid=None):
    qs = MessengerThread.objects.filter(user=user, characters=character)
    t = qs.filter(pk=int(tid)).first() if str(tid or "").isdigit() else None
    return t or qs.order_by("-updated").first()


@login_required
def api(request):
    user = request.user
    try:
        if request.method == "GET":
            return JsonResponse(state(user))
        if request.method != "POST":
            return JsonResponse({"error": "GET or POST required."}, status=405)
        body = json.loads(request.body or b"{}")
        if not isinstance(body, dict):
            raise ValueError("Expected an object.")
        action = body.get("action")
        if action == "search":
            return JsonResponse({"results": search(user, body.get("q"))})
        if action == "add":
            track = from_link(body["url"]) if body.get("url") else body.get("track")
            if isinstance(track, dict) and body.get("why") is not None:
                track = {**track, "why": body.get("why")}
            add_mine(user, track)
            return JsonResponse(state(user))
        if action in ("remove", "note"):
            wave, t = find_track(user, "mine", body.get("id"))
            if action == "remove":
                wave["mine"] = [x for x in wave["mine"] if x is not t]
            else:
                t["why"] = str(body.get("why") or "").strip()[:300]
            save(user, wave)
            return JsonResponse(state(user))
        if action == "resolve":
            owner = "mine" if body.get("owner") == "mine" else str(body.get("owner") or "")
            wave, t = find_track(user, owner, body.get("id"))
            resolve(user, t)
            save(user, wave)
            return JsonResponse({"track": t})
        if action == "link":  # 🔗 the right video for a song (when the found one is wrong, or none was found)
            owner = "mine" if body.get("owner") == "mine" else str(body.get("owner") or "")
            wave, t = find_track(user, owner, body.get("id"))
            got = from_link(body.get("url"))
            t.update(yt=got["yt"], art=got["art"], link=got["link"], preview="")
            save(user, wave)
            return JsonResponse({"track": t})
        if action == "playlist":
            character = _character(user, body.get("slug"))
            made = make_playlist(user, character, again=bool(body.get("again")))
            return JsonResponse({"playlist": made, **state(user)})
        if action == "key":
            from users.models import ApiConfig
            cfg, _ = ApiConfig.objects.get_or_create(user=user)
            cfg.youtube_key = "" if body.get("clear") else str(body.get("key") or "").strip()[:200]
            cfg.save(update_fields=["youtube_key"])
            return JsonResponse({"has_key": bool(cfg.youtube_key)})
        if action == "listen":
            character = _character(user, body.get("slug"))
            thread = _thread_for(user, character, body.get("thread_id"))
            for old in ScreenEntry.objects.filter(owner=user, kind="listen", data__status="live"):
                end(user, old, heard=0.5)
            entry = listen(user, thread, character, body.get("track"), "user" if body.get("picked_by") != "them" else "them",
                           str(body.get("comment") or "").strip()[:300])
            return JsonResponse({"session": packed_listen(entry)})
        entry = ScreenEntry.objects.filter(owner=user, kind="listen", pk=int(body.get("id") or 0)).select_related("thread").first()
        if entry is None:
            return JsonResponse({"error": "That listening session isn't here any more."}, status=404)
        if action == "say":
            answer = say(user, entry, body.get("text"), body.get("at", 0.5))
            return JsonResponse({"say": answer, "session": packed_listen(entry)})
        if action == "end":
            end(user, entry, body.get("heard", 1.0))
            return JsonResponse({"session": packed_listen(entry)})
        raise ValueError("Unknown action.")
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc) if not isinstance(exc, KeyError) else "Something's missing."}, status=400)
    except ai_client.AIError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
