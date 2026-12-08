# Elektron Octatrack MKII

## Profile implementation status

Octatrack MKII support is blocked by a limitation in the current profile schema. The device has eight audio tracks, eight MIDI tracks, and a separate auto channel. The schema requires all track channels to be unique and requires the auto channel to differ from every track channel. That requires 17 distinct MIDI channel assignments, while MIDI provides 16 channels. The Octatrack's channel model also permits configurable channel overlap, which the schema cannot represent.

The profile maps all 16 tracks with provisional channel numbers so parameter lookup works, but these assignments are assumptions, not verified factory defaults. The profile cannot express the separate factory auto channel or overlapping channel assignments. Do not rely on its channel map for hardware use until the schema supports this device model and factory settings are verified. The Octatrack has no Overbridge plugin. Step editing and settings menus remain on-device only.

The public MIDI table contains controls for audio tracks, MIDI tracks, two FX slots, crossfader and scene selection. It does not include a trigger map. FX type sections include filter, equalizer, DJ equalizer, phaser, flanger, chorus, spatializer, comp filter, compressor, lo-fi, delay, and plate, spring, and dark reverb. A future profile must map each section to an appropriate context while preserving the distinction between the two slots.

This profile was built from the public Octatrack MKII manual and vendored MIDI table and has not been tested on hardware. See [VERIFY.md](../VERIFY.md) for the hardware verification checklist.

## Assumed factory defaults and connection

These are profile assumptions. Verify channel assignments in the device MIDI settings before use.

- **Track channels:** audio tracks 1-8 on channels 1-8; MIDI tracks 9-16 on channels 9-16, provisional assumptions.
- **FX channel:** no FX track/channel; FX sections are assigned to audio track context.
- **Auto channel:** not representable with the current profile schema and 16 unique track channels.
- **Program change channel:** not specified in the profile.
- **Default port name match:** `Elektron Octatrack`. Operating system port labels can vary; inspect available ports and configure the matching name.
- **Connection requirements:** Octatrack MKII has no class-compliant USB MIDI. Connect it through a MIDI interface and select that interface’s matching input and output ports.

Step editing and settings menus are on-device only. This profile has not been tested on hardware.
