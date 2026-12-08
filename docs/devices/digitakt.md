# Elektron Digitakt

trigwire reads Digitakt parameter addresses from the vendored public MIDI table. The profile supports named parameter
control for the audio-track source, filter, amp, LFO, trigger-parameter and track-parameter sections, along with the
shared delay and reverb sections. It also supports chromatic MIDI note output on the eight audio and eight MIDI
tracks, and the Digitakt Overbridge plugin name.

The table describes `Solo`, `Global mute`, and `Track level`. The high-level mute, solo and level commands use
parameter names that are not present in this table, so those commands cannot control these entries. The entries can
be addressed by their table names with `set_param`. The table has no machine selector, trigger-note map, MIDI-track
parameter section, Auto-channel assignment, or program-change channel assignment. FX parameters are shared entries
without a dedicated FX track or channel in the table.

## MIDI defaults to check

The profile assumes audio tracks use channels 1-8 and MIDI tracks use channels 9-16. These assignments were not
verified against a Digitakt manual or hardware and should be checked in SETTINGS > MIDI CONFIG before use. Since the
profile schema requires unique track channels, it cannot also assign Auto or program-change channels alongside
these sixteen track channels. The public parameter table does not specify those channels.

## On-device limits and assumptions

SETTINGS menus, including MIDI CONFIG, are changed on the Digitakt. Step editing, sound selection and sample
management are also on-device only. The profile's section and track mapping follows the public MIDI table. The
factory channels above are assumptions rather than confirmed defaults. Feedback behavior and the practical routing
of shared FX parameters are unverified.

This profile was built from the public MIDI table and has not been tested on hardware. See the [hardware verification
checklist](../VERIFY.md) before relying on it with a device.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** audio tracks 1-8 on channels 1-8; MIDI tracks 9-16 on channels 9-16.
- **FX channel:** no FX track or FX channel is specified by the table; delay and reverb are shared sections.
- **Auto channel:** not specified; the profile leaves it unset.
- **Program change channel:** not specified; the profile leaves it unset.
- **Default port name match:** `Elektron Digitakt`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** USB MIDI connection to the Digitakt is required; use the matching MIDI input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
