# Elektron Model:Cycles

> Hardware status: **untested**. This profile was built from the public
> [pencilresearch/midi](https://github.com/pencilresearch/midi) CC table (`src/trigwire/data/model_cycles/model_cycles.csv`)
> and the Elektron Model:Cycles manual. It has not been verified on a real unit yet.

Select this device with `--device model_cycles` on `trigwire` or `trigwire-mcp`, or set `device: model_cycles` in a
YAML configuration file.

```sh
trigwire --device model_cycles status
trigwire --device model_cycles find_params Color
trigwire --device model_cycles snapshot_apply presets/kits/model_cycles/starter.yaml
```

## What works over MIDI

- **30 CC-only parameters (no NRPN).** All parameters in `model_cycles.csv` are 7-bit MIDI CC messages (values 0-127)
  grouped into four sections:
  - `Track` (16 parameters): `Note`, `Mute`, `Track Level`, `Pan`, `Pitch`, `Decay Time`, `Color`, `Shape`, `Sweep`,
    `Contour`, `Delay Send`, `Reverb Send`, `Volume and Distortion`, `Swing`, `Chance`, and `Machine Selection`.
  - `Playback` (2 parameters): `Punch` and `Gate`.
  - `LFO` (8 parameters): `Speed`, `Multiplier`, `Fade In/Out`, `Destination`, `Waveform`, `Start Phase`, `Reset`, and
    `Depth`.
  - `FX Parameters` (4 parameters): `Delay Time`, `Delay Feedback`, `Reverb Size`, and `Reverb Tone`.
- **Six audio tracks plus FX.** Tracks 1-6 are sound tracks on MIDI channels 1-6 (`Track`, `Playback`, and `LFO`
  sections). Track 7 is the FX track on MIDI channel 7 (`FX Parameters` section). Track parameters are refused on track
  7, and FX parameters are refused on tracks 1-6.
- **Chromatic notes and patterns.** `play_note` and `play_pattern` play chromatic MIDI notes on tracks 1-6. Because
  there is no trigger table for the Model:Cycles, `trigger` and pattern hits without an explicit `note` are refused
  cleanly; always supply a MIDI note number in patterns.
- **Track mute, solo, and level.**
  - `set_mute` sends CC 94 (`Track: Mute`) on the track channel.
  - `set_solo` is refused because `model_cycles.csv` does not define a solo CC.
  - Track level is CC 95 (`Track Level`). Use `set_param "Track Level" <0-127> --track <1-6>` (the `set_level`
    shorthand currently looks for `"Track: Level"` and is refused against `model_cycles.csv`).
- **Machine selection.** `model_cycles.csv` defines `Machine Selection` (CC 70) without value labels (`usage` is
  blank) and without per-machine parameter sections, because all six FM machines share `Color`, `Shape`, `Sweep`, and
  `Contour`. Set the machine with a raw CC value via `set_param "Machine Selection" <0-5> --track <1-6>` (0 = Kick,
  1 = Snare, 2 = Metal, 3 = Perc, 4 = Tone, 5 = Chord on hardware) instead of `set_machine` by name.
- **Transport, clock, program change, panic, and snapshots.** `transport`, `set_tempo`, `select_pattern`, `panic`,
  `snapshot_save`, and `snapshot_apply` work over standard MIDI. An example starter kit is included at
  `presets/kits/model_cycles/starter.yaml`.
- **Identify (Universal Identity fallback).** The Model:Cycles does not support Elektron RPC. `identify` falls back to
  the standard MIDI Universal Identity request (`F0 7E 7F 06 01 F7`).
- **No Overbridge.** The Model:Cycles does not support Overbridge; it uses class-compliant USB Audio and MIDI. Ableton
  Live Overbridge commands (`live ob-*`, `live stems`) report that the device has no Overbridge plugin.

## What stays on the device

- `CONFIG` menus (MIDI port routing, sync, channel assignments, and USB mode) are changed on the Model:Cycles only.
- Direct step editing is on-device only; patterns are played over MIDI or recorded live.
- Live recording requires arming `REC + PLAY` on the Model:Cycles before running `record_pattern`.
- Parameter feedback requires encoder MIDI output enabled (`ENCS` set to `I+E`, plus `MOUT` enabled on each track).
- Backups and SysEx transfers are started on the Model:Cycles or with Elektron Transfer.

## Hardware MIDI settings checklist

Check these menus on the Model:Cycles under `CONFIG > MIDI`. Menu wording can vary slightly between OS versions.

### `PORTS`

- [ ] `INP FROM`: `USB` (or `M+U`) so the Model:Cycles receives MIDI from the computer.
- [ ] `OUT TO`: `USB` (or `M+U`) so feedback and Universal Identity replies reach the computer.
- [ ] `ENCS`: `I+E` (and enable `MOUT` per track in track setup) if knob moves should return as MIDI feedback
      (`listen`, `get_state`).
- [ ] USB mode (`CONFIG > DEVICE > USB`): `A+M` (Audio + MIDI) or `MIDI` so USB MIDI ports appear on the host.

### `SYNC`

- [ ] `CLK IN`: on, if the Model:Cycles should follow clock sent by `set_tempo` or `play_pattern`.
- [ ] `CLK OUT`: on, if `play_pattern --clock-source incoming` or `record_pattern` should follow the device tempo.
- [ ] `PCH IN`: on, if `select_pattern` should switch patterns over MIDI Program Change.

### `IN CHAN`

The host configuration must match the channels configured on the Model:Cycles.

| On the Model:Cycles | Profile default | YAML key                 |
|---------------------|-----------------|--------------------------|
| `T1 IN` to `T6 IN`  | 1 to 6          | `track_channels`         |
| `FX IN` (track 7)   | 7               | `fx_channel`             |
| `AUTO IN`           | 10              | `auto_channel`           |
| `PCH IN`            | 10 (`AUTO`)     | `program_change_channel` |

Override any changed channel in your YAML configuration file and pass it with `--config`.

## Assumed defaults to verify on hardware

The following values in `src/trigwire/data/model_cycles/profile.yaml` are documented defaults or conventions not
present in `model_cycles.csv` and should be confirmed on a real unit:

1. **`port_match: Elektron Model:Cycles`**: Some operating systems expose the USB MIDI port as `Model:Cycles` without
   the `Elektron ` prefix. Run `trigwire list_ports` and override `port_match` in a config file if needed.
2. **`fx_channel: 7` (track 7, `FX IN`)**: Set to channel 7 right after tracks 1-6. Some firmware revisions ship with
   `FX IN` set to `OFF`; check `CONFIG > MIDI > IN CHAN > FX IN` and set it to 7, or override `fx_channel` in config.
3. **`auto_channel: 10` (`AUTO IN`)**: Assumed factory default channel 10 in `CONFIG > MIDI > IN CHAN`.
4. **`program_change_channel: 10` (`PCH IN`)**: Assumed `PCH IN` is set to `AUTO` (following `AUTO IN` on channel 10)
   with `PCH IN` receive enabled in `CONFIG > MIDI > SYNC`.
5. **Switch thresholds and machine numbers**: `model_cycles.csv` leaves `cc_min_value`, `cc_max_value`,
   `cc_default_value`, and `usage` blank. Verify on hardware that `Machine Selection` (CC 70) maps 0-5 to Kick, Snare,
   Metal, Perc, Tone, and Chord, and check whether switch CCs (`Mute` CC 94, `Punch` CC 66, `Gate` CC 67) treat 0-63 as
   off and 64-127 as on (note that `set_mute` sends raw 0 and 1).

## Hardware verification

If you own a Model:Cycles, run the checklist in [../VERIFY.md](../VERIFY.md) with `--device model_cycles` (skipping
Syntakt-only items such as `trigger`, `set_solo`, `set_machine` by name, NRPN fine values, and Overbridge), record the
OS version and results, and update `hardware_status` in `src/trigwire/data/model_cycles/profile.yaml`.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** audio tracks 1-6 on channels 1-6.
- **FX channel:** FX track/channel 7.
- **Auto channel:** Auto channel 10.
- **Program change channel:** program change channel 10, assumed to follow Auto.
- **Default port name match:** `Elektron Model:Cycles`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to Model:Cycles is required; use matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
