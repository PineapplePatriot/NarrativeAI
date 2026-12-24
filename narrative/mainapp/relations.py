"""
💞 The relationship matrix: how each person feels about each other person, on twelve axes (the Greek kinds of love
and their opposites), moved by what happens, never set by a model.

- After a reply, a cheap background call names what happened between people, from a fixed list of events
  (`data/relations/events.json`), each with a quote from the text. Code does the arithmetic (apply_events).
- The brakes, all in code: at most +2 / −3 per axis per reply (falling is quicker than rising, so nothing sticks
  at the top); an event closer than the pair's current stage counts half (harm always counts in full); routine
  ("weak") events count half again; the card's pace slows or speeds growth; an axis left alone drifts back toward
  where it started; nothing goes below 1 (nobody feels nothing) or above 20.
- Directional: A→B and B→A are separate records.
- The label (stranger, warm, slow burn, lovers, committed, hostile…) is worked out by code from the axes, the
  dam and how long the pair has known each other, never by the model.
- The dam: whether a feeling shows in behaviour (E) or in words (L); the feeling door (dormant → open, forward
  only); four filters (social, values, compatibility, circumstances) that crack or strain; a debt flag.
- The wall: two opposite axes both high (desire and hatred) come out sideways; the words say how.

The chat model reads only words, and only how the characters in the scene feel about the people present: nothing
about the user's own feelings, no numbers. Stored in the chat file under "relations", with snapshots by message
count so a regenerate or delete rewinds it (views.py, like the trackers).
"""
import json
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "relations" / "events.json"
POSITIVE = ("E", "L", "Ph", "Pr", "Sg", "Ag")
NEGATIVE = ("M", "Er", "Ec", "St", "Ad", "Pt")
AXES = POSITIVE + NEGATIVE
LOW, HIGH, START = 1, 20, 3
UP_CAP, DOWN_CAP = 2, 3
DRIFT_AFTER = 3            # replies an axis can go untouched before it starts drifting back
GATES = ["dormant", "attentive", "aware", "longing", "open"]
FILTERS = ("Social", "Values", "Compatibility", "State")
FILTER_STEPS = ["closed", "cracked", "relaxed", "open"]
PACE = {"slow": 0.5, "steady": 1.0, "fast": 1.5}
SCOPES = ("off", "mine", "all")
VIEWS = ("player", "director", "hidden")
# Where a pair starts, by the card's route (temperament): a little above the floor where the route begins
ROUTE_SEEDS = {
    "basic": {}, "romance": {"E": 6, "L": 5}, "enemies": {"Ec": 9, "Er": 7, "M": 5},
    "enemies_to_lovers": {"Ec": 8, "Er": 8, "E": 6}, "mentor": {"Pr": 7, "Ph": 5},
    "rivals": {"Er": 8, "L": 5, "Pt": 5}, "family": {"Sg": 7, "Ph": 6},
}
# Replies a pair must have known each other before a label can show (feelings take time)
MIN_AGE = {"slow-burn": 6, "lovers": 40, "committed": 90, "physical": 8}
MAX_HISTORY = 30
# Plain names for the page (the Greek ones stay as hover text) and the words for how strong a feeling is
PLAIN = {"E": "Desire", "L": "Flirting", "Ph": "Friendship", "Pr": "Commitment", "Sg": "Fondness", "Ag": "Devotion",
         "M": "Hatred", "Er": "Conflict", "Ec": "Hostility", "St": "Stuck", "Ad": "Indifference", "Pt": "Jealousy"}
GATE_WORDS = {"dormant": "hasn't noticed it", "attentive": "starting to notice", "aware": "knows they feel it",
              "longing": "longing", "open": "open about it"}
FILTER_WORDS = {"Social": "social position", "Values": "values", "Compatibility": "compatibility",
                "State": "circumstances"}
# First impressions: the first few replies of a pair count more, and where the pair stands after them becomes
# what feelings drift back to (the per-reply cap is one higher while they're new). Later, lowering a deep feeling (10 or more) counts half: it takes more to undo.
FIRST_TURNS = 5
FIRST_BOOST = 1.5
DEEP = 10
# Impressions (what A thinks B is like, in words): the first one comes at once, after that one can change only
# every IMPRESSION_GAP replies; one set by hand holds until cleared.
IMPRESSION_GAP = 6
IMPRESSION_LEN = 160


@lru_cache(maxsize=1)
def catalog():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return {"axes": data["axes"], "families": data["families"], "events": {e["id"]: e for e in data["events"]}}


def axis_meta():
    return {a: {**m, "plain": PLAIN.get(a, m["name"])} for a, m in catalog()["axes"].items()}


# --- state ---------------------------------------------------------------------------------------------------------

def empty():
    return {"pairs": {}, "turn": 0, "last": None, "user": "", "repaired": False}


def key(a, b):
    return f"{a}→{b}"


def split_key(k):
    a, _, b = str(k).partition("→")
    return a, b


