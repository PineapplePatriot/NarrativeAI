# Relationship events: draft for review

Draft 2026-12-03. Source of truth: `narrative/mainapp/data/relations/events.json` (this page is generated from it).

How to read it: an event is something that happened between two people, as the background model names it after a
reply (it must quote the line). The **feeler** is the one whose feelings move; **mutual** means both directions.
Effects are nudges on the feeler's axes toward the other; code caps them at ±2 per axis per reply. An event whose
**level** is above the pair's current stage counts half (harm always counts in full). **Weak** events count half
again (routine shouldn't build a bond fast).

Axes: 🌶️ E Eros (desire, attraction) · 🎲 L Ludus (playfulness, flirting) · 🤝 Ph Philia (friendship) · 🛠️ Pr Pragma (practical, committed bond) · 🏠 Sg Storge (familiar fondness) · 🕊️ Ag Agape (selfless love) · 😠 M Misos (hatred) · 🥊 Er Eris (strife, conflict) · ❄️ Ec Echthros (enmity) · 🪨 St Stasis (stagnation) · 🌫️ Ad Adiaphora (indifference) · 🐍 Pt Phthonos (envy, jealousy, possessiveness)

Things to review: missing events you'd expect, effects that feel wrong, levels too low or too high.


## Small warmth and friendship

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Laughed together | anyone | both | 🤝+1 🎲+1 🌫️-1 | – |  |
| Did them a small kindness | anyone | the one it happened to | 🤝+1 🏠+1 🌫️-1 | – |  |
| Helped with something practical | anyone | the one it happened to | 🛠️+1 🤝+1 | – |  |
| Shared a meal or a drink | anyone | both | 🏠+1 🤝+1 | – |  |
| Remembered something small about them | warm | the one it happened to | 🏠+1 🤝+1 🌫️-1 | – |  |
| Really listened to their problem | warm | the one it happened to | 🤝+1 🕊️+1 | – |  |
| Gave a gift that fit them | warm | the one it happened to | 🏠+1 🤝+1 | – |  |
| Complimented them sincerely | anyone | the one it happened to | 🤝+1 | – |  |
| Made or used an inside joke | warm | both | 🎲+1 🏠+1 | – |  |

## Reliability and commitment

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Kept a promise | anyone | the one it happened to | 🛠️+2 🪨-1 | – |  |
| Showed up when it mattered | warm | the one it happened to | 🛠️+2 🕊️+1 | – |  |
| Worked well together under pressure | anyone | both | 🛠️+1 🤝+1 | – |  |
| Made plans together for later | warm | both | 🛠️+1 🪨-1 | – |  |
| Defended them in front of others | warm | the one it happened to | 🤝+2 🛠️+1 ❄️-1 | – |  |
| Chose them over someone else | close | the one it happened to | 🛠️+2 🕊️+1 🐍-1 | – |  |
| Gave something up for them | close | the one it happened to | 🕊️+2 🛠️+1 | – |  |
| Trusted them with something important | warm | the one it happened to | 🛠️+1 🤝+1 | – |  |

## Play and flirting

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Teased them, playfully | anyone | the one it happened to | 🎲+1 | – |  |
| Traded quick banter | anyone | both | 🎲+1 🥊+1 | – |  |
| Flirted | warm | the one it happened to | 🎲+1 🌶️+1 | – |  |
| Played or competed for fun | anyone | both | 🎲+1 🥊+1 | – |  |

## Attraction and intimacy

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Caught themselves noticing them | anyone | the one it happened to | 🌶️+1 | – |  |
| A touch that lasted a moment too long | warm | both | 🌶️+1 🎲+1 | – |  |
| First kiss | close | both | 🌶️+2 🎲+1 | door +1 |  |
| Kissed | close | both | 🌶️+1 | – |  |
| Were physically intimate | intimate | both | 🌶️+2 | – | Physical intimacy isn't a relationship: it moves Eros, not Pragma or Agape. |
| Stayed the night (and the morning after) | intimate | both | 🏠+1 🌶️+1 | – |  |
| Confessed feelings | close | the one it happened to | 🕊️+1 | door +1 | Moves the one who confessed. The other reacts by their own matrix, never matched automatically. |
| Was turned down (harm) | warm | the one it happened to | 🌶️-1 🥊+1 🐍+1 | – |  |

## Familiarity and care

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Ordinary time together (routine) (weak) | anyone | both | 🏠+1 | – |  |
| Remembered shared history together | warm | both | 🏠+1 🤝+1 | – |  |
| Comforted them in a bad moment | warm | the one it happened to | 🕊️+1 🏠+1 | – |  |
| Looked after them (ill, hurt, drunk) | warm | the one it happened to | 🕊️+2 🏠+1 | – |  |
| Saw them at their worst and stayed | close | the one it happened to | 🕊️+1 🛠️+1 | door +1 |  |

## Conflict and harm

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Argued (harm) | anyone | both | 🥊+2 🤝-1 | – |  |
| Was insulted by them (harm) | anyone | the one it happened to | 🥊+1 ❄️+1 🤝-1 | – |  |
| Was humiliated by them in public (harm) | anyone | the one it happened to | 😠+2 ❄️+1 🤝-2 | debt on |  |
| Was mocked cruelly (harm) | anyone | the one it happened to | ❄️+2 🎲-1 | – |  |
| They broke a promise (harm) | anyone | the one it happened to | 🛠️-2 🪨+1 | debt on |  |
| Caught them lying (harm) | anyone | the one it happened to | 🛠️-1 🤝-1 ❄️+1 | Values strains |  |
| Was betrayed by them (harm) | anyone | the one it happened to | ❄️+2 😠+2 🛠️-2 🕊️-1 | Values strains, debt on |  |
| Was threatened by them (harm) | anyone | the one it happened to | ❄️+2 😠+1 | – |  |
| Was physically hurt by them (harm) | anyone | the one it happened to | 😠+2 ❄️+2 🤝-2 | debt on |  |
| Was left alone by them when it mattered (harm) | warm | the one it happened to | 🛠️-2 🕊️-1 ❄️+1 | debt on |  |
| They took the credit (harm) | anyone | the one it happened to | 🥊+1 🐍+1 | – |  |
| Was sabotaged by them (harm) | anyone | the one it happened to | ❄️+2 🥊+1 | debt on |  |
| They hurt someone they love (harm) | anyone | the one it happened to | 😠+2 ❄️+1 | – |  |
| Told them a hard truth to their face | warm | the one it happened to | 🥊+1 🛠️+1 | – |  |

## Jealousy and envy

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Saw them close with someone else | warm | the one it happened to | 🐍+1 🌶️+1 | – | Only moves someone already drawn to them (Eros or Storge above 8); otherwise nothing. |
| They got what this one wanted | anyone | the one it happened to | 🐍+2 🥊+1 | – |  |
| Acted possessive over them | warm | the one it happened to | 🐍+1 | – |  |
| Was outshone by them | anyone | the one it happened to | 🐍+1 🥊+1 | – |  |

## Drift and indifference

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Nothing new between them for a while (weak) | anyone | both | 🪨+1 | – |  |
| They forgot or didn't notice them (harm) | anyone | the one it happened to | 🌫️+1 🏠-1 | – |  |
| Was neglected by them (harm) | warm | the one it happened to | 🌫️+1 🛠️-1 | – |  |
| A long time apart (weak) | anyone | both | 🌫️+1 | – | Usually set by the app from story time, not by the model. |

## Repair

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| They apologized sincerely | anyone | the one it happened to | 🥊-1 ❄️-1 | – | One apology doesn't wipe it out: it eases strife and enmity a step, and pays no debt on its own. |
| They made it right | anyone | the one it happened to | ❄️-1 😠-1 🛠️+1 | debt paid |  |
| Forgave them | warm | the one it happened to | ❄️-2 🕊️+1 | debt paid |  |
| Talked it out and made up | warm | both | 🥊-1 🤝+1 | – |  |

## Opening up (the dam)

| Event | Level | Who | Effects | Dam | Note |
|---|---|---|---|---|---|
| Showed them something vulnerable | warm | the one it happened to | 🤝+1 | door +1, State cracks |  |
| Trusted them with a secret | close | the one it happened to | 🛠️+1 🤝+1 | door +1, Social cracks |  |
| Found they share something that matters | anyone | both | 🤝+1 | Compatibility cracks |  |
| Clashed over what's right | anyone | both | 🥊+1 | Values strains |  |
| Seen together by people whose opinion matters | warm | both | – | Social cracks |  |
| Now owes them something (a debt, a favour) | anyone | the one it happened to | 🛠️+1 | debt on |  |
| A debt between them was paid | anyone | the one it happened to | 🛠️+1 | debt paid |  |

67 events.
