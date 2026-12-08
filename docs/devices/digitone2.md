# Elektron Digitone II

The Digitone II profile supports its published CC and NRPN parameters through `trigwire --device digitone2`. The
profile maps synth, MIDI, and FX sections to the corresponding track kinds, including machine-specific synth
sections. Chromatic notes work on synth and MIDI tracks. Track mute and track level are available from the table.
The table contains no track solo parameter and no drum trigger map, so those controls are unavailable.

The FX section is available only on the FX track and its configured channel. Mixer and Misc parameters are global
because the table does not associate them with an individual track kind. Program Change pattern selection and
auto-channel triggers are not configured pending confirmation of their factory channels.

## Factory MIDI settings to check

The profile assumes tracks 1-12 are synth tracks, tracks 13-15 are MIDI tracks, the FX track is track 16, and track
channels match their track numbers. Confirm these defaults and the USB port name under SETTINGS > MIDI CONFIG before
using the profile. The track type assignment is configurable on the device. No factory auto channel or Program
Change channel is assumed.

SETTINGS menus, MIDI CONFIG, track type assignment, and direct step editing remain on-device. Parameter feedback
requires SEND CC/NRPN to be enabled.

The profile was built from the public MIDI table and its supplied source metadata. It has not yet been tested on
hardware. After checking a Digitone II, follow [the hardware verification checklist](../VERIFY.md).

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** synth tracks 1-12 on channels 1-12; MIDI tracks 13-15 on channels 13-15.
- **FX channel:** FX track/channel 16.
- **Auto channel:** not specified in the profile.
- **Program change channel:** not specified in the profile.
- **Default port name match:** `Elektron Digitone II`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to Digitone II is required; use matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