def new_pair(route="basic", pace="steady", start_values=None, turn=0):
    """A pair as it starts: every axis at START, the route's seeds, then any values the card gives."""
    values = {a: START for a in AXES}
    values.update(ROUTE_SEEDS.get(route, {}))
    for a, v in (start_values or {}).items():
        if a in AXES:
            values[a] = _clamp(v)
    return {"axes": {a: {"v": values[a], "acc": 0.0, "touched": turn} for a in AXES},
            "base": dict(values), "pace": pace if pace in PACE else "steady", "since": turn,
            "dam": {"E": "sealed", "L": "sealed", "gate": 0, "filters": {f: 0 for f in FILTERS}, "debt": False,
                    "intent": ""},
            "history": [], "hand": {}, "impression": _impression(), "settled": False}


def _impression(raw=None):
    raw = raw if isinstance(raw, dict) else {}
    return {"text": str(raw.get("text") or "").strip()[:IMPRESSION_LEN], "hand": bool(raw.get("hand")),
            "turn": int(raw.get("turn") or 0), "quote": str(raw.get("quote") or "")[:200],
            "before": str(raw.get("before") or "")[:IMPRESSION_LEN]}


def _clamp(v):
    try:
        return max(LOW, min(HIGH, int(round(float(v)))))
    except (TypeError, ValueError):
        return START


def normalize(raw):
    """A stored state made safe to use (old or hand-edited data)."""
    state = empty()
    if not isinstance(raw, dict):
        return state
    state["turn"] = int(raw.get("turn") or 0)
    state["last"] = raw.get("last") if isinstance(raw.get("last"), dict) else None
    state["user"] = str(raw.get("user") or "")
    state["repaired"] = bool(raw.get("repaired"))
    for k, p in (raw.get("pairs") or {}).items():
        if "→" not in str(k) or not isinstance(p, dict):
            continue
        fresh = new_pair(turn=int(p.get("since") or 0))
        for a in AXES:
            ax = (p.get("axes") or {}).get(a) or {}
            fresh["axes"][a] = {"v": _clamp(ax.get("v", START)), "acc": float(ax.get("acc") or 0.0),
                                "touched": int(ax.get("touched") or 0)}
        fresh["base"] = {a: _clamp((p.get("base") or {}).get(a, fresh["axes"][a]["v"])) for a in AXES}
        fresh["pace"] = p.get("pace") if p.get("pace") in PACE else "steady"
        dam = p.get("dam") or {}
        fresh["dam"] = {"E": "open" if dam.get("E") == "open" else "sealed",
                        "L": "open" if dam.get("L") == "open" else "sealed",
                        "gate": max(0, min(len(GATES) - 1, int(dam.get("gate") or 0))),
                        "filters": {f: max(0, min(3, int((dam.get("filters") or {}).get(f) or 0))) for f in FILTERS},
                        "debt": bool(dam.get("debt")), "intent": str(dam.get("intent") or "")[:200]}
        fresh["history"] = [h for h in p.get("history") or [] if isinstance(h, dict)][-MAX_HISTORY:]
        fresh["hand"] = {a: _clamp(v) for a, v in (p.get("hand") or {}).items() if a in AXES}
        fresh["impression"] = _impression(p.get("impression"))
        fresh["settled"] = bool(p.get("settled"))
        fresh["start"] = p.get("start") if p.get("start") in STARTS else ""
        state["pairs"][k] = fresh
    return state


def blank(pair):
    """A pair with nothing in it yet: no history, started as strangers (or nothing), nothing set by hand, no
    impression, no wish. Only these give way when relationships move to a new name."""
    return (not pair.get("history") and (pair.get("start") or "") in ("", "strangers") and not pair.get("hand")
            and not (pair.get("impression") or {}).get("text") and not (pair.get("dam") or {}).get("intent"))


def follow_user(state, user_name, cast_names):
    """The user's relationships follow them when the persona's name changes (a new persona in the chat, a rename on
    the profile): pairs filed under the old name move to the new one instead of staying behind while the new name
    starts over as strangers. The state remembers whose seat it is ("user"); a chat from before that knew nothing,
    so there the old name is the one name in the pairs that is neither the card's people nor the user now. A pair
    the new name already has wins only if it has more of a story than the old one (fresh "strangers" don't).
    Returns True when something moved."""
    cast_names = set(cast_names or [])
    old = state.get("user") or ""
    if not old:
        orphans = {n for k in state["pairs"] for n in split_key(k)} - cast_names - {user_name}
        old = next(iter(orphans)) if len(orphans) == 1 else ""
    state["user"] = user_name
    if not old or not user_name or old == user_name or old in cast_names:
        return False
    swap = lambda n: user_name if n == old else n
    moved = False
    for k in list(state["pairs"]):
        a, b = split_key(k)
        if old not in (a, b):
            continue
        nk = key(swap(a), swap(b))
        theirs = state["pairs"].get(nk)
        if theirs is not None and not blank(theirs):
            continue  # the new name has its own bond here: never overwrite it, the old pair stays where it is
        state["pairs"][nk] = state["pairs"].pop(k)
        moved = True
    last = state.get("last")
    if moved and last and isinstance(last.get("changes"), list):
        for c in last["changes"]:
            if isinstance(c, dict) and "→" in str(c.get("pair")):
                a, b = split_key(c["pair"])
                c["pair"] = key(swap(a), swap(b))
    return moved


