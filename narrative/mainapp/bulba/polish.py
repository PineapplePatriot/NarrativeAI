"""
Penafora's polish (the "desloppifier"): once they've told Penafora Watch that a habit is unwanted ("Fix this
automatically" on its note), every new reply (a swipe, a regenerated reply, a continued one) gets a quick
pass that rewrites just the sentences with that habit, before they read on.

- Only the habits they approved, and only when there are any. When every approved habit can be spotted for
  free (same openings, a repeated phrase) and this reply has none, nothing is called.
- The rewriter (Penafora's model by default, or their chat model if they pick it on the Extras page) sees the
  reply, the habits with real quotes from this chat, and the chat's summary: not the whole chat.
- It answers with small find-and-replace fixes. Code checks each one (the words must be there exactly once;
  story-extra markers and colour tags must survive; not too much may change) and drops any that fail.
- The original is kept with the reply (chats.polish_of), so "Show original" and "Undo fixes" always work.
"""
import json
import re
from pathlib import Path

from mainapp import ai_client
from mainapp.bulba import watch

INSTRUCTIONS = Path(__file__).resolve().parent.parent / "data" / "bulba" / "polish.md"
MAX_FIXES = 12  # long replies can hold more slips than a short one
MAX_CHANGED = 0.4  # at most this share of the reply may change...
MAX_CHANGED_SHORT = 300  # ...or this many characters, so a short reply can still get a sentence fixed
PROTECTED = re.compile(r"\[\[extra \d+\]\]|<[^>]{1,80}>|\{\{(?:char|user)\}\}")

# What each habit means, for the rewriter (watch.md has the full version for the reader)
MEANING = {
    "same_openings": "sentence after sentence starts the same way (he… he… he…)",
    "staccato": "drama made of fragments (\"The key. His hand. Still.\"): join them into complete sentences",
    "coy_evasion": "dodging questions with coy non-answers (\"wouldn't you like to know\", \"maybe 😏\"): answer them",
    "negated_action": "telling what a character doesn't do before what they do (\"She doesn't step back. She tips her "
                      "chin up instead.\"): keep only what they do",
    "corrective_contrast": "feelings defined by what they're not (\"It wasn't anger. It was something older.\"): say it directly",
    "ending_formula": "the reply ending on a stock question, cliffhanger or one-liner: end on the scene's own last beat",
    "leaked_markup": "the model's machinery in the story: written tool calls like note_milestone(...), thinking or "
                     "template tags, out-of-character notes, unfilled {{macros}}; remove them, keep the story",
    "overworked_metaphor": "a small gesture or object stretched into a showy figure of speech",
    "forced_callback": "describing something by pointing back at an earlier scene instead of describing it here",
    "unearned_depth": "a profound line or life lesson the moment and the relationship haven't earned",
    "overexplaining": "spelling out subtext, feelings or jokes the reader already got",
    "detail_fixation": "lingering on small physical details while the scene waits",
    "out_of_character": "the character acting or speaking against who they are",
    "echoing_user": "repeating or paraphrasing the person's own words back at them",
    "writing_for_user": "deciding what the person's character says, does or feels",
    "pet_phrase": "a stock phrase this model keeps using",
    "repeated_phrase": "the same phrase, word for word, as in recent replies",
    "recounting": "reciting earlier events as evidence, keeping score with numbers, summing up the relationship, or a "
                  "performed witty or therapist-like insight (say it the way this person would just talk, or drop it)",
    "misremembered_past": "retelling earlier events inaccurately, leaving out what mattered, or inventing details "
                          "of the past (correct it to what the summary says happened)",
    "stock_reactions": "stock physical reactions standing in for emotion: hands clenching and unclenching, a jaw "
                       "tightening, breath caught or let out, a gesture he 'doesn't notice' himself making, often in "
                       "pairs; in any language, translated forms included. Replace with what this person would "
                       "actually do or say here, or cut it",
    "vague_emotion": "vague changes in the eyes, face or voice (\"something in his gaze shifts\", \"something "
                     "flickers in her eyes\", \"his voice changes\"): say the specific thing, or cut it",
    "emotional_annotation": "explaining the feeling after a line or gesture that already showed it: cut the "
                            "explanation",
    "decorative_stacking": "piling up descriptions that add no new meaning: keep the one that does the work",
    "therapy_voice": "psychological analysis in a voice the character wouldn't use: say it the way they would",
    "stalled_scene": "reactions repeating while nothing in the interaction moves: let the character decide or act",
    # 🔎 the "witty writing" family (mainapp/bulba/analyst.py)
    **{k: f"{what}: {instead}" for k, (what, instead) in __import__("mainapp.bulba.analyst", fromlist=["HABITS"]).HABITS.items()},
}


