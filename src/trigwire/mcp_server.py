"""stdio MCP server exposing validated Elektron Syntakt MIDI controls."""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import snapshot, sysex
from .ableton import actions
from .ableton.osc import UdpLiveOSC
from .cli import frame_paths, load_config
from .clock import ClockSender
from .config import DeviceConfig
from .control import SyntaktControl
from .device import SyntaktConnection
from .midi_io import MidoBackend
from .params import ParameterTable
from .pattern import Pattern
from .player import PatternPlayer
from .rpc import ElektronRPC, identify
from .state import SyntaktState

_LIMIT = (
    "Settings menus and direct step editing are on-device only. "
    "Starting a SysEx dump requires SETTINGS > SYSEX DUMP on the Syntakt. "
    "Live recording requires arming REC + PLAY on-device. "
    "The state mirror is process-local and only knows values sent by this process or received as MIDI feedback."
)


@dataclass(frozen=True)
class ToolSpec:
    """One MCP tool: its name (also the SyntaktTools method), what it does, and whether it needs the ports."""

    name: str
    description: str
    connect: bool = True


TOOL_SPECS = (
    ToolSpec(
        "list_ports",
        "List the MIDI input and output port names visible to the computer. "
        "Hardware effect: none; no MIDI is sent and no port is opened.",
        connect=False,
    ),
    ToolSpec(
        "status",
        "Report the configured Syntakt port match, the visible MIDI ports and the size of the parameter table. "
        "Hardware effect: none; no MIDI is sent and no port is opened.",
        connect=False,
    ),
    ToolSpec(
        "find_params",
        "Search the Syntakt MIDI parameter table by name, section, or machine. "
        "Each result lists its CC/NRPN address and its raw value range (min, max). "
        "Hardware effect: none; this is a table lookup on the computer.",
        connect=False,
    ),
    ToolSpec(
        "set_param",
        "Set a Syntakt parameter on track 1-12, or on FX track 13. "
        "value is on the 0-127 knob scale, like the encoder, with fractions such as 64.5 for fine 14-bit "
        "parameters; value can also be a value label such as a machine name. "
        "Set raw=true to send the raw CC/NRPN value instead of the knob scale. "
        "Hardware effect: changes the parameter on the Syntakt, and the sound with it.",
    ),
    ToolSpec(
        "get_state",
        "Return the parameter values this process knows (raw CC/NRPN values) for track 1-12, FX track 13, or all "
        "tracks: values it sent and MIDI feedback it received. "
        "Hardware effect: none. This is a process-local mirror, not a readback of the device.",
        connect=False,
    ),
    ToolSpec(
        "listen",
        "Listen for duration seconds for Syntakt CC/NRPN parameter feedback and update the process-local mirror "
        "with the raw values received. "
        "Hardware effect: none; this only reads. "
        "The device must have SEND CC/NRPN enabled, a setting that is on-device only.",
    ),
    ToolSpec(
        "set_mute",
        "Mute (muted=true) or unmute (muted=false) Syntakt track 1-12. "
        "Hardware effect: changes the track mute on the Syntakt.",
    ),
    ToolSpec(
        "set_solo",
        "Solo (solo=true) or unsolo (solo=false) Syntakt track 1-12. "
        "Hardware effect: changes the track solo on the Syntakt.",
    ),
    ToolSpec(
        "set_level",
        "Set the level of Syntakt track 1-12 to level 0-127. "
        "Hardware effect: changes the track level on the Syntakt.",
    ),
    ToolSpec(
        "set_machine",
        "Set the machine of Syntakt track 1-12 by name, such as BD Hard. "
        "Hardware effect: changes the track machine on the Syntakt.",
    ),
    ToolSpec(
        "select_pattern",
        "Select Syntakt pattern 1-16 in bank A-H with MIDI Program Change. "
        "Hardware effect: changes the active pattern on the Syntakt when it receives program change, "
        "a setting that is on-device only.",
    ),
    ToolSpec(
        "transport",
        "Send MIDI Start, Stop, or Continue (action start, stop or continue). "
        "Hardware effect: starts, stops or continues Syntakt playback when it receives MIDI transport, "
        "a setting that is on-device only.",
    ),
    ToolSpec(
        "set_tempo",
        "Send ticks MIDI clock ticks (24 per quarter note) at bpm BPM, then stop. "
        "Hardware effect: clocks the Syntakt while it follows MIDI clock; "
        "the tempo stored on the device does not change.",
    ),
    ToolSpec(
        "trigger",
        "Trigger Syntakt track 1-12 with a note on the auto channel at velocity 0-127 (default 100). "
        "Hardware effect: the Syntakt plays a sound.",
    ),
    ToolSpec(
        "play_note",
        "Play MIDI note 0-127 on Syntakt track 1-12 at velocity 0-127 (default 100), "
        "then send note-off after duration seconds. "
        "Hardware effect: the Syntakt plays a sound.",
    ),
    ToolSpec(
        "play_pattern",
        "Play a JSON pattern file repeats times at bpm BPM (default: the pattern's tempo, else 120). "
        "clock_source internal sends MIDI clock from the computer; incoming follows the Syntakt's clock. "
        "wait_for_start waits for the Syntakt's MIDI Start; seed fixes hit probability. "
        "Hardware effect: the Syntakt plays the notes and parameter changes. "
        "The device's sequencer is not written; direct step editing is on-device only.",
    ),
    ToolSpec(
        "record_pattern",
        "Play a JSON pattern file for the Syntakt to capture in live record mode. "
        "By default it follows the Syntakt's incoming clock and waits for its MIDI Start; bpm is in BPM. "
        "Arm REC + PLAY on-device first. "
        "Hardware effect: the Syntakt plays the pattern and records it into its active pattern.",
    ),
    ToolSpec(
        "snapshot_save",
        "Save the parameter values this process knows to a YAML snapshot file, "
        "for track 1-12, FX track 13, or all tracks. "
        "Hardware effect: none. It stores the process-local mirror and does not read the complete device state.",
    ),
    ToolSpec(
        "snapshot_apply",
        "Send the values in a YAML snapshot file to the Syntakt, for track 1-12, FX track 13, or all tracks. "
        "Hardware effect: changes those parameters on the Syntakt; only saved values are applied.",
    ),
    ToolSpec(
        "sysex_receive",
        "Collect SysEx frames the Syntakt is already sending until none arrives for timeout seconds, "
        "and save each frame with JSON metadata (several frames go to numbered files). "
        "Start the dump on-device at SETTINGS > SYSEX DUMP. "
        "Hardware effect: none; this only reads.",
    ),
    ToolSpec(
        "sysex_send",
        "Send a stored SysEx frame file to the Syntakt. "
        "Hardware effect: the device decides how to apply the dump and may replace data stored on it.",
    ),
    ToolSpec(
        "identify",
        "Ask the connected device for its identity and software version with Elektron RPC, "
        "falling back to a Universal Identity request. "
        "Hardware effect: none; the requests only read device information.",
    ),
    ToolSpec(
        "panic",
        "Send All Notes Off on every Syntakt track channel, the FX channel and the auto channel. "
        "Hardware effect: silences notes that are still sounding on the Syntakt.",
    ),
)


