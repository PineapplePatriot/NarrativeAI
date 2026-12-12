"""
Story trackers (Marinara-style): a separate, cheap AI call keeps structured
story state up to date after replies, instead of the main model writing it
into its reply.

- The registry (TRACKERS) defines each tracker's fields.
- Per-character config (Character.tracker_config) says which trackers are on,
  which go into the main prompt, the custom tracker's fields and the layout.
- Per-chat state (chat file, "trackers" key) holds the values and locks.
  Locked fields are never changed by the AI.

Two tracker kinds:
- "object": one record with fixed fields (World, Custom)
- "list": several records, identified by their key field (Characters, Stats...)
"""
import json
import re

from mainapp import story

PANELS = [
    {"id": "scene", "label": "Scene", "icon": "🌍"},
    {"id": "characters", "label": "Characters", "icon": "🎭"},
    {"id": "you", "label": "You", "icon": "🧍"},
    {"id": "custom", "label": "Custom", "icon": "🧩"},
]


def _f(key, label, type="text", hint="", **extra):
    return {"key": key, "label": label, "type": type, "hint": hint, **extra}


TRACKERS = [
    # --- Scene ---
    {"id": "world", "panel": "scene", "kind": "object", "icon": "📍", "label": "World",
     "help": "Where and when the story is: location, date, time, weather, who is present.",
     "fields": [_f("location", "Location"), _f("date", "Date"), _f("time", "Time"),
                _f("weather", "Weather"), _f("temperature", "Temperature"),
                _f("present", "Present", "list", "names of everyone in the scene"),
                _f("details", "Other details", "list", "anything else about the world right now, a few words each")]},
    {"id": "events", "panel": "scene", "kind": "list", "key": "title", "icon": "🧵", "label": "Plot threads",
     "help": "Set-ups, promises and dangers that have not paid off yet.",
     "fields": [_f("title", "Thread"), _f("status", "Status", hint="brewing / imminent / resolved"),
                _f("detail", "Detail")]},
    {"id": "quests", "panel": "scene", "kind": "list", "key": "title", "icon": "🗺️", "label": "Quests",
     "help": "Goals with a current objective.",
     "fields": [_f("title", "Quest"), _f("objective", "Current objective"), _f("reward", "Reward"),
                _f("done", "Done", "bool")]},
    {"id": "offscreen", "panel": "scene", "kind": "list", "key": "name", "icon": "👁️", "label": "Off-screen",
     "help": "What important characters who are not in the scene are doing meanwhile.",
     "fields": [_f("name", "Who"), _f("location", "Where"), _f("doing", "Doing")]},
    # --- Characters ---
    {"id": "characters", "panel": "characters", "kind": "list", "key": "name", "icon": "👥",
     "label": "Present characters",
     "help": "Everyone in the scene: mood, look, outfit and private thoughts.",
     "fields": [_f("name", "Name"), _f("mood", "Mood"), _f("doing", "Doing"), _f("appearance", "Look"),
                _f("outfit", "Outfit"), _f("thoughts", "Thinks")]},
    {"id": "clothing", "panel": "characters", "kind": "list", "key": "name", "icon": "👗",
     "label": "Detailed clothing",
     "help": "Clothing by body part, held items and injuries. More precise than Outfit.",
     "fields": [_f("name", "Name"), _f("head", "Head"), _f("upper_body", "Upper body"),
                _f("lower_body", "Lower body"), _f("feet", "Feet"), _f("accessories", "Accessories"),
                _f("held", "Holding"), _f("wounds", "Wounds")]},
    {"id": "relationships", "panel": "characters", "kind": "list", "key": "name", "icon": "❤️",
     "label": "Relationships",
     "help": "How each character feels about the user (your persona), with the reason for the last change.",
     "fields": [_f("name", "Name"), _f("affection", "Affection", "meter", min=-100, max=100),
                _f("trust", "Trust", "meter", min=0, max=100), _f("tension", "Tension", "meter", min=0, max=100),
                _f("status", "Status", hint="e.g. wary allies"), _f("last_change", "Last change")]},
    {"id": "milestones", "panel": "characters", "kind": "list", "key": "who", "icon": "💞", "label": "Milestones",
     "help": "Where each relationship stands, in words, and what changed it. Kept by the app when the "
             "Relationship milestones story extra is on.",
     "fields": [_f("who", "Who"), _f("toward", "Toward"), _f("now", "Now"), _f("because", "After")]},
    {"id": "favours", "panel": "characters", "kind": "list", "key": "favour", "icon": "🤝", "label": "Favours & debts",
     "help": "Promises and obligations: who owes whom what, and whether it's been called in.",
     "fields": [_f("favour", "What"), _f("owed_by", "Owed by"), _f("owed_to", "Owed to"),
                _f("status", "Status", hint="promised / called in / repaid / broken")]},
    {"id": "secrets", "panel": "characters", "kind": "list", "key": "secret", "icon": "🤫", "label": "Secrets",
     "help": "Who knows what, and who it is hidden from.",
     "fields": [_f("secret", "Secret"), _f("known_by", "Known by"), _f("hidden_from", "Hidden from")]},
    {"id": "memories", "panel": "scene", "kind": "list", "key": "memory", "icon": "📌", "label": "Memories",
     "help": "Small story details worth remembering (a promise, a clue, a name). Only the unresolved ones go "
             "into the prompt, so the story comes back to them.",
     "fields": [_f("memory", "Memory"), _f("resolved", "Resolved", "bool")]},
    {"id": "scrapbook", "panel": "characters", "kind": "list", "key": "title", "icon": "📔", "label": "Scrapbook",
     "help": "Keepsakes of shared moments. Kept by the app while the Scrapbook story extra is on.",
     "fields": [_f("title", "Keepsake"), _f("detail", "Detail")]},
    # --- You (the persona) ---
    {"id": "stats", "panel": "you", "kind": "list", "key": "name", "icon": "📊", "label": "Stats",
     "help": "Status bars such as Health, Energy or Hunger.",
     "fields": [_f("name", "Stat"), _f("value", "Value", "number"), _f("max", "Max", "number")]},
    {"id": "conditions", "panel": "you", "kind": "list", "key": "name", "icon": "🩹", "label": "Conditions",
     "help": "Temporary states: injured, drunk, cursed, exhausted...",
     "fields": [_f("name", "Condition"), _f("effect", "Effect"), _f("duration", "Duration")]},
    {"id": "inventory", "panel": "you", "kind": "list", "key": "name", "icon": "🎒", "label": "Inventory",
     "help": "Money, equipped gear and carried items.",
     "fields": [_f("name", "Item"), _f("qty", "Qty", "number"),
                _f("group", "Group", hint="currency / equipped / carried")]},
    {"id": "reputation", "panel": "you", "kind": "list", "key": "group", "icon": "🏛️", "label": "Reputation",
     "help": "Standing with factions, places or groups.",
     "fields": [_f("group", "Group"), _f("standing", "Standing", "meter", min=-100, max=100), _f("note", "Why")]},
    {"id": "achievements", "panel": "you", "kind": "list", "key": "name", "icon": "🏆", "label": "Achievements",
     "help": "Milestones you have reached.",
     "fields": [_f("name", "Achievement"), _f("detail", "Detail")]},
    # --- Custom ---
    {"id": "custom", "panel": "custom", "kind": "object", "icon": "🧩", "label": "Custom tracker",
     "help": "Your own fields: counters, currencies, flags, anything the story needs.",
     "fields": []},  # filled from the character's config
]

