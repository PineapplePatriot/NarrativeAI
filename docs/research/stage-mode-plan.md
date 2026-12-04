# 🎬 Stage mode: a reply as a play, not a roleplay (research + draft plan)

Draft for review (December 2026). Nothing here is built yet.

## The idea

One reply is a small production. A **Director** reads the whole chat and plans the beat; **actors** (each
character, a narrator, and the user's character when the user asks for that) each do one job in their own call,
seeing only what they would know; the Director puts the pieces together; a **Writer** (a stronger model on a
small context) rewrites the result so it reads as one creative, non-sloppy reply.

Why: one prompt asking a model to "stay in character + don't be sloppy + push the story + write good dialogue +
narrate creatively + keep secrets" gets each of those half done. One job per call gets each done well. And secrets
work because a character's call never contains what the character doesn't know: nothing to resist, nothing to
leak.

## What exists already (research)

The pattern exists in research for **writing scripts and stories**, and for games. I found nothing that does it
**live, in a roleplay chat, with knowledge kept apart per character**. That combination looks new.

| Work | What it does | What we take from it |
|---|---|---|
| [IBSEN](https://aclanthology.org/2024.acl-long.88.pdf) (ACL 2024; [code](https://github.com/OpenDFM/ibsen)) | Director plans, checks each scene against goals, and gives each actor an instruction with **only the plot information they need**; actors write the dialogue; an optional human "player" joins | Director-actor split; briefs that carry only what's needed; the user as an optional player |
| [Agents' Room](https://arxiv.org/pdf/2410.02603) (Google DeepMind, ICLR 2025) | Planning agents (plot, character, setting, conflict) + writing agents, an orchestrator assigns subtasks, shared scratchpad; humans preferred its stories over single-model baselines | Orchestrator that plans and assembles, not writes; a scratchpad between calls |
| [HoLLMwood](https://aclanthology.org/2024.findings-emnlp.474.pdf) (EMNLP 2024) | Writer, Editor, Actors roles; actors role-play to add dialogue; beat strong baselines on coherence, interest, quality | Actors for dialogue, a separate pass for craft |
| [OPEN-THEATRE](https://arxiv.org/pdf/2509.16713) (2025) | Compares setups for interactive drama: one model for all is fastest but weaker at several characters and consistency; a Director + actors setup balances coordination and coherence | Evidence that one-model-for-all is the weak point |
| [Multi-Actor GenAI as a Game Engine](https://arxiv.org/html/2507.08892v1) (2025) | A game master controls **what each actor knows** (an antagonist who knows the future, a hero who doesn't) for tension | Knowledge per actor as a storytelling tool, not just a safety rule |
| [Murder-mystery agents](https://arxiv.org/pdf/2412.04937) (2024) | Each agent has its own background and goals; only surface facts about others are shared | Information asymmetry drives strategy and interest |
| [Long-horizon consistency benchmark](https://arxiv.org/pdf/2608.08160) | Tests interactive narratives for leaks: a narrator revealing what a character shouldn't know yet | How to measure leaks |
| [Multi-agent storytelling blog](https://blog.apiad.net/p/ai-storytelling-1) (anecdotal) | Multi-agent: more believable, consistent characters; single model: more polished prose | Exactly why we add the Writer at the end |

Honest gap: no paper measures **knowledge leaks** with multi-agent vs single-agent side by side. We'd be measuring
that ourselves (see Testing). Licences: we write our own code; the papers are ideas only.

## How one reply works

```
your message
   │
   ▼
1. DIRECTOR (full chat, card, lore, memory, everyone's knowledge)      → a plan (JSON):
   what happens in this beat, who acts, in what order, a brief for each
   │
   ├──► 2a. CHARACTER A (own card part, own feelings from the matrix, own knowledge,
   │        the scene as they saw it, the brief)                         → what A says and does
   ├──► 2b. CHARACTER B (same, for B)                                    → what B says and does
   ├──► 2c. NARRATOR (setting, lore, consequences, pacing)               → the world's part
   └──► 2d. YOUR CHARACTER (only in modes where you direct)              → your part
   │        (these run at the same time)
   ▼
3. DIRECTOR assembles (the plan + the pieces, not the whole chat)        → a draft in order
   (optional second round: B reacts to what A just said; at most one more)
   ▼
4. WRITER (stronger model, small context: the draft, the style rules,    → the reply you see
   a couple of earlier replies for voice)
```

### The hard part: keeping secrets out of the briefs

The Director sees everything, including secrets, so it could leak a secret through a brief ("Mara: act normal,
you don't know Vex stole the ledger" tells Mara exactly that). Three guards:

1. **The rule:** briefs are written from what that character can perceive, never what they don't know.
2. **Code check:** before a brief goes to a character, code looks for any secret that character doesn't hold
   (its key words and names) and sends the brief back for a rewrite if one shows up.
3. **Knowledge slices by code, not by the Director:** a character's knowledge in their call comes from the
   knowledge store (next phase), filtered by code. The Director never decides what a character knows.

The same goes for the chat history a character sees: later, scenes they weren't present for get left out of
their call (needs presence tracking, part of the knowledge phase).

### What the Writer may and may not do

- May: rewrite narration freely, improve rhythm, cut slop, vary sentence shape, sharpen what's said.
- May not: add facts, change who knows what, change what happens, or give a line to someone else.
- A cheap code check afterwards: names and key facts in the final reply should match the draft.

## Cost and time (estimates to check on Wednesday)

| Call | Context | Model |
|---|---|---|
| Director plan | full | the chat model (or a planner pick) |
| Each character | small (card part + knowledge + recent scene + brief) | cheaper |
| Narrator | small to medium | cheaper |
| Director assembly | small | the planner |
| Writer | small | the user's pick (stronger) |

- **Money:** maybe 1.5–3× a normal reply in a one-on-one chat, more with many characters. Only one call reads
  everything.
- **Time:** three rounds of calls; 20–60 s is likely, more with a second round. You've said that's fine if quality
  is there. The page shows progress ("Director is planning… Mara… the narrator… the Writer is finishing…").
- **Cutting costs later:** skip characters with nothing to do in the beat; prompt caching on the Director;
  cheaper actor models; skip the Writer when the draft passes the free slop checks.

## How it fits what's already built

- 💞 **Relationship matrix** → each character's own feelings go only to their call.
- 🧭 **Story direction** → the Director's goal for every beat.
- **Groups** (Conversation / Lively) → the Director decides who speaks, replacing the turn logic in Stage mode.
- **Polish and the free slop detectors** → the Writer replaces Polish in this mode; detectors check the result.
- **Watch and the stats page** → cost per 100 replies per role, like Watch and Polish today.
- **Knowledge and secrets** (next phase) → built for Stage mode first: it's the mode where they pay off most.

## Build order (draft)

1. **Minimal knowledge:** per character, "knows" and "doesn't know" items (from the card's knowledge section,
   Bulba, and hand edits). Enough to test secrets.
2. **Stage mode, opt-in per chat**, with a **Backstage** view: open any reply and see the Director's plan, each
   actor's piece and the Writer's changes. Essential for tuning, and fun.
3. **The Writer**, with its own model choice.
4. **Second round** (reactions) and **your character as an actor** (the directing modes).
5. **Cost cutting**, once quality is proven.

## Testing (Wednesday budget)

The same scenes, run as a normal reply and as Stage mode:

- **Leaks:** plant a secret one character doesn't know; count replies where they act on it.
- **Agency:** does a character do something on their own (not just react)? Count per 10 replies.
- **Slop:** the free detectors' hits per reply.
- **Cost and time** per reply, per role.
- **Blind preference:** you read pairs without knowing which is which.

## Open questions

1. Name: "Stage mode"? Something else?
2. Backstage view: always available, or only in a Director view (like the matrix's Player/Director)?
3. Writer's freedom with dialogue: rewrite lines freely, or keep each line's words mostly and only fix craft?
4. First version's knowledge: start from the card's knowledge section plus hand edits, before the full
   knowledge system?