def _same(p, q):
    pick = lambda x: json.dumps({k: x.get(k) for k in ("axes", "history", "dam", "impression", "hand")}, sort_keys=True)
    return pick(p) == pick(q)


def repair_overwrites(state, history, cast_names):
    """Once per chat: undo what the first version of follow_user did when it let a pair moving in from an old name
    replace a bond the user's name already had (seeded, no history yet). The last checkpoint from before follow_user
    (no "user" in it) still has that bond; where the pair there now is exactly the one that moved in, the bond goes
    back and the moved pair returns to its old name. Pairs that changed since are left alone. True when it fixed any."""
    if state.get("repaired") or not state.get("user"):
        return False
    state["repaired"] = True
    before = next((normalize(h["state"]) for h in reversed(history or []) if isinstance(h, dict)
                   and isinstance(h.get("state"), dict) and not h["state"].get("user")), None)
    if not before:
        return False
    me, cast_names = state["user"], set(cast_names or [])
    others = {n for k in before["pairs"] for n in split_key(k)} - cast_names - {me}
    fixed = False
    for k in list(state["pairs"]):
        a, b = split_key(k)
        if me not in (a, b) or k not in before["pairs"] or blank(before["pairs"][k]):
            continue
        for old in others:
            ok = key(old if a == me else a, old if b == me else b)
            if ok in before["pairs"] and ok not in state["pairs"] and _same(state["pairs"][k], before["pairs"][ok]):
                state["pairs"][ok], state["pairs"][k] = state["pairs"][k], before["pairs"][k]
                fixed = True
                break
    return fixed


def ensure_pair(state, a, b, temperament=None):
    k = key(a, b)
    if k not in state["pairs"]:
        t = temperament or {}
        state["pairs"][k] = new_pair(t.get("route") or "basic", t.get("pace") or "steady", t.get("matrix"), state["turn"])
    return state["pairs"][k]


# --- reading a pair ---------------------------------------------------------------------------------------------------

def values(pair):
    return {a: pair["axes"][a]["v"] for a in AXES}


def stage(pair):
    """How close the pair is: 0 strangers, 1 warm, 2 close, 3 intimate (from the strongest warm axis)."""
    top = max(pair["axes"][a]["v"] for a in ("E", "Ph", "Pr", "Sg", "Ag"))
    return 0 if top < 8 else 1 if top < 12 else 2 if top < 16 else 3


def wall(pair):
    """Mirrored axes both high: the pairs of codes, e.g. [("E", "M")]."""
    v = values(pair)
    meta = axis_meta()
    return [(a, meta[a]["mirror"]) for a in POSITIVE if v[a] >= 12 and v[meta[a]["mirror"]] >= 12]


def mode(pair, other=None, turn=0):
    """The relationship's label, from the axes, the dam and how long they've known each other."""
    v, age, gate = values(pair), turn - pair.get("since", 0), pair["dam"]["gate"]
    warmth = max(v["Ph"], v["Sg"], v["Pr"], v["Ag"])
    if v["Ec"] >= 16 and v["Ph"] <= 4:
        return "severed"
    if v["M"] >= 12 or v["Ec"] >= 14:
        return "hostile"
    if v["E"] >= 12 and (v["Pr"] >= 15 or v["Ag"] >= 14) and gate >= 4 and age >= MIN_AGE["committed"]:
        return "committed"
    if v["E"] >= 12 and (v["Pr"] >= 11 or v["Ag"] >= 10) and gate >= 4 and age >= MIN_AGE["lovers"]:
        return "lovers"
    if other is not None and max(v["E"], v["Ag"]) >= 12 and max(values(other)["E"], values(other)["Ag"]) <= 6 \
            and age >= MIN_AGE["slow-burn"]:
        return "unrequited"
    if v["E"] >= 12 and age >= MIN_AGE["physical"]:
        return "physical"
    if v["Er"] >= 12 and warmth >= 10:
        return "strained"
    if v["E"] >= 8 and 1 <= gate <= 3 and age >= MIN_AGE["slow-burn"]:
        return "slow-burn"
    if warmth >= 10:
        return "warm"
    return "stranger" if warmth < 8 and age < 20 else "acquainted"


# --- the arithmetic -----------------------------------------------------------------------------------------------------

def _nudges(event, pair, other):
    """{axis: amount} this event gives the feeler's pair (gated by closeness, weak, pace)."""
    out = {}
    gated = event["level"] > stage(pair) and not event.get("harm")
    for a, n in (event.get("effects") or {}).items():
        if a not in AXES:
            continue
        amount = float(n)
        if amount > 0:
            if gated:
                amount *= 0.5
            if event.get("weak"):
                amount *= 0.5
            amount *= PACE.get(pair.get("pace"), 1.0)
        out[a] = out.get(a, 0.0) + amount
    if event["id"] == "saw_with_rival" and max(pair["axes"]["E"]["v"], pair["axes"]["Sg"]["v"]) <= 8:
        return {}  # jealousy needs a pull to begin with
    return out