TRACKERS_BY_ID = {t["id"]: t for t in TRACKERS}
FIELD_TYPES = ("text", "number", "meter", "bool", "list")
DEFAULT_ON = {"world": True}  # a new character starts with only World on


# ---------------------------------------------------------------------------
# Config (per character)
# ---------------------------------------------------------------------------

def normalize_custom_fields(raw):
    fields, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("key") or "").strip()[:60]
        if not label:
            continue
        key = re.sub(r"[^a-z0-9_]+", "_", label.lower()).strip("_") or "field"
        while key in seen:
            key += "_"
        seen.add(key)
        ftype = item.get("type") if item.get("type") in FIELD_TYPES else "text"
        field = _f(key, label, ftype, str(item.get("hint") or "")[:200])
        if ftype == "meter":
            field["min"] = _num(item.get("min"), 0)
            field["max"] = _num(item.get("max"), 100)
            if field["max"] <= field["min"]:
                field["max"] = field["min"] + 100
        field.update(_design(item, ftype))
        fields.append(field)
    # Triggers name their target by key or label: resolved now that every field has its key
    keys = {f["key"]: f for f in fields}
    by_label = {f["label"].lower(): f["key"] for f in fields}
    for f in fields:
        rules = []
        for t in f.pop("_triggers", []):
            target = t["then"] if t["then"] in keys else by_label.get(t["then"].lower())
            if target and target != f["key"] and keys[target]["type"] in ("number", "meter"):
                rules.append({**t, "then": target})
        if rules:
            f["triggers"] = rules[:4]
    return fields


