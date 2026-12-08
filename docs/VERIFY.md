# Hardware verification

Use this checklist to check trigwire against a real Syntakt. The automated tests use a fake MIDI backend and
never open a real port, so this is the only place where the hardware is exercised.

Write down what you see, with the Syntakt OS version. [HARDWARE-LOG.md](HARDWARE-LOG.md) is an example log.

## Before you start

- Complete the on-device checklist in [SETTINGS.md](SETTINGS.md).
- Load a kit you know, with sound on the tracks you test, and keep the volume low.
- Save anything on the Syntakt you want to keep. Kits, snapshots and SysEx restores change device data.
- Pick how you will listen: by ear on the main output, or with a per-track audio return if your setup has one
  (for example Overbridge, which gives the main mix and each track as separate inputs).

Every command below takes `--config path/to/syntakt.yaml` before the subcommand if you do not use the defaults.

## Checklist

### Ports and channels

- [ ] `trigwire list_ports` shows the Syntakt input and output ports.
- [ ] `trigwire status` reports the matched ports and the parameter count.
- [ ] `trigwire identify` returns the device id and the OS version.
- [ ] The device and host agree on the channels for tracks 1-12, FX, Auto and program change (defaults 1-12, 13,
      14 and 14).
- [ ] `trigwire play_note 60 --track 1` is heard on the main output (and on the track 1 return, if you have one).
- [ ] `trigwire trigger 1` fires track 1 through the Auto channel.

### Parameter control and feedback

- [ ] `trigwire set_param 'Filter: Frequency' 40 --track 1` closes the filter audibly, and the value shows on the
      device; `127` opens it again.
- [ ] A fine parameter takes a fraction (`64.5`), and `--raw` sends the raw value.
- [ ] `trigwire listen --duration 5` while you turn a track knob shows CC or NRPN feedback for that track.
- [ ] The same while you turn an FX knob shows feedback in FX context.
- [ ] Track feedback resolves in the track's machine context; FX feedback resolves in FX context.

### Track control

- [ ] `trigwire set_mute 1 on` with the sequencer playing silences the track; `off` brings it back.
- [ ] `trigwire set_solo 1 on` and `off` work the same way.
- [ ] `trigwire set_level 1 0` and `set_level 1 100` change the track level (check on the main output; a
      per-track return may be taken before the level stage).
- [ ] `trigwire set_machine` changes the machine on a track.

Note: a track mute stops the sequencer's own trigs; MIDI notes sent from outside may still sound. That is device
behaviour, not a failure of this project.

### Transport, patterns and timing

- [ ] `trigwire transport start`, `stop` and `continue` control the sequencer (Transport receive on).
- [ ] `trigwire select_pattern 2 --bank A` selects A02 (Program change receive on).
- [ ] `trigwire set_tempo 120` sends clock and the Syntakt follows it (Clock receive on).
- [ ] `trigwire play_pattern patterns/examples/basic.json --bpm 120` plays the expected notes, timing and tracks.
- [ ] `trigwire play_pattern ... --clock-source incoming` follows the Syntakt's tempo (Clock send on).
- [ ] Live recording: arm REC and press PLAY on the Syntakt, run `trigwire record_pattern` on the same pattern,
      and confirm the notes land in the sequencer. This streams MIDI for one pass; it does not edit steps
      remotely.

### Kits, snapshots, SysEx and panic

- [ ] `trigwire snapshot_apply presets/kits/<kit>.yaml` sets machines and values on the device, also while a
      pattern plays.
- [ ] `trigwire snapshot_save` after some `set_param` calls writes those values; applying the file restores them.
- [ ] `trigwire sysex_receive dump.syx` while you send a dump from the device saves it.
- [ ] `trigwire sysex_send dump.syx` restores it. A restore can replace device data: use a dump you made yourself.
- [ ] `trigwire panic` stops every hanging note on the track, FX and Auto channels.

## On-device only

Sequencer step editing and the SETTINGS menus are on-device only. This project does not edit steps or change
device settings. `record_pattern` sends a performance for live recording and needs REC and PLAY on the Syntakt.
The host can save and send SysEx frames, but the backup and restore procedure itself is run on the device.