def apply_events(state, events, temperaments=None, quotes_ok=True):
    """Apply one reply's events. `events`: [{"feeler", "other", "event", "quote", "intent"?}] already checked.
    Returns the changes for the page's strip: [{"pair", "event", "label", "quote", "moved": {axis: [old, new]},
    "gate": [old, new]?, "mode": [old, new]?}]."""
    temperaments = temperaments or {}
    cat = catalog()["events"]
    state["turn"] += 1
    turn = state["turn"]
    sums, notes = {}, {}
    for ev in events:
        e = cat.get(ev.get("event"))
        if not e:
            continue
        sides = [(ev["feeler"], ev["other"])] + ([(ev["other"], ev["feeler"])] if e.get("mutual") else [])
        for a, b in sides:
            pair = ensure_pair(state, a, b, temperaments.get(a))
            other = state["pairs"].get(key(b, a))
            k = key(a, b)
            for axis, n in _nudges(e, pair, other).items():
                sums.setdefault(k, {}).setdefault(axis, 0.0)
                sums[k][axis] += n
            notes.setdefault(k, []).append((e, ev))
    changes = []
    for k, pair in state["pairs"].items():
        before = values(pair)
        old_gate, old_mode = pair["dam"]["gate"], mode(pair, state["pairs"].get(key(*reversed(split_key(k)))), turn - 1)
        young = turn - pair.get("since", 0) <= FIRST_TURNS
        for axis, total in (sums.get(k) or {}).items():
            ax = pair["axes"][axis]
            if young:  # first impressions form fast
                total *= FIRST_BOOST
            elif total < 0 and ax["v"] >= DEEP:  # a deep feeling takes more to undo
                total *= 0.5
            total = max(-DOWN_CAP, min(UP_CAP + (1 if young else 0), total))
            ax["acc"] += total
            step = int(ax["acc"]) if abs(ax["acc"]) >= 1 else 0
            if step:
                ax["v"] = _clamp(ax["v"] + step)
                ax["acc"] -= step
            ax["touched"] = turn
        for e, ev in notes.get(k, []):  # the dam
            dam = pair["dam"]
            d = e.get("dam") or {}
            if d.get("gate") and dam["gate"] == old_gate:  # forward only, one step a reply at most
                dam["gate"] = min(len(GATES) - 1, dam["gate"] + 1)
            if d.get("crack") in FILTERS and dam["filters"][d["crack"]] < 3:
                dam["filters"][d["crack"]] += 1
            if d.get("strain") in FILTERS and 0 < dam["filters"][d["strain"]] < 3:  # fully open never closes
                dam["filters"][d["strain"]] -= 1
            if "debt" in d:
                dam["debt"] = bool(d["debt"])
            if ev.get("intent"):
                dam["intent"] = str(ev["intent"])[:200]
            if e["id"] == "confessed_feelings":
                dam["L"] = "open"
        if not young and not pair.get("settled"):  # the first impression sticks: feelings drift back to it
            now = values(pair)
            pair["base"] = {a: max(pair["base"].get(a, START), now[a]) for a in AXES}
            pair["settled"] = True
        _drift(pair, turn)
        _channels(pair)
        for axis, v in pair.get("hand", {}).items():  # a value they set by hand holds against the arithmetic
            pair["axes"][axis]["v"] = v
        after = values(pair)
        moved = {a: [before[a], after[a]] for a in AXES if before[a] != after[a]}
        new_mode = mode(pair, state["pairs"].get(key(*reversed(split_key(k)))), turn)
        happened = notes.get(k, [])
        if moved or happened or pair["dam"]["gate"] != old_gate or new_mode != old_mode:
            change = {"pair": k, "moved": moved,
                      "events": [{"id": e["id"], "label": e["label"], "quote": str(ev.get("quote") or "")[:200]}
                                 for e, ev in happened]}
            if pair["dam"]["gate"] != old_gate:
                change["gate"] = [GATES[old_gate], GATES[pair["dam"]["gate"]]]
            if new_mode != old_mode:
                change["mode"] = [old_mode, new_mode]
            changes.append(change)
            if happened or moved:
                pair["history"] = (pair["history"] + [{"turn": turn, **change}])[-MAX_HISTORY:]
    state["last"] = {"turn": turn, "changes": changes}
    return changes


def _drift(pair, turn):
    """Axes left alone drift back toward where the pair started, one step every DRIFT_AFTER replies."""
    for axis, ax in pair["axes"].items():
        base = pair["base"].get(axis, START)
        idle = turn - ax["touched"]
        if ax["v"] != base and idle >= DRIFT_AFTER and idle % DRIFT_AFTER == 0:
            ax["v"] += 1 if ax["v"] < base else -1


