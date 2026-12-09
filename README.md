<p align="center">
  <img src="https://raw.githubusercontent.com/vkorf/trigwire/main/assets/banner.png" alt="trigwire: remote control for Elektron instruments" width="100%">
</p>

<p align="center">
  <a href="https://trigwire.korf.us"><img alt="site" src="https://img.shields.io/badge/site-trigwire.korf.us-ff641c?style=flat-square&labelColor=050505"></a>
  <img alt="python" src="https://img.shields.io/badge/python-3.12%20%7C%203.13-dbdbda?style=flat-square&labelColor=050505">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-server-ff641c?style=flat-square&labelColor=050505">
  <img alt="devices" src="https://img.shields.io/badge/Elektron%20devices-11-dbdbda?style=flat-square&labelColor=050505">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-dbdbda?style=flat-square&labelColor=050505">
  <a href="https://glama.ai/mcp/servers/vkorf/trigwire"><img alt="trigwire MCP server on Glama" src="https://glama.ai/mcp/servers/vkorf/trigwire/badges/score.svg"></a>
</p>

<p align="center"><b>Every knob of your Elektron box, from the computer.</b></p>

**trigwire** is open source remote control for Elektron instruments over USB MIDI, three ways in: Syntakt,
Digitakt, Digitakt II, Digitone, Digitone II, Analog Rytm MKII, Analog Four MKII, Model:Cycles, Model:Samples,
Octatrack MKII and Tonverk (see [Devices](#devices)).

| | |
|---|---|
| 🐍 **Python library** | `import trigwire` and script your box |
| ⌨️ **Command line** | `trigwire set_param "Filter: Frequency" 72 --track 1` |
| 🤖 **MCP server** | `trigwire-mcp` lets an AI assistant play and shape the box, and Ableton Live |

It runs on macOS, Linux and Windows. Nothing in it is tied to one studio: the defaults are the Syntakt factory
MIDI settings, and a small YAML file overrides them.

<p align="center">
  <img src="https://raw.githubusercontent.com/vkorf/trigwire/main/assets/how-it-works.png" alt="An AI assistant, the shell or Python talk to trigwire; trigwire talks USB MIDI to Elektron instruments and OSC to Ableton Live" width="100%">
</p>

### Thirty seconds of it

```sh
uv run trigwire identify                                  # Syntakt, OS 1.42, over the RPC protocol
uv run trigwire snapshot_apply presets/kits/psytrance.yaml # load a whole kit
uv run trigwire play_pattern patterns/goa-145-triplets.json --repeats 8
uv run trigwire live push patterns/goa-145-triplets.json  # same pattern as routed MIDI clips in Ableton Live
```

## What it does

- **Parameters**: sets any track or FX parameter by name over CC or NRPN, from the parameter table of the
  Syntakt manual (OS 1.42). Values are typed on the familiar 0-127 knob scale.
- **Notes and triggers**: plays chromatic notes on a track and fires drum tracks through the Auto channel.
- **Track control**: mute, solo, level and machine per track.
- **Patterns**: plays JSON patterns (steps, velocity, probability, micro timing, parameter locks) on its own clock
  or following the Syntakt's clock, and streams a pattern for one pass so you can live record it on the device.
  An optional `machines` map lets parameter locks use short machine parameter names.
- **Kits and snapshots**: saves and applies YAML files with machines and parameter values per track and FX.
- **Clock and transport**: sends MIDI clock at a tempo, start, stop and continue, and selects patterns by
  program change.
- **Feedback**: listens to the CC and NRPN the Syntakt sends when you turn a knob and keeps a state mirror.
- **SysEx**: receives a dump into a file and sends it back.
- **RPC**: identifies the device and reads its OS version.
- **Panic**: all notes off on every configured channel.

## What it does not do

- **No direct step editing.** The Syntakt does not accept sequencer step edits over MIDI. To get a pattern into
  the sequencer, arm live recording on the device and play it with `record_pattern`.
- **No SETTINGS menus.** MIDI channels, port configuration and sync settings are set on the device by hand
  (see [docs/SETTINGS.md](https://github.com/vkorf/trigwire/blob/main/docs/SETTINGS.md)).
- **The state mirror is process local.** `get_state` shows what this process sent or heard. It does not read
  the device's current values, and it starts empty in every new CLI call.

## Devices

| Device | `--device` | Support |
|---|---|---|
| Syntakt | `syntakt` | Full |
| [Digitakt](https://github.com/vkorf/trigwire/blob/main/docs/devices/digitakt.md) | `digitakt` | Full |
| [Digitakt II](https://github.com/vkorf/trigwire/blob/main/docs/devices/digitakt2.md) | `digitakt2` | Full |
| [Digitone](https://github.com/vkorf/trigwire/blob/main/docs/devices/digitone.md) | `digitone` | Full |
| [Digitone II](https://github.com/vkorf/trigwire/blob/main/docs/devices/digitone2.md) | `digitone2` | Full |
| [Analog Rytm MKII](https://github.com/vkorf/trigwire/blob/main/docs/devices/analog_rytm_mk2.md) | `analog_rytm_mk2` | Full |
| [Analog Four MKII](https://github.com/vkorf/trigwire/blob/main/docs/devices/analog_four_mk2.md) | `analog_four_mk2` | Full |
| [Model:Cycles](https://github.com/vkorf/trigwire/blob/main/docs/devices/model_cycles.md) | `model_cycles` | Full |
| [Model:Samples](https://github.com/vkorf/trigwire/blob/main/docs/devices/model_samples.md) | `model_samples` | Full |
| [Octatrack MKII](https://github.com/vkorf/trigwire/blob/main/docs/devices/octatrack.md) | `octatrack` | Partial: all parameters, provisional channel map |
| [Tonverk](https://github.com/vkorf/trigwire/blob/main/docs/devices/tonverk.md) | `tonverk` | Partial: audio tracks 1-8 |

Pick the device with `--device <key>`, the `device` key in a config file, or the MCP server's config;
`trigwire list_devices` shows them all. Profiles are built from Elektron's published MIDI tables (via
pencilresearch/midi) and the manuals, and every one runs the same test suite. Hardware reports are welcome: run
[docs/VERIFY.md](https://github.com/vkorf/trigwire/blob/main/docs/VERIFY.md) on your box and open an issue. How
profiles work and how to add a device: [docs/DEVICES.md](https://github.com/vkorf/trigwire/blob/main/docs/DEVICES.md).

## Install

You need Python 3.12 or newer and an Elektron device connected over USB (the Octatrack through a MIDI interface).

```sh
pip install trigwire            # or: uv tool install trigwire
trigwire --help
```

Run the MCP server without installing anything: `uvx --from trigwire trigwire-mcp`.

The example patterns and kits (`patterns/`, `presets/`) live in the repository. To use them, or to work on
trigwire itself, clone it:

```sh
git clone https://github.com/vkorf/trigwire.git
cd trigwire
uv sync
uv run trigwire --help
```

On Linux, `python-rtmidi` uses ALSA; you may need the ALSA development package (for example `libasound2-dev`)
if no prebuilt wheel fits your system. On Windows, a MIDI port can be open in only one program at a time, so
close other software that holds the Syntakt ports.

## Set up the Syntakt

Before the first run, check the MIDI settings on the device: USB MIDI on, CC/NRPN receive (and send, for
feedback), and the channels for tracks, FX and Auto. The checklist is in [docs/SETTINGS.md](https://github.com/vkorf/trigwire/blob/main/docs/SETTINGS.md).

The defaults match the Syntakt factory settings:

| Setting                  | Default            |
|--------------------------|--------------------|
| `port_match`             | `Elektron Syntakt` |
| `track_channels`         | 1 to 12            |
| `fx_channel`             | 13                 |
| `auto_channel`           | 14                 |
| `program_change_channel` | 14                 |
| `default_velocity`       | 100                |

If your device differs, copy [config/syntakt.yaml](https://github.com/vkorf/trigwire/blob/main/config/syntakt.yaml), edit it, and pass it with
`--config path/to/syntakt.yaml`. `port_match` is a case-insensitive part of the port name; it must match exactly
one input and one output port. Run `trigwire list_ports` to see the names your system uses.

## Command line quick start

`--config` and `--json` go before the subcommand. Output is JSON: indented by default, one line with `--json`.

```sh
uv run trigwire list_ports                      # find the Syntakt ports
uv run trigwire status                          # ports and parameter count
uv run trigwire identify                        # device id and OS version over RPC
uv run trigwire find_params filter              # search the parameter table
uv run trigwire set_param 'Filter: Frequency' 72 --track 1
uv run trigwire trigger 1                       # fire drum track 1
uv run trigwire play_note 60 --track 5 --velocity 90
uv run trigwire select_pattern 2 --bank A
uv run trigwire transport start
uv run trigwire listen --duration 3             # turn knobs, see the feedback
uv run trigwire panic
```

Run `uv run trigwire <subcommand> --help` for the arguments of each command. Other subcommands: `set_mute`,
`set_solo`, `set_level`, `set_machine`, `set_tempo`, `play_pattern`, `record_pattern`, `snapshot_save`,
`snapshot_apply`, `sysex_receive`, `sysex_send`, `get_state`.

## MCP server

`trigwire-mcp` is a stdio MCP server. It exposes the same operations as the CLI as tools, and opens the MIDI
ports on the first tool call that needs them. It takes the same `--config` option.

### Claude Code

```sh
claude mcp add trigwire -- uvx --from trigwire trigwire-mcp
```

Add `--config /path/to/syntakt.yaml` at the end if you use a config file.

### Claude Desktop

Add this to `claude_desktop_config.json` (Settings, Developer, Edit Config) and restart the app:

```json
{
  "mcpServers": {
    "trigwire": {
      "command": "uvx",
      "args": ["--from", "trigwire", "trigwire-mcp"]
    }
  }
}
```

If the app cannot find `uvx`, put its full path in `command` (`which uvx` on macOS and Linux, `where uvx` on
Windows).

### Glama

trigwire is listed on [Glama](https://glama.ai/mcp/servers/vkorf/trigwire). There you can browse its tools and quality
score, and try the server online with the [MCP Inspector](https://glama.ai/mcp/inspector).

[![trigwire MCP server](https://glama.ai/mcp/servers/vkorf/trigwire/badges/card.svg)](https://glama.ai/mcp/servers/vkorf/trigwire)

### Other MCP clients

Any client that launches stdio servers works. The command is `uv --directory /path/to/trigwire run
trigwire-mcp`, or the `trigwire-mcp` executable inside the virtual environment when you installed with pip.

## The 0-127 knob scale

Values you type (CLI `set_param`, MCP `set_param`, pattern parameter locks) are on the 0-127 scale the Syntakt
shows for most knobs. Fine parameters with 14-bit resolution take fractions, such as `64.5`; they are scaled to
their raw range for you. A parameter with named values (a machine or a filter type) also takes its label.

To send the raw CC or NRPN value instead, use `--raw` on the CLI or `raw=true` in MCP. Kit and snapshot files
store raw values.

## Patterns and kits

A pattern is a JSON file. A minimal one:

```json
{
  "name": "Basic pulse",
  "length": 16,
  "tempo": 120,
  "hits": [
    {"step": 0, "track": 1, "velocity": 100},
    {"step": 4, "track": 1, "velocity": 96},
    {"step": 4, "track": 5, "velocity": 84, "probability": 0.7, "micro": 1,
     "locks": [{"name": "Filter: Frequency", "value": 80}]}
  ]
}
```

Hits without a `note` fire the track like a trigger; hits with a `note` play that note on the track channel.
`locks` set parameters just before the hit. See [patterns/examples/](https://github.com/vkorf/trigwire/tree/main/patterns/examples/) and the other files in
[patterns/](https://github.com/vkorf/trigwire/tree/main/patterns/).

```sh
uv run trigwire play_pattern patterns/examples/basic.json --bpm 120 --repeats 4
uv run trigwire record_pattern patterns/examples/basic.json   # arm REC + PLAY on the Syntakt first
```

A kit is a YAML file with `machines` and `tracks` (raw parameter values per track), the same format that
`snapshot_save` writes. Examples are in [presets/kits/](https://github.com/vkorf/trigwire/tree/main/presets/kits/).

```sh
uv run trigwire snapshot_apply presets/kits/berlin-industrial.yaml
uv run trigwire snapshot_save my-kit.yaml
```

## Ableton Live and Overbridge

With the Syntakt in Overbridge mode inside Ableton Live, trigwire can also drive Live through the free
[AbletonOSC](https://github.com/ideoforms/AbletonOSC) Remote Script: the `trigwire live` commands and the `live_`
MCP tools set Live's tempo and transport, write a pattern into Live MIDI clips routed to the Syntakt Overbridge
plugin, read a clip back as pattern JSON, read and set the plugin's configured parameters, and create audio
tracks for the Overbridge stems.

```sh
uv run trigwire live status
uv run trigwire live push patterns/examples/basic.json
```

Setup (AbletonOSC, the plugin's Configure step, clock and sample rate settings) is in
[docs/ABLETON.md](https://github.com/vkorf/trigwire/blob/main/docs/ABLETON.md).

## Safety

- Notes, triggers and patterns make sound right away. Start with the volume low.
- The default velocity is 100. Keep velocities at or below that until you know the kit.
- Applying a kit or a snapshot changes the sound of the active kit on the device. Save your work on the Syntakt
  first if you want to keep it.
- `sysex_send` can replace data on the device. Send only dumps you made yourself and keep a backup.
- If something keeps sounding, run `trigwire panic` (or the `panic` MCP tool): all notes off on every
  configured channel.

## Hardware verification

The tests never touch hardware. To check a real Syntakt end to end, follow [docs/VERIFY.md](https://github.com/vkorf/trigwire/blob/main/docs/VERIFY.md).
[docs/HARDWARE-LOG.md](https://github.com/vkorf/trigwire/blob/main/docs/HARDWARE-LOG.md) is an example of a filled-in log.

## Contributing

See [CONTRIBUTING.md](https://github.com/vkorf/trigwire/blob/main/CONTRIBUTING.md).

## License

- The code is MIT licensed, see [LICENSE](https://github.com/vkorf/trigwire/blob/main/LICENSE).
- The device parameter tables in `src/trigwire/data/<device>/` come from
  [pencilresearch/midi](https://github.com/pencilresearch/midi) and are licensed CC-BY-SA-4.0. See
  the `SOURCE.md` next to each table.

trigwire is an independent project, not made or endorsed by Elektron. Elektron, Syntakt, Digitakt, Digitone,
Analog Rytm, Analog Four, Octatrack and Overbridge are trademarks of Elektron Music Machines.
