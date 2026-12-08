# Hardware log (example)

An example of a filled-in [VERIFY.md](VERIFY.md) run. Use it as a template for your own notes. Levels are peak
values read from the Overbridge per-track audio returns.

## Syntakt OS 1.42, 2026-12-07

Setup: Syntakt over USB in Overbridge mode (USB MIDI plus 20 audio inputs at 48 kHz: main L/R, then tracks 1-12).
Default channels. A pattern playing on the device for the track tests.

| Check | Result |
|-------|--------|
| Ports, `status`, `identify` | Pass. RPC reports Syntakt, device id 30, OS 1.42. |
| `play_note` on track 1, `trigger 1` | Pass. Heard on the main output and on the track 1 return. Tracks 2-5 had no sound in the loaded kit (silent on main as well), so not a control failure. |
| `set_mute 4 on`, then `off`, pattern playing | Pass. Track 4 peak went from 0.013 to 0.0 and back. |
| `set_param 'Filter: Frequency'` on track 1 | Pass. Knob value 47 (raw 6000) lowered the track peak from 0.037 to 0.022; 127 restored it. Before the knob scale fix, 127 was sent as a raw value and closed the filter. |
| `set_level 8 0` | No change on the track 8 return. The per-track returns are taken before the level stage, so track level is checked on main or by ear. |
| External audio input | Pass. A device plugged into the Syntakt's external audio input was heard while a pattern ran. The input level is a kit parameter (`Input: LR` on the FX track) and starts at 0 in a new kit, so a kit has to set it. |
| `snapshot_apply` of a kit while a pattern plays | Hung in 2 of 4 tries: closing the input port blocked in python-rtmidi 1.5.8 on macOS while the Syntakt sent a lot of data. Commands that only send now leave the input closed. 6 of 6 tries passed after the fix. |

## Observations

- A MIDI note on a track channel plays even when that track is muted with Track Mute (CC 94). Mute stops the
  sequencer's own trigs, not incoming notes.
- Per-track audio returns are pre level. Use the main output to judge `set_level`.

## Ableton Live 12.4.3 with AbletonOSC, 2026-12-07

Setup: Syntakt over USB in Overbridge mode, the Syntakt Overbridge plugin on a MIDI track in Live, AbletonOSC
selected as a Control Surface, default ports (11000 and 11001). Checked with the `trigwire.ableton` modules.

| Check | Result |
|-------|--------|
| Read and set the tempo | Pass. |
| Track list | Pass. |
| Create a MIDI track | Pass. |
| Write a pattern to a clip and read it back | Pass. The notes came back unchanged, triplet micro timing kept. |
| Route a MIDI track's output to the Overbridge plugin track | Pass. Output type set to the plugin track, output channel 10. |
| Overbridge plugin parameters | Not available until Configure is clicked on the plugin in Live. Only configured parameters appear (up to 128). |

## Ableton Live push, 2026-12-07 (Live 12.4.3, AbletonOSC, Overbridge plugin on track 1)

- `trigwire live push patterns/goa-145-triplets.json --seed 1` created 8 MIDI tracks (`Syntakt T3` to
  `Syntakt T12`), each with a 64-beat clip in slot 0, output routed to the Overbridge plugin track on the matching
  channel (`10-Syntakt` for track 10). No manual steps reported. Pass.
