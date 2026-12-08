# Syntakt MIDI settings checklist

Set these on the Syntakt itself, under SETTINGS > MIDI CONFIG. Menu wording may differ a little between OS
versions. The library, CLI and MCP server only send and receive MIDI; they cannot open or change the SETTINGS
menus.

## PORT CONFIG

- [ ] Input from: USB (or MIDI + USB), so the Syntakt listens to the computer.
- [ ] Output to: USB (or MIDI + USB), so feedback and SysEx reach the computer.
- [ ] Receive CC/NRPN: on, so remote parameter changes are applied.
- [ ] Send CC/NRPN: on, if knob moves on the device should come back as feedback (`listen`, `get_state`).
- [ ] Receive notes: on, for `play_note`, `trigger` and patterns.

## SYNC

- [ ] Clock receive: on, if the Syntakt should follow the clock sent by `set_tempo` or `play_pattern`.
- [ ] Clock send: on, if `play_pattern --clock-source incoming` or `record_pattern` should follow the Syntakt's
      own tempo.
- [ ] Transport receive: on, if `transport start`, `stop` and `continue` should control the sequencer.
- [ ] Transport send: on, if `record_pattern` (or `--wait-for-start`) should start when you press PLAY.
- [ ] Program change receive: on, if `select_pattern` should change patterns.

## CHANNELS

The host configuration must agree with these assignments. The defaults below are the Syntakt factory settings
and the defaults of this project. Channel numbers are 1-16.

| On the Syntakt           | Default | YAML key                 |
|--------------------------|---------|--------------------------|
| Track 1 to Track 12      | 1 to 12 | `track_channels`         |
| FX channel               | 13      | `fx_channel`             |
| Auto channel             | 14      | `auto_channel`           |
| Program change channel   | 14      | `program_change_channel` |

If you change a channel on the device, change the same key in your YAML file and pass it with `--config`.
`config/syntakt.yaml` in the repository is a template with the defaults.

## USB CONFIG

- [ ] Choose a USB mode that includes USB MIDI (for example USB MIDI only, or Overbridge mode, which also
      carries MIDI).
- [ ] Run `trigwire list_ports` and confirm the Syntakt input and output ports appear.
- [ ] Confirm `port_match` (default `Elektron Syntakt`) matches exactly one input and one output port name. The
      match is case insensitive and checks for a part of the name, so it works with the port names that macOS,
      Linux (ALSA) and Windows give the device.

## How feedback is read

Incoming CC and NRPN feedback updates the host state only when its MIDI channel is a configured track channel or
the FX channel. Track NRPNs resolve in the context of that track and its active machine; FX NRPNs resolve in FX
context. NRPN bytes are assembled separately for each MIDI channel, so interleaved streams do not mix. Feedback
on other channels is ignored.

## On-device only

These settings are checked and changed on the Syntakt. The host does not change SETTINGS menus, does not edit
sequencer steps and does not write patterns into the sequencer. `play_pattern` and `record_pattern` send MIDI
performance data; live recording still needs REC and PLAY pressed on the device.