MODEL_KNOWN = "model_known"  # the chat model's own known habits (its profile's watch_for, the ticked ones)


def model_habits(user):
    """Their chat model's known habits that are ticked on the Notebook page."""
    from mainapp import model_profiles
    try:
        _, model = ai_client.resolve(user, "chat")
    except ai_client.AIError:
        return []
    off = set(watch.user_data(user).get("model_off") or [])
    items = ((model_profiles.for_style(model) or {}).get("style") or {}).get("watch_for") or []
    return [h for h in items if h not in off]


def approved(user):
    """The habits rewritten out of new replies (Watch must be on): the ones they asked for, plus the known slop
    (watch.KNOWN_FIX, their model's known habits and the ones Watch learned it has) unless they switched that off
    or muted one."""
    if not watch.is_on(user):
        return []
    mine = watch.user_data(user)
    habits = list(mine.get("fix") or [])
    if mine.get("fix_known", True):
        habits += [h for h in watch.KNOWN_FIX if h not in mine.get("muted", []) and h not in habits]
        if model_habits(user):
            habits.append(MODEL_KNOWN)
        habits += [h for h in watch.learned(mine, watch.chat_model(user)) if h not in habits]  # Watch learned them
    return habits


# Habits that can't apply to the person's own message ("Write my message")
NOT_FOR_THEIR_MESSAGE = {"writing_for_user", "echoing_user", "out_of_character"}


def due(user, chat_obj, messages):
    """Should the newest reply be polished? Free when it can be decided in code."""
    habits = approved(user)
    if not habits or not messages or messages[-1][0] != "assistant" or watch.chat_data(chat_obj).get("off"):
        return False
    hit = bool(_free_hits(messages, habits) or flagged(str(messages[-1][2]), habits)[0])
    if code_checked(habits):  # every habit has a free check: only call when one hits
        return hit
    return hit or full_turn(messages)  # the rest: a full check every FULL_EVERY replies


# 🛡 Prevention: what the reply itself is asked to avoid (cheaper than fixing it afterwards). The witty-writing
# family always; the habits they asked polish to fix, too
ALWAYS_AVOID = ("theme_saturation", "quiet_menace", "absolutes", "epigram", "quip_loop", "negated_action", "coy_evasion")


# 🧭 Habits a "don't" doesn't cure (models, Gemini and MiMo especially, drift back to what they're told to avoid, and
# naming it primes it): for these the reply gets what to do instead.
STEER = {
    "detail_fixation": "Keep the scene moving: in this reply something is said, decided or done that changes the "
                       "situation. At most one sensory detail, and only one that matters to what happens next.",
    "recounting": "Stay in the present: talk about what's happening now. If the past comes up, one passing mention "
                  "in the character's own words; no lists of earlier events, no tallies or scores.",
    "stalled_scene": "Move the exchange on: the character answers, decides or acts on what was just said.",
    "forced_callback": "Describe this moment on its own terms, without pointing back at earlier scenes.",
    "overexplaining": "Trust the reader: show it once and let it land, no explaining afterwards.",
    "decorative_stacking": "One precise description per thing, then move on.",
    "ending_formula": "End on the scene's own last beat, not on a question or a cliffhanger line.",
    "same_openings": "Vary how sentences begin: not two in a row starting with the same word or name.",
    "theme_saturation": "Talk about people, plans and feelings in plain everyday words, the way anyone would; the "
                        "vocabulary of their job only when they're at work, talking about work.",
    "coy_evasion": "When asked something, answer it: yes, no, or the actual thing. A tease is fine on top of a real "
                   "answer, never instead of one.",
    "apart_scene": "Keep the story where the person's character is: if the characters are apart, bring them together "
                   "or skip ahead to when they meet, rather than narrating a long stretch of someone on their own.",
    "negated_action": "Describe what each character does, start each beat on the action itself; leave out what "
                      "they don't do or hold back from doing.",
}
STEER_MAX = 6
FLAGGED_FOR = 20  # replies a habit Watch caught in this chat keeps being steered against


def _flagged(chat_obj, at):
    """Habits Watch raised in this chat lately (not the ones they said they don't mind)."""
    if chat_obj is None:
        return []
    try:
        data = watch.chat_data(chat_obj)
    except Exception:
        return []
    return list(dict.fromkeys(n["label"] for n in data.get("notices") or []
                              if n.get("kind") in ("pattern", "user") and n.get("status") not in ("muted", "dismissed")
                              and n.get("at", -1) >= at - FLAGGED_FOR))


