# Elektron Analog Four MKII

> **Hardware status: untested.** This profile was built from the public
> `pencilresearch/midi` CC/NRPN table and the Elektron Analog Four MKII manual.
> It has not yet been tested against physical hardware. If you own an Analog Four
> MKII, you can check it against the [hardware verification checklist](../VERIFY.md)
> using `--device analog_four_mk2`.

Select this device with `--device analog_four_mk2` on the `trigwire` CLI or
`trigwire-mcp` server, or by setting `device: analog_four_mk2` in a YAML
configuration file.

## What works over MIDI

- **Four analog synth tracks (tracks 1-4, channels 1-4):** chromatic notes
  (`play_note`, `play_pattern`), track mute (`set_mute`), track level
  (`set_level`), modulation (`Modulation: Modwheel`, `Modulation: Breath`),
  oscillators (`Synth: OSC1`, `Synth: OSC2`, `Synth: OSC`, `Synth: Noise`),
  dual filters (`Filters`), amp sends/pan/volume (`Amp`), envelopes (`Envelopes`),
  and LFOs (`LFOs`). Both 7-bit CC and 14-bit/NRPN parameters (`OSC1: Pitch`,
  `OSC2: Pitch`, and NRPN-only parameters) are supported.
- **FX track (track 5, channel 5):** external inputs (`FX: Extern In`), chorus
  (`FX: Chorus`), delay (`FX: Delay`), reverb (`FX: Reverb`), and FX LFOs
  (`FX: LFOs`). FX parameters are accepted only on track 5 and refused on synth
  and CV tracks.
- **CV track (track 6, channel 6):** chromatic notes (`play_note`, `play_pattern`),
  CV outputs (`CVs`), CV envelopes (`Envelopes`), and CV LFOs (`LFOs`).
- **Performance macros (`Performance`):** `Performance: Parameter A` through
  `Performance: Parameter J` can be addressed by full parameter name (see
  Assumed defaults below).
- **Transport, clock, patterns, snapshots, and SysEx:** `transport`, `set_tempo`,
  `select_pattern`, `snapshot_save`, `snapshot_apply` (including
  `presets/kits/analog_four_mk2/starter.yaml`), `sysex_receive`, `sysex_send`,
  `panic`, and Overbridge plugin integration (`Analog Four MKII`) in Ableton Live.

## What stays on the device

- `GLOBAL SETTINGS` menus, including `MIDI CONFIG`, are changed on the Analog
  Four MKII only.
- Direct sequencer step editing is on-device only; patterns are played over MIDI
  or recorded live.
- Live recording requires `REC + PLAY` armed on the Analog Four MKII.
- A SysEx dump must be started on the device at `GLOBAL SETTINGS > SYSEX DUMP`.
- Parameter feedback (`listen`, `get_state`) requires encoder MIDI output enabled
  on the device.
- Performance macro assignments (which parameters each macro A-J modulates) are
  configured on the Analog Four MKII only.
- **No track solo over MIDI:** `Track: Solo` is not in the public Analog Four
  MKII MIDI table, so `set_solo` is refused.
- **No drum trigger map:** no trigger note table is vendored for the Analog Four
  MKII, so `trigger` is refused; use `play_note` or patterned hits with explicit
  MIDI notes instead.
- **No selectable machines:** each synth track has a fixed analog synth voice
  rather than switchable machines, so `set_machine` is refused.

## Factory MIDI settings to check

Set these on the Analog Four MKII under `GLOBAL SETTINGS > MIDI CONFIG`. Menu
wording may vary slightly across OS versions.

### PORT CONFIG

- [ ] Input from: `USB` (or `MIDI + USB`), so the Analog Four MKII receives from
      the computer.
- [ ] Output to: `USB` (or `MIDI + USB`), so feedback and SysEx reach the
      computer.
- [ ] Receive CC/NRPN: on, so remote parameter changes are applied.
- [ ] Encoder destination: `INT+EXT` (with CC or NRPN output enabled), if knob
      turns on the device should come back as feedback (`listen`, `get_state`).
- [ ] Receive notes: on, for `play_note` and patterns.

### SYNC

- [ ] Clock receive: on, if the device should follow `set_tempo` or `play_pattern`.
- [ ] Clock send: on, if `play_pattern --clock-source incoming` or `record_pattern`
      should follow the device's tempo.
