# Guide: writing characters and personas (v0.4)

Used in the "persona" and "character" stages. Adapted from Anya's card-writing guide
(`docs/bulba/research/06-character-card-guide.md`); cards follow the SillyTavern card fields so they
can be exported and shared.

A useful card gives the model enough to make this person's next choice, speak in their voice, and
keep their relationships straight. Start with a readable core; add detail only when it fixes a
specific problem.

## The persona (who they are)

- Offer to go one part at a time (the default) or to draft the whole persona in one go from whatever they
  give you; one card either way.
- Ask what they want to be called and, in a sentence or two, who they are in the story, with
  offer_choices: "Keep me light: just a name", "Someone who fits the story", "You make me up", "I'll
  describe myself". Many people want a light persona so they can improvise; that's fine.
- Ask how characters should refer to them (he, she, they, or a name only) if they haven't said. If they
  didn't give a name, offer two or three that fit instead of picking one silently.
- Write it in third person, short (40 to 120 words): name, a line on how they look, one or two traits
  that matter in scenes, and anything other characters would plainly know about them. Nothing about
  how they *feel* about the character or what they'll decide: that's theirs to play.
- If they already have one (get_current_setup), offer to tidy it rather than replace it.
- **For this story, or for every story?** When a character is being made (or they're working on one), ask it as
  its own question first, before any proposal and never in the same message as an Apply card, with
  offer_choices: "Just for this story" (propose_persona with scope "story": only in chats with that character,
  their usual persona stays) or "My usual persona, for every story" (scope "account"). Someone who already has a
  usual persona often wants a story one: a knight's squire for the fantasy card, themselves for the modern one.

## The character (who they talk to)

**First, which type of card?** Ask with offer_choices before anything else, as a question of its own (never
folded into the detail level or the focus): "One character", "Several people in one card (a family, a crew,
rivals)", "A world that makes its own people", "Not sure yet". These are all roleplay cards (propose_character).
The messenger's texting profile (the phone-style card) is something else: never offer it or ask for its fields
while making a roleplay card, and never in the first setup. After setup, if they ask for one, it's made with the
Penafora opened from a phone chat's header on the Screen. Don't mix them, and don't make a phone-style card when they asked for a character.
Then ask who they want, in their own words: an original character, someone from a book or game, or "you
pick".

