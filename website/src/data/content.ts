import type { ClipKey } from "../lib/clips";

/**
 * All editable website copy in one place.
 * Edit text here and save; `pnpm --dir site/website dev` reloads automatically.
 */
export const CONTENT = {
  site: {
    name: "Audio Production",
    // Each item renders on its own line in the hero and joins with spaces for meta description.
    taglineLines: [
      "Make sound effects and speech, record audio, and manage your project's audio in one workspace.",    ],
    parentLabel: "Amplifier Smart Tool",
    nav: {
      docs: "Docs",
      github: "GitHub",
    },
  },

  seo: {
    title: "Audio Production - Sound effects, speech, and recording workspace",
    description:
      "Make sound effects and speech, record audio, and manage your project's audio in one workspace. Works with coding agents, CLI, Python, MCP Apps, and Windows.",
    ogImageAlt:
      "Audio Production workspace preview showing interactive audio waveforms, ElevenLabs and ChatGPT Sound takes, and a text-to-speech transcript with delivery tags.",
  },

  hero: {
    install: {
      windowsTab: "Windows",
      agentTab: "Agent",
      agentTabNote: "(Other Platforms)",
      windowsLead: "Install the app from",
      windowsLinkLabel: "GitHub",
      agentPrefix: "Go to",
      agentSuffix: "and install it.",
    },
  },

  providersBand: {
    title: "Built-in expertise",
    lead: "Bundles ElevenLabs and ChatGPT Sound specific skills, so your agent chooses the right tool and formats prompts for how each model works best.",
    pairs: [
      {
        id: "airlock-open",
        title: "Airlock open",
        eleven: {
          clip: "providers/airlock-elevenlabs" as ClipKey,
          folder: "compare",
          filename: "airlock-open.mp3",
          badge: "ElevenLabs",
          prompt:
            "Twin small pneumatic airlock panels glide apart immediately, one crisp magnetic latch clack at 0.93s with a short defined bass pulse, silvery pressure hiss disperses, natural decay to silence by 2.5s, bright polished minimal one-shot clear on small speakers, no music, voice or background",
          meta: ["Eleven Text to Sound v3", "2.5 s", "Influence 0.3"],
        },
        chatgpt: {
          clip: "providers/airlock-chatgpt" as ClipKey,
          folder: "compare",
          filename: "airlock-open.wav",
          badge: "ChatGPT Sound",
          prompt:
            "Close isolated one-shot. From 0s: Two sleek pneumatic airlock panels slide apart with increasing speed. One crisp accent at exactly 0.93s: magnetic latch clack with a tight bass pulse, then a short silvery pressure release disperses. Natural decay to silence by 2.5s. Bright, polished, minimal, clear on small speakers. No music, voice or background.",
          meta: ["ChatGPT Sound", "2.5 s", "Timed sequence"],
        },
      },
      {
        id: "tape-reel",
        title: "Tape reel lock",
        eleven: {
          clip: "providers/reel-elevenlabs" as ClipKey,
          folder: "compare",
          filename: "tape-reel.mp3",
          badge: "ElevenLabs",
          prompt:
            "Tape reel accelerates instantly, articulate spool flutter rising into a bright tape zip, one dry close metal transport lock click at 0.93s with a short tight bass bloom, lean low mids, natural decay to silence by 2.5s, bright polished minimal one-shot clear on small speakers, no music, voice or background",
          meta: ["Eleven Text to Sound v3", "2.5 s", "Influence 0.3"],
        },
        chatgpt: {
          clip: "providers/reel-chatgpt" as ClipKey,
          folder: "compare",
          filename: "tape-reel.wav",
          badge: "ChatGPT Sound",
          prompt:
            "Close isolated one-shot. From 0s: Tape reel accelerates upward with articulate spool flutter and a bright tape zip, lean low mids. One crisp accent at exactly 0.93s: dry metal transport locking click with a tight bass bloom. Natural decay to silence by 2.5s. Bright, polished, minimal, clear on small speakers. No music, voice or background.",
          meta: ["ChatGPT Sound", "2.5 s", "Timed sequence"],
        },
      },
      {
        id: "console-switch",
        title: "Console switch",
        eleven: {
          clip: "providers/console-elevenlabs" as ClipKey,
          folder: "compare",
          filename: "console-switch.mp3",
          badge: "ElevenLabs",
          prompt:
            "Close recording desk fader glides immediately over fine notches into one solid mechanical pushbutton click at 0.93s with a tight bass pulse and brief warm analog circuit resonance, natural decay to silence by 2.5s, bright polished minimal one-shot clear on small speakers, no music, voice or background",
          meta: ["Eleven Text to Sound v3", "2.5 s", "Influence 0.3"],
        },
        chatgpt: {
          clip: "providers/console-chatgpt" as ClipKey,
          folder: "compare",
          filename: "console-switch.wav",
          badge: "ChatGPT Sound",
          prompt:
            "Close isolated one-shot. From 0s: Recording console fader glides faster across fine tactile notches. One crisp accent at exactly 0.93s: solid illuminated mechanical key press with a tight bass pulse and compact analog circuit resonance. Natural decay to silence by 2.5s. Bright, polished, minimal, clear on small speakers. No music, voice or background.",
          meta: ["ChatGPT Sound", "2.5 s", "Timed sequence"],
        },
      },
    ],
  },

  appBand: {
    title: "App for quick feedback and options",
    lead: "Compare takes side by side, ask for changes, or make them yourself. Runs in your browser, inline as an MCP App, or from the Windows tray.",
    tabs: {
      clips: "Airlock",
      drafts: "Draft form",
    },
    playSequenceLabel: "Play sequence",
    sequenceClipIds: ["airlock-hatch-2", "airlock-seal"] as const,
    tracks: [
      {
        clip: "airlock/hatch-slide" as ClipKey,
        clipId: "airlock-hatch-1",
        folder: "airlock",
        filename: "hatch-slide.mp3",
        badge: "Take 1",
        badgeTone: "default" as const,
        prompt:
          "Heavy steel airlock hatch sliding shut on motorized rails, a low hydraulic hum slowing into a single deep metallic thud with a brief frame rattle, close in a small metal chamber.",
        meta: ["Eleven Text to Sound v3", "2.2 s"],
      },
      {
        clip: "airlock/hatch-slide-2" as ClipKey,
        clipId: "airlock-hatch-2",
        folder: "airlock",
        filename: "hatch-slide-2.mp3",
        badge: "Refined",
        badgeTone: "accent" as const,
        prompt:
          "Massive steel airlock hatch glides smoothly shut with a quiet steady motor hum, stops abruptly with one powerful deep bass-heavy THUD that resonates through the frame, then after a beat a crisp metallic lock click.",
        meta: ["Eleven Text to Sound v3", "2.2 s", "Influence 0.3"],
      },
      {
        clip: "airlock/pressure-seal" as ClipKey,
        clipId: "airlock-seal",
        folder: "airlock",
        filename: "pressure-seal.mp3",
        badge: "Paired",
        badgeTone: "default" as const,
        prompt:
          "Pneumatic airlock gasket inflating tight, a quick, soft hiss that narrows and cuts off with a soft rubbery snap, close-mic.",
        meta: ["Eleven Text to Sound v3", "1.1 s"],
      },
    ],
    drafts: [
      {
        kind: "Sound effect",
        badge: "Draft",
        name: "airlock/hatch-slide",
        prompt:
          "Heavy steel airlock hatch sliding shut on motorized rails, a low hydraulic hum slowing into a single deep metallic thud with a brief frame rattle, close in a small metal chamber.",
        model: "Eleven Text to Sound v3",
        duration: "2.2",
        showLoop: true,
        takes: 1,
      },
      {
        kind: "Sound effect",
        badge: "Draft",
        name: "airlock/pressure-seal",
        prompt:
          "Pneumatic airlock gasket inflating tight, a quick, soft hiss that narrows and cuts off with a soft rubbery snap, close-mic.",
        model: "Eleven Text to Sound v3",
        duration: "1.1",
        showLoop: false,
        takes: 1,
      },
    ],
  },

  speechBand: {
    title: "Text to speech workspace",
    lead: "Create and voice scripts, inline delivery tags, and effects in the same workspace.",
    clip: "speech/station-broadcast" as ClipKey,
    folder: "speech",
    filename: "station-broadcast.mp3",
    transcriptLabel: "Transcript",
    tagsLabel: "Delivery tags",
    // Bracketed delivery tags like [measured] are highlighted automatically.
    transcript:
      "[measured] My fellow citizens, [short pause] today we celebrate the arrival of the first permanent residents of Orbital Station. [long pause] [softly] Humanity has a second home.",
    settings: {
      voice: "Presidential 2",
      stabilityLabel: "Creative - robust",
      stabilityValue: "0.5",
      stabilityPercent: 50,
      similarityLabel: "Low - high",
      similarityValue: "0.75",
      similarityPercent: 75,
      format: "MP3",
    },
  },
} as const;
