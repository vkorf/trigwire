# Elektron Digitone

trigwire addresses the Digitone's four synth tracks, four MIDI tracks, and dedicated FX channel using the public
Digitone MIDI parameter table. Track parameters, synth FM, filter, amp, LFO, MIDI track CC values, delay, reverb,
master and miscellaneous parameters can be addressed by name. CC and NRPN values are sent using the addresses and
ranges in that table. FX parameters are scoped to the FX channel.

Chromatic notes can be sent on each synth and MIDI track channel. The table lists a track mute value and track level
value. It does not list track solo, so solo is unavailable. The mute table parameter is named `Mute`, rather than
the `Track: Mute` name expected by the generic mute helper; use `set_param` with the table name. Likewise, the level
parameter is named `Track level`, so use its table name with `set_param`.

## Check factory MIDI settings

The profile assumes synth track channels 1-4, MIDI track channels 5-8, FX channel 9, and AUTO and Program Change
channels 10. Confirm these under SETTINGS > MIDI CONFIG > CHANNELS on the device. The track and FX channel values
are documented here as assumed factory defaults. Change the trigwire configuration if the device has been set up
differently. Confirm the USB MIDI port appears as `Elektron Digitone`.

## Limits

Direct step editing, pattern editing, sound design, and MIDI settings remain on the device. The Digitone table has
no drum trigger map, so the `trigger` command is unavailable. `play_note` sends chromatic notes directly on a
track's channel. Parameter feedback requires the relevant SEND CC/NRPN options on the device.

The profile was built from the public MIDI table and the Digitone user manual. It has not yet been tested on
hardware. See [docs/VERIFY.md](../VERIFY.md) for the hardware verification checklist.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** synth tracks 1-4 on channels 1-4; MIDI tracks 5-8 on channels 5-8.
- **FX channel:** FX track/channel 9.
- **Auto channel:** Auto channel 10.
- **Program change channel:** program change channel 10, assumed to follow Auto.
- **Default port name match:** `Elektron Digitone`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to Digitone is required; use matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