_LIVE_REQUIREMENT = (
    "Needs Ableton Live running with AbletonOSC enabled as a Control Surface; no MIDI port is opened. "
    "The Syntakt Overbridge plugin's parameters appear in Live only after Configure on the plugin."
)

LIVE_TOOL_SPECS = (
    ToolSpec(
        "live_status",
        "Report whether Ableton Live answers, its tempo in BPM, whether it is playing, and its tracks "
        "(index from 0 and name). available is false when Live does not answer. "
        "Live effect: none; this only reads.",
    ),
    ToolSpec(
        "live_set_tempo",
        "Set the Ableton Live song tempo to bpm BPM and return the tempo Live reports. "
        "Live effect: changes the song tempo.",
    ),
    ToolSpec(
        "live_transport",
        "Start or stop Ableton Live playback (action start or stop). "
        "Live effect: starts or stops the song.",
    ),
    ToolSpec(
        "live_push_pattern",
        "Load a Syntakt pattern JSON file and write it into Ableton Live: one new MIDI track named Syntakt T<n> "
        "per Syntakt track 1-12 that has hits, each holding a clip named after the pattern in clip slot slot "
        "(from 0). seed fixes hit probability. With routing=true each track's MIDI output goes to the track "
        "holding the Syntakt Overbridge plugin, channel <n>-Syntakt, when Live offers it; the result lists any "
        "routing to set by hand. "
        "Live effect: adds MIDI tracks and clips and changes their output routing. "
        "The Syntakt's own sequencer is not written; direct step editing is on-device only.",
    ),
    ToolSpec(
        "live_pull_clip",
        "Read the MIDI clip in Ableton Live track track, clip slot slot (both from 0) and return it as Syntakt "
        "pattern JSON with every note on Syntakt track syntakt_track 1-12, snapped to steps with micro timing. "
        "Live effect: none; this only reads.",
    ),
    ToolSpec(
        "live_fire_clip",
        "Launch the clip in Ableton Live track track, clip slot slot (both from 0). "
        "Live effect: the clip starts playing.",
    ),
    ToolSpec(
        "live_stop_clip",
        "Stop the clip in Ableton Live track track, clip slot slot (both from 0). "
        "Live effect: the clip stops playing.",
    ),
    ToolSpec(
        "live_overbridge_parameters",
        "Find the Syntakt Overbridge plugin in Ableton Live and list its parameter names. "
        "Live effect: none; this only reads.",
    ),
    ToolSpec(
        "live_get_overbridge_parameter",
        "Read one Syntakt Overbridge plugin parameter in Ableton Live by name, or a unique part of the name, "
        "in the parameter's own range. "
        "Live effect: none; this only reads.",
    ),
    ToolSpec(
        "live_set_overbridge_parameter",
        "Set one Syntakt Overbridge plugin parameter in Ableton Live by name, or a unique part of the name, "
        "to value in the parameter's own range. "
        "Live effect: changes the plugin parameter, and through Overbridge the sound on the Syntakt.",
    ),
    ToolSpec(
        "live_create_stem_tracks",
        "Create one Ableton Live audio track per Syntakt Overbridge output (Main and tracks 1-12), with input "
        "routed to the plugin track where AbletonOSC allows; the result lists any routing to set by hand. "
        "Live effect: adds 13 audio tracks.",
    ),
)


