# Analog Rytm MKII

Built from the public MIDI table and user manual; not yet tested on hardware (`hardware_status: untested`).
Once an owner runs the hardware checklist in [VERIFY.md](../VERIFY.md) with `--device analog_rytm_mk2`, the profile can be updated to `tested` with the OS version.

Select the device with `--device analog_rytm_mk2` on `trigwire` or `trigwire-mcp`, or with `device: analog_rytm_mk2` in a YAML configuration file.

## What works over MIDI

- Parameter control over CC and NRPN across all 12 drum tracks (`Kit`, `Trig`, `Synth: General`, `Synth: <machine>`, `Sample`, `Filter`, `Amp`, `Euclidean`, `LFO`, `Performance`) and the FX track (`FX: Delay`, `FX: Reverb`, `FX: Distortion`, `FX: Compressor`).
- Selecting analog synth machines by name with `set_machine` (sets `Kit: Track Machine Type`, CC 15) and scoping short machine parameter names (such as `Tune` or `Decay`) to the active machine on each track.
- Track mute, solo, and level via `set_param` using the CSV parameter names:
  - `Kit: Track Mute (seq. mute)` (CC 94, labels `Unmute` / `Mute`)
  - `Kit: Track Solo (seq. mute)` (CC 93, labels `Unsolo` / `Solo`)
  - `Kit: Track Level` (CC 95, 0-127)
- Chromatic notes on tracks 1-12 via `play_note` and patterns with explicit note numbers.
- MIDI clock (`set_tempo`, `play_pattern`), transport (`start`, `stop`, `continue`), and pattern selection (`select_pattern`, banks A-H, patterns 1-16) via Program Change.
- Process-local state mirror, incoming CC/NRPN feedback (`listen`, `get_state`), and kit/track YAML snapshots (`snapshot_save`, `snapshot_apply`). A starter kit is included at `presets/kits/analog_rytm_mk2/starter.yaml`.
- SysEx capture and restore (`sysex_receive`, `sysex_send`) and device identity (`identify`).
- Ableton Live Overbridge integration looking for the `Analog Rytm MKII` plugin.

## Known profile limitations

The declarative profile format leaves a few Analog Rytm MKII details to address in shared code later:

- `set_mute`, `set_solo`, and `set_level` currently hardcode the Syntakt names (`Track: Mute`, `Track: Solo`, `Track: Level`). On the Analog Rytm MKII, use `set_param` with `Kit: Track Mute (seq. mute)`, `Kit: Track Solo (seq. mute)`, and `Kit: Track Level`.
- `trigger` and note-less pattern hits currently look up `Track <n>` in the trigger table, while the vendored `analog_rytm_mk2.triggers.csv` names the 12 drum triggers `Sound track 1` through `Sound track 12` (notes 0-11).
- The vendored `analog_rytm_mk2.csv` omits `BD Hard` from the `Kit: Track Machine Type` value labels and lists `RS Hard` twice (values 4 and 5) instead of `RS Classic`. Parameters in `Synth: BD Hard` and `Synth: RS Classic` can still be sent by their full names on tracks 1-12, while `set_machine` supports the 31 machines listed in the table.
- On the Analog Rytm MKII, `Performance` macros default to `PERF CH = AUTO` (channel 14). Because Profiles do not yet define a separate performance channel, `Performance` parameters are mapped to audio tracks (channels 1-12).

## Factory MIDI settings to check

Check these settings on the Analog Rytm MKII under `GLOBAL > MIDI CONFIG`. Menu wording may differ slightly across OS versions.

### PORT CONFIG

- [ ] `INPUT FROM`: `USB` (or `MIDI + USB`), so the device receives MIDI from the computer.
- [ ] `OUTPUT TO`: `USB` (or `MIDI + USB`), so feedback and SysEx reach the computer.
- [ ] `PARAM OUTPUT`: `CC` or `NRPN`, if knob moves on the device should come back as feedback (`listen`, `get_state`).
- [ ] `RECEIVE NOTES`: on, for `play_note`, drum triggers, and patterns.
- [ ] `RECEIVE CC/NRPN`: on, so remote parameter changes apply.

