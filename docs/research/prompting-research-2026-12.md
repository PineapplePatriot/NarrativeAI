# Prompting research beyond Reddit: what papers say (December 2026)

Written 2026-12-03, for the question "are persona narrators, rigid thinking templates and long rule lists what
makes long replies hollow?" Sources are listed under each point. Most are arXiv preprints (not peer reviewed);
newer 2026 ones were read at the abstract level only, so their numbers are quoted as their authors give them.
None of these papers tests roleplay presets directly: they are the closest evidence, not proof.

## 1. Persona prompts ("You are Sola, goddess of poetry")

- On objective tasks, personas in the system prompt **don't help on average**, sometimes hurt a little, and the
  best persona changes from question to question (162 personas, four model families).
  [Zheng et al., "When 'A Helpful Assistant' Is Not Really Helpful"](https://arxiv.org/abs/2311.10054)
- A persona is "a double-edged sword": it helps some reasoning questions and hurts others.
  [Kim et al., "Persona is a Double-edged Sword"](https://arxiv.org/html/2408.08631v1)
- What personas change **reliably is style**, not substance: in a strategy game, personas changed how the text
  sounded, not the decisions. [Persona-infused LLMs in a strategic game](https://arxiv.org/abs/2512.06867)
- Expert roles on open questions: small overall differences, but real shifts in behaviour; more depth, **less
  clarity**. [When does persona prompting actually help?](https://arxiv.org/abs/2605.29420)
- Personas measurably change theory-of-mind answers (how the model reads other minds), the part roleplay needs.
  [PHAnToM](https://arxiv.org/abs/2403.02246)

**What it means for us:** a narrator persona is a strong *style* lever. That's why it works for people who love
that voice, and why it can make every story sound like the narrator, not the characters. It isn't a quality
lever on its own. This matches the owner's experience; the test plan checks it on our models.

## 2. Thinking templates (fixed step-by-step "chain of thought")

- Step-by-step thinking can make models **worse** on tasks where thinking it through also makes people worse
  (intuitive, pattern-based tasks). Writing a scene leans that way more than maths does.
  [Liu et al., "Mind Your Step (by Step)"](https://arxiv.org/abs/2410.21333)
- In judging creative writing, chain-of-thought made model judges **less** accurate.
  [LitBench](https://arxiv.org/abs/2507.00769)
- "Thinking" model variants wrote creative text further from human writers than their non-thinking versions
  (lower uncertainty, more predictable). [LLMs show lower uncertainty in creative writing](https://arxiv.org/abs/2602.16162)
- No study was found that tests a forced thinking template on long creative replies directly. The test plan
  covers that gap.

**What it means for us:** with models that already think on their own (MiMo, Gemini), a preset's template is a
second plan on top of theirs. The evidence leans toward "it can hurt creative writing". The app's starters
already keep thinking light; worth checking each imported preset.

## 3. Many rules at once

- The more instructions, the fewer are followed **all together**, even when each one alone is followed well.
  [How many instructions can LLMs follow at once? (IFScale)](https://arxiv.org/abs/2507.11538) ·
  [When Instructions Multiply](https://arxiv.org/abs/2509.21051) · [EifBench](https://arxiv.org/abs/2506.08375)
- One benchmark: about 96% followed with one instruction, falling to 20–60% with twenty, mostly because rules
  **conflict with each other**, not because they're forgotten. [Instruction Stacking Collapse](https://arxiv.org/abs/2608.02639)
- Instructions buried in the **middle** of a long prompt are used less than those at the start or the end (a
  U-shaped curve). [Liu et al., "Lost in the Middle" (TACL 2024)](https://arxiv.org/abs/2307.03172)

**What it means for us:** a long rule list costs attention, and rules that pull against each other ("be vivid"
vs "be concise", "drive the plot" vs "never act for {{user}}") are what break. Fewer, clearer goals beat many
fences; the important ones belong at the start or the end. This supports the cookbook's direction
(`preset-instruction-cookbook.md`).

## 4. "Don't do X" instructions

- Telling a model to avoid a topic and talk about something else is a known failure mode ("the pink elephant
  problem"), solvable only with extra training. [Suppressing Pink Elephants with Direct Principle Feedback](https://arxiv.org/abs/2402.07896)
- The same effect shows in image models: "no pink elephant" makes pink elephants more likely.
  [Do not think about pink elephant! (CVPR 2024 workshop)](https://arxiv.org/abs/2404.15154)
- Anthropic's own prompting guide: say what to do instead of what not to do ("write in flowing paragraphs" rather
  than "don't use markdown"), and give the reason behind a rule.
  [Claude prompting best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)

**What it means for us:** banned-phrase lists can plant the phrase. The app already does this the better way
(free detectors after the reply, polish that rewrites flagged sentences, positive "habits" in prompts); presets
with long "NEVER write X" lists are worth rewording into what to do.

## 5. Sameness in AI fiction

- Models echo the same narrative elements across stories; post-training improves quality but narrows
  variety. [Modifying post-training for diverse creative writing](https://arxiv.org/abs/2503.17126)
- Output diversity has been **falling across model generations**, and models are converging on similar
  creative choices. [Are LLMs becoming similarly creative?](https://arxiv.org/abs/2608.19437)
- AI-written chains of stories are rated well but homogenised; human chains are more varied.
  [Creativity and diversity in human-AI collaboration](https://arxiv.org/abs/2610.37916)

**What it means for us:** "hollow" partly comes from the models themselves, whatever the preset. Fresh concrete
details (the app's texture library and fresh-details note) push against it; presets can't fix it alone.

## 6. Long stories and character consistency

- Long-story consistency errors cluster around **facts and time**, and in the **middle** of a story.
  [Lost in Stories (ConStory-Bench)](https://arxiv.org/abs/2603.05890)
- Single-turn roleplay benchmarks find big differences between models in staying in character.
  [RPEval](https://arxiv.org/abs/2505.13157)
- Keeping an explicit record of the story's state helps long stories stay consistent (one paper reports no
  marked drop up to 100k words with state tracking). Unverified beyond the abstract.
  [Scaling long-form story generation via narrative state tracking](https://www.researchgate.net/publication/415029552_Scaling_Long-Form_Story_Generation_via_Narrative_State_Tracking)

**What it means for us:** the app's trackers, story memory and summary are the right kind of help for long
stories; the preset's job is the writing, not the bookkeeping.

## 7. Using a model as the judge (for our test)

- Model judges favour a familiar **style** most of all; length matters less once quality is controlled; position
  bias is small. [Judging the Judges](https://arxiv.org/abs/2604.23178)
- When length isn't controlled, it dominates; an "equal" option and judging per criterion help.
  [Biases in LLM-as-a-judge for summaries](https://arxiv.org/abs/2611.37292)
- Judges tend to prefer their own family's writing. [MLLM-as-a-Judge model preference bias](https://arxiv.org/abs/2604.11589) ·
  [LLMs-as-Judges survey](https://arxiv.org/abs/2412.05579)

**What it means for us:** the test plan judges blind, per criterion, compares within the same length, and has
the owner blind-read a sample. The judge (a Claude model) never judges Claude's own replies without that check.

## Short answer to the owner's question

It isn't only taste. The evidence says: personas reliably change *style* (good if you love the narrator's voice,
hollow if you wanted the characters'), forced step-by-step thinking can hurt intuitive creative work, and long
rule lists fail together, especially rules that conflict. All three likely weigh more on long replies with
strong models. The planned test checks it on MiMo and Gemini.