# How a designed field is drawn in the chat (trackers.js designedField)
LOOKS = ("bar", "ring", "stars", "counter", "badge", "pips", "gauge", "thermometer", "segments", "vial", "hourglass",
         "tally")
EFFECTS = ("glow", "pulse", "shimmer")  # a touch of motion or light on the look
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _design(item, ftype):
    """A field Penafora designed: its look, colour and icon, what raises and lowers it, and named levels whose note
    changes how the story is written while the value is in that range (numbers and meters)."""
    out = {}
    look = str(item.get("look") or "").strip().lower()
    if look in LOOKS:
        out["look"] = look
    if COLOR.match(str(item.get("color") or "")):
        out["color"] = item["color"]
    if COLOR.match(str(item.get("color2") or "")):
        out["color2"] = item["color2"]  # a second colour: the look runs from one to the other
    if str(item.get("effect") or "").strip().lower() in EFFECTS:
        out["effect"] = str(item["effect"]).strip().lower()
    icon = str(item.get("icon") or "").strip()
    if icon and len(icon) <= 4:
        out["icon"] = icon
    if ftype in ("number", "meter"):
        for side in ("raises", "lowers"):
            items = [str(x).strip()[:80] for x in (item.get(side) or []) if str(x).strip()] \
                if isinstance(item.get(side), list) else []
            if items:
                out[side] = items[:6]
        levels = []
        for lv in item.get("levels") or [] if isinstance(item.get("levels"), list) else []:
            if not isinstance(lv, dict) or not str(lv.get("name") or "").strip():
                continue
            lo = _num(lv.get("from"), 0)
            hi = _num(lv.get("to"), lo)
            level = {"from": min(lo, hi), "to": max(lo, hi), "name": str(lv["name"]).strip()[:40],
                     "note": str(lv.get("note") or "").strip()[:200]}
            if COLOR.match(str(lv.get("color") or "")):
                level["color"] = lv["color"]  # the look takes this colour while the value is here
            lv_icon = str(lv.get("icon") or "").strip()
            if lv_icon and len(lv_icon) <= 4:
                level["icon"] = lv_icon
            levels.append(level)
        if levels:
            out["levels"] = sorted(levels, key=lambda lv: lv["from"])[:8]
        rules = []
        for t in item.get("triggers") or [] if isinstance(item.get("triggers"), list) else []:
            if not isinstance(t, dict) or t.get("if") not in (">=", "<=") or not str(t.get("then") or "").strip():
                continue
            change = _num(t.get("change"), 0)
            if not change:
                continue
            rules.append({"if": t["if"], "at": _num(t.get("at"), 0), "then": str(t["then"]).strip()[:60],
                          "change": change, "repeat": bool(t.get("repeat"))})
        if rules:
            out["_triggers"] = rules
    return out


TRIGGER_PASSES = 3  # a trigger can set off another, at most this deep (no loops)


def _holds(rule, n):
    return n >= rule["at"] if rule["if"] == ">=" else n <= rule["at"]


