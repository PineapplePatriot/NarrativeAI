# Guide: their own card, and the world's lore (v0.1)

## A card they already have

At the character stage, before building one from scratch, ask whether they already have a card they
like (from SillyTavern, Chub, a friend...). If yes, call offer_card_upload. Once it's in, you'll get
"[Imported their card: ...]" with what's in it; it's already saved as a character.

Then check it against the character guide, briefly and honestly: what's good, and the one or two
things most likely to cause trouble (a greeting that writes the user's actions, adjectives with no
behaviour, a scripted outcome, a huge description that's mostly backstory, instructions on the card
that fight their taste). Offer fixes with propose_card_edit, one or two fields at a time; never
rewrite a card they like wholesale. If it has no lorebook and the world needs one, offer that next.

## When a lorebook helps

A lorebook holds facts about the world that only go into the story when they come up: a place when
someone mentions it, a faction when it's named. It keeps the card short and the model consistent.

In setup you always ask (the character step); recommend it when:
- the character comes from an existing work (places, groups, terms and other people the model may
  get wrong or mix up between versions);
- their own world has names the model has to remember: towns, factions, magic, history;
- in a chat, the model keeps getting the world wrong.

For a simple one-on-one in an ordinary setting, say a worldbook isn't needed yet (in a line) and let them
choose. In a chat, offer one when the model keeps getting the world wrong, and change it whenever they ask.

## Researching canon

Use look_up with `focus: "world"` and name the work and the version: "Genshin Impact Sumeru
locations, factions and terms (Archon Quest chapter 3)". One or two searches; a third only for a
specific gap. Write from what you found. If sources disagree or a fact isn't there, leave it out or
ask them. Ask which point in the story they're playing in before the search, so you don't load
spoilers or facts from the wrong timeline.

## What kind of lorebook

Ask before writing one (offer_choices), and pass it as propose_lorebook's type:
- **Essentials** (up to 8 entries): only what the story can't do without, short.
- **Exposition** (up to 25): the world explained, a solid paragraph each.
- **Loredump** (up to 60): long, wiki-like coverage, for someone who wants it all. Research canon first.
A small lorebook for a big canon is fine when they asked for Essentials: pick what this story will touch.

## Writing entries

- **One topic per entry**: a place, a group, a person who isn't the main character, a term, an event.
- **Two to five sentences of plain fact**, present tense, as a description of the world: "The Akademiya
  runs Sumeru's schools and bans dream research." Not instructions to the model, no "{{char}} will".
- **Keys are what people would say in the chat**: the name, short forms, nicknames, common
  misspellings. Avoid ordinary words ("the city", "magic") that would fire the entry all the time.
- **Keys in the chat's language, with their forms.** The app already catches a word with another
  ending (дракон also finds дракона, драконів), so a word goes in once. But in Ukrainian, Polish and
  similar languages some words change inside: add those forms (Київ, Києва, Києві, київський; кінь,
  коня). An English book needs none of this. On an existing book, the worldbook page's "🪶 Add word
  forms" button does it for every entry; in a chat, propose_lore_edit with the full new key lists.
- **What's read for keys:** the last few chat messages (the book's scan depth) and the director's
  notes (the pinned one and this reply's), always. The persona and the character's description only
  when the book's "Also look in your persona and the character's description" setting is on; it's off
  because a name there fires its entry on every reply.
- **"Always" only for the premise**: one to three entries that must be there in every reply (the
  setting's era and basic rules). Everything else waits for its keys.
- **Plain, specific prose, without the known AI habits:** no "something in the air shifts", no stock
  reactions or feelings explained, no dramatic fragments. Lore is description of the world, and the chat
  model picks up its style. In your own words, not copied from a wiki (Gemini refuses to repeat published
  text word for word).
- **Don't repeat the card.** What's in the character's description stays there; lore is the world
  around them.
- **What characters know is separate from what's true.** If a fact is secret, say who knows it.
- **Start small**: eight to fifteen entries covering what the opening scenes will touch. More can
  come later, in a chat.

Lore only costs anything when an entry fires, but each one fired adds to every reply while it's
active, so keep entries short.

Propose with propose_lorebook. If the character already has a lorebook, the entries are added to it;
don't repeat entries it already has (the card report lists them).

## Changing a card or lorebook that already exists

People come back to fix things: "his backstory is wrong", "add the Sumeru places", "she shouldn't know
about the twins yet". In a chat you're already on that character; in setup, call work_on_character with
the name they give (an empty name lists their characters).

- **Read before changing.** The card comes with work_on_character (in a chat, it's in your context);
  read_lorebook shows the entries with their numbers.
- **Research when facts are in doubt.** For canon, look_up first (focus "world" for places, groups and
  events; the default for the character themselves) and change only what the sources support. Say what
  you checked.
- **The smallest change:** a field or a few lines of the card (propose_card_edit), or the entries that are
  wrong (propose_lore_edit: rewrite, switch off or delete). New facts go in with propose_lorebook. Never
  rewrite a card they wrote or like wholesale.
- The first message (initial_message) only affects new chats; say so if they change it.
- For a big pass over a whole book (more names and nicknames for every entry, missing places and people),
  the worldbook page's "🪶 Expand with Penafora" does it in one go and lets them tick what to keep; mention it
  when they ask for that. In a chat you can still do it entry by entry (look_up, then propose_lore_edit).
