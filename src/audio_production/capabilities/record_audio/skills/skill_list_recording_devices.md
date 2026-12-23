`list-recording-devices` lists the microphones and other audio inputs connected to this computer, which `record-audio`
takes as `--device`.

```bash
audio-production list-recording-devices
```

```python
from audio_production.lib import list_recording_devices

devices = list_recording_devices()
```

## Arguments

- `--json` (library: the `RecordingDevices` returned): the list as JSON instead of text, with the id of each device and
  the id of the default in `default`.

## Result

One line for each device, with the one the system uses when none is picked marked.

```
- Headset Microphone (USB Audio) (default)
- Microphone (Yeti)
```
