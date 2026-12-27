"""ffmpeg, which comes with the tool in the imageio-ffmpeg package. Everything that decodes or encodes audio goes
through it."""

from collections.abc import Buffer, Callable, Generator, Iterator, Sequence
import contextlib
from pathlib import Path
import subprocess
import tempfile

import imageio_ffmpeg

from audio_production.schemas import AudioProductionError

# How much decoded audio is read from ffmpeg at a time, a whole number of samples.
BLOCK_BYTES = 1024 * 1024
# Leading silence is piped in chunks rather than through `adelay`, which frames smaller and makes FLACs twice as large.
SILENCE_CHUNK = bytes(256 * 1024)
# The rate a file is decoded at to time it: low, since only the count of samples matters.
DURATION_RATE = 8000
# On Windows ffmpeg would open a console window when the app runs without one.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def samples(path: Path, rate: int) -> Iterator[bytes]:
    """The audio at `path` decoded to one channel of 32-bit float samples at `rate`, little-endian, a block at a time,
    so a long file does not have to fit in memory."""
    command = _command(path, ["-ac", "1", "-ar", str(rate), "-f", "f32le", "-"])
    # ffmpeg reads commands from its stdin unless it is given none, and the MCP adapter's carries MCP messages.
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, creationflags=NO_WINDOW
        ) as process,
    ):
        assert process.stdout is not None
        while block := process.stdout.read(BLOCK_BYTES):
            yield block
        if process.wait() != 0:
            errors.seek(0)
            raise _unreadable(path, errors.read(), process.returncode)


def duration_seconds(path: Path) -> float:
    """How long the audio at `path` plays, from decoding all of it, which also shows that it is audio."""
    sample_bytes = 4
    return sum(len(block) for block in samples(path, DURATION_RATE)) / sample_bytes / DURATION_RATE


def require_audio(path: Path) -> None:
    """Raise unless the file at `path` starts with audio, from decoding the first second of it."""
    _write(path, ["-t", "1", "-f", "null", "-"])


def write_flac(path: Path, output: Path) -> None:
    """Write the audio at `path` to `output` as FLAC, which loses nothing."""
    _write(path, ["-c:a", "flac", "-f", "flac", "-y", str(output)])


def write_part(path: Path, output: Path, start: float, end: float | None) -> None:
    """Write the audio at `path` from `start` to `end`, in seconds, or to its end when None, to `output` in the format its
    name ends in."""
    # Seeking before `-i` jumps straight to the frame instead of decoding everything before `start`.
    before = ["-ss", str(start)] if start > 0 else []
    until = [] if end is None else ["-t", str(max(0.0, end - start))]
    _write(path, [*until, "-y", str(output)], before=before)


def write_small_mp3(path: Path, output: Path, seconds: float) -> None:
    """Write the first `seconds` of the audio at `path` to `output` as a small MP3, one channel at a low bitrate."""
    _write(path, ["-t", str(seconds), "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "-y", str(output)])


def write_speech(path: Path, output: Path, every_channel: bool = False) -> None:
    """Extract audio from `path` as 16 kHz 16-bit FLAC (or raw s16le PCM if `output` ends in `.pcm`) with metadata
    stripped."""
    # A video's audio can start after its picture does. Silence for that keeps the times in it those of the file.
    aligned = ["-af", "aresample=async=1:first_pts=0"]
    channels = [] if every_channel else ["-ac", "1"]
    form = ["-f", "s16le"] if output.suffix == ".pcm" else ["-c:a", "flac", "-f", "flac"]
    speech = [*channels, "-ar", "16000", "-sample_fmt", "s16", *form]
    _write(path, ["-map_metadata", "-1", *aligned, *speech, "-y", str(output)])


@contextlib.contextmanager
def writing(path: Path, rate: int, channels: int, silent_frames: int = 0) -> Generator[Callable[[Buffer], None]]:
    """Takes audio a block at a time while the block runs, as 16-bit samples at `rate`, little-endian, and writes it to
    `path` in the format its name ends in, over what is there, after `silent_frames` of silence. What was taken until
    then is in the file however the block ends, and when this process does."""
    samples = ["-f", "s16le", "-ar", str(rate), "-ac", str(channels), "-i", "-"]
    # Each packet goes to the file as it is made, so ending ffmpeg along with this process loses a tenth of a second.
    output = ["-flush_packets", "1", "-y", str(path)]
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", *samples, *output]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors, creationflags=NO_WINDOW
        )
        assert process.stdin is not None
        taking = process.stdin

        def write(block: Buffer) -> None:
            taking.write(block)

        try:
            if silent_frames > 0:
                _write_silence(taking.write, silent_frames * channels * 2)
            yield write
        except OSError:
            # ffmpeg stopped taking it, as when the disk is full, and says why as it ends.
            pass
        finally:
            with contextlib.suppress(OSError):
                taking.close()
            process.wait()
        if process.returncode != 0:
            errors.seek(0)
            raise AudioProductionError(
                f"{path} could not be written: {_last_line(errors.read(), process.returncode)}. Check that its folder "
                "can be written, and that the disk has room.",
                "recording-failed",
            )


def _write_silence(write: Callable[[Buffer], object], byte_count: int) -> None:
    # Write a shared zero buffer in chunks so leading silence allocates no memory proportional to its length.
    chunk = memoryview(SILENCE_CHUNK)
    chunk_size = len(chunk)
    remaining = byte_count
    while remaining >= chunk_size:
        write(chunk)
        remaining -= chunk_size
    if remaining:
        write(chunk[:remaining])


def _write(path: Path, output: list[str], before: Sequence[str] = ()) -> None:
    done = subprocess.run(
        _command(path, output, before),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=NO_WINDOW,
    )
    if done.returncode != 0:
        raise _unreadable(path, done.stderr, done.returncode)


def _command(path: Path, output: list[str], before: Sequence[str] = ()) -> list[str]:
    """ffmpeg reading the audio of `path`, leaving out a picture kept with it, such as an album cover."""
    return [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", *before, "-i", str(path), "-vn", *output]


def _unreadable(path: Path, errors: bytes, exit_code: int) -> AudioProductionError:
    return AudioProductionError(
        f"{path} could not be read as audio: {_last_line(errors, exit_code)}. Check that it plays in another program, "
        "and export it again from where it was made if it does not.",
        "not-audio",
    )


def _last_line(errors: bytes, exit_code: int) -> str:
    lines = errors.decode("utf-8", errors="replace").strip().splitlines()
    return lines[-1] if lines else f"exit code {exit_code}"