def _channels(pair):
    """Whether the feeling shows in behaviour (E) and in words (L), from the door and the filters."""
    dam = pair["dam"]
    v = values(pair)
    open_filters = sum(1 for f in FILTERS if dam["filters"][f] >= 2)
    if dam["gate"] >= 2 or max(v["E"], v["Ph"], v["Ag"]) >= 14:
        dam["E"] = "open"
    if dam["gate"] >= 4 or (dam["gate"] >= 3 and open_filters >= 3):
        dam["L"] = "open"


# --- words for the chat model ---------------------------------------------------------------------------------------

AXIS_WORDS = {
    "E": ("drawn to", "strongly attracted to", "consumed with desire for"),
    "L": ("playful with", "flirts openly with", "can't stop teasing"),
    "Ph": ("friendly with", "a real friend to", "fiercely loyal to"),
    "Pr": ("relies on", "committed to", "builds their life around"),
    "Sg": ("comfortable with", "fond of", "feels at home with"),
    "Ag": ("cares about", "would put themselves second for", "would give anything for"),
    "M": ("dislikes", "resents", "hates"),
    "Er": ("clashes with", "keeps fighting with", "is at war with"),
    "Ec": ("wary of", "hostile to", "sees as an enemy:"),
    "St": ("in a rut with", "stuck with", "suffocating with"),
    "Ad": ("indifferent to", "detached from", "barely registers"),
    "Pt": ("envious of", "jealous and possessive of", "consumed by jealousy over"),
}
WALL_WORDS = {
    ("E", "M"): "desire and hatred at once: it comes out as provocation",
    ("L", "Er"): "playful and combative at once: banter with an edge",
    ("Ph", "Ec"): "friend and enemy at once: a guarded, testing loyalty",
    ("Pr", "St"): "committed but stuck: duty without spark",
    ("Sg", "Ad"): "fond yet detached: warmth kept at arm's length",
    ("Ag", "Pt"): "selfless and possessive at once: jealous care",
}
MODE_WORDS = {"stranger": "strangers", "acquainted": "acquaintances", "warm": "on warm terms", "slow-burn": "a slow burn",
              "physical": "physical, not (yet) a relationship", "lovers": "lovers", "committed": "a committed couple",
              "strained": "strained", "hostile": "hostile", "severed": "estranged", "unrequited": "one-sided"}


def pair_words(state, a, b):
    """One line: how A feels about B, in words (never numbers or codes)."""
    pair = state["pairs"].get(key(a, b))
    if not pair:
        return ""
    v = values(pair)
    strong = sorted(((v[x], x) for x in AXES if v[x] >= 8), reverse=True)[:4]
    bits = [f"{AXIS_WORDS[x][0 if n < 12 else 1 if n < 16 else 2]} {b}" for n, x in strong]
    walls = [WALL_WORDS[w] for w in wall(pair) if w in WALL_WORDS]
    dam = pair["dam"]
    shows = ("says it and shows it" if dam["E"] == "open" and dam["L"] == "open"
             else "shows it in what they do, never says it" if dam["E"] == "open"
             else "keeps it hidden")
    parts = [", ".join(bits) or f"no strong feelings about {b} yet"]
    parts += walls
    if strong:
        parts.append(shows)
    if dam["debt"]:
        parts.append(f"there's an unpaid debt between them")
    if dam["intent"]:
        parts.append(f"wants: {dam['intent']}")
    if pair["impression"]["text"]:
        parts.append(f"sees {b} as: {pair['impression']['text'].rstrip('. ')}")
    m = mode(pair, state["pairs"].get(key(b, a)), state["turn"])
    return f"{a} → {b} ({MODE_WORDS.get(m, m)}): " + "; ".join(parts) + "."


def for_prompt(state, speakers, present):
    """The block the chat model reads: how each speaking character feels about each person present. Never the
    user's own feelings (they're the user's to play), never numbers."""
    lines = [pair_words(state, a, b) for a in speakers for b in present if a != b]
    lines = [l for l in lines if l]
    if not lines:
        return ""
    return ("How the characters feel about the people here (let it show in what they do and say, at the strength "
            "given; never name these labels):\n" + "\n".join(lines))


# --- the background call --------------------------------------------------------------------------------------------

def events_prompt():
    cat = catalog()
    lines = []
    for fam, title in cat["families"].items():
        lines.append(f"[{title}]")
        lines += [f"{e['id']}: {e['label']}" + (" (both)" if e.get("mutual") else "")
                  for e in cat["events"].values() if e["family"] == fam]
    return "\n".join(lines)


