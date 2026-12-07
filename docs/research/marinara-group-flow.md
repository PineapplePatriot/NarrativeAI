# Screen group chats: what Marinara does differently (and what to change)

Source: Marinara Engine (github.com/Pasta-Devs/Marinara-Engine), read December 2026. It is AGPL-3.0, so this is
ideas only: no code copied.

## Why our group chats feel awkward today

1. **Replies are written before the wait, not after it.** `generate_reply` writes the whole turn (every character's
   bubbles) in one go and saves it. The page then plays the bubbles back with fake typing time. Anything you send
   during that playback can't change them: the next reply only starts after the last bubble shows. That's the
   "characters piling up pre-fired messages".
2. **"Left on read" is pre-written too.** When the app decides a character ignores you, it writes the reply right
   away and hides it until `deliver_at`. Meanwhile, `generate_turn` answers anything new with "later", so the
   reply that finally arrives never reacts to what you sent while you were being ignored, and you can't break
   through ("hard to interrupt ignoring").
3. **One call voices everyone, every time.** Every character tends to answer every message, so groups pile up.

## What Marinara does

- **Wait first, write after.** The delay for a busy or away character happens *before* the model call. When the
  wait ends, it reloads the chat and writes the reply from what's there now, so messages sent during the wait
  are answered. If the person is "busy in a scene" when the wait ends, it says they're unavailable instead.
- **Statuses drive the wait:** online (no wait), away (1-3 min by default), busy (2-5 min, 3x for check-ins),
  offline (never writes first). An @mention shortens the wait.
- **Two group modes:** *Grouped* (default: one call voices everyone) and *Individual* (one call per speaker).
  Individual has a response order: Sequential, **Smart** (a tiny hidden call picks who has a reason to answer,
  usually one; the one who just spoke waits if someone else has a reason), or Manual (@mention).
- **Smart order queues, it doesn't pre-write.** If several should answer, only the first one replies right away.
  The rest wait in line and are written only when triggered (a button, or sending an empty message).
- **One reply at a time per chat.** While one is being written, Send becomes Stop, and stopping keeps what's
  already in.

## Proposed changes for Screen (for the user to approve)

1. **Wait, then write (the core fix).** "Left on read" and busy delays save a *pending reply*: who, and when
   it's due. Nothing is written yet. When it's due, the reply is written from the chat as it is then, so
   it answers everything sent meanwhile. Sending again while someone is ignoring you can (sometimes, depending
   on the character) cut the wait short, like a real "are you ignoring me??".
2. **Play out bubbles one speaker at a time, and let the user cut in.** The model call still writes the turn,
   but the page shows one speaker's bubbles, then checks: if the user sent something in the meantime, the
   remaining speakers' bubbles are dropped (deleted on the server) and a new turn starts that sees the user's
   message. That's a "they saw your message and stopped typing" moment.
3. **Who answers: a smart pick per message.** Before writing, a tiny cheap call (or a free rule: @mention, name
   said, who was addressed, who spoke last) picks one to two characters with a reason to answer. Others stay
   quiet, and the one who just spoke waits if someone else has a reason. Lively mode keeps today's
   free-for-all.
4. **Optional queue.** If the pick names more than two, the extras go in a short queue shown as "Mara is
   typing…" that the user can let play out, or interrupt by sending.

Order of work: 1 → 2 → 3 (4 only if 3 still feels crowded). Each step is testable alone.

## Status (December 2026)

- **1 done.** A late reply is saved as "when and why" only; it's written when due (by the open page, or the
  background poll when the page is closed). Each new message while waiting has a 35% chance (more if it asks,
  insists or says their name) to bring it within 15-40 seconds. Also fixed: a message sent while a reply was being
  written used to be overwritten by that reply's save.
- **2 done.** Sending while bubbles play out (or while the reply is still being written) stops the typing; the
  unshown bubbles are deleted and a new turn answers you. Applies to one-on-one chats too.
- **3 done, the free version** (no extra model call): whoever you name or reply to; "guys"/"everyone" gets two;
  otherwise mostly the one you were talking with (65%). Whether one more member answers *them* is left to the
  reply itself (only when it concerns them, they'd disagree, or it's an opening they'd take): at most one, two
  bubbles at most. Bubbles from anyone else are dropped. Lively mode unchanged.
- **4 not started**: only if groups still feel crowded.