SHAPE_HINTS = {  # what to ask for, by what the recent replies keep doing (the build only: never the length, that's
    # their preset's choice)
    "a": "open with a line of dialogue rather than an action",
    "d": "open in the middle of an action rather than with dialogue",
    "n": "open with dialogue or an action rather than scene-setting",
    "q": "end on an action or a statement, not a question",
    "order": "put the dialogue and the action in a different order than the last few replies",
}


def shape_hint(replies):
    """For "every reply built the same way": a different build from the one the recent replies share (from their
    paragraph shapes, worked out in code), so the model can't just copy the last one. Never asks for a different
    length: how long a reply is stays the preset's call."""
    shapes = [watch.shape(t) for t in replies[-3:] if t]
    if len(shapes) < 2:
        return ""
    hints = []
    if len({sh[0] for sh in shapes if sh}) == 1 and shapes[-1]:
        hints.append(SHAPE_HINTS[shapes[-1][0]])
    if all(sh and sh[-1] == "q" for sh in shapes):
        hints.append(SHAPE_HINTS["q"])
    if not hints:
        hints.append(SHAPE_HINTS["order"])
    return "Build this reply differently from the last ones (same length as usual): " + "; ".join(hints[:2]) + "."


def model_steer(user):
    """Habits their chat model is known for that every reply is steered against (its profile's style "steer")."""
    from mainapp import model_profiles
    try:
        _, model = ai_client.resolve(user, "chat")
    except ai_client.AIError:
        return []
    return [h for h in ((model_profiles.for_style(model) or {}).get("style") or {}).get("steer") or [] if h in STEER]


def avoid_line(user, chat_obj=None, replies=None, at=None):
    """A short line for the end of every reply request: what to do instead for the habits that need steering
    (asked to be fixed, or caught by Watch in this chat lately), and the rest to keep out of this reply."""
    try:
        mine = approved(user)
        muted = set(watch.user_data(user).get("muted") or [])
    except Exception:
        mine, muted = [], set()
    flagged = _flagged(chat_obj, at if at is not None else 0) if chat_obj is not None and at is not None else []
    try:
        known = model_steer(user)
    except Exception:
        known = []
    wanted = [h for h in dict.fromkeys((*known, *ALWAYS_AVOID, *mine, *flagged)) if h not in muted and h != MODEL_KNOWN]
    steer = [STEER[h] for h in wanted if h in STEER][:STEER_MAX]
    if "same_shape" in wanted and replies:
        hint = shape_hint(replies)
        if hint:
            steer.append(hint)
    keep_out = [h for h in wanted if h in MEANING and h not in STEER and h not in watch.FREE_LABELS][:8]
    parts = []
    if steer:
        parts.append("For this reply: " + " ".join(steer))
    if keep_out:
        parts.append("Keep out of it: " + "; ".join(MEANING[h].split(":")[0].split(" (")[0] for h in keep_out)
                     + ". Write what this person specifically does and says instead.")
    if parts:  # swaps, not cuts: a model (MiMo especially) otherwise writes less to stay clear of the list
        parts.append("Replace each with something specific of your own, and keep the reply as full and long as usual.")
    return ("[" + " ".join(parts) + "]") if parts else ""


def others_before(messages, index, role="assistant"):
    """The texts of the earlier messages of the same role (for the repeated-phrase check)."""
    return [str(m[2]) for m in messages[:index] if m[0] == role]