- [ ] Transport receive: on, if `transport start`, `stop`, and `continue` should
      control the sequencer.
- [ ] Transport send: on, if `record_pattern` (or `--wait-for-start`) should
      start when you press `PLAY`.
- [ ] Program change receive: on, if `select_pattern` should switch patterns.

### CHANNELS

The defaults below match the Analog Four MKII factory channel layout and this
profile. Override any changed channel in your YAML configuration file and pass
it with `--config`.

| On the Analog Four MKII | Default | Track / YAML key                         |
|-------------------------|---------|------------------------------------------|
| Track 1 to Track 4      | 1 to 4  | tracks 1-4 (`track_channels` entries 1-4)|
| FX channel              | 5       | track 5 (`fx_channel`)                   |
| CV channel              | 6       | track 6 (`track_channels` entry 5)       |
| Auto channel            | 9       | `auto_channel`                           |
| Program change in       | 9       | `program_change_channel` (follows Auto)  |
| Performance channel     | 8       | See Assumed defaults below               |

### USB CONFIG

- [ ] Choose `USB MIDI` or `OVERBRIDGE` mode so USB MIDI ports are exposed.
- [ ] Run `trigwire --device analog_four_mk2 list_ports` and confirm the input
      and output ports appear.
- [ ] Confirm `port_match` matches exactly one input and one output port.

## Assumed defaults and schema notes

Because this profile was assembled without hardware, verify these assumptions on
your unit:

1. **USB MIDI port name (`port_match: Elektron Analog Four MKII`):** follows
   Elektron's standard USB MIDI port naming convention. Some operating systems
   or Overbridge drivers may advertise the port simply as `Analog Four MKII`
   (without `Elektron`). If `list_ports` shows a different name, override
   `port_match` in your user YAML configuration file.
2. **Factory channels:** tracks 1-4 on channels 1-4, FX on channel 5, CV on
   channel 6, Auto channel on 9, and `PROG CH IN CH` set to `AUTO` (following
   channel 9). Channel 7 is skipped by default and channel 8 is the device's
   default `PERF CHANNEL`.
3. **CV track modeled as `kind: midi` (track 6):** trigwire's device profile
   schema defines five track kinds (`audio`, `synth`, `midi`, `fx`, `mixer`)
   with no separate `cv` kind. Using `midi` allows chromatic notes (`play_note`,
   `play_pattern`) on track 6 (channel 6) to drive external CV/Gate gear while
   scoping CV parameters (`CVs`) to track 6.
4. **Performance macros (`Performance` section as `global`):** the Analog Four
   MKII listens for Performance macros A-J on a separate `PERF CHANNEL`
   (factory default 8). Trigwire's profile schema does not have a dedicated
   performance channel field, so `Performance` is listed under `contexts.global`.
   Performance parameters can be sent by full name (such as
   `Performance: Parameter A`) on any configured track channel; to use them on
   hardware, align `PERF CHANNEL` on the Analog Four MKII with the channel you
   send on, or override a channel in your config YAML.
5. **Shared `Envelopes` and `LFOs` CC numbers:** the vendored
   `analog_four_mk2.csv` groups synth envelopes (NRPN MSB 1) and CV envelopes
   (NRPN MSB 3) in the `Envelopes` section, and synth LFOs (NRPN MSB 1) and CV
   LFOs (NRPN MSB 3) in the `LFOs` section. Because synth and CV tracks reuse
   the same CC numbers (CC 20-27 and CC 108-119), address those parameters by
   full name or by NRPN `(MSB, LSB)` pair rather than by bare CC number.

## Verifying on hardware

If you have an Analog Four MKII, run the checklist in
[docs/VERIFY.md](../VERIFY.md) with `--device analog_four_mk2` (for example,
`trigwire --device analog_four_mk2 status`,
`trigwire --device analog_four_mk2 set_param 'Filter 1: Frequency' 40 --track 1`,
and `trigwire --device analog_four_mk2 snapshot_apply presets/kits/analog_four_mk2/starter.yaml`),
note the OS version, and report any discrepancies in channel defaults or port
names.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** synth tracks 1-4 on channels 1-4; CV track 6 on channel 6.
- **FX channel:** FX track/channel 5.
- **Auto channel:** Auto channel 9.
- **Program change channel:** program change channel 9, assumed to follow Auto.
- **Default port name match:** `Elektron Analog Four MKII`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to Analog Four MKII is required; use matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
