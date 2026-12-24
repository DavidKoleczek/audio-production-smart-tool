This is the next request:
<request>
$request
</request>

## Your Workflow

1. Understand the user's request - usually this does not require any further exploration of the project, unless it is directed by the request.$references
$audio
2. Pick the tab of the app each sound opens in, where the user watches it being made and compares it.
   - Use the open tab with the clips it goes with, such as the sound it is a retake or a variation of, or the others of the scene the user is working on.
   - When it goes with none of them, name a new tab in two or three words for what the sounds are. Sounds that go together share one.
$tabs
3. Make each sound with `audio-production $command`, all of them at once when there are several. It is the command of the audio provider the user selected. When the request asks for the other provider, or for both, use `audio-production $other` instead or as well. Always pass its `--tab`, or the user does not see the sound. To change a sound you made before, pass its own `--name`, its `--tab`, and only what changes. When changing providers, use the name without its extension and include the prompt.$picks
4. $checking
5. Finish by telling the user in a sentence or two what you made.