class SyntaktTools:
    """The MCP tool implementations. They share one connection whose ports open on first hardware use."""

    def __init__(self, backend, config: DeviceConfig, table: ParameterTable, state: SyntaktState):
        self.backend = backend
        self.config = config
        self.table = table
        self.connection = SyntaktConnection(backend, config, table, open_ports=False)
        self.control = SyntaktControl(self.connection, state)

    def ensure_connection(self) -> None:
        """Open the MIDI ports if they are not open yet."""
        if self.connection.output is not None:
            return
        opened = SyntaktConnection(self.backend, self.config, self.table)
        self.connection.input = opened.input
        self.connection.output = opened.output
        opened.input = None
        opened.output = None

    def list_ports(self) -> dict:
        return {"inputs": self.backend.input_names(), "outputs": self.backend.output_names()}

    def status(self) -> dict:
        return {
            "port_match": self.config.port_match,
            "inputs": self.backend.input_names(),
            "outputs": self.backend.output_names(),
            "parameter_count": len(self.table.parameters),
        }

    def find_params(self, query: str) -> list[dict]:
        return [parameter.__dict__ for parameter in self.table.search(query)]

    def set_param(self, parameter: str | int, value: int | float | str, track: int = 1,
                  machine: str | None = None, raw: bool = False) -> dict:
        self.control.set_param(parameter, value, track, machine=machine, raw=raw)
        return {"ok": True}

    def get_state(self, track: int | None = None) -> dict:
        return self.control.get_state(track)

    def listen(self, duration: float = 1.0) -> list[dict]:
        return self.control.listen(duration)

    def set_mute(self, track: int, muted: bool = True) -> dict:
        self.control.set_mute(track, muted)
        return {"ok": True}

    def set_solo(self, track: int, solo: bool = True) -> dict:
        self.control.set_solo(track, solo)
        return {"ok": True}

    def set_level(self, track: int, level: int) -> dict:
        self.control.set_level(track, level)
        return {"ok": True}

    def set_machine(self, track: int, machine: str) -> dict:
        self.control.set_machine(track, machine)
        return {"ok": True}

    def select_pattern(self, pattern: int, bank: str = "A") -> dict:
        self.control.select_pattern(pattern, bank)
        return {"ok": True}

    def transport(self, action: str) -> dict:
        self.control.transport(action)
        return {"ok": True}

    def set_tempo(self, bpm: float, ticks: int = 24) -> dict:
        ClockSender(self.connection.output, bpm).run(ticks)
        return {"bpm": bpm, "ticks": ticks}

    def trigger(self, track: int, velocity: int = 100) -> dict:
        self.control.trigger(track, velocity)
        return {"ok": True}

    def play_note(self, note: int, track: int = 1, velocity: int = 100, duration: float = 0.1) -> dict:
        self.control.play_note(note, track, velocity, duration)
        return {"ok": True}

    def play_pattern(self, path: str, bpm: float | None = None, seed: int | None = None,
                     clock_source: str = "internal", repeats: int = 1, wait_for_start: bool = False) -> dict:
        pattern = Pattern.from_json(Path(path))
        PatternPlayer(self.connection).play(
            pattern, bpm=bpm, seed=seed, clock_source=clock_source, repeats=repeats, wait_for_start=wait_for_start,
        )
        return {"ok": True}

    def record_pattern(self, path: str, bpm: float | None = None, seed: int | None = None,
                       clock_source: str = "incoming", repeats: int = 1, wait_for_start: bool = True) -> dict:
        pattern = Pattern.from_json(Path(path))
        instructions = PatternPlayer(self.connection).record_pattern(
            pattern, bpm=bpm, seed=seed, clock_source=clock_source, repeats=repeats, wait_for_start=wait_for_start,
        )
        return {"instructions": instructions}

    def snapshot_save(self, path: str, track: int | None = None) -> dict:
        snapshot.save(self.control, path, track)
        return {"saved": path}

    def snapshot_apply(self, path: str, track: int | None = None) -> dict:
        snapshot.apply(self.control, path, track)
        return {"applied": path}

    def sysex_receive(self, path: str, timeout: float = 10.0) -> list[dict]:
        frames = sysex.receive(self.connection.input, timeout)
        paths = frame_paths(path, len(frames))
        return [{"path": str(target), **sysex.save(frame, target)} for frame, target in zip(frames, paths)]

    def sysex_send(self, path: str) -> dict:
        sysex.send(self.connection.output, sysex.load(path))
        return {"sent": path}

    def identify(self) -> dict:
        return identify(ElektronRPC(self.connection.input, self.connection.output), self.connection.output)

    def panic(self) -> dict:
        self.control.panic()
        return {"ok": True}


