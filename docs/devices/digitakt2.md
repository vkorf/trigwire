# Elektron Digitakt II

trigwire reads the Digitakt II CC and NRPN table for named parameters on audio and MIDI tracks. The profile includes
track level and mute, track parameter sections, filter and source sections, MIDI track CC values, effects sends and
the shared mixer section. Chromatic notes can be sent on either audio or MIDI tracks. The profile uses the
Digitakt II Overbridge plugin name for Live routing.

## Limits

Step editing, sound design, and MIDI CONFIG changes happen on the device. The shipped public trigger table has an
Active track trigger on the Auto channel. The current profile format requires an Auto channel that does not overlap
any track channel, but this device has 16 tracks and the table assigns all 16 unique channels. The profile therefore
does not enable trigger playback or claim support for that Active track entry.

The profile assumes audio tracks 1-8 and MIDI tracks 9-16 use matching MIDI channels. Check factory channel
assignments in SETTINGS > MIDI CONFIG before connecting. The public table does not establish every factory routing
default, so this mapping is an explicit assumption.

This profile was built from the public MIDI table and has not been tested on hardware. See [VERIFY.md](../VERIFY.md)
for the hardware verification checklist.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** audio tracks 1-8 on channels 1-8; MIDI tracks 9-16 on channels 9-16.
- **FX channel:** no separate FX track or FX channel; FX parameters are track scoped per the profile.
- **Auto channel:** not configured because the channel map uses all 16 channels.
- **Program change channel:** not configured in the profile.
- **Default port name match:** `Elektron Digitakt II`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to Digitakt II is required; use matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