SENSOR_PROMPT = """You read the latest exchange of a roleplay and report what happened BETWEEN people, using only \
the event list below. You never judge feelings or give numbers: you name events, each with a short exact quote \
from the exchange that shows it. Report only what clearly happened in this exchange, not what was felt or hinted. \
Most exchanges have 0 to 3 events; ordinary chatter has none. "feeler" is the one the event happened to (whose \
feelings it moves); for events marked (both) the order doesn't matter. Names must be from: {names}.
Optionally, "intent": in a few words, what the feeler now wants from the other, if the exchange makes it plain.
Optionally, "impressions": only when this exchange clearly shapes what one person thinks the other is LIKE (a \
first meeting, or something that changes their read of them): "who" thinks it, "of" whom, "text" in one short \
line in plain words ("a charming liar who wants something", "kinder than she lets on"), and an exact "quote" that \
shows why. Most exchanges have none.

Events:
{events}

Answer with JSON only: {{"events": [{{"feeler": "", "other": "", "event": "", "quote": "", "intent": ""}}], \
"impressions": [{{"who": "", "of": "", "text": "", "quote": ""}}]}}"""


def sensor_messages(names, exchange_text):
    return [{"role": "system", "content": SENSOR_PROMPT.format(names=", ".join(names), events=events_prompt())},
            {"role": "user", "content": exchange_text}]


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[\"“”«»'’*_]", "", str(s or ""))).strip().lower()


def check_events(raw, names, exchange_text):
    """The model's answer, kept only where it holds: a known event, known names (not the same person), and a quote
    actually in the exchange. Returns the events to apply."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    cat = catalog()["events"]
    text = _norm(exchange_text)
    known = {n.lower(): n for n in names}
    out = []
    for e in (data or {}).get("events") or []:
        if not isinstance(e, dict) or e.get("event") not in cat:
            continue
        a, b = known.get(str(e.get("feeler") or "").strip().lower()), known.get(str(e.get("other") or "").strip().lower())
        quote = _norm(e.get("quote"))
        if not a or not b or a == b or len(quote) < 4 or quote not in text:
            continue
        out.append({"feeler": a, "other": b, "event": e["event"], "quote": str(e.get("quote"))[:200],
                    "intent": str(e.get("intent") or "").strip()[:200]})
    return out[:8]


def check_impressions(raw, names, exchange_text):
    """The model's impressions, kept only with known names and a quote actually in the exchange."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    text = _norm(exchange_text)
    known = {n.lower(): n for n in names}
    out = []
    for i in (data or {}).get("impressions") or [] if isinstance(data, dict) else []:
        if not isinstance(i, dict):
            continue
        a, b = known.get(str(i.get("who") or "").strip().lower()), known.get(str(i.get("of") or "").strip().lower())
        words = re.sub(r"\s+", " ", str(i.get("text") or "")).strip()
        quote = _norm(i.get("quote"))
        if not a or not b or a == b or len(words) < 3 or len(quote) < 4 or quote not in text:
            continue
        out.append({"who": a, "of": b, "text": words[:IMPRESSION_LEN], "quote": str(i.get("quote"))[:200]})
    return out[:4]


def apply_impressions(state, found, temperaments=None):
    """Impressions change slowly: the first comes at once, later ones only every IMPRESSION_GAP replies, and one set
    by hand holds. Adds what changed to the strip (state["last"]). Call after apply_events (same turn)."""
    turn = state["turn"]
    changed = []
    for i in found:
        pair = ensure_pair(state, i["who"], i["of"], (temperaments or {}).get(i["who"]))
        imp = pair["impression"]
        if imp["hand"] or (imp["text"] and turn - imp["turn"] < IMPRESSION_GAP) or _norm(imp["text"]) == _norm(i["text"]):
            continue
        pair["impression"] = {"text": i["text"], "hand": False, "turn": turn, "quote": i["quote"], "before": imp["text"]}
        changed.append({"pair": key(i["who"], i["of"]), "impression": [imp["text"], i["text"]], "quote": i["quote"]})
    if changed:
        last = state.get("last") or {"turn": turn, "changes": []}
        by_pair = {c["pair"]: c for c in last["changes"]}
        for c in changed:
            if c["pair"] in by_pair:
                by_pair[c["pair"]]["impression"] = c["impression"]
            else:
                last["changes"].append({"pair": c["pair"], "moved": {}, "events": [], "impression": c["impression"]})
            pair = state["pairs"][c["pair"]]
            pair["history"] = (pair["history"] + [{"turn": turn, "pair": c["pair"], "moved": {}, "events": [],
                                                   "impression": c["impression"], "quote": c["quote"]}])[-MAX_HISTORY:]
        state["last"] = last
    return changed


def set_impression(state, pair_key, text):
    """What A thinks B is like, set by hand: it holds until cleared (empty text hands it back to the story)."""
    pair = state["pairs"].get(pair_key)
    if not pair:
        a, b = split_key(pair_key)
        if not a or not b or a == b:
            raise ValueError("Which pair?")
        pair = ensure_pair(state, a, b)
    words = re.sub(r"\s+", " ", str(text or "")).strip()[:IMPRESSION_LEN]
    imp = pair["impression"]
    if words:
        pair["impression"] = {**imp, "text": words, "hand": True, "turn": state["turn"]}
    else:
        pair["impression"] = {**imp, "hand": False}
    return state


