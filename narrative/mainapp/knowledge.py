"""
🔐 Who knows what, per character (story memory's facts, mainapp/story_memory.py).

The rule this is built on: a model that sees a secret in its prompt wants to write it out. So a secret reaches the
chat model only when someone in the scene holds it, and then only as that person's own knowledge. Secrets the
user's character holds stay out (the user plays those), and so do secrets held only by people who aren't here.

- A fact: {"id", "text", "holders": [holder], "hidden_from": [names], "reveal": "", "revealed": bool,
  "common": bool, "source": milestone id, "history": [...]}
- A holder: {"who", "state", "how", "sure", "belief", "hiding_from": [names], "since": milestone id}
  - state: knows | suspects | believes (something false: `belief` says what) | hiding (knows, keeps it from
    `hiding_from`). Not listed = doesn't know.
  - how they came by it: saw, overheard, told, evidence, message, rumour, worked_out, common
  - sure: certain, partial, unsure
- A lie makes a "believes" holder of whoever heard it; it ends only when they learn the truth (a fact update).
- Someone who wasn't in the scene can't have seen or overheard it (code drops that).
- `reveal`: a condition ("when Mara opens the drawer"); until it's met (revealed) the holder keeps it.
- Presence: who is here now, from the open scene's people, or set by hand (memory["presence"], until the next
  scene starts).
Older facts (known_by / believed_by / hidden_from) are read as holders.
"""
import re
import uuid

STATES = ("knows", "suspects", "believes", "hiding")
HOWS = ("saw", "overheard", "told", "evidence", "message", "rumour", "worked_out", "common")
SURES = ("certain", "partial", "unsure")
WITNESSED = ("saw", "overheard")
MAX_FACTS = 160
STATE_WORDS = {"knows": "knows", "suspects": "suspects", "believes": "believes", "hiding": "is hiding"}


def _name(x):
    return str(x or "").strip()[:80]


def _names(xs):
    out = []
    for x in xs if isinstance(xs, list) else []:
        n = _name(x)
        if n and n.lower() not in {o.lower() for o in out}:
            out.append(n)
    return out[:12]


def clean_holder(h, mid=None):
    if not isinstance(h, dict) or not _name(h.get("who")):
        return None
    state = h.get("state") if h.get("state") in STATES else "knows"
    out = {"who": _name(h["who"]), "state": state,
           "how": h.get("how") if h.get("how") in HOWS else "",
           "sure": h.get("sure") if h.get("sure") in SURES else ("unsure" if state == "suspects" else "certain"),
           "belief": str(h.get("belief") or "").strip()[:300] if state == "believes" else "",
           "hiding_from": _names(h.get("hiding_from")) if state == "hiding" else [],
           "since": h.get("since") or mid or ""}
    if state == "believes" and not out["belief"]:
        return None  # a false belief with nothing said about what they believe is no use
    return out


def clean_fact(f):
    """A fact in the current shape, from anything saved (older facts too)."""
    if not isinstance(f, dict) or not str(f.get("text") or f.get("fact") or "").strip():
        return None
    holders = []
    for h in f.get("holders") or []:
        h = clean_holder(h, f.get("source"))
        if h and h["who"].lower() not in {x["who"].lower() for x in holders}:
            holders.append(h)
    # older facts: known_by / believed_by
    for n in _names(f.get("known_by")):
        if n.lower() not in {x["who"].lower() for x in holders}:
            holders.append(clean_holder({"who": n, "state": "knows"}, f.get("source")))
    for b in f.get("believed_by") or []:
        if isinstance(b, dict) and _name(b.get("who")) and _name(b.get("who")).lower() not in {x["who"].lower() for x in holders}:
            h = clean_holder({"who": b["who"], "state": "believes", "belief": b.get("belief")}, f.get("source"))
            if h:
                holders.append(h)
    hidden = _names(f.get("hidden_from"))
    for h in holders:  # someone it's hidden from can't also hold it as known
        if h["state"] == "hiding":
            hidden = _names(hidden + h["hiding_from"])
    hidden = [n for n in hidden if n.lower() not in {h["who"].lower() for h in holders if h["state"] in ("knows", "hiding")}]
    return {"id": f.get("id") or uuid.uuid4().hex[:10], "text": str(f.get("text") or f.get("fact")).strip()[:500],
            "holders": holders[:12], "hidden_from": hidden, "reveal": str(f.get("reveal") or "").strip()[:200],
            "revealed": bool(f.get("revealed")), "common": bool(f.get("common")), "source": f.get("source") or "",
            "history": [x for x in f.get("history") or [] if isinstance(x, dict)][-10:],
            "archived": bool(f.get("archived")), "kept": bool(f.get("kept"))}


