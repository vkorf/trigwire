# Ableton Live and Overbridge

trigwire can drive Ableton Live (Live 12 or newer) while the Syntakt runs inside Live through its Overbridge
plugin. It talks to Live through [AbletonOSC](https://github.com/ideoforms/AbletonOSC), a free Remote Script that
answers Open Sound Control (OSC) messages over UDP on your own computer. You get:

- the `trigwire live ...` commands,
- the `live_` tools in the `trigwire-mcp` server.

With them you can read and set the tempo, start and stop Live, write a trigwire pattern into Live MIDI clips that
play the Syntakt through Overbridge, read a clip back as pattern JSON, fire and stop clips, read and set the
Overbridge plugin's parameters, and create audio tracks for the Overbridge stems.

Nothing here edits the Syntakt sequencer. Patterns live in Live clips; the device's own steps are edited on the
device (or live recorded, see the main [README](../README.md)).

## 1. Install AbletonOSC

1. Quit Live.
2. Clone AbletonOSC into the Remote Scripts folder of your Live User Library:

   ```sh
   git clone https://github.com/ideoforms/AbletonOSC.git "$HOME/Music/Ableton/User Library/Remote Scripts/AbletonOSC"
   ```

   If you moved your User Library, use that location instead (Live settings, Library, Location of User Library).
3. Start Live.
4. Open Live settings, Link/Tempo/MIDI, and pick `AbletonOSC` in an empty Control Surface slot. Input and Output
   stay at `None`.
5. Live shows a message that AbletonOSC is listening for OSC on port 11000.

Check the link from a terminal:

```sh
uv run trigwire live status
```

It prints whether Live answers, the tempo, whether Live is playing, and the track list.

## 2. Put the Syntakt Overbridge plugin on a track

1. Install Overbridge from Elektron and set the Syntakt to `SETTINGS > SYSTEM > USB CONFIG > OVERBRIDGE`.
2. Set the Live Set and your audio device to 48 kHz, the rate the Syntakt streams at.
3. Drag the Syntakt Overbridge plugin onto a MIDI track. On macOS the VST3 version is recommended. Overbridge
   allows one plugin instance per device.
4. Save this as a template set if you use it often.

AbletonOSC cannot insert devices. trigwire finds the plugin on whatever track already holds it (any device whose
name contains "Syntakt"), so add it by hand or start from a template set that has it.

### Configure the plugin parameters

Live does not list all of a large plugin's parameters on its own. Until you configure them, the Overbridge
plugin shows no parameters to AbletonOSC, and `ob-params` returns an empty or short list.

1. Click the wrench (Configure) button in the plugin's title bar in Live's device view.
2. Touch each control you want in the Overbridge window (or turn the knob on the Syntakt). Live adds it to the
   device panel.
3. Click Configure again to finish. Live keeps at most 128 parameters per plugin instance.
4. Save the Live Set (or your template) so the list is kept.

Only configured parameters can be read or set through `ob-get`, `ob-set` and the matching MCP tools.

## 3. Live settings for the Syntakt

- **One clock master.** Let Live and Overbridge clock the Syntakt. In Live settings, Link/Tempo/MIDI, turn off the
  Track, Sync and Remote checkboxes for every Syntakt MIDI port, as Elektron's Overbridge guide says. Do not send
  MIDI clock or transport from trigwire (`trigwire transport`, `set_tempo`, `play_pattern` on its own clock) while
  Live is running the Syntakt. Use `trigwire live tempo`, `start` and `stop` instead.
- **No parameter fights.** Do not move the same parameter from two places at once: an Overbridge automation lane
  in Live and a USB MIDI CC or NRPN from trigwire (`set_param`, pattern parameter locks) will overwrite each
  other. Pick one source per parameter.
- **Stem capture.** Keep the Set at 48 kHz, Options, Delay Compensation on, and Reduced Latency When Monitoring
  off. With Reduced Latency on, monitored Overbridge stems are recorded off the grid.
- **Dry stems.** The per-track stems are taken before the Syntakt's FX block. If you monitor both a track stem and
  the main or FX output, the sound doubles; mute one of them in Live.

### USB CONFIG: Overbridge or USB MIDI

The Syntakt's USB port runs one mode at a time (`SETTINGS > SYSTEM > USB CONFIG`):

| Mode             | Audio over USB              | Overbridge plugin | SysEx and Elektron Transfer |
|------------------|-----------------------------|-------------------|-----------------------------|
| `USB MIDI`       | none                        | no                | yes                         |
| `USB AUDIO/MIDI` | stereo, class compliant     | no                | yes                         |
| `OVERBRIDGE`     | 20 channels: main, FX, 1-12 | yes               | not reliable                |

- Use `OVERBRIDGE` for the `live` commands, plugin parameters and stems.
- Use `USB MIDI` or `USB AUDIO/MIDI` for SysEx dumps (`sysex_receive`, `sysex_send`) and when trigwire alone
  plays the Syntakt over USB MIDI.
- Whether other programs can still use the Syntakt's USB MIDI port while Overbridge holds it varies between
  systems. Check with `trigwire list_ports` and a single `set_param` before you rely on it. A DIN MIDI cable to
  the Syntakt's MIDI In keeps USB free for Overbridge.

## 4. Command line

The `live` commands share these connection options:

| Option         | Default     | Meaning                                    |
|----------------|-------------|--------------------------------------------|
| `--host`       | `127.0.0.1` | where AbletonOSC listens                   |
| `--port`       | `11000`     | AbletonOSC's port                          |
| `--reply-port` | `11001`     | the local port AbletonOSC answers on       |

Track and clip slot numbers are 0-based, as in Live's own scripting (the first track is 0). Syntakt tracks keep
their 1-12 numbers.

| Command                       | What it does                                                              |
|-------------------------------|---------------------------------------------------------------------------|
| `trigwire live status`        | whether Live answers, tempo, playing, track list                         |
| `trigwire live tempo`         | set Live's tempo in BPM                                                   |
| `trigwire live start`         | start Live's transport                                                    |
| `trigwire live stop`          | stop Live's transport                                                     |
| `trigwire live push`          | write a pattern JSON into Live MIDI clips, one track per Syntakt track    |
| `trigwire live pull`          | read a Live MIDI clip back as pattern JSON for one Syntakt track          |
| `trigwire live fire`          | launch a clip                                                             |
| `trigwire live stop-clip`     | stop a clip                                                               |
| `trigwire live ob-params`     | list the configured parameters of the Syntakt Overbridge plugin           |
| `trigwire live ob-get`        | read one Overbridge parameter by name                                     |
| `trigwire live ob-set`        | set one Overbridge parameter by name                                      |
| `trigwire live stems`         | create audio tracks for the Overbridge outputs                            |

Run `uv run trigwire live <command> --help` for the exact arguments of each command.

### Push a pattern and route it to the Syntakt

```sh
uv run trigwire live tempo 128
uv run trigwire live push patterns/examples/basic.json
uv run trigwire live start
```

`push` creates one MIDI track for every Syntakt track that has hits, named `Syntakt T<n>`, writes the pattern
into a clip named after the pattern, and routes each track's MIDI output to the track that holds the Syntakt
Overbridge plugin, on the channel `<n>-Syntakt` (for example `Syntakt T5` goes to `5-Syntakt`). Hits with a
probability are rolled once when the clip is written; pass a seed to get the same clip again. When Live does not
offer a routing, the output lists what to set by hand (MIDI To on that track).

Launch a clip with `trigwire live fire` and stop it with `trigwire live stop-clip`, both by track index and clip
slot.

### Pull a clip back to pattern JSON

`pull` takes the Live track index, the clip slot and the Syntakt track number the notes belong to. It reads the
notes of that clip and writes them as hits for one Syntakt track, with micro timing kept
(triplets survive the round trip). Edit the clip in Live, pull it, and play the result on the device with
`trigwire play_pattern` or `record_pattern`.

### Overbridge parameters

After Configure (see above):

```sh
uv run trigwire live ob-params                       # the configured parameter names
uv run trigwire live ob-get "Filter Frequency"
uv run trigwire live ob-set "Filter Frequency" 0.5
```

Names match case-insensitively, and a unique part of a name is enough. If a name matches several parameters,
the error lists them. Values are Live's parameter values as Live reports them (most plugin parameters run from
0.0 to 1.0), not the Syntakt's 0-127 knob scale.

