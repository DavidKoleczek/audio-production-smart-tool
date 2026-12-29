import type { APIRoute } from "astro";
import {
  AMPLIFIER_SMART_TOOLS_URL,
  DOCS_URL,
  RELEASES_URL,
  REPO_URL,
  SEO_DESCRIPTION,
  SITE_NAME,
  absoluteUrl,
} from "../lib/site";

export const GET: APIRoute = ({ site }) => {
  const siteUrl = absoluteUrl("", site);
  const docsBase = `${REPO_URL}/blob/main/docs`;

  const body = `# ${SITE_NAME}

> ${SEO_DESCRIPTION}

Audio Production is an open-source (MIT) [Amplifier Smart Tool](${AMPLIFIER_SMART_TOOLS_URL}) that combines AI sound effect generation, directed text-to-speech, computer and microphone recording, speech-to-text transcription, and waveform comparison inside a project's \`.audio-production/\` workspace.

- Website: ${siteUrl}
- Repository: ${REPO_URL}
- Documentation index: ${DOCS_URL}
- Latest releases (including Windows installer): ${RELEASES_URL}

## Core capabilities

- **Sound effects (multi-provider with built-in skills)**: Generate and refine sound effects via ElevenLabs Sound v3 or ChatGPT Sound. Bundled provider-specific skills help coding agents pick the right provider and format prompts for each model.
- **Text-to-speech workspace**: Write and voice scripts with your own ElevenLabs voices, inline delivery tags (such as \`[measured]\`, \`[short pause]\`, \`[long pause]\`, \`[softly]\`), voice stability/similarity controls, and acoustic effects.
- **Interactive app for comparison and feedback**: Play waveforms side by side in tabs, draft and edit prompts directly, iterate through chat, and keep audio consistent across a project. Runs in a browser (\`audio-production app\`), inline inside MCP App hosts (\`audio-production mcp\`), or as a Windows tray desktop app.
- **Recording**: Capture computer playback (Windows and Linux, including per-program tracks on Windows) or a microphone directly into \`.audio-production/\`.
- **Speech to text**: Transcribe audio or video files with word-level timestamps via CLI or Python library.
- **Workspace management**: Import, organize into folders, inspect waveforms, and keep sound records alongside project files so prompt and provider provenance stay reproducible.

## Interfaces

- **Coding agents**: Agent Skill (\`npx skills add DavidKoleczek/audio-production-smart-tool\`) plus MCP App server (\`audio-production mcp\`) for Claude Code, Codex, and other MCP App hosts.
- **Windows desktop app**: Standalone installer (\`AudioProductionSetup.exe\`) bundling the CLI, Agent Skill, tray icon, automatic updates, and global recording hotkeys.
- **CLI**: \`audio-production\` (\`app\`, \`mcp\`, \`produce-audio\`, \`create-elevenlabs-sfx\`, \`create-elevenlabs-speech\`, \`record-audio\`, \`speech-to-text\`, \`import-audio\`).
- **Python library**: \`audio_production.lib\` exposes every capability programmatically except \`mcp\`.

## Installation

Windows desktop app (recommended on Windows):

- Download \`AudioProductionSetup.exe\` from ${RELEASES_URL}

Agent Skill and CLI (Windows, macOS, Linux):

\`\`\`bash
npx skills add DavidKoleczek/audio-production-smart-tool
uv tool install "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
\`\`\`

Python library:

\`\`\`bash
uv add "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
\`\`\`

## Documentation

- [Documentation index](${docsBase}/01-index.md): All guides, feature pages, and references.
- [Vision](${docsBase}/00-vision.md): Goals and design principles.
- [Getting started](${docsBase}/02-getting-started.md): Install, provider setup, and first sound.
- [Producing audio](${docsBase}/features/produce-audio.md): Agent-driven sound effects, speech, drafts, chats, and references.
- [Sound effects](${docsBase}/features/sound-effects.md): ElevenLabs and ChatGPT Sound generation, retakes, and credits.
- [Speech](${docsBase}/features/speech.md): Text-to-speech with ElevenLabs voices, delivery tags, and effects.
- [Recording](${docsBase}/features/recording.md): Computer audio, microphones, and per-program Windows tracks.
- [Speech to text](${docsBase}/features/speech-to-text.md): Audio and video transcription with word-level timestamps.
- [App](${docsBase}/features/app.md): Browser and MCP App UI, waveform playback, and shortcuts.
- [Providers](${docsBase}/features/providers.md): Codex and Claude agent providers and audio provider setup.
- [CLI overview](${docsBase}/04-cli.md): Commands, flags, and exit codes.
- [Library overview](${docsBase}/03-library.md): Python \`audio_production.lib\` API reference.
- [MCP App reference](${docsBase}/05-mcp-app.md): MCP server tools and resources.
- [Windows app](${docsBase}/07-windows-app.md): Desktop installer, tray icon, and global hotkeys.

## Common questions

- **Which audio providers are supported?** ElevenLabs (sound effects via MCP sign-in without an API key; text-to-speech and speech-to-text with an ElevenLabs API key) and ChatGPT Sound (via Codex signed in with ChatGPT and the Sound plugin enabled).
- **Which agent providers are supported?** OpenAI Codex SDK (\`codex\`) and Claude Agent SDK (\`claude\`).
- **Can I use it without AI accounts or API keys?** Yes. Recording computer/microphone audio, waveform playback, importing, and organizing project audio work locally with bundled ffmpeg and require no AI provider or audio account.
- **Which platforms are supported?** Windows, macOS, and Linux for the CLI, Python library, browser app, and MCP App. The standalone tray app installer and per-program computer audio capture are Windows-specific; computer playback recording also supports Linux.
- **What is the license?** MIT License (free and open source).
`;

  return new Response(body, {
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
    },
  });
};
