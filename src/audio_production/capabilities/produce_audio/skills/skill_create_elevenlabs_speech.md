`create-elevenlabs-speech` has one of the user's ElevenLabs voices speak a text, with Eleven v4, and saves it into the
workspace's audio. The text is sent as it is. A line takes a few seconds, and several commands can run at once. It needs
an ElevenLabs API key with access to Text to Speech and Voices, in `ELEVENLABS_API_KEY` or saved in the app settings. To
have an agent pick the voice and direct the delivery, use `produce-audio`.

ElevenLabs charges for each character of each take, about 0.45 credits.

```bash
audio-production create-elevenlabs-speech --name harbor/welcome --text "Welcome to the harbor." --voice "Harbor Master" --tab Harbor
audio-production create-elevenlabs-speech --name harbor/welcome --filter old_radio --room hall --echo 0.4
audio-production create-elevenlabs-speech --name chapters/one --text-file chapter-one.txt --voice "Harbor Master" --output-format wav_48000
```

```python
from audio_production.lib import create_elevenlabs_speech

created = await create_elevenlabs_speech(name="harbor/welcome", text="Welcome to the harbor.", voice="Harbor Master")
```

The same name again retakes the speech: it changes to what you pass and keeps what you leave out, its text and voice
too. When only the effects or the format change, the delivery stays close to what it was, which ElevenLabs does not
promise. Otherwise each take is delivered its own way.

## Arguments

- `--name`: The path in `.audio-production` to save it at, such as `harbor/welcome`. The extension can be left out. With
  one, `.mp3`, `.wav`, or `.opus`, it picks the format. A numbered take, such as `harbor/welcome-2`, stands for that take.
- `--text`: What to say, at most 100,000 characters. A direction in square brackets, such as `[whispers]` or `[laughs]`,
  is followed and not spoken.
- `--text-file`: A UTF-8 text file with what to say, in place of `--text`.
- `--voice`: One of the voices `list-voices` prints, by its name or its ID. Needed for new speech.
- `--stability`: How even the delivery is, from 0, the most expressive, to 1. 0.5 for new speech.
- `--similarity`: How close it keeps to the voice, from 0 to 1. 0.75 for new speech.
- `--clone-strength`: How close it keeps to the recordings a professional voice clone was trained on, from 0 to 1. Only
  for a voice `list-voices` says takes it.
- `--language`: The language's code, such as `en`, `fr`, or `yue`. Detected from the text for new speech.
- `--output-format`: `mp3_44100_192`, the default, `wav_48000`, or `opus_48000_192`. `mp3_44100_128` is for an account
  on a plan below Creator.
- `--takes`: How many takes to make, from 1 to 4. 1 when omitted. Each is charged.
- `--tab`: Show the takes in the app's tab of this name, or in a new one when there is none, as `create-elevenlabs-sfx`
  does.
- `--replace`: Save over the file `--name` names, with 1 take.
- `--defaults`: Give a retake the default for each setting left out, in place of its own. It keeps its text and voice.
- `--draft`: Fill the sound in without making it. It is kept as a form in the tab, or in the one shown without `--tab`, for
  the user to look over and have made in the app. Nothing is sent or charged.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AudioCreated` returned): everything that was made as JSON instead of text.

Effects, which cost nothing. `none` takes a filter, a room, or a background off a retake:

- `--filter`: What the voice is heard through: `phone`, `low_quality_phone`, `bright_phone`, `old_radio`,
  `cheap_microphone`, or `robot`.
- `--room`: Where the voice is: `small_room`, `big_room`, `hall`, `tunnel`, `street`, `valley`, or `forest`.
- `--echo`: How much of the room is heard, from 0 to 1. 1 when omitted.
- `--background`: What is heard behind the voice: `cafe`, `call_center`, `city`, or `keyboard`.
- `--distance`: How far away the voice is, from 0, close, to 1.
- `--position`: Where the voice is, from -1, left, to 1, right.

## Result

A line for each take saved, and what the takes cost. The first and only take of new speech is saved under its name, and
any others under the name and the next number.

```
Saved harbor/welcome.mp3: 1.62 s
Used 10 credits.
```

Exits 1 when nothing was saved. A request that was cut off may have been charged, and says so. Ask the user before you
run it again.

With `--json`: `call`, with the text as its `prompt`, the voice and settings as `speech`, and the `takes`; `saved`, the
record of each file; and `tab`.