# 🔍 Free checks (no AI) for habits code can spot: a reply is only sent to the polish model when one fires, and
# then only the flagged sentences. English and Ukrainian/Russian forms where they're common.
_I = re.I | re.U
DETECTORS = {
    # "wouldn't you like to know" / "maybe 😏" / "that's classified": a dodge where an answer should be
    "coy_evasion": re.compile(
        r"\b(wouldn'?t you like to know|that'?s for me to know|that'?s classified|guess you'?ll (?:have to|never) "
        r"(?:find out|know)|a lady never tells|a gentleman never tells|i'?ll never tell|you'?ll see\b|"
        r"maybe,? maybe not|wouldn'?t you want to know|хотів би знати|хотіла б знати|багато будеш знати)", _I),
    "stock_reactions": re.compile(
        r"\b(jaw (?:tighten|clench|set)|clench(?:es|ed|ing)? (?:his|her|their) (?:jaw|fists?|hands?)|"
        r"unclench|breath (?:caught|hitched|he didn't know|she didn't know)|swallow(?:s|ed)? hard|"
        r"knuckles (?:whiten|white)|щелепа напруж|стиснув кулак|стиснула кулак|затамува)", _I),
    "vague_emotion": re.compile(
        r"\b(something (?:shift|flicker|chang|dark)\w* (?:in|behind|across) (?:his|her|their) (?:eyes|gaze|face|"
        r"expression|voice)|(?:his|her|their) eyes darken|a flicker of \w+ (?:in|across)|щось (?:змінилось|"
        r"майнуло|промайнуло) в (?:його|її) (?:очах|погляді|голосі))", _I),
    "corrective_contrast": re.compile(
        r"\b(?:it|this|that) (?:wasn't|was not|isn't|is not)\b[^.!?\n]{1,60}[.,;:—-]\s*(?:it|this|that) (?:was|is)\b|"
        r"\bnot (?:a|an) \w+[,;—-]\s*(?:but )?(?:a|an) \w+\b|\bце (?:не|була не)\b[^.!?\n]{1,60}[.,—-]\s*це\b", _I),
    # "She doesn't step back. She tips her chin up instead." (a short "doesn't" beat, then the same person acting; or
    # anything followed by "instead"), and the Ukrainian forms
    "negated_action": re.compile(
        r"(?:^|(?<=[.!?…\"”*_])\s+|\n)(she|he|they|[A-Z][a-z]+) (?:doesn't|does not|didn't|did not|won't|never) "
        r"(?:\w+[ ,]?){1,4}[.!?]\s+\1\b|"
        r"\b(?:doesn't|does not|didn't|did not|won't|don't|do not)\s[^.!?\n]{1,60}[.!?]\s+[^.!?\n]{1,120}\binstead\b|"
        r"\b([Вв]она|[Вв]ін|[Вв]они) не (?:\w+ ?){1,3}[.!?]\s+\2\b|\b[Нн]е \w+[^.!?\n]{0,40}[.!?]\s+[^.!?\n]{0,80}\b(?i:натомість|замість цього)\b",
        re.U),
    "quiet_menace": re.compile(
        r"\b((?:didn't|doesn't|does not|never|did not) raise (?:his|her|their) voice|(?:voice|tone) (?:went|goes|"
        r"dropped|drops|turned) (?:quiet|soft|low|cold|very quiet)|dangerous(?:ly)? (?:calm|quiet|soft)|"
        r"deceptively (?:calm|soft|gentle)|quiet(?:ly)? dangerous|went (?:very )?(?:quiet|still)|"
        r"не підвищ\w* голос|небезпечно спокій|голос став тих)", _I),
    "absolutes": re.compile(
        r"\b((?:never|always) (?:forget|forgets|forgot|forgive|forgives|loses|wins|gets what)|ніколи не забува)", _I),
}
# A character's job or world in every line: a family of words, counted over the reply
THEMES = [
    re.compile(r"\b(ledger|debts?|prices?|priced|costs?|invest\w*|interest|dividends?|collateral|leverage|"
               r"accounts?|transactions?|bargain\w*|wager\w*|gambl\w*|profit\w*|assets?|liabilit\w*|"
               r"payments?|repay\w*|interest rate|креди\w*|борг\w*|ціна|ціни|рахун\w*|інвест\w*|ставк\w*)\b", _I),
    re.compile(r"\b(data|experiment\w*|variables?|hypothes\w*|specimens?|samples?|results?|subjects?|"
               r"observation\w*|експеримент\w*|зразк\w*|гіпотез\w*)\b", _I),
]
THEME_MIN = 4  # words of one family in a reply before it counts
CODE_CHECKED = set(DETECTORS) | {"staccato", "theme_saturation"}
_SENT = re.compile(r"[^.!?…\n]+[.!?…]*[\"”»]?|\n")


def _sentences(text):
    return [s for s in (m.group(0).strip() for m in _SENT.finditer(text or "")) if s]


