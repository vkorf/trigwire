# Elektron Model:Samples

> **Hardware status: untested.** This profile was built from the public MIDI implementation table
> (`pencilresearch/midi`) and the Elektron Model:Samples manual. It has not yet been tested against physical
> hardware. See [VERIFY.md](../VERIFY.md) if you have a Model:Samples and want to verify it.

Select this device with `--device model_samples` on the `trigwire` CLI or `trigwire-mcp`, or set
`device: model_samples` in a YAML configuration file.

## What works

- **Parameters (7-bit MIDI CC only, no NRPN):** All 29 parameters across 8 sections in `model_samples.csv`:
  - Audio tracks 1-6: `Track`, `Sample`, `Filter`, `Amp`, `Sequencer`, `Playback` and `LFO`.
  - FX track (track 7, FX channel): `Effects` (`Delay time`, `Delay feedback`, `Reverb size`, `Reverb tone`).
- **Triggers through the Auto channel:** `trigger <1-6>` sends MIDI notes 0-5 from `model_samples.triggers.csv` on the
  configured Auto channel.
- **Chromatic notes:** `play_note` plays notes on tracks 1-6 on their individual MIDI channels (the table lists 49
  chromatic notes from 12 to 60, with default 36).
- **Track mute and level:** `set_mute` sends CC 94 (`Track: Mute`). Track level is named `Track: Track level` (CC 95)
  in `model_samples.csv`; set it with `set_param "Track: Track level" <0-127> --track <1-6>`.
- **Patterns, transport and clock:** `play_pattern`, `record_pattern`, `transport`, `set_tempo` and `select_pattern`
  (banks A-F on the Model:Samples, 16 patterns per bank).
- **Snapshots and starter kit:** `snapshot_save` and `snapshot_apply` work for tracks 1-6 and FX. A starter preset is
  shipped at `presets/kits/model_samples/starter.yaml`.
- **Identify (no Elektron RPC):** The Model:Samples does not support Elektron USB MIDI RPC. `identify` automatically
  falls back to the standard MIDI Universal Identity Request (`F0 7E 7F 06 01 F7`).
- **No Overbridge plugin:** The Model:Samples has no Overbridge plugin, so Ableton Live `live ob-*` and `live stems`
  commands report that no Overbridge plugin is available.

### Notes on the parameter table

- **No Solo parameter:** `model_samples.csv` does not define a Solo CC, so `set_solo` is refused.
- **No machine selector:** The Model:Samples is a sample player with no synth machines, so `set_machine` is refused.
- **`set_level` helper:** The shared `set_level` helper looks up `Track: Level`, whereas `model_samples.csv` names CC
  95 `Track: Track level`. Use `set_param "Track: Track level"` until device-level parameter aliases are supported.
- **LFO Depth:** `model_samples.csv` lists CC 109 (MSB) and CC 110 (LSB) with range 0-127. trigwire sends 7-bit CC 109.

## What stays on the device

- Changing `CONFIG` menus, including MIDI channels, ports, sync and encoder filters.
- Direct step editing in the sequencer; patterns are played over MIDI or recorded live.
- Arming live recording (`REC + PLAY` on the Model:Samples before running `record_pattern`).
- Loading, browsing and managing samples and projects (done on the Model:Samples or through Elektron Transfer).
- Enabling MIDI encoder output (`ENCS`) and CC output if you want knob turns to appear in `listen` or `get_state`.
- Overbridge audio streaming and plugin automation (not supported by the Model:Samples).

## Factory MIDI settings to check on the hardware

Check these settings on the Model:Samples under `CONFIG > MIDI` (press the wrench/config button). Menu wording can
differ slightly across OS versions.

### PORTS (`CONFIG > MIDI > PORTS`)

- [ ] `INP FROM`: `USB` (or `M+U`) so the Model:Samples receives MIDI from the computer.
- [ ] `OUT TO`: `USB` (or `M+U`) so feedback and Universal Identity replies reach the computer.
- [ ] `OUT POL`: leave at default unless using TRS MIDI adapters.

### FILTER (`CONFIG > MIDI > FILTER`)

- [ ] `RCV NOTE`: on, for `play_note`, `trigger` and patterns.
- [ ] `RCV CC`: on, so remote parameter changes and starter kits apply.
- [ ] `ENCS`: `I+E` (or `EXT`), if knob turns on the device should come back as MIDI CC feedback (`listen`).

### SYNC (`CONFIG > MIDI > SYNC`)

- [ ] `CLK IN`: on, if the Model:Samples should follow MIDI clock sent by `set_tempo` or `play_pattern`.
- [ ] `CLK OUT`: on, if `play_pattern --clock-source incoming` or `record_pattern` should follow the device's clock.
- [ ] `PCH IN`: on, if `select_pattern` should switch patterns via Program Change.

### CHANNELS (`CONFIG > MIDI > IN CHAN`)

Host configuration and hardware channels must match. Override any channel in a YAML config file passed with
`--config` if your unit uses different assignments.

| On the Model:Samples | Profile default | YAML key                 |
|----------------------|-----------------|--------------------------|
| `T1 IN` to `T6 IN`   | 1 to 6          | `track_channels`         |
| `FX IN`              | 7               | `fx_channel`             |
| `AUTO IN`            | 10              | `auto_channel`           |
| `PCH IN`             | 10 (`AUTO`)     | `program_change_channel` |

## Assumed defaults

The items below are not stated unambiguously as fixed numeric defaults in `model_samples.csv` or may vary across OS
versions and operating systems. Each one matches an inline comment in
[`src/trigwire/data/model_samples/profile.yaml`](../../src/trigwire/data/model_samples/profile.yaml) and should be
checked on real hardware:

1. **`port_match: Elektron Model:Samples`** - Class-compliant USB MIDI port names vary by OS and driver; macOS, Linux
   (ALSA) and Windows typically expose `Elektron Model:Samples`, while some systems show `Model:Samples`. Run
   `trigwire list_ports` and override `port_match` in your config file if the port name omits `Elektron`.
2. **`fx_channel: 7` (track 7, `kind: fx`)** - The manual documents `FX IN` for global Delay and Reverb CCs (85-88),
   but `model_samples.csv` does not state a channel number. Channel 7 is chosen as the first unused channel after
   tracks 1-6; set `FX IN` to `7` on the device or override `fx_channel` in your config file.
3. **`auto_channel: 10`** - Channel 10 is the documented Model:Samples Auto channel default and does not collide with
   tracks 1-6 or FX channel 7. Verify `AUTO IN` in `CONFIG > MIDI > IN CHAN` and override `auto_channel` if different.
4. **`program_change_channel: 10`** - The manual documents `PCH IN` defaulting to `AUTO`, which follows `AUTO IN`
   (channel 10). Override `program_change_channel` if you assign a separate channel to `PCH IN`.

## Hardware verification

When a physical Model:Samples is available, run through the checklist in [VERIFY.md](../VERIFY.md) with
`--device model_samples` (keeping in mind the differences above: 6 audio tracks, FX on track 7, no machine selector,
no Solo CC, no Overbridge, and Universal Identity fallback for `identify`). Once verified, update `hardware_status` in
`src/trigwire/data/model_samples/profile.yaml` to `tested` with the OS version.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** audio tracks 1-6 on channels 1-6.
- **FX channel:** FX track/channel 7.
- **Auto channel:** Auto channel 10.
- **Program change channel:** program change channel 10, assumed to follow Auto.
- **Default port name match:** `Elektron Model:Samples`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to Model:Samples is required; use matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