### Stem tracks

```sh
uv run trigwire live stems
```

This creates 13 audio tracks, `Syntakt Main` and `Syntakt T1` to `Syntakt T12`, and sets each one's input to the
Overbridge plugin track and the matching Overbridge output where Live offers it. Anything it could not set is
listed as a manual step. Arm the tracks and record in Live.

## 5. MCP tools

The `trigwire-mcp` server has these tools. Each needs Live running with AbletonOSC selected as a Control
Surface. The OSC connection opens on the first `live_` tool call; when Live does not answer, the error says
what to check.

| Tool                             | What it does                                                         |
|----------------------------------|----------------------------------------------------------------------|
| `live_status`                    | whether Live answers, tempo, playing, track list                    |
| `live_set_tempo`                 | set Live's tempo                                                     |
| `live_transport`                 | start or stop Live                                                   |
| `live_push_pattern`              | write a pattern JSON into Live clips routed to the Syntakt plugin    |
| `live_pull_clip`                 | read a Live clip back as pattern JSON                                |
| `live_fire_clip`                 | launch a clip                                                        |
| `live_stop_clip`                 | stop a clip                                                          |
| `live_overbridge_parameters`     | list the configured Overbridge plugin parameters                     |
| `live_get_overbridge_parameter`  | read one Overbridge parameter by name                                |
| `live_set_overbridge_parameter`  | set one Overbridge parameter by name                                 |
| `live_create_stem_tracks`        | create audio tracks for the Overbridge outputs                      |

Things you can ask an assistant:

- "Check that Live answers and list its tracks." (`live_status`)
- "Push `patterns/examples/basic.json` into Live at 128 BPM and start it." (`live_set_tempo`,
  `live_push_pattern`, `live_transport`)
- "Read the clip on track 3, slot 0 as Syntakt track 1 and save it as a pattern." (`live_pull_clip`)
- "Open the filter on the Overbridge plugin halfway." (`live_overbridge_parameters`,
  `live_set_overbridge_parameter`)
- "Make stem tracks for every Syntakt output." (`live_create_stem_tracks`)

## Troubleshooting

- **Live does not answer.** Check that Live is running, AbletonOSC is selected as a Control Surface, and nothing
  else uses UDP port 11001 (another OSC client, or a second trigwire process waiting for replies).
- **No Syntakt plugin found.** Put the Syntakt Overbridge plugin on a track; AbletonOSC cannot insert it.
- **No parameters, or a parameter is missing.** Click Configure on the plugin and touch the controls you want.
- **Double triggers or tempo jumps.** Turn off Track, Sync and Remote for the Syntakt MIDI ports in Live, and
  stop any clock trigwire sends.
