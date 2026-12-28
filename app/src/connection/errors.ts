/** A failure from the server, with which one it was when the library named it. */
export class AppError extends Error {
  readonly reason: string | null;

  constructor(message: string, reason: string | null = null) {
    super(message);
    this.reason = reason;
  }
}

/**
 * The library's message names commands and arguments for an agent, so each failure it names is worded here for the
 * person, in the app's terms. One without a wording here shows the library's message.
 */
function worded(error: AppError): string | null {
  switch (error.reason) {
    case "no-such-workspace":
      return "That folder isn't there anymore, or isn't a folder. Pick another workspace.";
    case "no-workspace":
      return "Pick a workspace first: your project's top-level folder.";
    case "workspace-changed":
      return "The app had switched to another workspace, so that wasn't done. Try it again here.";
    case "no-such-audio":
      return "That file is no longer there. It may have been moved or deleted outside the app.";
    case "in-use":
      return "Another program has it open. Close it there, then try again.";
    case "being-recorded":
      return "It is being recorded. Stop the recording first.";
    case "no-such-folder":
      return "That folder is no longer there. It may have been moved or deleted outside the app.";
    case "missing-folder":
      return "That folder can't be read. If it moved, unpin it and add it from where it is now.";
    case "no-such-file":
      return "A file is no longer there. It may have been moved or deleted outside the app.";
    case "not-offered":
      return "The app can't open that file anymore. Take it off, and choose it again.";
    case "not-audio":
      return "It has no audio the app can read.";
    case "too-large":
      return "It is too large to drop here. Use the Import button instead.";
    case "dialog-open":
      return "A window asking for something is already open. It may be behind another window.";
    case "bad-key":
      return "That is not an API key. Copy it again and paste it whole.";
    case "no-api-key":
      return "No ElevenLabs API key is set. Add one in Settings to use speech.";
    case "no-such-voice":
      return "That voice isn't in your ElevenLabs voices anymore. Pick another voice.";
    case "provider-busy":
      return "ElevenLabs is busy right now. Try again in a moment.";
    case "no-credential-store":
      return "This computer has no credential store to keep the key in. Set ELEVENLABS_API_KEY in the environment the app is started in instead.";
    case "already-running":
      return "The agent of this chat is still working. Send it a message, stop it, or start a new chat.";
    case "not-running":
      return "That agent has already finished.";
    case "no-such-session":
      return "This chat's session is no longer there. Start a new chat.";
    case "no-such-device":
      return "That microphone isn't connected. Connect it, or pick another in Settings.";
    case "no-microphone":
      return "No microphone is connected. Connect one, then record again.";
    case "no-such-track":
      return "What that program played is no longer there. It is kept in the workspace's .audio-production/.agents/tracks folder.";
    case "not-recording":
      return "That recording has already stopped.";
    case "unreachable":
      return "Audio Production is not running. Start it again, then try again.";
    case "bad-arguments":
      return "The app and its server don't match. Reload the app and try again.";
    default:
      return null;
  }
}

/** What went wrong, for the person. */
export function describe(cause: unknown): string {
  if (cause instanceof AppError) {
    return worded(cause) ?? cause.message;
  }
  return cause instanceof Error ? cause.message : String(cause);
}