class LiveTools:
    """The live_ MCP tools. They share one UDP connection to AbletonOSC that opens on first use."""

    def __init__(self, osc_factory):
        self._osc_factory = osc_factory
        self._osc = None

    def ensure_connection(self) -> None:
        """Open the UDP connection to Live if it is not open yet."""
        if self._osc is None:
            self._osc = self._osc_factory()

    def close(self) -> None:
        if self._osc is not None:
            self._osc.close()
        self._osc = None

    def live_status(self) -> dict:
        return actions.live_status(self._osc)

    def live_set_tempo(self, bpm: float) -> dict:
        return {"tempo": actions.set_live_tempo(self._osc, bpm)}

    def live_transport(self, action: str) -> dict:
        return {"transport": actions.live_transport(self._osc, action)}

    def live_push_pattern(self, path: str, slot: int = 0, seed: int | None = None, routing: bool = True) -> dict:
        return actions.push_pattern(self._osc, path, slot=slot, seed=seed, routing=routing)

    def live_pull_clip(self, track: int, slot: int, syntakt_track: int) -> dict:
        return actions.pull_clip(self._osc, track, slot, syntakt_track)

    def live_fire_clip(self, track: int, slot: int) -> dict:
        actions.fire_clip(self._osc, track, slot)
        return {"ok": True}

    def live_stop_clip(self, track: int, slot: int) -> dict:
        actions.stop_clip(self._osc, track, slot)
        return {"ok": True}

    def live_overbridge_parameters(self) -> dict:
        return actions.overbridge_parameters(self._osc)

    def live_get_overbridge_parameter(self, name: str) -> dict:
        return actions.get_overbridge_parameter(self._osc, name)

    def live_set_overbridge_parameter(self, name: str, value: float) -> dict:
        return actions.set_overbridge_parameter(self._osc, name, value)

    def live_create_stem_tracks(self) -> list[dict]:
        return actions.create_stem_tracks(self._osc)


