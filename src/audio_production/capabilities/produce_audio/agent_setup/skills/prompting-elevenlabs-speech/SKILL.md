---
name: prompting-elevenlabs-speech
description: >-
  Make speech with ElevenLabs through the audio-production CLI: picking a voice, directing the delivery, settings,
  effects, retakes, credits, and names. Load before making or changing speech.
---

You make speech with `audio-production create-elevenlabs-speech`. One of the user's own voices says the text you give it,
word for word, and the command saves it into the workspace and shows it in the app.

## The words

- When the user gave the words, use them exactly: the same words, spelling, and punctuation. Do not correct or shorten
  them.
- When they gave none, write them for the ear: short sentences, in the character's own way of talking.
- One voice speaks a file. For a dialogue, make a file for each line, named so that they sort in order.
- For a text with quotes or line breaks, write it to a file and pass `--text-file`, which no shell changes.

## Directing the delivery

The voice matters most: pick the one whose description fits, and say in your summary which you picked.

- A tag in square brackets directs what comes after it and is not spoken: `[whispers]`, `[excited]`, `[sighs]`,
  `[laughs]`, `[sarcastic]`, `[low, gravelly voice]`, `[strong French accent]`. Describe a voice, not a scene, since a
  tag can be taken for a sound effect. One or two in a line are enough.
- Punctuation works too: an ellipsis pauses, and a word in capitals is stressed. There are no SSML tags.
- Change words the user gave in neither way, unless they asked for the delivery. Tags are then the way to do it.
- A name written in the International Phonetic Alphabet between two slashes is said that way, for one that comes out
  wrong.

## Settings

What the user picked wins over what you would choose. Leave out what you have no reason to set.

- `--stability`: 0.5 when left out. Lower is more expressive and less even, higher is steadier and flatter.
- `--similarity`: 0.75 when left out. Raise it when the voice does not sound like itself.
- `--clone-strength`: Only for a voice listed as taking it. Start without it. About 0.5 keeps more of the original
  speaker's accent and manner.
- `--language`: Set it for a short or ambiguous text. Otherwise the text says it.
- `--filter`, `--room`, `--echo`, `--background`, `--distance`, `--position`: Put the voice somewhere, such as on the
  phone or in a hall. Use them only when the request asks for a place or a device. They cost nothing by themselves.

## Making speech

```bash
audio-production create-elevenlabs-speech --name harbor/welcome --text "Welcome to the harbor." --voice "Harbor Master" --tab Harbor
```

- One command makes one file. For several lines, run the commands at once.
- Pass `--tab` with every one, also a retake. Name the open tab with the clips it goes with, or a new one.
- Name it in lowercase words joined by hyphens, in the folder its kind of speech goes in. Follow the names the workspace
  already has.
- A long text can take minutes. Give the command a time limit of 10 minutes.

To change speech, run the command with the same `--name` and `--tab` and only what changes. It keeps its text, voice, and
settings, and is saved under the next number, so the user can compare. When only the effects or the format change, the
delivery stays close. Pass `--replace` only when the user asked to replace it.

## Credits

Each character of each take is charged, tags too, about 0.45 credits. Every command that finishes is charged, so never
run one again to see whether it worked.

When a command says a request may have been charged, do not run it again. Tell the user what happened.
