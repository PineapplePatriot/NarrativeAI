# Character state for long-form RP: Vexa + nine memory/relationship projects (plan, v2)

Status: proposal, waiting for the owner's decisions ("Questions" at the end). v1 2026-12-03; v2 the same day,
after reading the Vexa v1.0 preset itself and the nine repositories from the GPT research batch.

The owner's three problems, in their words: trackers **escalate relationships too fast**; the **emotional
mapping isn't sophisticated enough**; **secrets tracking** is too simple. Vexa looked promising in RP; its style
is not wanted (prose voice, short turns, "deception/hostility by default", "NPC protagonist", its reasoning
checklist, the persona "Vexa", the jailbreaks).

## Sources read (ideas only; nothing copied)

| Source | Licence | What it's good for here |
|---|---|---|
| Vexa / FrankenSIM v1.0 preset (owner's file) | n/a (a preset) | Parrott dual emotions, TFDY + Inner Weather, the 12-axis matrix, the dam, knowledge vectors and confidence, gossip spread, agendas, Chekhov locks, arc ratchets, pacing |
| [Molfar Vertep](https://github.com/MolfarWav/Molfar.Vertep) | AGPL-3.0 | **The fix for escalation**: the model names events from a fixed table, code does the arithmetic, gated by closeness stage; bond in words; lies → beliefs; suspects, provers, rumours |
| [Storyhold](https://github.com/cspiritsong/Storyhold) | AGPL-3.0 | Five knowledge states per character (knows, suspects, falsely believes, unaware, hiding from); relationship descriptors with magnitudes |
| [MultiAgent BrainEngine](https://github.com/DonBananas/MultiAgent-BrainEngine-SillyTavern) | MIT | Beliefs about the user that change slowly (first impressions stick, one kind act doesn't erase distrust, fade unreinforced); memories strengthen on recall, fade when neglected; written only once the reply is kept |
| [Marinara Offstage](https://github.com/RadaOgrada/Marinara-Offstage) | MIT | Up to three emotions with a target and intensity; whispers only some characters hear; "in their ear" private cues; life off-stage as the character's secret |
| [ChronicleDB](https://github.com/alani-fan-club/chronicledb) | none yet (pending) | Lasting traits kept apart from passing feelings (a trait needs evidence and a check); events as nodes linked to who took part |
| [Cairn Memory](https://github.com/ember-and-ink/cairn-memory) | MIT | A short "canon" of events that constrain later choices (a death, a promise, a debt) kept at the top |
| [Continuity Memory](https://github.com/scatteredlilies2020/Continuity-Memory) | AGPL-3.0 | Every record links to its source messages; memory records history, not required behaviour; repair after edits |
| [Timeline Memory](https://github.com/unkarelian/timeline-memory) | AGPL-3.0 | Ask a question of the original chapter text when a summary dropped a detail |
| [SillyTavern Chat Assistant](https://github.com/brucestarkallen/SillyTavern-Chat-Assistant) | MIT | A separate helper that audits memory against the chat and proposes fixes with a preview and undo |

## Why our trackers escalate too fast (checked in our code)

`mainapp/trackers.py` asks the tracker model for each meter's **new value** and only clamps it to its range
(Affection −100..100). Nothing limits how far it moves in one reply, so one warm exchange can take Affection
from 10 to 80. Story memory's relationship stage is already limited to one step per milestone, but its
trust/warmth/tension numbers are model-set too.

Every system that handles this well does the opposite: **the model reports what happened; code decides how much
it changes.**

## The plan, by problem

### 1. Relationships move at the speed of real ones

- **The model names events, never numbers.** A fixed vocabulary (Molfar has 88), each with an evidence quote
  from the reply: "kept a promise", "lied and was caught", "defended them in front of others", "first kiss",
  "shared a meal", "ignored them when it mattered"… Each event has its effects on the axes, written in code.
- **Closeness gates the effect** (Molfar): each event has a level (anyone, warm, close, intimate). An intimate
  event between near-strangers counts at half; harm always counts fully.
- **Caps and decay in code** (Vexa): at most ±2 per axis per reply; decay works faster than growth so nothing
  sticks at the top; nothing starts below 3 or reaches 0.
- **First impressions stick, deep feelings resist** (BrainEngine): a change against a long-held feeling counts
  less; an unreinforced feeling slowly fades toward the character's baseline.
- **Labels come slowly** (Vexa): the relationship label (stranger, warm, slow burn, physical, lovers, strained,
  hostile, unrequited…) is set by code from the axes **and** a minimum of story time (days to weeks), never by
  the model. Physical intimacy doesn't make a relationship; an early "I love you" from the user isn't matched
  automatically.
- **Both directions are separate** (everyone): A→B is not B→A.
- **The chat model reads words** (Molfar's bond line): "loyal to Ana and respectful, no romance; lately a romantic
  interest is stirring", never "E12 M10".

### 2. Emotions deep enough to be contradictory

Per character, updated after each reply (the background call trackers already make):
- **Two emotions at once** (Vexa): a friction one and a warm one, each a Parrott path
  (`Anger→Irritation→Annoyance` + `Love→Affection→Fondness`); the tree is a fixed list in code, invalid paths
  rejected. Each has a **target** and an **intensity** (Offstage), and a blast radius: people nearby catch some.
- **A residual mood** (Vexa): the strongest feeling carried over from earlier, with its target and how old it is.
- **The mood layer** (Vexa TFDY): Tenderness, Fury, Dread, Yearning 0–4, baseline from the card's temperament,
  ±1 a reply with evidence, back to baseline after 3 replies unreinforced. **Inner Weather** 0–4: how warm they
  look, separate from what they feel (warm inside, frozen outside is valid; coldness needs a reason).
- **Lasting traits vs passing feelings** (ChronicleDB): a feeling never rewrites who they are; a new lasting
  trait needs repeated evidence.
- **The dam** (Vexa), per direction: shows it in behaviour / says it in words (sealed or open each); the "feeling
  door" (dormant → attentive → aware → longing → open, forward only, on events); four filters (social, values,
  compatibility, circumstances) on closed → cracked → relaxed → open; an unpaid-debt flag; what they want from
  the other.
- **The wall** (Vexa): when two opposite feelings are both high (desire and hatred), code marks it, and the words
  say how it comes out (needling, picking fights).

### 3. Secrets: who knows what, and how

Story memory already records facts with who knows them, who believes otherwise, and who they're hidden from.
Add:
- **Five states per character** (Storyhold): knows, suspects, falsely believes, unaware, hiding it from someone.
- **How they learned it** (Vexa vectors): saw it, told by someone, evidence, a message, common knowledge,
  overheard, gossip, worked it out; and **how sure**: certain, partial, uncertain, wrong.
- **Lies become beliefs** (Molfar): a lie creates a belief for whoever heard it, with the liar; it ends only when
  the holder learns the truth. Mistakes aren't corrected by magic (Vexa).
- **Who can prove it** (Molfar) and **rumours are hearsay, not knowledge**.
- **Gossip spreads by rule, in code** (Vexa's gossip cycle): each round it reaches a friend or someone in the same
  place; people who care act on it (a close friend confronts, an enemy uses it).
- **Memory fades** (Vexa, BrainEngine): ordinary days blur; vivid events stay; recalled memories strengthen.
- **Each record links to the message it came from** (Continuity), so a correction can be checked.

### 4. A world that moves without the user (lighter, later)

- **Own plans** (Molfar agendas, Vexa off-screen agendas): up to 3 open plans a person, with a next step and when
  it's done; plans age.
- **Reason to be here** (Vexa anti-orbit): a character arrives or stays only with their own reason.
- **Chekhov's gun with locks** (Vexa): planted details wait behind a time, a person or a condition.
- **Pacing** (Vexa's Gemini pacing note): ordinary life first; spread events out; a cool-down after intimacy.
- Not taken: Vexa's room maps and pathfinding, dice-driven chaos, its arc engine as a checklist.

### 5. The camera and prose checks

As in v1: a "camera on you" module with the owner's exception (one NPC, behind a scene break), and the prose
checks after the reply (re-describing within 3 replies, run-on chains, receipt beats, explained subtext, echoing
the user, half-smiles, the trimmed banned list). Vexa's own versions confirm the list.

## How it runs (cost and safety)

- **One background call per reply** (Molfar's "sensor", cheap model, low temperature) returns JSON: events with
  quotes, emotions, mood ticks, knowledge changes. Code checks every value against the vocabularies and rules,
  then stores a snapshot per reply. Vexa instead makes the chat model print ~16 blocks every reply; we don't.
- **Swipe-proof**: a regenerate or edit rolls the snapshot back (our trackers already rewind on regenerate).
- **The chat model gets one short block of words** per character in focus, in the memory slot.
- The user can see and correct it in the trackers panel; corrections stay against later updates (Molfar's
  hand-set side).

## Phases (suggested)

1. **Relationships**: the event vocabulary, code arithmetic with caps, stage gating and decay, labels with
   minimum story time, both directions, the words line. Replaces model-set meters (old values kept as start).
2. **Emotions**: dual Parrott, targets and intensity, residual mood, TFDY + Inner Weather.
3. **Secrets**: five states, vectors and confidence, lies → beliefs, gossip in code, fading.
4. **The dam and the wall**, then the world (plans, anti-orbit, Chekhov locks), the camera and prose checks.

Each phase is tested on the same long scenes with and without it (see `preset-style-test-plan.md`), checking
escalation speed, emotional resets, knowledge leaks, and cost per 100 replies.

## Decisions (owner, 2026-12-03)

- **All twelve axes**, no cutting: relationships matter for story memory and for card definitions.
- **Run alongside**: nothing is deleted; the current Relationships tracker and story memory stay as they are.
- **A visible matrix**, like Vexa's codes at the end, made by the app (not printed by the chat model).
- **Scope is the user's choice**: only their own relationships, or character↔character too.
- **Cards carry it**: each person's temperament gets starting matrix values and a baseline mood; Bulba sets them
  every time (onboarding, the Bulba page, in-chat Bulba, the Screen), not only sometimes.
- Event list: drafted in `relationship-events-draft.md` (67 events) for review.
- Start: wherever is most comfortable (suggested: relationships first).

## Earlier questions (kept for the record)

1. The 12 Greek axes or fewer? Molfar uses five numbers plus words; Vexa twelve. Twelve is richer but harder to
   read and correct. Suggestion: keep the twelve inside, show 4–6 summary words in the panel.
2. Replace the current Relationships tracker and story memory's trust/warmth/tension, or run alongside first?
3. Who it covers: user↔characters only, or also character↔character (Vexa's NPC↔NPC, much heavier)?
4. The event vocabulary: start from a list the assistant writes (about 60 events, levels and effects) for the
   owner to review?
5. What players see: words only, numbers on demand, or full director view?
6. Start with phase 1 (relationships)?