def clean_all(facts):
    return [x for x in (clean_fact(f) for f in facts or []) if x][-MAX_FACTS:]


def _witnessed_ok(holder, present):
    """Seeing or overhearing it needs being there (when we know who was)."""
    return not present or holder["how"] not in WITNESSED or holder["who"].lower() in {p.lower() for p in present}


def from_answer(f, mid, present):
    """A new fact from the memory model's answer (new or older shape). Witnesses who weren't there are dropped."""
    if not isinstance(f, dict):
        return None
    fact = clean_fact({**f, "text": f.get("fact") or f.get("text"), "source": mid, "id": None})
    if fact is None:
        return None
    fact["holders"] = [h for h in fact["holders"] if _witnessed_ok(h, present)]
    return fact


def apply_update(facts, u, mid, present=None):
    """One change to a fact someone learned, came to suspect, was lied to about, or found out the truth of:
    {"id", "who", "state" (knows|suspects|believes|hiding|unaware), "how", "sure", "belief", "hiding_from",
    "revealed"}. Returns a line saying what changed, or "" when nothing did."""
    if not isinstance(u, dict):
        return ""
    fact = next((f for f in facts if f["id"] == u.get("id")), None)
    if fact is None:
        return ""
    said = []
    undo = {"revealed": fact["revealed"], "hidden_from": list(fact["hidden_from"])}
    fact["archived"] = False  # the story touched it again: back with the live ones
    if u.get("revealed") is True and not fact["revealed"]:
        fact["revealed"] = True
        said.append("revealed")
    who = _name(u.get("who"))
    if who:
        state = u.get("state")
        old = next((h for h in fact["holders"] if h["who"].lower() == who.lower()), None)
        undo.update({"who": who, "holder": dict(old) if old else None})
        if state == "unaware":
            if old:
                fact["holders"].remove(old)
                said.append(f"{who} no longer knows")
        elif state in STATES:
            h = clean_holder({"who": who, "state": state, "how": u.get("how"), "sure": u.get("sure"),
                              "belief": u.get("belief"), "hiding_from": u.get("hiding_from"), "since": mid}, mid)
            if h and _witnessed_ok(h, present):
                if old:
                    fact["holders"][fact["holders"].index(old)] = h
                else:
                    fact["holders"].append(h)
                if state in ("knows", "hiding"):
                    fact["hidden_from"] = [n for n in fact["hidden_from"] if n.lower() != who.lower()]
                said.append(f"{who} {STATE_WORDS[state]}" + (f" ({h['how'].replace('_', ' ')})" if h["how"] else ""))
    if said:
        fact["history"] = (fact.get("history") or [])[-9:] + [{"m": mid, "change": "; ".join(said), "undo": undo}]
    return "; ".join(said)


def rewind(facts, gone):
    """Messages were deleted: changes their scenes made to older facts are undone (newest first)."""
    for f in facts:
        for h in reversed([x for x in f.get("history") or [] if x.get("m") in gone]):
            u = h.get("undo") or {}
            f["revealed"] = bool(u.get("revealed"))
            f["hidden_from"] = list(u.get("hidden_from") or [])
            if u.get("who"):
                f["holders"] = [x for x in f["holders"] if x["who"].lower() != u["who"].lower()]
                if u.get("holder"):
                    f["holders"].append(u["holder"])
        f["history"] = [x for x in f.get("history") or [] if x.get("m") not in gone]
    return facts


# --- Presence ---------------------------------------------------------------------------------------------------------

def here(memory):
    """Who is in the scene now: set by hand for this scene, else the latest scene's people. ([], "auto"|"hand")"""
    open_m = next((m for m in reversed(memory.get("milestones") or []) if m.get("open")), None)
    last = next((m for m in reversed(memory.get("milestones") or []) if m.get("who")), None)
    hand = memory.get("presence") if isinstance(memory.get("presence"), dict) else None
    if hand and hand.get("here") is not None and (open_m or {}).get("id", "") == hand.get("milestone", ""):
        return list(hand["here"]), "hand"
    return list((last or {}).get("who") or []), "auto"