def apply_triggers(fields, before, values, locks):
    """Automatic escalation after an AI update (in place on `values`): a field reaching its threshold moves another
    field. Fires when the threshold is newly reached, or on every update while it holds ("repeat"). Locked targets
    don't move. Returns lines describing what fired."""
    by_key = {f["key"]: f for f in fields}
    fired, done = [], set()
    previous = dict(before)
    for _ in range(TRIGGER_PASSES):
        moved = False
        for f in fields:
            for i, rule in enumerate(f.get("triggers") or []):
                if (f["key"], i) in done:
                    continue
                try:
                    now = float(values.get(f["key"]))
                except (TypeError, ValueError):
                    continue
                try:
                    was = float(previous.get(f["key"]))
                except (TypeError, ValueError):
                    was = None
                newly = _holds(rule, now) and (was is None or not _holds(rule, was))
                if not (newly or (rule["repeat"] and _holds(rule, now))):
                    continue
                target = by_key.get(rule["then"])
                if not target or lock_path("custom", target["key"]) in locks:
                    continue
                old = values.get(target["key"], target.get("min", 0))
                new = coerce_field(target, _num(old, 0) + rule["change"])
                done.add((f["key"], i))
                if new != old:
                    previous[target["key"]] = old
                    values[target["key"]] = new
                    moved = True
                    fired.append(f"{f['label']} {rule['if']} {rule['at']:g} → {target['label']} "
                                 f"{'+' if rule['change'] > 0 else ''}{rule['change']:g}")
        if not moved:
            break
    return fired


