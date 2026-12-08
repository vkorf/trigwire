# Elektron Tonverk

This profile is an incomplete implementation based on the public Tonverk MIDI table and the public user manual. It
has not been tested on hardware. See [VERIFY.md](../VERIFY.md) before treating any device behavior as verified.

## Current profile boundary

The current profile format cannot correctly model the Tonverk table's distinct bus, send, and mix track
contexts, nor scope its eight subtrack sections to the parent audio track while selecting each separate NRPN
address. The format also has no way to scope the effect engine sections independently from track effects. Those
sections are listed as global in the partial profile so every CSV section remains accounted for; they are not
correctly addressed as global device parameters. Do not rely on those sections through trigwire. Supporting Tonverk
fully requires a shared profile model change, which is outside this unit's allowed files.

## MIDI settings and defaults

The manual says tracks 1-16 use their matching MIDI channel; the profile lists audio tracks 1-8 on channels 1-8.
The manual's channel menu depicts AUTO CHANNEL as OFF and program change input and output as AUTO. These settings
are configurable and this profile does not assume enabled auto or program change channels. Check SETTINGS > MIDI
CONFIG > CHANNELS on the device.

The manual identifies the USB MIDI port as Tonverk; the profile matches `Elektron Tonverk`. The device manual
describes RECEIVE NOTES and RECEIVE CC/NRPN as configurable port settings. Enable them as needed in SETTINGS > MIDI
CONFIG > PORT CONFIG.

## On-device work

Step editing, pattern and sound selection, and track routing remain on-device. MIDI configuration is also changed
on the Tonverk. Parameter feedback requires RECEIVE CC/NRPN enabled.