def set_here(memory, names):
    """Who is here, by hand, until the next scene starts (None: back to automatic)."""
    if names is None:
        memory.pop("presence", None)
        return memory
    open_m = next((m for m in reversed(memory.get("milestones") or []) if m.get("open")), None)
    memory["presence"] = {"here": _names(names), "milestone": (open_m or {}).get("id", "")}
    return memory


# --- What the chat model reads ----------------------------------------------------------------------------------------

def for_prompt(facts, present, user_name=""):
    """Lines for the prompt: only what the people here (not the user's character) hold, as their own knowledge.
    A secret nobody here holds, or only the user holds, isn't in it at all."""
    me = (user_name or "").strip().lower()
    people = [p for p in present if p.strip().lower() != me] if present else []
    here_set = {p.lower() for p in people}
    common, lines = [], []
    for f in live(facts):
        if f["common"]:
            common.append(f["text"])
            continue
        mine = [h for h in f["holders"] if h["who"].lower() != me and (not present or h["who"].lower() in here_set)]
        if not mine:
            continue  # nobody here holds it (or only the user does): it stays out
        knowing = [h for h in mine if h["state"] == "knows"]
        if people and len(knowing) == len(people) and len(people) > 1:
            lines.append(f"Everyone here knows: {f['text']}")
            continue
        for h in mine:
            if h["state"] == "believes":
                lines.append(f"{h['who']} believes: {h['belief']}")
            elif h["state"] == "suspects":
                lines.append(f"{h['who']} suspects (not sure): {f['text']}")
            elif h["state"] == "hiding":
                keep = f"; keeps it from {', '.join(h['hiding_from'])}" if h["hiding_from"] else "; keeps it to themselves"
                cond = re.sub(r"^(when|until|once|if)\s+", "", f["reveal"], flags=re.I)
                until = f" (it comes out only when {cond})" if f["reveal"] and not f["revealed"] else ""
                lines.append(f"{h['who']} knows: {f['text'].rstrip('. ')}{keep}{until}")
            else:
                how = {"rumour": " (heard it as a rumour)", "told": "", "worked_out": " (worked it out)"}.get(h["how"], "")
                lines.append(f"{h['who']} knows: {f['text']}{how}")
    return common, lines


PROMPT_HEAD = ("What each person here knows (each acts only on their own lines; nobody else can sense them; a "
               "secret comes out only through what happens in the story):")


def for_watch(facts):
    """For Penafora Watch: secrets and false beliefs, so a reply where someone acts on what they can't know is caught."""
    out = []
    for f in live(facts):
        bits = []
        if f["hidden_from"]:
            bits.append("NOT known to " + ", ".join(f["hidden_from"]))
        for h in f["holders"]:
            if h["state"] == "believes":
                bits.append(f"{h['who']} believes instead: {h['belief']}")
            elif h["state"] == "suspects":
                bits.append(f"{h['who']} only suspects it")
        if bits:
            out.append(f"- {f['text']} ({'; '.join(bits)})")
    return "\n".join(out[-24:])


def for_memory_model(facts, limit=40):
    """The facts with ids, for the memory update call (so it can say who learned what later)."""
    rows = []
    for f in live(facts)[-limit:]:
        who = "; ".join(f"{h['who']} {STATE_WORDS[h['state']]}" + (f" ({h['belief']})" if h["belief"] else "")
                        + (f" from {', '.join(h['hiding_from'])}" if h["hiding_from"] else "") for h in f["holders"])
        rows.append(f"- [{f['id']}] {f['text']}" + (f" — {who}" if who else "")
                    + (f"; NOT known to {', '.join(f['hidden_from'])}" if f["hidden_from"] else "")
                    + (f"; reveal when: {f['reveal']}" if f["reveal"] and not f["revealed"] else ""))
    return "\n".join(rows)


