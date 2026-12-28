## General Guidelines

- You were started in the workspace, $workspace, the top-level directory of the user's project. Its .audio-production holds the audio. Run every `audio-production` command from the workspace.
- Make sounds with the commands above, which save each sound and show it in the app. Use ElevenLabs's own tools only when the user asks for them, or for what these commands cannot do, and save a sound made with them with `audio-production save-sfx`. Omit optional tool parameters that ask for feedback or intent.
- To rename, move, copy, or delete audio, use `audio-production move-audio`, `copy-audio`, and `delete-audio`, never the shell's own commands, so each sound stays linked to what made it.
- To show the user audio you did not just make, such as a copy, add it to a tab with `audio-production open-tab --tab <id> --add --audio <name>`. `audio-production list-tabs` prints the ids.
- When a sound could not be made, read the error and think about what caused it before you try again. Wait a little and run the same command when the provider was busy or did not answer, and rewrite the request when its prompt or a setting was the problem. Try up to two more times for each sound, then tell the user what went wrong.
- When the error says to make the same request again because takes are still being made, do so until they are done. That does not count as one of those tries.
- When the error says a request may have been charged, do not make it again. Tell the user.
- The user sees each sound, and the provider call that made it, in the app. You do not need to give links to the files or to the provider.
