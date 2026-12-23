# Workspaces

Every capability that reads, creates, or organizes audio operates in a workspace: the top-level directory of a user's project.

## Directory layout

Audio Production keeps all project audio in `.audio-production/` at the workspace root, and keeps tool state and metadata in `.audio-production/.agents/`.

```text
<workspace>/
  .audio-production/
    theme.wav
    footsteps/
      gravel.wav
    .agents/
      .gitignore
      app/
      moves.json
      sfx/
      tracks/
```

- Passing a path to `.audio-production` itself resolves to its parent workspace.
- When `workspace` is omitted, CLI commands and library functions default to the current working directory. The browser app defaults to the last opened workspace that still exists.
- A workspace path that is not a directory fails with reason `no-such-workspace`.
- A workspace with no `.audio-production/` directory yet lists as empty. Opening or listing a workspace writes nothing in it.
- `.agents/` is created the first time the tool stores state or metadata. It writes a `.gitignore` that ignores everything inside `.agents/` except `sfx/records/`, so sound provenance records can be committed with the project.

See [Storage](../06-storage.md) for every file stored inside `.agents/` and in user config and state directories.

## Audio file names and formats

An audio file is identified by its path inside `.audio-production/` using forward slashes, such as `footsteps/gravel.wav`.

- Supported extensions: `.wav`, `.mp3`, `.flac`, `.ogg`, `.oga`, `.opus`, `.m4a`, `.aac`, `.aiff`, `.aif`, and `.wma`.
- Hidden files and folders (names starting with `.`) are excluded from listings.
- Audio files placed directly into `.audio-production/` outside the tool are listed and playable like any other.
- Case is ignored when looking up a file by name; results return the file's actual casing on disk.

## Decoding

Audio decoding and waveform extraction use ffmpeg bundled through `imageio-ffmpeg`, so no separate ffmpeg installation is required. It is a GPL build invoked as a separate process.
