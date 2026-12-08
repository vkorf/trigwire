# Changelog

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