def flagged(text, habits):
    """(the habits a free check found in `text`, the sentences that showed them), no AI."""
    sents, hits, picked = _sentences(text), [], []
    for label, rx in DETECTORS.items():
        if label in habits:
            these = [s for s in sents if rx.search(s)]
            if these:
                hits.append(label)
                picked += these
    if "staccato" in habits:  # three or more very short sentences in a row
        run = []
        for s in sents + [""]:
            if s and len(s.split()) <= 3:
                run.append(s)
                continue
            if len(run) >= 3:
                hits.append("staccato") if "staccato" not in hits else None
                picked += run
            run = []
    if "theme_saturation" in habits:
        for rx in THEMES:
            if len(rx.findall(text or "")) >= THEME_MIN:
                hits.append("theme_saturation")
                picked += [s for s in sents if rx.search(s)]
                break
    seen = set()
    return hits, [s for s in picked if not (s in seen or seen.add(s))]


FULL_EVERY = 3  # habits code can't spot (the model's own, unearned depth…): a full check every third reply


def full_turn(messages, index=None):
    """This reply gets the full (whole-reply) check for the habits code can't spot."""
    index = len(messages) - 1 if index is None else index
    return sum(1 for m in messages[:index + 1] if m[0] == "assistant") % FULL_EVERY == 0


def code_checked(habits):
    """Every habit can be spotted for free (then the polish model is only called on a hit)."""
    return bool(habits) and set(habits) <= (CODE_CHECKED | watch.FREE_LABELS)


def free_hits_text(text, others, habits):
    hits = []
    if "same_openings" in habits and watch.same_openings(text):
        hits.append("same_openings")
    if "repeated_phrase" in habits and _repeated(text, others):
        hits.append("repeated_phrase")
    return hits


def _repeated(text, others):
    texts = dict(enumerate(others[-(watch.WINDOW - 1):]))
    texts[-1] = text
    return watch.repeated_phrases(texts, -1)


def _free_hits(messages, habits, index=None):
    index = len(messages) - 1 if index is None else index
    return free_hits_text(str(messages[index][2]), others_before(messages, index), habits)


def _examples(chat_obj, label):
    quotes = [e["quote"] for e in watch.chat_data(chat_obj)["log"] if e["label"] == label]
    return quotes[-2:]


def _prompt(character, chat_obj, text, others, summary, habits, whose="reply", rejected=()):
    dislikes = watch.user_data(character.author)["dislikes"]  # their own dislikes, in their (Penafora-worded) words
    lines = []
    for label in habits:
        if label == MODEL_KNOWN:
            known = model_habits(character.author)
            if known:
                lines.append("- Known habits of this model: " + "; ".join(known))
            continue
        if label in watch.LABELS or label.startswith("other: "):
            meaning = MEANING.get(label) or dislikes.get(label) or "a habit they noticed in this chat"
            line = f"- {watch.title_of(label, character.name)}: {meaning}"
            examples = _examples(chat_obj, label)
            if examples:
                line += ". Seen in this chat: " + "; ".join(f"“{q}”" for q in examples)
        else:  # something they asked Penafora for in their own words
            line = f"- What they asked for: {label}"
        lines.append(line)
    if "repeated_phrase" in habits:
        found = _repeated(text, others)
        if found:
            lines.append("  (repeated from earlier messages: " + "; ".join(f"“{p}”" for p, _ in found) + ")")
    heading = ("## The reply" if whose == "reply" else
               "## Their message (the AI wrote it for them with \"Write my message\"; fix the same habits in it)")
    parts = [f"## The character: {character.name}",
             "## The story so far (summary)\n" + (summary.strip()[:3000] or "(no summary yet)"),
             "## Habits to fix\n" + "\n".join(lines),
             heading + "\n" + text]
    if rejected:  # rewrites they turned down before: the same kind of change won't do
        parts.insert(3, "## Rewrites they turned down before (don't fix things this way)\n" + "\n".join(
            f"- “{r['before']}” → “{r['after'] or '(removed)'}”" for r in rejected[-5:]))
    return [{"role": "system", "content": INSTRUCTIONS.read_text(encoding="utf-8")},
            {"role": "user", "content": "\n\n".join(parts)}]


def _parse(text):
    data = watch._parse(text)
    fixes = data.get("fixes") if isinstance(data, dict) else None
    return [f for f in (fixes or []) if isinstance(f, dict)][:MAX_FIXES]