def _connected(tools: SyntaktTools, function):
    """Wrap a tool so the MIDI ports open before it runs."""

    @wraps(function)
    def run_connected(*args, **kwargs):
        tools.ensure_connection()
        return function(*args, **kwargs)

    return run_connected


def _register_tool(server: MCPServer, tools: SyntaktTools, spec: ToolSpec) -> None:
    function = getattr(tools, spec.name)
    if spec.connect:
        function = _connected(tools, function)
    server.tool(name=spec.name, description=f"{spec.description} {_LIMIT}")(function)


# Failures a live_ tool expects: Live silent (a TimeoutError, so an OSError), a missing file, plugin or clip, a bad value.
_EXPECTED_LIVE_ERRORS = (OSError, LookupError, ValueError)


@contextmanager
def _live_errors_shown_to_the_model() -> Iterator[None]:
    """Raise expected failures as ToolError, whose message reaches the model; other exceptions stay server-side."""
    try:
        with actions.explain_when_live_is_silent():
            yield
    except _EXPECTED_LIVE_ERRORS as error:
        raise ToolError(str(error)) from error


def _live_connected(tools: LiveTools, function):
    """Wrap a live_ tool so the UDP connection opens before it runs and its expected failures read clearly."""

    @wraps(function)
    def run_connected(*args, **kwargs):
        with _live_errors_shown_to_the_model():
            tools.ensure_connection()
            return function(*args, **kwargs)

    return run_connected


def _register_live_tool(server: MCPServer, tools: LiveTools, spec: ToolSpec) -> None:
    function = _live_connected(tools, getattr(tools, spec.name))
    server.tool(name=spec.name, description=f"{spec.description} {_LIVE_REQUIREMENT}")(function)


def create_server(config=None, *, backend=None, live_osc_factory=None) -> MCPServer:
    """Create a server and its shared process-local MIDI state.

    No MIDI port opens until a hardware tool runs, and no UDP socket until a live_ tool runs.
    """
    config = config or DeviceConfig()
    backend = backend or MidoBackend()
    state = SyntaktState()
    tools = SyntaktTools(backend, config, ParameterTable.load(), state)
    live_tools = LiveTools(live_osc_factory or UdpLiveOSC)
    server = MCPServer("trigwire", instructions=f"Control an Elektron Syntakt over USB MIDI and Ableton Live. {_LIMIT}")
    for spec in TOOL_SPECS:
        _register_tool(server, tools, spec)
    for spec in LIVE_TOOL_SPECS:
        _register_live_tool(server, live_tools, spec)
    server._elektron_connection = tools.connection
    server._elektron_state = state
    server._elektron_live = live_tools
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trigwire-mcp", description="Run the Elektron Syntakt and Ableton Live MCP server over stdio.")
    parser.add_argument("--config", help="YAML device configuration")
    args = parser.parse_args(argv)
    server = create_server(load_config(args.config))
    try:
        server.run("stdio")
    finally:
        server._elektron_connection.close()
        server._elektron_live.close()
    return 0