### SYNC

- [ ] `CLOCK RECEIVE`: on, if the Analog Rytm MKII should follow clock from `set_tempo` or `play_pattern`.
- [ ] `CLOCK SEND`: on, if `play_pattern --clock-source incoming` or `record_pattern` should follow the device's tempo.
- [ ] `TRANSPORT RECEIVE`: on, if `transport start`, `stop`, and `continue` should control the sequencer.
- [ ] `TRANSPORT SEND`: on, if `record_pattern` (or `--wait-for-start`) should wait for PLAY on the device.
- [ ] `PROG CH RECEIVE`: on, if `select_pattern` should change patterns.

### CHANNELS

The host configuration must match these assignments (all channels are 1-16):

| On the Analog Rytm MKII                  | Default | YAML key                 |
|------------------------------------------|---------|--------------------------|
| Track 1 to Track 12 (BD through CB)      | 1 to 12 | `track_channels`         |
| FX channel (`FX CH`)                     | 13      | `fx_channel`             |
| Auto channel (`AUTO CH`)                 | 14      | `auto_channel`           |
| Program change channel (`PROG CH IN CH`) | 14      | `program_change_channel` |

If you change a channel on the device, override the matching key in a YAML config file and pass `--config`.

### USB CONFIG

- [ ] Pick a USB mode that includes USB MIDI (such as `USB MIDI` or `OVERBRIDGE`).
- [ ] Run `trigwire --device analog_rytm_mk2 list_ports` and confirm the Analog Rytm MKII input and output ports appear.
- [ ] Confirm `port_match` (default `Elektron Analog Rytm MKII`) matches one input and one output port.

## Assumed defaults

Because this profile was built without hardware from the public MIDI table and manual, verify these defaults on your unit:

- `port_match`: `Elektron Analog Rytm MKII` (case-insensitive substring).
- `overbridge_plugin`: `Analog Rytm MKII`.
- `tracks`: tracks 1-12 as `audio` on MIDI channels 1-12, and track 13 as `fx` on channel 13.
- `auto_channel`: 14 (`AUTO CH` factory default).
- `program_change_channel`: 14 (`PROG CH IN CH` defaults to `AUTO`, which follows channel 14).
- `Performance` section: mapped to `audio` track context (on-device `PERF CH` defaults to `AUTO`; set `PERF CH` to a matching track channel if sending performance CCs on a track channel).
- `Synth: BD Hard` and `Synth: RS Classic`: mapped to `audio` track context to keep every section in the vendored CSV reachable despite the `Kit: Track Machine Type` label omission/duplication.

## On-device only

- `GLOBAL` menus, including `MIDI CONFIG`, are changed on the Analog Rytm MKII only.
- Direct sequencer step editing is on-device only; patterns are streamed over MIDI or live-recorded.
- Live recording requires arming `REC + PLAY` on the Analog Rytm MKII before running `record_pattern`.
- SysEx dumps are initiated on the Analog Rytm MKII at `GLOBAL > SYSEX DUMP`.
- Parameter feedback requires `PARAM OUTPUT` enabled on the device.
- Analog voice sharing (choke pairs), pad/track voice routing, kit saving, and sample loading are managed on-device.

## Hardware verification

Follow [VERIFY.md](../VERIFY.md) with `--device analog_rytm_mk2` (adjusting mute, solo, level, and trigger commands for these limitations listed above) and record the OS version before marking the profile `tested`.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** audio tracks 1-12 on channels 1-12.
- **FX channel:** FX track/channel 13.
- **Auto channel:** Auto channel 14.
- **Program change channel:** program change channel 14, assumed to follow Auto.
- **Default port name match:** `Elektron Analog Rytm MKII`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to Analog Rytm MKII is required; use matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