def apply_fixes(text, fixes):
    """Applies the fixes that pass the checks. Returns (new text, [the fixes kept])."""
    kept, new = [], text
    for f in fixes:
        find, replace = str(f.get("find") or ""), str(f.get("replace") or "")
        if not find.strip() or find == replace or new.count(find) != 1:
            continue  # not there, or not exactly once
        if sorted(PROTECTED.findall(find)) != sorted(PROTECTED.findall(replace)):
            continue  # a story-extra marker, a colour tag or a name placeholder would be lost or added
        new = new.replace(find, replace, 1)
        kept.append({"habit": str(f.get("habit") or "")[:80], "before": find, "after": replace})
    changed = sum(len(k["before"]) for k in kept)
    if not kept or changed > max(MAX_CHANGED * len(text), MAX_CHANGED_SHORT):
        return text, []  # nothing usable, or too much rewritten: keep the original
    new = re.sub(r"[ \t]{2,}", " ", new)
    new = re.sub(r"\n{3,}", "\n\n", new).strip()
    return new, kept


def polish_text(user, character, chat_obj, text, others, summary, habits, whose="reply", excerpt=None):
    """One polish pass over `text`. Returns (new text, fixes kept); the text is unchanged when nothing passed.
    With `excerpt` (the flagged sentences), the model sees only those: a far smaller and cheaper call; the fixes
    still apply to the whole text."""
    rejected = watch.user_data(user)["polish"].get("examples") or []
    shown = text if excerpt is None else excerpt
    messages = _prompt(character, chat_obj, shown, others, "" if excerpt is not None else summary, habits, whose, rejected)
    if excerpt is not None:
        messages[-1]["content"] = messages[-1]["content"].replace(
            "## The reply\n", "## Sentences from the reply that look like slips (fix only these; each find must be "
                               "copied exactly from them)\n")
    answer = ai_client.complete(user, "polish", messages,
                                max_tokens=1500 if excerpt is not None else 4000, temperature=0,
                                response_format={"type": "json_object"})
    return apply_fixes(text, _parse(answer))


def why_not_now(user, chat_obj, messages, index=None):
    """When they ask for a reply to be polished right away ("Fix this automatically", or 🧹 on a message): a
    reason in plain words when there's nothing to do, else None."""
    index = len(messages) - 1 if index is None else index
    if not messages or not 0 <= index < len(messages) or messages[index][0] != "assistant":
        return "There's no reply to polish there."
    if watch.chat_data(chat_obj).get("off"):
        return "Penafora Watch is off in this chat."
    habits = approved(user)
    if not habits:
        return "No habits are set to be fixed."
    if set(habits) <= watch.FREE_LABELS and not _free_hits(messages, habits, index):
        return "That reply doesn't have it; new replies will be checked for it."
    return None


def polish(user, character, chat_obj, messages, summary="", index=None, full=False):
    """Polishes a reply (the newest by default) with the habits they approved. Automatic passes look only at what
    the free checks flagged (and the whole reply every FULL_EVERY replies); `full` (they pressed 🧹) checks all."""
    index = len(messages) - 1 if index is None else index
    habits = approved(user)
    text, others = str(messages[index][2]), others_before(messages, index)
    if not full and (code_checked(habits) or not full_turn(messages, index)):  # 🔍 the flagged sentences only
        found, sentences = flagged(text, habits)
        free = _free_hits(messages, habits, index)
        if "same_openings" in free:  # (that one is about the whole reply)
            return polish_text(user, character, chat_obj, text, others, summary, found + free)
        if "repeated_phrase" in free:
            phrases = [p for p, _ in _repeated(text, others)]
            sentences += [s for s in _sentences(text) if any(p in s.lower() for p in phrases) and s not in sentences]
        if found or free:
            return polish_text(user, character, chat_obj, text, others, summary, found + free,
                               excerpt="\n".join(sentences) or text)
    return polish_text(user, character, chat_obj, text, others, summary, habits)


def habits_for_draft(user, chat_obj, text, others):
    """The approved habits worth a pass over a "Write my message" text ([] = no call)."""
    if watch.chat_data(chat_obj).get("off"):
        return []
    habits = [h for h in approved(user) if h not in NOT_FOR_THEIR_MESSAGE]
    if habits and set(habits) <= watch.FREE_LABELS:
        return free_hits_text(text, others, habits)
    return habits


def record(original, fixes, habits=()):
    """What's kept with the reply: its text before polishing, what changed and for which habits."""
    return {"original": original, "fixes": fixes, "habits": list(habits)}


def habits_of(user, fixes):
    """The approved habits a set of fixes was for (by the titles the polisher names), else all approved."""
    titles = {watch.title_of(h).lower(): h for h in approved(user)}
    named = [titles[str(f.get("habit") or "").lower()] for f in fixes if str(f.get("habit") or "").lower() in titles]
    return list(dict.fromkeys(named)) or approved(user)


def model_choice(user):
    return "chat" if watch.user_data(user).get("fix_model") == "chat" else "bulba"