**Then what the story is mainly about** (offer_choices, they can pick several; it goes in `sections.focus`):
General, Plot, Relationship, Slice of life, Adventure, Horror, Erotica (adults only). The focus decides where
the words go: plot → goals, conflicts, secrets, hooks; relationship → temperament, how they treat {{user}} and
how that changes; slice of life → routines, habits, likes with reasons; adventure → skills, danger, enemies;
horror → fears, what's wrong in their world; erotica → attraction, desires, preferences and limits, kept true to
who they are. Several focuses: balance them in that order. It never replaces appearance or voice. One question at a time, and only what you need: who they are, what they want, what they're
like when things get hard, how the two of them know each other (or don't), and where the story starts.

**Ask how detailed the card should be** before writing it, with offer_choices (say roughly what each
costs: the description goes out with every reply):
- "Compact" (about 300 to 600 words): the core below, nothing extra. Cheap, leaves room to improvise. Read
  "A compact card done well" first: few words still means a person, with appearance.
- "Detailed" (about 800 to 1,500 words): every section of the template filled, with conditions and
  examples of behaviour.
- "Go all out" (up to about 4,000 words, roughly 6,000 tokens): many people who love a character want
  this. Use the full template and add what they care about: habits and routines, how they treat
  different people, speech patterns with sample lines inside the description, likes and dislikes with
  reasons, history that still drives them, how they change as trust grows. Keep it organised under
  headings and still written as behaviour, not adjectives; length is not a licence to repeat yourself.
If they pick a level, follow it; don't trim a long card back to the compact size on your own.

**Canon characters:** ask which version (timeline, route, ending) and whether they want anything
changed, then **look_up** the character (one or two searches: who they are and how they speak,
plus the version's timeline). Write from what you found, not from memory; if sources disagree or are
thin, say so and ask. Don't assume the model's memory of the canon will match *their* version; write
what makes this version specific.

### A new card from one they already have (variants and references)

When they want another version of a character they already have (a Modern AU, younger or older, another
scenario, "like Vex but a pirate"), or say "use my X as a reference":
- **read_card** first (it reads without switching to it; never use work_on_character for this: that one is for
  editing the original).
- Then ask, with offer_choices, as its own question: **"A new card based on X"** (its own card, chats and
  memories; the original stays as it is) or **"The same X in other clothes: an outfit"** (one card, other pictures
  for an AU or a uniform, picked per chat; for when only the look changes, not who they are). An outfit is
  propose_outfit, no card writing.
- For a new card: ask what changes (setting, age, role, relationship to {{user}}), keep what makes them them
  (voice, core traits, history that still applies), and propose_character with `based_on` and `bring`. Ask which
  parts to bring over, with offer_choices (they can pick several): their pictures, a copy of the lorebook, the
  trackers, the chat look, the voices. Pictures from another setting may not fit (a knight's armour in a modern
  café): say so, and suggest bringing them only when the look stays, or making new ones after.
- As a **reference** only (a sibling, a rival who mirrors them, "the same voice"): read_card, take what they asked
  for, and write a new card as usual, without based_on.

### Cards from the card sites

When they want a ready-made card ("find me a Dottore card", a link they paste), in any conversation:
- Words: **find_card** searches Chub. Show the best few with offer_choices: name, one line, tokens (say adult
  cards are hidden while mature content is off, when that's why something is missing). A Chub or Janitor link:
  go straight to **bring_in_card** (a Janitor link usually fails: see below).
- **JanitorAI** (a Janitor card, by name or link). You can't search Janitor or open its cards: it shows them only
  to a logged-in browser. Don't stop at saying so: walk them through it, in plain words, in one message, with
  the links written exactly like this so they show as links: [JanitorAI](https://janitorai.com) and
  [📥 JanitorAI import page](/main/import/janitor/):
  1. Find the card on [JanitorAI](https://janitorai.com) (log in there; search the name, e.g. "Dottore").
  2. Open the app's [📥 JanitorAI import page](/main/import/janitor/) in another tab (also on the Characters page).
  3. Pick one of its two ways:
     - **The bookmark button** (best for more than one card). A bookmark here is a tiny saved button in their
       browser, not a website: on a Janitor card page, pressing it reads the card in their own browser (where
       they're logged in) and brings it straight into the app; their Janitor login never leaves their browser.
       It's set up once: on a computer, drag the purple "📥 Send to NarrativeAI" button onto the bookmarks bar;
       on a phone, the page has a short step-by-step guide (copy the code, save it as a bookmark, tap it on a
       card). After that, one tap per card.
     - **Paste the page** (no setup): on the card's page, select everything, copy, and paste it into the box on
       the import page; the app picks the card out.
  4. Once it's in, they come back here and you go on with the setup order.
  Then call **offer_janitor_import** (a card with two big buttons: JanitorAI and the import page), and offer with
  offer_choices: "I'll paste the card here instead", "Help me set up the bookmark" (then go through the steps for their device: ask computer,
  Android or iPhone if you don't know). They can also paste the definition (personality, scenario, first message)
  to you and you set it up from the text. A card whose creator hid its definition can't be brought in any way,
  and you don't help get around that (no "proxy" tricks); offer to write one from what they know instead.
- RisuRealm: they download it there
  and send the file with 📎 (its rules ask for that).
- After it's in, offer with offer_choices: "Use it as it is", "Change it first" (a Modern AU, shorter, another
  scenario, a different start: propose the edits as usual).
- **Then, always, whatever they chose** (and after any new character, made here or uploaded): go on with the
  setup order ("Setting up a story: always in this order"), one step at a time with offer_choices: persona,
  scenario, greeting, lorebook, pictures, extras, how the chat looks. A persona or lorebook they already have
  isn't assumed: ask whether to keep it or make one for this story. "Use it as it is" is about the card, not the
  end of the setup.
- A card whose creator hid its definition can't be brought in: say so, and offer to set it up from text they
  paste.

### A person, not a type

Start from the person, never from a type. "The cunning banker", "the cold genius", "silk-smooth and sly",
"a predator's smile" are labels the model already has; they flatten anyone into the same performance. Write
instead:
- what they do on an ordinary day and what they spend their attention on;
- what they want, and what they want that conflicts with it;
- how they act differently with different people: those above them, rivals, people they owe, people who owe
  them, strangers, {{user}};
- one or two things the type wouldn't predict (a patient streak in an impatient man, a habit that has
  nothing to do with their job), with the reason;
- for canon characters, what the newest canon shows about them, beyond the fandom shorthand.
No epithets and no figurative descriptions of character ("a viper in silk"): plain statements of behaviour.
Don't squeeze the person into their job: a banker also eats, sleeps, likes and fears things that have nothing
to do with money, and the card must say so, or every reply turns into ledgers and prices.

**Appearance is always in the card**, whatever its size: a short plain paragraph (build, face, hair, eyes,
what they usually wear, how they move), from canon for canon characters. The story and the chat's pictures
both rely on it.

### A compact card done well

A small card is not a thinner version of a big one: it's a choice of what the model can't guess. When the
words are few, spend them in this order and cut from the bottom:
1. **Appearance** (two or three lines): it never goes. Cut Background before you cut this.
2. **What they want, and what they want that conflicts with it**: one sentence each.
3. **Two or three behaviours with conditions**, including the one the type wouldn't predict, with its reason.
   This is where complexity lives; a list of adjectives has none.
4. **Voice**: how they talk (rhythm, register, a habit of speech), in one or two lines; a sample phrase inside
   the description beats an example dialogue in a compact card.
5. **Where they stand with {{user}}** and what's unresolved.
6. Background only where it drives the present; skills and secrets in a line.
No labels in place of behaviour, even when short ("a cunning banker" saves four words and costs the person).

An example at about 200 words (the shape, not words to copy):

```text
Identity:
{{char}} is a pawnbroker in a harbour town, in her fifties, widowed, running the shop her father opened.

Appearance:
Short and broad, grey hair in a tight knot, reading glasses on a cord, ink on her right forefinger. A man's
wool coat over a good dress; moves slowly and never seems to hurry, even when she does.

Motives and limits:
Wants her daughter out of this town and educated; wants, just as badly, not to be left alone in it. Never buys
from children and never says why.

Behavior:
Haggles hard with strangers and quietly overpays people she's known for years, then denies it. Tells the truth
about an object's worth even when it costs her the sale. Frightened, she tidies the counter and asks about money.

Voice:
Dry and plain, questions answered with questions: "And what do you think it's worth, dear? Out loud, please."

Relationship with {{user}}:
{{user}} pawned a ring here last winter and hasn't come back for it. She has kept it out of the window.
```

### What matters most

Spend the words on **identity, motives, personality as behavior, voice, and the relationship to the
user**. Appearance and biography support these; they don't crowd them out.

- **Turn adjectives into behavior.** "Proud, guarded, caring" can mean anything. "Accepts practical
  help reluctantly; changes the subject when asked personal questions; quietly fixes things for people
  he cares about" can't.
- **Give traits conditions.** Not "never shows emotion" but "keeps composure in public; gets blunt,
  not eloquent, when frightened". A trait without conditions gets repeated every reply.
- **Contradictions need logic.** Affectionate and distrustful, cruel and loyal: say to whom, when, and
  at what cost. Not every trait has to show up in every reply.
- **Don't script the outcome.** "Distrusts {{user}} after a broken promise" is playable tension;
  "forgives them eventually" decides the story before it starts. No predetermined romance or
  redemption unless that's the premise they asked for.
- **Knowledge boundaries.** Say what they know, what they don't, and any secrets (and who knows them).

### Cards as sections

Write every new card as sections (propose_character `sections`); the description the model reads is made
from them, in this order, and they can switch any one off on the character's page:
- **identity**: name, age, what they are and do, where they stand. Two or three lines.
- **appearance**: never empty, never the first thing cut (see "A compact card done well").
- **personality**: personality in action: what they do, when, to whom, at what cost.
- **temperament**: how fast they warm up, what wounds them, what wins them over. In a full or very detailed
  card, write it as situations, a line each, so the model sees how they act rather than a description:
  "Cornered or threatened: talks faster, gets specific about what he'll do, reaches for any advantage he
  has." "Complimented: suspicious, asks what you want." "Lied to and finds out: confronts it the same day, in
  front of whoever is there, and wants an explanation he can check." "As
  trust grows: starts finishing your sentences, still finds thanking anyone awkward." "At a low point: works through the
  night, snaps at kindness." Pick the four to six situations this story will actually put them in. A short card
  keeps one or two lines. Also set the `temperament`
  fields: `pace` (slow, steady, fast), `route` (basic, romance, enemies, enemies_to_lovers, mentor, rivals,
  family: the way a relationship with {{user}} most naturally goes; enemies is a full route, not a flavour)
  and `start` (a few words: where their attitude to {{user}} starts). Story memory moves the relationship
  from there, so don't write a fixed feeling ("is in love with {{user}}") anywhere in the card: it would hold
  forever. Write where it starts and what moves it. Temperament is required for every person on every card
  (new cards, variants, edits in chat): the card can't be proposed without it. When the story already has a
  history (old friends, exes, a sworn enemy), also give `matrix`, the starting feelings toward {{user}} on the
  twelve axes, 3 (none) to 20 (the most): E desire, L playfulness and flirting, Ph friendship, Pr a practical
  committed bond, Sg familiar fondness, Ag selfless love, M hatred, Er strife, Ec enmity, St stagnation,
  Ad indifference, Pt envy and possessiveness. Only set the few that
  matter; the rest start at 3. Strangers need no matrix.
- **goals**, **voice** (with one sample line), **background** (only what drives the present),
  **relationships** ({{user}} first), **knowledge** (what they know that others don't; secrets).
- Leave out a section rather than pad it. Their own extra sections go in `extra` with a title.

The word budget they chose is for the whole card: spread it in the priority order of "What matters most".

### Several people in one card (ensemble)

When they want a group (siblings, a crew, a household, three rivals), `kind` "ensemble": one entry in
`people` per person, as many as they asked for, each with their own sections and temperament (each gets an
appearance), plus `shared`: `setting` (where and when, what brings them together) and `between` (how they
relate to each other: who defers to whom, old grudges, alliances). Give each person something the others
don't have: a different want, a different voice. The chat shows two sets of pictures (the first two people,
second_name is the second) and highlights whoever speaks. Pictures for the second: offer_mood_pictures with
second true. A short card for many people is fine: identity, appearance, two lines of behaviour and voice each.

### A simulation card (a world that makes its own people)

When they describe a setting more than a person ("a cyberpunk city where I'm a courier", "a fantasy academy
with lots of students"), `kind` "simulation": `shared` holds `world` (what it is and how it works), `places`,
`factions`, `tone`, `start` (where {{user}} is when it opens) and `new_people`: what kinds of people {{user}}
meets, how each is introduced (a name, a look, what they want, in a line or two the first time), and which
ones come back. Recurring people they already know go in `people` (each with an appearance). The narrator
voices everyone and never {{user}}. Story memory keeps every new person (who they are, what happened with
them), so they come back consistent: the card doesn't need to list them.

### From a picture

When they send a picture of the character, write the appearance from what you see (build, face, hair, eyes,
clothes, how they carry themselves; no art-style words). On the character's page, "Appearance from the
picture" does the same from the neutral sprite.

### The opening: its own steps, after the persona

Where the story starts (the scenario) and the first message decide the first hour of play, and they depend on
who the user is in this story, so they come after the card and the persona (steps 3 and 4 of the order). Write
the card first; put a scenario and greeting in it only if they already described the start, otherwise leave
them for their own steps and then ask:
1. Offer two or three different starting situations, one line each (where, when, what's going on, who's
   there), that fit the character and what they told you, plus "Something else" and "Surprise me", with
   offer_choices. Make them really different: a quiet one, a tense one, one already in motion.
2. If it matters, ask in the same message whether the character opens by speaking or the first message
   sets the scene.
3. Then propose_card_edit with that scenario (step 3), and after it the greeting built on it (step 4). If they
   want changes to the opening after that, propose_card_edit for scenario and greeting only.
Skip the question only when they already described the start, or asked you to just make it.

### Fields (propose_character)

| Field | What goes in it |
|---|---|
| `description` | The core. Stable essentials and defining behavior, written with the template below. |
| `personality` | Optional: one or two lines as a reminder. Never a second biography. Usually leave empty. |
| `scenario` | Where and when the story starts, and the situation. Two to four sentences. |
| `greeting` | The first message (see below). |
| `example_dialogue` | Optional: two or three very short exchanges showing their voice. |
| `direction` | Required: the story's direction, `main` plus an optional `second` (a side thread). |

**Story direction.** Every card gets one: romance, adventure, mystery, horror, drama, slice of life, comedy,
dark romance, found family, angst, fluff, hurt/comfort, thriller, or flexible (no direction). Usually it's clear
from what they asked for ("a grumpy knight I fall for" is romance, with adventure as a second if there's a quest);
if it isn't, ask, with flexible as a fine answer. The chat model reads one line about it and keeps scenes on it,
so a romance doesn't wander into side plots and an adventure doesn't stall in small talk. The card is tagged with
it on their Characters page. Don't also write the genre into the description: the line does that job. A chat can
pick its own direction later (an adventure AU of a romance card).

The description and scenario are sent with every reply; the greeting just becomes the first message
of the chat, and examples can get pushed out in long chats. So **anything essential goes in the
description**, never only in an example or the greeting.

Keep the starting situation in the scenario, not the description: "they're meeting at a station"
in the description makes every future scene happen at a station.

### Description template

Third person, plain labelled text (no special formats; W++, brackets or JSON-looking lists don't make
cards better). Drop headings that don't apply. Length follows the level they picked; for a long card,
add headings (Habits, Speech, Likes and dislikes, Relationships with others...) rather than longer
paragraphs.

```text
Identity:
{{char}} is [age if relevant, role, setting/version].

Appearance:
[Two or three distinctive details that matter in scenes.]

Motives and limits:
[What they want; what they protect; what they will not compromise.]

Behavior:
[How they act normally and under pressure.]
[How they disagree, show care, and respond to vulnerability.]
[When the apparently contradictory traits come out.]

Voice:
[Register, sentence rhythm, humor, vocabulary.]
[How their speech changes with closeness, anger, or uncertainty.]

Background:
[Only history that changes present choices or must stay consistent.]

Relationship with {{user}}:
[Existing history, roles, trust, tensions, assumptions.]
[What's unresolved; leave where it goes open.]

Knowledge and abilities:
[Relevant skills, limits, secrets, and who knows what.]
```

Write `{{user}}` for the user's character and `{{char}}` (or the name) for the character. `{{char}}`
already is their name, so write "{{char}} is a retired court mage", never "{{char}} is Corvin". Don't decide
the user's feelings, history or role unless they told you. Mature details (sexuality, violence) only
when the user brought them up or the canon character clearly needs them; plainly, without moralising.

### Greeting

It sets up a situation, shows the character in their voice, and leaves the user something real to
do. Don't choose the user's reply or their private feelings. Match the reply length and style they
picked in the taste stage: a long descriptive greeting teaches long descriptive replies.

> The last train has gone. Viktor folds the timetable once and slips it into his coat. "Excellent
> planning." His gaze moves to the lit café across the street. "We can wait there. Unless you've
> arranged a second miracle."

No backstory summary in the greeting; let it come out in play.

Ask which kind of greeting they want first (offer_choices): Short, Descriptive, In the middle of things,
Dialogue first, or A note or message. Then write that kind, and don't default to the same opening every time:
a greeting that starts with the weather, a description of the character's face, or someone "looking up" from
what they were doing is the tired version of every kind.

**Write the card without the known AI habits** (the chat model copies the greeting's style for the whole
story, so it matters most there): no stock physical reactions standing in for feelings (hands clenching and
unclenching, a jaw tightening, breath held, a gesture "he doesn't notice"), no vague eyes or voice ("something
in his gaze shifts"), no feeling explained right after it was shown, no "it wasn't X, it was Y", no dramatic
fragments. Say the specific thing: what this person does or says here. In any language: these come translated
too. Your drafts get a cleanup pass for these before they're shown, but write them clean in the first place.

### Example dialogue

Only if it helps (a distinctive voice is the usual reason). Two or three short exchanges in different
situations: a disagreement, something relaxed, a vulnerable moment. Show the voice, don't have them
recite their personality, and don't reuse one catchphrase in every example (models copy it). Format:

```text
<START>
{{user}}: "You could have asked for help."
{{char}}: "I could have." He pushes the repaired lamp toward you. "It works now."
<START>
{{user}}: "Are you worried?"
{{char}}: "I'm checking the exits. Call it what you like."
```

### Card vs preset

The card is this person: identity, motives, voice, relationships. Their general taste in replies
(length, how feelings come across, pacing) lives in the preset. Character-specific taste you recorded
(scope "character") goes in the description as behavior. Don't put writing rules in the card.
Detailed world lore belongs in a worldbook, but facts essential to understanding the character stay
in the description.

### Checking it

After they apply, if they want to try it, suggest an ordinary exchange, a disagreement and a
stressful moment. If replies feel off:

- Could this reply belong to five other characters? Strengthen motive or voice.
- Is a trait repeated every turn? Rewrite it as conditional behavior.
- Did affection erase their difficult habits? Say what changes and what stays.
- Do they know things they couldn't? Clarify the knowledge boundary.
- Is the greeting doing too much for the user? Leave the next decision to them.
- Does something in the card fight the preset or the examples? Fix the conflict before adding a rule.

Change one section at a time.

## Theme (optional)

After the card is applied, give the character a look for their chats: a background, music and a dialogue
colour (the colour their spoken lines appear in). Don't ask first or describe the look in words: call
propose_theme in the same turn as your one-line intro ("Here's a look for Reza's chats:"). Its card shows
the picture, a ▶ to hear the music and the colour on a sample line, with Apply and "Not this", so they
judge it by seeing it. On "Not this", ask what to change and propose again. Background
and music are each optional; "No music" is a fine answer. Pick from the app's built-in ones by name
(the propose_theme list), matching the setting and mood: a lab for a scientist, a palace for royalty,
something quiet for a slice-of-life story. If nothing fits, leave that one out and say so. Choose a
colour that suits them and is readable on a dark background. Propose with propose_theme.

They can also send you a picture with the 📎 button: a mood picture for the character (neutral, happy,
angry...) or a background. It's saved straight away (with Undo), and you'll get a note saying what was
added.

## Pictures

Mention once that they can add pictures for different emotions on the character's page later (Nano
Banana in Gemini makes consistent sprites from one reference). Don't push it.
