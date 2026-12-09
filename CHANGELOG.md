# Changelog

## Unreleased

- README: Glama listing and badge in the MCP server section, Glama score badge in the header row.

## 0.2.0 (2026-12-08)

- **Ten more Elektron devices**: Digitakt, Digitakt II, Digitone, Digitone II, Analog Rytm MKII, Analog Four MKII,
  Model:Cycles, Model:Samples, and partial support for Octatrack MKII (provisional channel map) and Tonverk (audio
  tracks 1-8). Built from the public MIDI tables of pencilresearch/midi (CC-BY-SA-4.0, vendored with credit) and the
  manuals, proved by tests without hardware, marked untested on hardware. A page per device in `docs/devices/`.
- **Device profiles**: each device is a declarative `profile.yaml` next to its tables (tracks and their kinds,
  factory channels, which table sections reach which tracks, machine sections, Overbridge plugin, on-device limits,
  hardware status). `docs/DEVICES.md` explains the format and how to add a device.
- `--device <key>` and the `device` config key; `list_devices` in the CLI and MCP server.
- A contract test suite runs every rule (every parameter at min and max, channels, triggers, snapshots, patterns)
  for every profile.
- Parameters with the same name in different sections resolve by section, so large tables (Tonverk) work.
- `ElektronConnection` replaces `SyntaktConnection`, which stays as an alias.
- The Analog Four MKI is not supported: its public table has no sections to route parameters by.

## Unreleased

- **Device profiles**: what trigwire knows about a device (tables, tracks, channels, machine parameter, section
  contexts, Overbridge plugin, on-device limits, hardware status) lives in
  `src/trigwire/data/<key>/profile.yaml`. The Syntakt is the first profile and behaves as before. See
  [docs/DEVICES.md](docs/DEVICES.md).
- `--device <key>` on `trigwire` and `trigwire-mcp`, and `device` in the configuration file (default `syntakt`).
- `trigwire list_devices` and the MCP tool `list_devices` show every profile with its hardware status; `status` and
  `identify` name the device profile.
- `ElektronConnection` replaces `SyntaktConnection`, which stays as an alias.
- Contract tests run every profile through the same rules on the fake backend.

## 0.1.1 (2026-12-08)

- On PyPI: `pip install trigwire`, or `uvx --from trigwire trigwire-mcp` for the MCP server.
- The parameter tables ship inside the package (`trigwire/data/`), so an install from PyPI works without a clone.
- README images and links use absolute URLs, so they also show on PyPI; MCP setup uses `uvx`.

## 0.1.0 (2026-12-08)

First public release. Remote control for Elektron instruments over USB MIDI; the Syntakt (OS 1.42) is supported
and checked on hardware.

- **Parameters**: every track and FX parameter of the Syntakt by name, over CC or NRPN, on the 0-127 knob scale
  (fine 14-bit parameters take fractions; `--raw` sends raw values).
- **Notes, triggers, tracks**: chromatic notes, drum triggers through the Auto channel, mute, solo, level and
  machine per track.
- **Patterns**: JSON patterns with velocity, probability, micro timing and parameter locks, played on trigwire's
  own clock or following the device; one-pass playback for live recording on the box.
- **Kits and snapshots**: YAML files with machines and values per track and FX.
- **Clock and transport**: MIDI clock, start, stop, continue, pattern select by program change.
- **Feedback**: a state mirror of the CC and NRPN the device sends when you turn a knob.
- **SysEx and RPC**: dump capture and send-back; device identity and OS version over Elektron's RPC protocol.
- **Ableton Live** through AbletonOSC: tempo, transport, push patterns into clips routed to the Overbridge plugin,
  pull clips back, Overbridge plugin parameters, stem tracks.
- **Front ends**: Python library, `trigwire` command line tool, `trigwire-mcp` MCP server for AI assistants.
- Example patterns and kits (Berlin industrial, Berghain hypnotic and acid, psytrance, Goa triplets).
- Tests run without hardware on a fake MIDI backend and a fake Live, on Linux and macOS, Python 3.12 and 3.13.