# --- where a pair already stands (a chat or card that starts mid-story) -------------------------------------------
# The first time the matrix meets a pair, one small read picks where they already stand from this list, with a
# quote from the card or the story; code turns it into numbers (the model never gives numbers). "age" is how long
# they've known each other in replies, so labels like lovers (which need time) can show at once; "gate" is the
# feeling door; "open" says the feeling already shows in deeds (E) and words (L).
STARTS = {
    "strangers": {"label": "strangers", "values": {}, "gate": 0, "open": "", "age": 0},
    "acquaintances": {"label": "know each other a little", "values": {"Ph": 6, "Sg": 5}, "gate": 0, "open": "", "age": 25},
    "friends": {"label": "friends", "values": {"Ph": 11, "Sg": 9, "L": 6, "Pr": 6}, "gate": 0, "open": "", "age": 60},
    "close_friends": {"label": "close friends", "values": {"Ph": 14, "Sg": 12, "Pr": 9, "Ag": 9, "L": 7}, "gate": 1, "open": "E", "age": 120},
    "family": {"label": "family", "values": {"Sg": 14, "Ph": 10, "Ag": 11, "Pr": 9}, "gate": 0, "open": "E", "age": 200},
    "mentor": {"label": "mentor and student", "values": {"Pr": 11, "Ph": 9, "Sg": 7}, "gate": 0, "open": "", "age": 60},
    "crush": {"label": "secretly attracted", "values": {"E": 11, "L": 8, "Ph": 7}, "gate": 2, "open": "", "age": 30},
    "slow_burn": {"label": "drawn to each other, unspoken", "values": {"E": 10, "L": 9, "Ph": 9, "Sg": 7}, "gate": 2, "open": "E", "age": 40},
    "lovers": {"label": "established lovers", "values": {"E": 14, "L": 11, "Ph": 12, "Pr": 12, "Sg": 12, "Ag": 11}, "gate": 4, "open": "EL", "age": 120},
    "committed": {"label": "married or a long-term couple", "values": {"E": 13, "L": 9, "Ph": 13, "Pr": 16, "Sg": 15, "Ag": 14}, "gate": 4, "open": "EL", "age": 300},
    "exes": {"label": "former lovers", "values": {"E": 8, "Sg": 8, "Er": 9, "M": 6, "Pt": 6}, "gate": 3, "open": "", "age": 150},
    "rivals": {"label": "rivals", "values": {"Er": 11, "L": 7, "Pt": 8, "Ec": 6}, "gate": 0, "open": "", "age": 40},
    "enemies": {"label": "enemies", "values": {"Ec": 14, "M": 11, "Er": 11}, "gate": 0, "open": "", "age": 40},
}

SEED_PROMPT = """You read a roleplay's character card and story so far, and say where each relationship ALREADY stands \
at this point, before anything new happens. For each pair below, pick one kind from this list, judging only from \
what the text says (a card that says they're married is "committed" even if the chat just started; no history at \
all is "strangers"). Each direction is separate: one can be secretly attracted to someone who sees them as a \
friend. Give an exact short quote from the text that shows it ("" for strangers).

Kinds: {kinds}

Pairs (feeler → other): {pairs}

Answer with JSON only: {{"pairs": [{{"feeler": "", "other": "", "kind": "", "quote": ""}}]}}"""


def seed_messages(pairs, context_text):
    kinds = "; ".join(f"{k} ({v['label']})" for k, v in STARTS.items())
    listed = ", ".join(f"{a} → {b}" for a, b in pairs)
    return [{"role": "system", "content": SEED_PROMPT.format(kinds=kinds, pairs=listed)},
            {"role": "user", "content": context_text}]


def check_seeds(raw, pairs, context_text):
    """{(feeler, other): kind} kept only for asked pairs, a known kind and (unless strangers) a quote in the text."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    text = _norm(context_text)
    wanted = {(a.lower(), b.lower()): (a, b) for a, b in pairs}
    out = {}
    for row in (data or {}).get("pairs") or [] if isinstance(data, dict) else []:
        if not isinstance(row, dict) or row.get("kind") not in STARTS:
            continue
        pair = wanted.get((str(row.get("feeler") or "").strip().lower(), str(row.get("other") or "").strip().lower()))
        quote = _norm(row.get("quote"))
        if not pair or (row["kind"] != "strangers" and (len(quote) < 4 or quote not in text)):
            continue
        out[pair] = row["kind"]
    return out


def missing_pairs(state, names, user_name="", scope="all"):
    """Directed pairs among `names` the matrix hasn't met yet ("mine": only those with the user)."""
    out = []
    for a in names:
        for b in names:
            if a != b and key(a, b) not in state["pairs"] and (scope != "mine" or user_name in (a, b)):
                out.append((a, b))
    return out