def level_of(field, value):
    """The named level the value is in, or None."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return next((lv for lv in field.get("levels") or [] if lv["from"] <= n <= lv["to"]), None)


GAME_CHOICES = ("default", "off", "dice", "full")  # see mainapp/game.py


def normalize_config(raw, game_mode=None, milestones=False, scrapbook=False):
    """`game_mode` "full": the app keeps Inventory and Conditions (dice and inventory), so they're shown,
    left out of the tracker AI's work and out of the prompt's tracker block (the game rules carry them)."""
    raw = raw if isinstance(raw, dict) else {}
    enabled_raw = raw.get("trackers") if isinstance(raw.get("trackers"), dict) else {}
    trackers = {}
    for t in TRACKERS:
        item = enabled_raw.get(t["id"]) if isinstance(enabled_raw.get(t["id"]), dict) else {}
        trackers[t["id"]] = {
            "on": bool(item.get("on", DEFAULT_ON.get(t["id"], False))),
            "prompt": bool(item.get("prompt", True)),  # add to the main prompt
        }
    layout = raw.get("layout") if isinstance(raw.get("layout"), dict) else {}
    game_owned = []
    owned = ((["inventory", "conditions"] if game_mode == "full" else []) + (["milestones"] if milestones else [])
             + (["scrapbook"] if scrapbook else []))
    for tid in owned:
        trackers[tid] = {"on": True, "prompt": False}  # the model already gets them (game rules, story extras)
        game_owned.append(tid)
    return {
        "trackers": trackers,
        "game": raw.get("game") if raw.get("game") in GAME_CHOICES else "default",
        "game_owned": game_owned,
        "custom_fields": normalize_custom_fields(raw.get("custom_fields")),
        "systems": story.normalize_systems(raw.get("systems")),  # Lattice-style story systems (mainapp/story.py)
        "layout": {
            "hud": bool(layout.get("hud", True)),        # pill strip above the chat
            "panel": bool(layout.get("panel", True)),    # tabbed side panel
            "side": "left" if layout.get("side") == "left" else "right",
        },
    }


def tracker_spec(tracker_id, config):
    spec = TRACKERS_BY_ID[tracker_id]
    if tracker_id == "custom":
        spec = {**spec, "fields": config["custom_fields"]}
    return spec


def enabled_trackers(config):
    out = []
    for t in TRACKERS:
        if not config["trackers"][t["id"]]["on"]:
            continue
        spec = tracker_spec(t["id"], config)
        if spec["fields"]:  # a custom tracker without fields has nothing to track
            out.append(spec)
    return out


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

def _num(value, default=0):
    try:
        n = float(value)
    except (TypeError, ValueError):
        m = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
        if not m:
            return default
        n = float(m.group())
    return int(n) if n == int(n) else round(n, 2)


def coerce_field(field, value):
    t = field["type"]
    if t == "bool":
        if isinstance(value, str):
            return value.strip().lower() in ("true", "yes", "1", "done", "y")
        return bool(value)
    if t == "list":
        if isinstance(value, str):
            value = [v for v in re.split(r"[,;\n]", value)]
        if not isinstance(value, list):
            return []
        return [str(v).strip()[:80] for v in value if str(v).strip()][:30]
    if t in ("number", "meter"):
        n = _num(value, field.get("min", 0) if t == "meter" else 0)
        if t == "meter":
            n = max(field["min"], min(field["max"], n))
        return n
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    return str(value).strip()[:500]


def empty_value(spec):
    return {} if spec["kind"] == "object" else []


def coerce_tracker(spec, value):
    """Clean a whole tracker value. Object: only known fields. List: records with a key."""
    if spec["kind"] == "object":
        value = value if isinstance(value, dict) else {}
        return {f["key"]: coerce_field(f, value[f["key"]]) for f in spec["fields"] if f["key"] in value}

    items, seen = [], set()
    for raw in value if isinstance(value, list) else []:
        if not isinstance(raw, dict):
            continue
        item = {f["key"]: coerce_field(f, raw.get(f["key"])) for f in spec["fields"]}
        key = str(item.get(spec["key"]) or "").strip()
        if not key or key.lower() in seen:
            continue
        seen.add(key.lower())
        items.append(item)
    return items[:40]


def lock_path(tracker_id, field_key, item_key=None):
    if item_key is None:
        return f"{tracker_id}.{field_key}"
    return f"{tracker_id}[{item_key.lower()}].{field_key}"


def merge(spec, old, new, locks):
    """Apply an AI update to a tracker, keeping locked fields (and items with locks)."""
    tid = spec["id"]
    if spec["kind"] == "object":
        result = dict(old or {})
        for key, value in coerce_tracker(spec, new).items():
            if lock_path(tid, key) not in locks:
                result[key] = value
        return result

    old_items = {str(i.get(spec["key"], "")).lower(): i for i in (old or [])}
    result, used = [], set()
    for item in coerce_tracker(spec, new):
        k = str(item[spec["key"]]).lower()
        if k in old_items:
            for f in spec["fields"]:
                if lock_path(tid, f["key"], k) in locks:
                    item[f["key"]] = old_items[k].get(f["key"], item[f["key"]])
        result.append(item)
        used.add(k)
    # Items the AI dropped survive if the user locked anything on them
    for k, item in old_items.items():
        if k not in used and any(lock_path(tid, f["key"], k) in locks for f in spec["fields"]):
            result.append(item)
    return result


def normalize_state(raw, config):
    raw = raw if isinstance(raw, dict) else {}
    values = raw.get("values") if isinstance(raw.get("values"), dict) else {}
    clean = {}
    for t in TRACKERS:
        spec = tracker_spec(t["id"], config)
        if t["id"] in values:
            clean[t["id"]] = coerce_tracker(spec, values[t["id"]])
    locks = [str(p) for p in raw.get("locks", []) if isinstance(p, str)][:500]
    return {"values": clean, "locks": locks, "upto": raw.get("upto")}


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

def _describe(spec):
    parts = []
    for f in spec["fields"]:
        desc = f'"{f["key"]}" ({f["type"]}'
        if f["type"] == "meter":
            desc += f' {f["min"]}..{f["max"]}'
        desc += ")"
        if f.get("hint"):
            desc += f" – {f['hint']}"
        if f.get("raises"):
            desc += f"; goes up with: {', '.join(f['raises'])}"
        if f.get("lowers"):
            desc += f"; goes down with: {', '.join(f['lowers'])}"
        for t in f.get("triggers") or []:
            desc += (f"; the app adds {t['change']:g} to \"{t['then']}\" when this reaches {t['if']} {t['at']:g}"
                     " (don't add that yourself)")
        parts.append(desc)
    shape = "object" if spec["kind"] == "object" else f'list of records, one per "{spec["key"]}"'
    return f'- "{spec["id"]}" ({spec["label"]}: {spec["help"]}) – {shape}; fields: ' + ", ".join(parts)


def ai_trackers(config):
    """The enabled trackers the tracker AI keeps (not the ones the app keeps itself)."""
    return [s for s in enabled_trackers(config) if s["id"] not in config.get("game_owned", [])]


def update_messages(config, state, recent_messages, char_name, user_name, only=None, rules=None):
    """Messages for the tracker AI call. `rules`: the preset's tracker rules (presets.JOB_DEFAULTS); the JSON
    answer, the tracker list and the locks are always added here."""
    from mainapp import presets
    rules = (rules or "").strip() or presets.JOB_DEFAULTS["tracker_rules"]
    specs = [s for s in ai_trackers(config) if not only or s["id"] in only]
    current = {s["id"]: state["values"].get(s["id"], empty_value(s)) for s in specs}
    system = (
        f"You keep the story-state trackers for a roleplay between {user_name} (the user) and {char_name}.\n"
        "Read the recent messages and update the trackers to match what is true NOW in the story.\n\n"
        "Rules:\n"
        "- Reply with ONLY a JSON object: {\"tracker_id\": value, ...}.\n"
        + rules + "\n"
        "- Never change locked values.\n\n"
        "Trackers:\n" + "\n".join(_describe(s) for s in specs) + "\n\n"
        "Current values:\n" + json.dumps(current, ensure_ascii=False) + "\n\n"
        "Locked (do not change): " + (", ".join(state["locks"]) if state["locks"] else "none")
    )
    transcript = "\n\n".join(f"{role.upper()}: {text}" for role, text in recent_messages)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Recent messages:\n\n{transcript}\n\nReturn the JSON update now."},
    ]


def parse_update(text):
    """Pull the JSON object out of the model's reply (tolerates code fences and chatter)."""
    text = re.sub(r"```(?:json)?", "", text or "")
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("The tracker model did not return JSON.")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("The tracker model did not return a JSON object.")
    return data


