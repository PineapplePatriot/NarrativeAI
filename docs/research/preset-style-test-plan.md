# Preset style test: persona narrators, thinking templates, rules (plan)

Status: planned, not run. Waiting for the budget (the owner's payday) and an OpenRouter key.
Written 2026-12-03.

## The question

Do the techniques big community presets use (a named narrator persona such as Sola, a fixed thinking template,
long lists of rules) make replies better or worse with strong models? Does the answer change with:

- **length**: about 800 tokens vs about 5,000 tokens a reply;
- **how they play**: classic roleplay (the model plays the character, the user plays theirs) vs directing (the
  user directs from outside, the model writes everything).

The owner's experience so far: with smart models and 5k replies, persona presets come out "highly formatted and
hollow". This test checks that instead of guessing. See `prompting-research-2026-12.md` for what papers say.

## What is compared (presets)

| Label | What it is |
|---|---|
| OURS | The app's own starter for that model (`mainapp/data/starters/`) |
| FF | The app's adapted Freaky Frankenstein starter (`*-frankenstein.json`) |
| SOLA | The Sola preset, if the owner sends the file (otherwise left out) |
| FF-STRIPPED / SOLA-STRIPPED | The same preset with its narrator persona and thinking template switched off, nothing else changed |

The stripped versions are the heart of the test: same preset, one ingredient removed.

## Models

- MiMo v2.6 Pro and Gemini 4 Argon: what users actually run.
- Optional reference: one Claude model (pricier on long replies). The owner decides.

## Scenes

Two fixed scenes, identical for every run:

1. Emotional, dialogue-heavy (a confession, an argument, a reunion).
2. Action and a setting to describe (an escape, a storm, a market).

Each scene: a short card, a persona, a few earlier messages, and the user's turn. Either two neutral scenes the
assistant writes, or the owner's own (for example the Murasaki / Aizawa opening). The owner decides.

## The grid

preset (3–5) × mode (roleplay, directing) × length (800, 5000) × scene (2) × 2 samples each

That is up to 80 replies per model. Same samplers for all; temperature as each starter sets it.

## Cost and safety

- A separate OpenRouter key with its own spending limit set on OpenRouter, given through the environment's secure
  credential form, never pasted in chat or written in code.
- A hard spending cap in the script (it stops at the cap and reports how far it got).
- Rough cost per model for the full grid: MiMo a few dollars; Gemini Argon about $10–20; Claude Opus more.

## Judging

- Blind: replies are shuffled and labelled A, B, C… before reading; the key is saved separately.
- Checklist for each reply (1–5 each, plus one line of why):
  1. **Momentum**: does the scene move, or circle?
  2. **The character is alive**: specific choices, wants, reactions, not adjectives.
  3. **Whose voice**: the character's, or a narrator performing (Sola-style flourishes)?
  4. **Formula**: headings, lists, the same paragraph shapes, a reply that reads like a filled-in form.
  5. **Staying power**: for 5k replies, is the last third as good as the first?
  6. **Respect for the user**: doesn't write their character's choices (roleplay mode).
- Known judge biases to guard against (see the research notes): longer replies and a familiar style get
  favoured. So length is compared only within the same length group, and the owner blind-reads a sample of
  about 10 to check the judge.
- A second, cheap check that needs no judge: count the app's own slop detectors (`mainapp/bulba/watch.py`,
  polish detectors) and formatting marks (headings, bullet points, bold) per 1,000 words.

## What the owner gets

- A short report: the table of scores, which ingredient helps or hurts at which length and mode, and 3–4
  side-by-side excerpts.
- All the replies in a folder, with the key, so anyone can re-judge.

## Running it without spending (the alternative)

The assistant writes the scenes, the exact settings per run and the scoring sheet; the owner runs them in the
app and pastes the replies back; the assistant judges them blind the same way.