def seed_pair(state, a, b, kind, temperament=None):
    """A new pair placed where it already stands. The card's own starting feelings (temperament "matrix") still win
    on the axes it gives; a kind that isn't known starts them as the card's route says."""
    t = temperament or {}
    start = STARTS.get(kind)
    turn = state["turn"]
    if not start or kind == "strangers":
        pair = new_pair(t.get("route") or "basic", t.get("pace") or "steady", t.get("matrix"), turn)
    else:
        pair = new_pair("basic", t.get("pace") or "steady", {**start["values"], **(t.get("matrix") or {})}, turn)
        pair["since"] = turn - start["age"]
        pair["dam"]["gate"] = start["gate"]
        pair["dam"]["E"] = "open" if "E" in start["open"] else "sealed"
        pair["dam"]["L"] = "open" if "L" in start["open"] else "sealed"
        if start["gate"] >= 4:
            pair["dam"]["filters"] = {f: 2 for f in FILTERS}
    pair["settled"] = kind not in (None, "strangers")  # an established bond isn't a first impression
    pair["start"] = kind or ""
    state["pairs"][key(a, b)] = pair
    return pair


# --- the page ---------------------------------------------------------------------------------------------------------

def public(state, view="player", user_name=""):
    """For the page: every pair's axes, label, dam and history. In the player view, feelings someone keeps sealed
    (both channels) show as unknown: "?" instead of numbers, unless it's the user's own side."""
    out = []
    for k, pair in state["pairs"].items():
        a, b = split_key(k)
        hidden = view == "player" and a != user_name and pair["dam"]["E"] == "sealed" and pair["dam"]["L"] == "sealed"
        out.append({"pair": k, "from": a, "to": b, "hidden": hidden,
                    "mode": mode(pair, state["pairs"].get(key(b, a)), state["turn"]),
                    "axes": None if hidden else values(pair),
                    "wall": [] if hidden else ["-".join(w) for w in wall(pair)],
                    "dam": None if hidden else {**pair["dam"], "gate": GATES[pair["dam"]["gate"]],
                                                "filters": {f: FILTER_STEPS[n] for f, n in pair["dam"]["filters"].items()}},
                    "history": pair["history"][-8:] if not hidden else
                    [{"turn": h["turn"], "events": h.get("events") or []} for h in pair["history"][-8:]],
                    "hand": sorted(pair.get("hand") or {}),
                    "impression": None if hidden else pair["impression"],
                    "start": STARTS.get(pair.get("start") or "", {}).get("label", "")})
    last = state.get("last")
    if last and view == "player":
        hidden_pairs = {p["pair"] for p in out if p["hidden"]}
        last = {"turn": last["turn"], "changes": [
            {**c, "moved": {}, "gate": None, "mode": None, "impression": None} if c["pair"] in hidden_pairs else c for c in last["changes"]]}
    return {"pairs": out, "last": last, "turn": state["turn"], "axes": axis_meta(), "view": view, "user": user_name,
            "words": {"gates": GATE_WORDS, "filters": FILTER_WORDS}}


def set_hand(state, pair_key, axis, value):
    """A value the user sets by hand: it holds against later updates until cleared (value None)."""
    pair = state["pairs"].get(pair_key)
    if not pair or axis not in AXES:
        raise ValueError("Which pair and axis?")
    if value is None:
        pair["hand"].pop(axis, None)
    else:
        pair["hand"][axis] = _clamp(value)
        pair["axes"][axis]["v"] = pair["hand"][axis]
    return state


# --- snapshots (a regenerate or a delete rewinds the matrix) ---------------------------------------------------------

MAX_SNAPSHOTS = 40


def snapshot(history, state, count):
    history = [h for h in history or [] if isinstance(h, dict) and h.get("at") != count]
    return (history + [{"at": count, "state": json.loads(json.dumps(state))}])[-MAX_SNAPSHOTS:]


def at(history, state, count):
    """The matrix as it was with `count` messages, and the snapshots up to then."""
    kept = [h for h in history or [] if isinstance(h, dict) and h.get("at", 0) <= count]
    if kept:
        return normalize(kept[-1]["state"]), kept
    return (empty() if history else normalize(state)), []


# --- settings (per user) ----------------------------------------------------------------------------------------------

def settings_of(user):
    from mainapp.models import ChatSettings
    obj = ChatSettings.objects.filter(author=user).first()
    raw = ((obj.appearance or {}) if obj else {}).get("relations") or {}
    return {"scope": raw.get("scope") if raw.get("scope") in SCOPES else "off",
            "view": raw.get("view") if raw.get("view") in VIEWS else "player"}


def save_settings(user, scope=None, view=None):
    from mainapp.models import ChatSettings
    obj, _ = ChatSettings.objects.get_or_create(author=user)
    now = settings_of(user)
    if scope in SCOPES:
        now["scope"] = scope
    if view in VIEWS:
        now["view"] = view
    obj.appearance = {**(obj.appearance or {}), "relations": now}
    obj.save(update_fields=["appearance"])
    return now


def cast_of(character):
    """The card's people (name → temperament) for the matrix."""
    people = {}
    sections = getattr(character, "sections", None) or {}
    for p in sections.get("people") or [] if isinstance(sections, dict) else []:
        if isinstance(p, dict) and p.get("name"):
            people[p["name"]] = p.get("temperament") or {}
    if not people:
        people[character.name] = {}
        if getattr(character, "is_mult", False) and getattr(character, "second_name", ""):
            people[character.second_name] = {}
    return people