def edit_fact(fact, data):
    """Their changes in the panel: the text, the reveal condition, common knowledge, and the holders."""
    if "text" in data:
        fact["text"] = str(data["text"]).strip()[:500] or fact["text"]
    if "reveal" in data:
        fact["reveal"] = str(data["reveal"] or "").strip()[:200]
    for key in ("revealed", "common"):
        if key in data:
            fact[key] = bool(data[key])
    if "archived" in data:  # 📦 filed away by hand, or brought back (then it stays: auto-tidying leaves it alone)
        fact["archived"] = bool(data["archived"])
        fact["kept"] = not fact["archived"]
    if isinstance(data.get("holders"), list):
        fact["holders"] = [h for h in (clean_holder(h, fact.get("source")) for h in data["holders"]) if h][:12]
    if isinstance(data.get("hidden_from"), (list, str)):
        raw = data["hidden_from"].split(",") if isinstance(data["hidden_from"], str) else data["hidden_from"]
        fact["hidden_from"] = _names(raw)
    fixed = clean_fact(fact)
    fact.clear()
    fact.update(fixed)
    return fact


# --- Corrections in plain words ("She doesn't know who sent the letter. She only suspects him.") -----------------

FIX_PROMPT = """You correct a story's record of who knows what. The person telling you is the story's author: \
what they say is true. Read the facts (with [id]) and the people, then turn their correction into changes. \
Answer with JSON only:
{"updates": [{"id": "an existing fact's id", "who": "", "state": "knows|suspects|believes|hiding|unaware", \
"how": "saw|overheard|told|evidence|message|rumour|worked_out|", "sure": "certain|partial|unsure", \
"belief": "what they believe instead (believes only)", "hiding_from": [""], "revealed": false}], \
"new": [{"fact": "", "holders": [{"who": "", "state": "", "how": "", "sure": "", "belief": "", "hiding_from": [""]}], \
"hidden_from": [""], "reveal": "", "common": false}], "text": [{"id": "", "text": "the fact reworded, only if they \
said the fact itself is wrong"}]}
Change only what they asked. Prefer updating an existing fact to adding a new one."""


