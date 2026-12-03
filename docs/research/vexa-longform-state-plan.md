# Character state for long-form RP: Vexa concepts + the scene-panel research (plan)

Status: proposal, waiting for the owner's decisions (see "Questions" at the end). Written 2026-12-03.

Inputs:
- The owner's brief on concepts from the "Vexa / FrankenSIM" SillyTavern preset (dual emotions, a mood layer, a
  12-axis relationship matrix, the "dam", a camera locked to the user's character, prose lint). Only the
  concepts, never its prose style, turn length, "NPCs lie by default" or its reasoning checklist.
- `long-form_rp_research_batch.docx` (a GPT research batch): a collapsible scene panel inspired by Offstage, with
  Storyhold, Molfar Vertep, BrainEngine, ChronicleDB, Timeline Memory, Cairn, Continuity Memory, Chat Assistant.
- `prompting-research-2026-12.md`: why state should be data and short words, not long rules or checklists.

Licences: ideas only. Molfar Vertep is AGPL; ChronicleDB's licence is pending; nothing is copied from any of them.

## The core idea

Vexa makes the model print all its state after every reply, because SillyTavern has no database. We have one, so:
- the **app keeps the state** and enforces the rules in code (caps, decay, "gates only move forward"). Models
  are bad at following numeric rules, while code follows them every time;
- a **cheap background call** updates it after each reply (the one trackers already use), never the chat model;
- the chat model gets **a few plain words** per character ("annoyed with Ilya and fond of him; shows neither"),
  never the codes or numbers, so the prose doesn't turn into stat sheets;
- the user can see and correct it in the trackers panel.

## What already exists (and what each idea adds)

| Concept | Already in the app | What's new |
|---|---|---|
| Who knows what (POV knowledge routes) | Story memory facts: `known_by`, `believed_by`, `hidden_from` (`story_memory.py`); Watch flags someone acting on what they can't know | *How* they learned it (saw, told, evidence, message, common knowledge); the camera rule in the prompt |
| Off-screen world | 👁️ Off-screen tracker; offscreen experiences in the research doc | Changes found on return ("the world kept moving") |
| Relationships, directional | Story memory: one per ordered pair, route + stage + trust/warmth/tension + history; card temperament sets pace | The 12-axis matrix (detail layer), the "wall", the dam |
| Secrets, favours and debts | 🤫 Secrets and 🤝 Favours & debts trackers | The dam's T (transgression) flag reads from debts |
| Emotion per reply | One mood per character per reply (for sprites) | Two at once: friction + warmth, as Parrott paths |
| Mood | none | TDFY + Inner Weather |
| Re-describing | Repeating-details detector ("street lamp hell") | Faster window (3 turns), user's unchanging looks only via reactions |
| Prose habits | Polish detectors + Watch (negated action, echo of the user cut, habits list) | Conjunction chains, receipt beats, explained subtext, inflated ordinary moments, half-smiles, the trimmed banned list |
| Steering | Directed notes; in-chat Bulba edits memory (`propose_memory_edit`) | A private cue per character ("in their ear"), scopes that expire (next reply / scene / lasting) |
| Corrections | Memory edits through Bulba | A plain correction box ("She doesn't know who sent the letter") with a preview |

## Proposed data (per chat, stored with story memory)

**Per character, per reply** (background call):
- `emotions`: two Parrott paths, friction and warmth, e.g. `Anger→Irritation→Annoyance` + `Love→Affection→Fondness`.
  The tree is a fixed list in code; an invalid path is rejected (no jumping branches).
- `mood`: T, F, D, Y (0–4) and IW (0–4). Code enforces: at most ±1 per axis per reply, only with a reason; back
  toward the baseline after 3 replies without reinforcement; the baseline comes from the card's temperament.

**Per ordered pair (A→B)**, updated per scene, with the existing relationship:
- `axes`: the 12 (E/M, L/Er, Ph/Ec, Pr/St, Sg/Ad, Ag/Pt), 0–20, start ≥3, never 0. Code enforces ±2 per scene,
  decay faster than growth. The **wall**: two mirrored axes both high gives a hint for the third axis that shows
  it (desire + hatred → strife), computed in code.
- `dam`: E channel and L channel (sealed/open), gate (dormant → attentive → aware → longing → open, forward only,
  on events), four filters (Social, Values, Compatibility, State) on closed → cracked → relaxed → open (strain moves
  back, fully open stays open), T (unpaid debt or wrong, from the debts tracker), intent (free text).
- `mode`: the relationship label (stranger … committed), moving slowly (days to weeks of story time).

## What the chat model reads (one short block, in the memory slot)

```
Mara (now): annoyed with Ilya and fond of him at once; underneath, dread is rising. Looks cool to others.
Mara → Ilya: playful and possessive, committed; desire and resentment both high, coming out as needling.
  Shows it in what she does, never says it. Wants: him to admit he was wrong, without asking.
Camera: Ana (the user's character). Only what she sees, hears, knows.
```

Words only, no codes. A private cue from the user is added with its scope and drops off when it expires.

## The camera (POV) rule

A small preset module, "Camera on you":
- narration shows what the user's character perceives and knows (about a 120° view, what they hear and feel);
  they can misread, and the narration reports the misreading without winking;
- NPCs know only what reached them by a route (saw, told, evidence, message, common knowledge); they can guess
  wrong; no magic correction;
- leaving a scene: the narration leaves too; changes show on return;
- **owner's exception**: the camera may move to one NPC when the user directs it or the scene needs it (that NPC
  alone), marked with a scene break, then back. One grammatical person throughout (no 2nd-person sensations).

## Prose lint (after the reply, not in the prompt)

Detectors for polish and Watch (free, regex and small checks), only the worst offenders: re-describing within 3
replies; conjunction chains (narration and dialogue); receipt beats (mouths opening and closing, words dying,
freezing as a reaction, "the words sank in", restating what was just said); explaining subtext right after it;
opening by echoing the user; inflated ordinary moments (heuristic, Watch only); half-smile / half-laugh by
default; the trimmed banned list from the brief. Flagged sentences go to polish as now; nothing new in the
prompt, so no new "NEVER" lists (see the pink-elephant research).

## The scene panel (from the research doc)

Later, on top of the data: the trackers panel gets a Scene / Characters / Threads view (compact by default;
detail on demand), each character with objective, private cue, directional note and a small knowledge list,
and every manual instruction with a visible scope that expires. Deferred: the graph view, autonomous off-screen
simulation, a multi-agent pipeline.

## Phases (suggested)

1. **Prose lint detectors + the camera module + knowledge routes.** Cheap, no new calls.
2. **Dual emotions + mood (TDFY/IW)**, in the existing after-reply call; the words block; shown in the panel.
3. **Matrix + dam**, per scene, next to the existing relationship; the wall in code.
4. **Steering**: private cue with scopes, the correction box; then the Scene/Characters/Threads panel.

Each phase is checked with the preset style test (`preset-style-test-plan.md`): the same scenes with and without
the new state, judged blind, plus a check for knowledge leaks and emotional resets.

## Questions for the owner

1. The 12-axis matrix: replace the current trust/warmth/tension relationship, or sit under it as detail?
2. What the user sees: the numbers and codes (director view), words only, or hidden unless opened (spoilers)?
3. Per-reply cost: emotions and mood update after every reply in the background call trackers already make (a
   little longer each time). Fine, or every few replies like memory?
4. The filters' four steps: closed → cracked → relaxed → open (the source never says what h/c/r/o mean). OK?
5. On by default for everyone, or a "long-form mode" switch (Extras page / per chat)?
6. Which phase first? Suggested: 1, then 2.