def page_payload(rec):
    """For the page: how many fixes, what they were, and the original."""
    if not rec:
        return None
    return {"count": len(rec.get("fixes") or []), "fixes": rec.get("fixes") or [], "original": rec.get("original", ""),
            "verdict": rec.get("verdict") or ""}


def dumps(rec):
    return json.dumps(page_payload(rec) or {}, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Penafora in a chat: fix one message when asked, or start fixing a habit automatically
# ---------------------------------------------------------------------------

def _habit_names(args):
    out = []
    for h in args.get("habits") or []:
        h = str(h).strip()
        if h:
            out.append(h if h in watch.LABELS else h[:200])
    return out[:6]


def tool_polish_message(session, args):
    """Fixes habits in one of the chat's messages; Apply puts the fixed text in the chat (the original is kept)."""
    from mainapp import chats
    from mainapp.bulba import agent
    chat = session.chat
    data = chats.read(chat)
    messages = [m for m in data.get("messages") or [] if isinstance(m, (list, tuple)) and len(m) > 2]
    habits = _habit_names(args)
    if not habits:
        return {"error": "Say which habits to fix (names from the list, or their words)."}, []
    role = "user" if args.get("whose") == "theirs" else "assistant"
    picks = [i for i, m in enumerate(messages) if m[0] == role]
    try:
        back = max(1, int(args.get("message") or 1))
        index = picks[-back]
    except (TypeError, ValueError, IndexError):
        return {"error": "There's no such message.", "messages_of_that_kind": len(picks)}, []
    agent._check_budget(session)
    agent.set_activity(session, "Fixing the message…")
    text = str(messages[index][2])
    try:
        new, fixes = polish_text(session.user, chat.character, chat, text, others_before(messages, index, role),
                                 data.get("summary") or "", habits, whose="reply" if role == "assistant" else "theirs")
    except ai_client.AIError as e:
        return {"error": str(e)}, [{"type": "error", "text": str(e)}]
    if not fixes:
        return {"result": "No fixes: the message doesn't have those habits, or the rewrite failed the safety checks. "
                          "Tell them plainly."}, []
    summary = []
    for f in fixes:
        summary += [f"{f['habit'] or 'Fix'}:", f"  Before: {f['before']}", f"  After: {f['after'] or '(removed)'}"]
    p = agent._proposal(session, "message_fix", f"Fixed {'reply' if role == 'assistant' else 'message'} "
                        f"({len(fixes)} change{'s' if len(fixes) != 1 else ''})", summary,
                        {"chat_id": chat.id, "index": index, "original": text, "text": new, "fixes": fixes})
    return {"proposal": p["id"], "status": "waiting for Apply (it replaces the message in the chat; the original "
            "stays one click away)"}, [{"type": "proposal", "id": p["id"]}]


def tool_fix_automatically(session, args):
    """Proposes adding habits to the polish list (they press Apply: that's their approval)."""
    from mainapp.bulba import agent
    labels = [h for h in _habit_names(args) if h in watch.LABELS]
    if not labels:
        return {"error": "Use habit names from the list: " + ", ".join(watch.LABELS)}, []
    mine = watch.user_data(session.user)
    new = [h for h in labels if h not in mine["fix"]]
    if not new:
        return {"result": "Those are already fixed automatically."}, []
    who = "your chat model" if mine.get("fix_model") == "chat" else "Penafora's model"
    summary = ["From now on, every new reply gets a quick polish for:", *[f"  {watch.title_of(h)}" for h in new],
               f"Rewritten by {who}: a small extra call when a reply needs it. Stop any time on the Extras page."]
    p = agent._proposal(session, "auto_fix", "Fix automatically: " + ", ".join(watch.title_of(h).lower() for h in new),
                        summary, {"labels": new})
    return {"proposal": p["id"], "status": "waiting for Apply"}, [{"type": "proposal", "id": p["id"]}]


def apply(session, p):
    from mainapp import chats
    data = p["payload"]
    if p["kind"] == "auto_fix":
        mine = watch.user_data(session.user)
        added = [h for h in data["labels"] if h not in mine["fix"]]
        mine["fix"] += added
        watch.save_user_data(session.user, mine)
        p["undo"] = {"added": added}
        return "Done: new replies get polished for that from now on."
    chat = session.chat
    saved = chats.read(chat)
    messages = saved.get("messages") or []
    i = data["index"]
    if not (0 <= i < len(messages)) or messages[i][2] != data["original"]:
        raise ValueError("That message changed since; ask me again.")
    messages[i] = list(chats.with_polish(tuple(messages[i]), data["text"], record(data["original"], data["fixes"])))
    saved["messages"] = messages
    chats.write(chat, saved)
    if i == len(messages) - 1:
        watch.recheck(session.user, chat, [tuple(m) for m in messages])
    return "The fixed version is in the chat now (the original is one click away under it)."


def undo(session, p):
    from mainapp import chats
    data = p["payload"]
    if p["kind"] == "auto_fix":
        mine = watch.user_data(session.user)
        mine["fix"] = [h for h in mine["fix"] if h not in (p.get("undo") or {}).get("added", [])]
        watch.save_user_data(session.user, mine)
        return
    saved = chats.read(session.chat)
    messages = saved.get("messages") or []
    i = data["index"]
    if 0 <= i < len(messages) and messages[i][2] == data["text"]:
        messages[i] = list(chats.with_polish(tuple(messages[i]), data["original"], None))
        saved["messages"] = messages
        chats.write(session.chat, saved)


KINDS = ("message_fix", "auto_fix")
HANDLERS = {"polish_message": tool_polish_message, "fix_automatically": tool_fix_automatically}
TURN_ENDING = set(HANDLERS)


def tool_defs(fn, STR):
    habits = {"type": "array", "items": STR, "maxItems": 6,
              "description": "Habit names: " + ", ".join(watch.LABELS) + "; or, for polish_message only, their "
                             "own words (e.g. 'fewer metaphors')"}
    return [
        fn("polish_message", "Fix habits in one message of this chat, sentence by sentence, keeping everything else. "
           "Shows a proposal with before and after; Apply replaces the message in the chat (the original is kept "
           "under it). Use when they ask to clean up a reply, or their own message written with 'Write my message'.",
           {"habits": habits,
            "message": {"type": "integer", "description": "Which one, counting back: 1 = the latest (default)"},
            "whose": {"type": "string", "enum": ["reply", "theirs"], "description": "The AI's reply (default) or their message"},
            "why": STR}, ["habits"]),
        fn("fix_automatically", "Start fixing habits automatically in every new reply (Penafora's polish). Only when "
           "they say they want that habit gone for good; they confirm with Apply.",
           {"habits": habits, "why": STR}, ["habits"]),
    ]


# --- Penafora's own drafts (a character card, lore entries): the known slop out before anyone sees them ---
SECTION = "§§ {} §§"


def clean_written(user, fields, what="character card", force=False):
    """{field: text} with the known AI habits rewritten out (one pass for all of them). On any trouble, or with
    "Always fix the known AI habits" off (unless `force`: they asked for this cleanup), the fields come back as
    they were."""
    from mainapp.bulba import analyst  # their card-writing model, if they chose one, rewrites it instead
    better = analyst.rewrite(user, fields, what)
    if better is not None:
        return better
    mine = watch.user_data(user)
    if not mine.get("fix_known", True) and not force:
        return fields
    texts = {k: v for k, v in fields.items() if isinstance(v, str) and v.strip()}
    if not texts:
        return fields
    habits = [h for h in watch.KNOWN_FIX if h not in mine.get("muted", [])]
    habits += [h for h in mine.get("fix") or [] if h in MEANING and h not in watch.FREE_LABELS
               and h not in NOT_FOR_THEIR_MESSAGE and h not in habits]
    if not habits:
        return fields
    combined = "\n\n".join(SECTION.format(k) + "\n" + v for k, v in texts.items())
    lines = "\n".join(f"- {watch.title_of(h)}: {MEANING[h]}" for h in habits)
    try:
        answer = ai_client.complete(user, "polish", [
            {"role": "system", "content": INSTRUCTIONS.read_text(encoding="utf-8")},
            {"role": "user", "content": f"## Habits to fix\n{lines}\n\n## A {what} Penafora drafted (not a reply: fix the "
                                        "same habits in its prose; keep every fact, name, {{char}}/{{user}} and the "
                                        f"§§ section lines exactly)\n{combined}"}],
            max_tokens=4000, temperature=0, response_format={"type": "json_object"})
        new, kept = apply_fixes(combined, _parse(answer))
    except ai_client.AIError:
        return fields
    if not kept:
        return fields
    parts = re.split(r"(?m)^§§ (\S+) §§\n", "\n\n" + new)
    out = dict(fields)
    found = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    if set(found) != set(texts) or not all(found.values()):
        return fields  # a section line was lost or emptied: keep the draft as it was
    out.update(found)
    return out