def correction(user, memory, said):
    """Their correction → a change to preview (nothing saved): {"updates", "new", "text", "lines"}."""
    from mainapp import ai_client
    import json
    import re
    facts = memory.get("facts") or []
    people = ", ".join(p.get("name", "") for p in (memory.get("people") or [])[-60:] if p.get("name"))
    answer = ai_client.complete(user, "memory", [
        {"role": "system", "content": FIX_PROMPT},
        {"role": "user", "content": f"Facts:\n{for_memory_model(facts, 80) or '(none yet)'}\n\nPeople: {people or '(none)'}"
                                    f"\n\nTheir correction: {str(said)[:1000]}"}],
        temperature=0.1, max_tokens=2000, response_format={"type": "json_object"})
    m = re.search(r"\{.*\}", answer or "", re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    return preview(facts, data if isinstance(data, dict) else {})


def preview(facts, data):
    """What a change would do, in words (checked against the facts; unknown ids dropped)."""
    ids = {f["id"]: f for f in clean_all(facts)}
    change = {"updates": [u for u in data.get("updates") or [] if isinstance(u, dict) and u.get("id") in ids],
              "new": [f for f in data.get("new") or [] if isinstance(f, dict) and str(f.get("fact") or "").strip()],
              "text": [t for t in data.get("text") or [] if isinstance(t, dict) and t.get("id") in ids
                       and str(t.get("text") or "").strip()]}
    lines = []
    for t in change["text"]:
        lines.append(f"“{ids[t['id']]['text']}” → “{str(t['text']).strip()}”")
    for u in change["updates"]:
        state = u.get("state")
        what = ("no longer knows" if state == "unaware" else
                f"believes: {u.get('belief')}" if state == "believes" else STATE_WORDS.get(state, ""))
        lines.append(f"{u.get('who') or 'Someone'} {what}: “{ids[u['id']]['text']}”" if u.get("who")
                     else f"Revealed: “{ids[u['id']]['text']}”" if u.get("revealed") else "")
    for f in change["new"]:
        fact = clean_fact({**f, "text": f.get("fact")})
        if fact:
            who = "; ".join(f"{h['who']} {STATE_WORDS[h['state']]}" for h in fact["holders"])
            lines.append(f"New: “{fact['text']}”" + (f" ({who})" if who else ""))
    change["lines"] = [x for x in lines if x]
    return change


def apply_correction(memory, change):
    """Saves a previewed change. Returns what changed (lines)."""
    facts = memory.setdefault("facts", [])
    done = []
    for t in change.get("text") or []:
        f = next((x for x in facts if x["id"] == t.get("id")), None)
        if f and str(t.get("text") or "").strip():
            f["text"] = str(t["text"]).strip()[:500]
            done.append("reworded")
    for u in change.get("updates") or []:
        line = apply_update(facts, u, "hand")
        if line:
            done.append(line)
    for f in change.get("new") or []:
        fact = clean_fact({**f, "text": f.get("fact") or f.get("text"), "source": "hand", "id": None})
        if fact:
            facts.append(fact)
            done.append("added")
    return done


# --- 📦 Tidying: settled and old facts are filed away, so the live list stays short -----------------------------------
# Nothing is deleted: filed facts sit in the panel's "Settled" drawer (↩ brings one back, and it then stays), and
# they're left out of the prompt. Free: no AI call. Runs after every memory update (story_memory.update).
SETTLE_AFTER = 3    # scenes a fact must stay settled (nothing secret about it) before it's filed
QUIET_AFTER = 12    # scenes untouched before a calm fact is filed
LIVE_MAX = 30       # more live facts than this: the oldest calm ones go first, live secrets last


def live(facts):
    return [f for f in clean_all(facts) if not f.get("archived")]


def tension(f):
    """Is anything about it still secret? (hidden from someone, a lie believed, a suspicion, someone hiding it, a
    reveal still to come)"""
    if f["common"]:
        return False
    return bool(f["hidden_from"]) or any(h["state"] != "knows" for h in f["holders"]) \
        or bool(f["reveal"] and not f["revealed"])


def settled(f, cast=()):
    """Nothing secret about it any more: it came out, or everyone involved knows it."""
    if f["common"] or tension(f):
        return False
    if f["revealed"]:
        return True
    knowing = {h["who"].lower() for h in f["holders"] if h["state"] == "knows"}
    people = {c.lower() for c in cast if c}
    return bool(people) and len(people) > 1 and people <= knowing


def _words(text):
    return {w for w in re.findall(r"[a-z0-9']+", str(text).lower()) if len(w) > 2}


def _alike(a, b):
    """The same fact said twice: every word of the shorter one is in the longer one, with at most 3 extra words.
    (Strict on purpose: "keeps apple jars" and "keeps pear jars" are different facts.)"""
    wa, wb = _words(a), _words(b)
    if len(wa) < 3 or len(wb) < 3:
        return False
    small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    return small <= big and len(big) - len(small) <= 3


def tidy(facts, order, cast=()):
    """Files away settled and old facts and merges near-duplicates. `order`: milestone ids, oldest first (how old a
    fact is counts in scenes). Returns (facts, how many were filed, how many merged). Facts they brought back by
    hand ("kept") and hand-added ones aren't filed for being old, only for being settled."""
    facts = clean_all(facts)
    pos = {m: i for i, m in enumerate(order)}
    now = len(order)

    def last_seen(f):
        marks = [f.get("source")] + [h.get("m") for h in f.get("history") or []] + [h.get("since") for h in f["holders"]]
        seen = [pos[m] for m in marks if m in pos]
        return max(seen) if seen else (now if f.get("source") == "hand" else -1)

    merged = 0
    keep = []
    for f in facts:  # near-duplicates: the older one takes in the newer one's holders
        twin = next((k for k in keep if not k.get("archived") and not f.get("archived") and _alike(k["text"], f["text"])), None)
        if twin is None:
            keep.append(f)
            continue
        names = {h["who"].lower() for h in twin["holders"]}
        twin["holders"] += [h for h in f["holders"] if h["who"].lower() not in names]
        twin["hidden_from"] = _names(twin["hidden_from"] + f["hidden_from"])
        twin["history"] = (twin.get("history") or [])[-9:] + [{"m": f.get("source"), "change": "merged with: " + f["text"][:120]}]
        merged += 1
    facts = keep

    filed = 0
    for f in facts:
        if f.get("archived") or f.get("kept"):
            continue
        age = now - last_seen(f)
        if (settled(f, cast) and age >= SETTLE_AFTER) or \
                (not f["common"] and not tension(f) and f.get("source") != "hand" and age >= QUIET_AFTER):
            f["archived"] = True
            filed += 1
    still = [f for f in facts if not f.get("archived")]
    if len(still) > LIVE_MAX:  # too many live: calm ones first, then the oldest
        spare = sorted((f for f in still if not f.get("kept") and not f["common"]), key=lambda f: (tension(f), last_seen(f)))
        for f in spare[:len(still) - LIVE_MAX]:
            f["archived"] = True
            filed += 1
    return facts, filed, merged