def apply_update(config, state, update, only=None):
    """Merge a parsed AI update into state (in place). Returns the ids that changed."""
    changed = []
    for spec in ai_trackers(config):
        tid = spec["id"]
        if tid not in update or (only and tid not in only):
            continue
        old = state["values"].get(tid, empty_value(spec))
        new = merge(spec, old, update[tid], set(state["locks"]))
        if tid == "custom" and isinstance(new, dict):  # automatic escalation between custom fields
            new = dict(new)
            apply_triggers(spec["fields"], old if isinstance(old, dict) else {}, new, set(state["locks"]))
        if new != old:
            state["values"][tid] = new
            changed.append(tid)
    return changed


def _fmt_value(field, value):
    if field["type"] == "list":
        return ", ".join(value)
    if field["type"] == "bool":
        return "yes" if value else "no"
    if field["type"] == "meter":
        return f"{value}/{field['max']}"
    return str(value)


def format_for_prompt(config, state):
    """The tracked state as text for the main chat prompt."""
    blocks = []
    for spec in enabled_trackers(config):
        if not config["trackers"][spec["id"]]["prompt"]:
            continue
        value = state["values"].get(spec["id"])
        if not value:
            continue
        if spec["kind"] == "object":
            parts, notes = [], []
            for f in spec["fields"]:
                if value.get(f["key"]) in ("", [], None):
                    continue
                level = level_of(f, value[f["key"]])
                parts.append(f"{f['label']}: {_fmt_value(f, value[f['key']])}" + (f" ({level['name']})" if level else ""))
                if level and level["note"]:
                    notes.append(f"- {f['label']} is {level['name']}: {level['note']}")
            if parts:
                blocks.append(f"{spec['label']}: " + "; ".join(parts)
                              + ("\nWrite the scene to fit these:\n" + "\n".join(notes) if notes else ""))
        else:
            lines = []
            if spec["id"] == "memories":  # only what's still open, so the story comes back to it
                value = [item for item in value if not item.get("resolved")]
                if not value:
                    continue
            for item in value:
                parts = [f"{f['label'].lower()} {_fmt_value(f, item[f['key']])}"
                         for f in spec["fields"][1:] if item.get(f["key"]) not in ("", [], None)]
                if spec["id"] == "stats" and item.get("max"):
                    parts = [f"{item['value']}/{item['max']}"]
                lines.append(f"- {item[spec['key']]}" + (": " + "; ".join(parts) if parts else ""))
            blocks.append(f"{spec['label']}:\n" + "\n".join(lines))
    if not blocks:
        return ""
    return "### Current story state (tracked; keep your reply consistent with it)\n" + "\n\n".join(blocks)
