"""Command line interface for controlling and inspecting a Syntakt."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from . import snapshot, sysex
from .ableton import actions
from .ableton.osc import LIVE_HOST, LIVE_PORT, REPLY_PORT, UdpLiveOSC
from .clock import ClockSender
from .config import DeviceConfig
from .control import SyntaktControl
from .device import SyntaktConnection
from .midi_io import MidoBackend
from .params import ParameterTable
from .pattern import Pattern
from .player import PatternPlayer
from .rpc import ElektronRPC, identify


INPUT_COMMANDS = {"listen", "sysex_receive", "identify"}
PATTERN_COMMANDS = {"play_pattern", "record_pattern"}


def _reads_input(args) -> bool:
    """Only commands that read from the device open its input port."""
    if args.command in INPUT_COMMANDS:
        return True
    if args.command in PATTERN_COMMANDS:
        return args.clock_source == "incoming" or args.wait_for_start
    return False


def _number_or_label(text: str) -> int | float | str:
    """Read a set_param value: an int, a finite fraction, or else a value label."""
    try:
        return int(text)
    except ValueError:
        pass
    try:
        number = float(text)
    except ValueError:
        return text
    if math.isfinite(number):
        return number
    return text


def frame_paths(base: str | Path, count: int) -> list[Path]:
    """One path for a single frame; numbered siblings (dump-001.syx, ...) for several."""
    base = Path(base)
    if count == 1:
        return [base]
    return [base.with_name(f"{base.stem}-{index:03d}{base.suffix}") for index in range(1, count + 1)]


# Parser construction


def _add_command(subparsers, name: str, help_text: str) -> argparse.ArgumentParser:
    command = subparsers.add_parser(name, help=help_text)
    command.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    return command


def _add_track_switch(subparsers, name: str, help_text: str) -> None:
    command = _add_command(subparsers, name, help_text)
    command.add_argument("track", type=int, help="track 1-12")
    command.add_argument("value", choices=["on", "off"])


def _add_pattern_command(subparsers, name: str, help_text: str) -> None:
    command = _add_command(subparsers, name, help_text)
    command.add_argument("path", help="pattern JSON file")
    command.add_argument("--bpm", type=float, help="tempo in BPM (default: the pattern's tempo, else 120)")
    command.add_argument("--seed", type=int, help="random seed for hit probability")
    command.add_argument("--clock-source", choices=["internal", "incoming"], default="internal")
    command.add_argument("--repeats", type=int, default=1, help="number of pattern passes")
    command.add_argument(
        "--wait-for-start",
        action="store_true",
        help="start on the device's MIDI Start (use with --clock-source incoming)",
    )


def _add_snapshot_command(subparsers, name: str, help_text: str) -> None:
    command = _add_command(subparsers, name, help_text)
    command.add_argument("path", help="YAML snapshot file")
    command.add_argument("--track", type=int, help="only this track (1-12, 13 for FX)")


def _add_inspection_commands(subparsers) -> None:
    _add_command(subparsers, "list_ports", "List available MIDI ports")
    _add_command(subparsers, "status", "Show configured ports and parameter count")
    find_params = _add_command(subparsers, "find_params", "Search the Syntakt parameter table")
    find_params.add_argument("query", help="Search text")


def _add_parameter_commands(subparsers) -> None:
    set_param = _add_command(
        subparsers,
        "set_param",
        "Set a parameter: value on the 0-127 knob scale (fractions for fine parameters), "
        "a value label, or a raw value with --raw",
    )
    set_param.add_argument("parameter")
    set_param.add_argument("value")
    set_param.add_argument("--track", type=int, default=1, help="track 1-12, 13 for FX")
    set_param.add_argument("--machine")
    set_param.add_argument("--raw", action="store_true", help="value is the raw CC/NRPN value")
    get_state = _add_command(subparsers, "get_state", "Show values known in this process")
    get_state.add_argument("--track", type=int)
    listen = _add_command(subparsers, "listen", "Capture incoming parameter feedback")
    listen.add_argument("--duration", type=float, default=1.0, help="seconds")


def _add_track_commands(subparsers) -> None:
    _add_track_switch(subparsers, "set_mute", "Set track mute")
    _add_track_switch(subparsers, "set_solo", "Set track solo")
    set_level = _add_command(subparsers, "set_level", "Set track level")
    set_level.add_argument("track", type=int, help="track 1-12")
    set_level.add_argument("value", type=int, help="level 0-127")
    set_machine = _add_command(subparsers, "set_machine", "Set track machine")
    set_machine.add_argument("track", type=int, help="track 1-12")
    set_machine.add_argument("value", type=str, help="machine name")


def _add_transport_commands(subparsers) -> None:
    select_pattern = _add_command(subparsers, "select_pattern", "Select a pattern")
    select_pattern.add_argument("pattern", type=int, help="pattern 1-16")
    select_pattern.add_argument("--bank", default="A", help="bank A-H")
    transport = _add_command(subparsers, "transport", "Control transport")
    transport.add_argument("action", choices=["start", "stop", "continue"])
    set_tempo = _add_command(subparsers, "set_tempo", "Send MIDI clock")
    set_tempo.add_argument("bpm", type=float, help="tempo in BPM")
    set_tempo.add_argument("--ticks", type=int, default=24, help="clock ticks to send (24 per quarter note)")


def _add_note_commands(subparsers) -> None:
    trigger = _add_command(subparsers, "trigger", "Trigger a drum track")
    trigger.add_argument("track", type=int, help="track 1-12")
    trigger.add_argument("--velocity", type=int, help="velocity 0-127")
    play_note = _add_command(subparsers, "play_note", "Play a chromatic note")
    play_note.add_argument("note", type=int, help="MIDI note 0-127")
    play_note.add_argument("--track", type=int, default=1, help="track 1-12")
    play_note.add_argument("--velocity", type=int, help="velocity 0-127")
    play_note.add_argument("--duration", type=float, default=0.1, help="seconds before note-off")


def _add_file_commands(subparsers) -> None:
    _add_pattern_command(subparsers, "play_pattern", "Play a pattern from JSON")
    _add_pattern_command(subparsers, "record_pattern", "Play a pattern from JSON for on-device live recording")
    _add_snapshot_command(subparsers, "snapshot_save", "Save known state to YAML")
    _add_snapshot_command(subparsers, "snapshot_apply", "Apply a YAML snapshot")
    sysex_receive = _add_command(subparsers, "sysex_receive", "Receive and save a SysEx dump")
    sysex_receive.add_argument("path")
    sysex_receive.add_argument("--timeout", type=float, default=10.0, help="seconds")
    sysex_send = _add_command(subparsers, "sysex_send", "Send a saved SysEx dump")
    sysex_send.add_argument("path")


def _add_device_commands(subparsers) -> None:
    _add_command(subparsers, "identify", "Identify the connected device")
    _add_command(subparsers, "panic", "Send all notes off")


def _add_live_clip_address(command: argparse.ArgumentParser) -> None:
    command.add_argument("track", type=int, help="Live track index, from 0")
    command.add_argument("slot", type=int, help="Live clip slot (scene) index, from 0")


def _add_live_song_commands(live_commands) -> None:
    _add_command(live_commands, "status", "Show whether Live answers, its tempo, transport and tracks")
    tempo = _add_command(live_commands, "tempo", "Set the Live tempo")
    tempo.add_argument("bpm", type=float, help="tempo in BPM")
    _add_command(live_commands, "start", "Start Live playback")
    _add_command(live_commands, "stop", "Stop Live playback")


def _add_live_clip_commands(live_commands) -> None:
    push = _add_command(live_commands, "push", "Write a pattern into new Live MIDI tracks routed to the Syntakt")
    push.add_argument("path", help="pattern JSON file")
    push.add_argument("--slot", type=int, default=0, help="clip slot (scene) index, from 0")
    push.add_argument("--seed", type=int, help="random seed for hit probability")
    push.add_argument("--no-routing", dest="routing", action="store_false",
                      help="leave the output routing of the new tracks as Live sets it")
    pull = _add_command(live_commands, "pull", "Read a Live MIDI clip as pattern JSON for one Syntakt track")
    _add_live_clip_address(pull)
    pull.add_argument("syntakt_track", type=int, help="Syntakt track 1-12 for the hits")
    pull.add_argument("--output", help="write the pattern JSON to this file")
    _add_live_clip_address(_add_command(live_commands, "fire", "Launch a Live clip"))
    _add_live_clip_address(_add_command(live_commands, "stop-clip", "Stop a Live clip"))


def _add_live_overbridge_commands(live_commands) -> None:
    _add_command(live_commands, "ob-params", "List the Syntakt Overbridge plugin parameters")
    ob_get = _add_command(live_commands, "ob-get", "Read a Syntakt Overbridge plugin parameter")
    ob_get.add_argument("name", help="parameter name, or a unique part of it")
    ob_set = _add_command(live_commands, "ob-set", "Set a Syntakt Overbridge plugin parameter")
    ob_set.add_argument("name", help="parameter name, or a unique part of it")
    ob_set.add_argument("value", type=float, help="value in the plugin parameter's own range")
    _add_command(live_commands, "stems", "Create one audio track per Syntakt Overbridge output")


def _add_live_commands(subparsers) -> None:
    live = _add_command(subparsers, "live", "Control Ableton Live through AbletonOSC (no MIDI port opens)")
    live.add_argument("--host", default=LIVE_HOST, help=f"AbletonOSC host (default {LIVE_HOST})")
    live.add_argument("--port", type=int, default=LIVE_PORT, help=f"AbletonOSC port (default {LIVE_PORT})")
    live.add_argument("--reply-port", type=int, default=REPLY_PORT,
                      help=f"local port for Live's replies (default {REPLY_PORT})")
    live_commands = live.add_subparsers(dest="live_command", required=True)
    _add_live_song_commands(live_commands)
    _add_live_clip_commands(live_commands)
    _add_live_overbridge_commands(live_commands)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="trigwire", description="Control and inspect an Elektron Syntakt over MIDI.")
    parser.add_argument("--config", help="YAML device configuration")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    subparsers = parser.add_subparsers(dest="command", required=True)
    _add_inspection_commands(subparsers)
    _add_parameter_commands(subparsers)
    _add_track_commands(subparsers)
    _add_transport_commands(subparsers)
    _add_note_commands(subparsers)
    _add_file_commands(subparsers)
    _add_device_commands(subparsers)
    _add_live_commands(subparsers)
    return parser


# Commands that need no device connection: (args, backend, config) -> result


def _list_ports(args, backend, config):
    return {"inputs": backend.input_names(), "outputs": backend.output_names()}


def _status(args, backend, config):
    return {
        "port_match": config.port_match,
        "inputs": backend.input_names(),
        "outputs": backend.output_names(),
        "parameter_count": len(ParameterTable.load().parameters),
    }


def _find_params(args, backend, config):
    return [parameter.__dict__ for parameter in ParameterTable.load().search(args.query)]


OFFLINE_COMMANDS = {
    "list_ports": _list_ports,
    "status": _status,
    "find_params": _find_params,
}


# Commands that talk to the device: (args, connection, control) -> result


def _set_param(args, connection, control):
    control.set_param(args.parameter, _number_or_label(args.value), args.track, machine=args.machine, raw=args.raw)
    return {"ok": True}


def _get_state(args, connection, control):
    return control.get_state(args.track)


def _listen(args, connection, control):
    return control.listen(args.duration)


def _set_mute(args, connection, control):
    control.set_mute(args.track, args.value == "on")
    return {"ok": True}


def _set_solo(args, connection, control):
    control.set_solo(args.track, args.value == "on")
    return {"ok": True}


def _set_level(args, connection, control):
    control.set_level(args.track, args.value)
    return {"ok": True}


def _set_machine(args, connection, control):
    control.set_machine(args.track, args.value)
    return {"ok": True}


def _select_pattern(args, connection, control):
    control.select_pattern(args.pattern, args.bank)
    return {"ok": True}


def _transport(args, connection, control):
    control.transport(args.action)
    return {"ok": True}


def _set_tempo(args, connection, control):
    ClockSender(connection.output, args.bpm).run(args.ticks)
    return {"bpm": args.bpm, "ticks": args.ticks}


def _trigger(args, connection, control):
    control.trigger(args.track, args.velocity)
    return {"ok": True}


def _play_note(args, connection, control):
    control.play_note(args.note, args.track, args.velocity, args.duration)
    return {"ok": True}


def _playback_options(args) -> dict:
    return {
        "bpm": args.bpm,
        "seed": args.seed,
        "clock_source": args.clock_source,
        "repeats": args.repeats,
        "wait_for_start": args.wait_for_start,
    }


def _play_pattern(args, connection, control):
    pattern = Pattern.from_json(Path(args.path))
    PatternPlayer(connection).play(pattern, **_playback_options(args))
    return {"ok": True}


def _record_pattern(args, connection, control):
    pattern = Pattern.from_json(Path(args.path))
    instructions = PatternPlayer(connection).record_pattern(pattern, **_playback_options(args))
    return {"instructions": instructions}


def _snapshot_save(args, connection, control):
    snapshot.save(control, args.path, args.track)
    return {"saved": args.path}


def _snapshot_apply(args, connection, control):
    snapshot.apply(control, args.path, args.track)
    return {"applied": args.path}


def _sysex_receive(args, connection, control):
    frames = sysex.receive(connection.input, args.timeout)
    paths = frame_paths(args.path, len(frames))
    return [{"path": str(path), "metadata": sysex.save(frame, path)} for frame, path in zip(frames, paths)]


def _sysex_send(args, connection, control):
    sysex.send(connection.output, sysex.load(args.path))
    return {"sent": args.path}


def _identify(args, connection, control):
    return identify(ElektronRPC(connection.input, connection.output), connection.output)


def _panic(args, connection, control):
    control.panic()
    return {"ok": True}


DEVICE_COMMANDS = {
    "set_param": _set_param,
    "get_state": _get_state,
    "listen": _listen,
    "set_mute": _set_mute,
    "set_solo": _set_solo,
    "set_level": _set_level,
    "set_machine": _set_machine,
    "select_pattern": _select_pattern,
    "transport": _transport,
    "set_tempo": _set_tempo,
    "trigger": _trigger,
    "play_note": _play_note,
    "play_pattern": _play_pattern,
    "record_pattern": _record_pattern,
    "snapshot_save": _snapshot_save,
    "snapshot_apply": _snapshot_apply,
    "sysex_receive": _sysex_receive,
    "sysex_send": _sysex_send,
    "identify": _identify,
    "panic": _panic,
}


# Ableton Live commands: (args, osc) -> result


def _live_status(args, osc):
    return actions.live_status(osc)


def _live_tempo(args, osc):
    return {"tempo": actions.set_live_tempo(osc, args.bpm)}


def _live_start(args, osc):
    return {"transport": actions.live_transport(osc, "start")}


def _live_stop(args, osc):
    return {"transport": actions.live_transport(osc, "stop")}


def _live_push(args, osc):
    return actions.push_pattern(osc, args.path, slot=args.slot, seed=args.seed, routing=args.routing)


def _live_pull(args, osc):
    pattern = actions.pull_clip(osc, args.track, args.slot, args.syntakt_track)
    if args.output is None:
        return pattern
    Path(args.output).write_text(json.dumps(pattern, indent=2) + "\n", encoding="utf-8")
    return {"saved": args.output}


def _live_fire(args, osc):
    actions.fire_clip(osc, args.track, args.slot)
    return {"ok": True}


def _live_stop_clip(args, osc):
    actions.stop_clip(osc, args.track, args.slot)
    return {"ok": True}


def _live_ob_params(args, osc):
    return actions.overbridge_parameters(osc)


def _live_ob_get(args, osc):
    return actions.get_overbridge_parameter(osc, args.name)


def _live_ob_set(args, osc):
    return actions.set_overbridge_parameter(osc, args.name, args.value)


def _live_stems(args, osc):
    return actions.create_stem_tracks(osc)


LIVE_COMMANDS = {
    "status": _live_status,
    "tempo": _live_tempo,
    "start": _live_start,
    "stop": _live_stop,
    "push": _live_push,
    "pull": _live_pull,
    "fire": _live_fire,
    "stop-clip": _live_stop_clip,
    "ob-params": _live_ob_params,
    "ob-get": _live_ob_get,
    "ob-set": _live_ob_set,
    "stems": _live_stems,
}


# Running a command


def _output(value, as_json: bool) -> None:
    indent = None if as_json else 2
    print(json.dumps(value, default=str, sort_keys=True, indent=indent))


def load_config(path: str | None) -> DeviceConfig:
    if path:
        return DeviceConfig.from_yaml(path)
    return DeviceConfig()


def _run_device_command(args, backend, config):
    """Open the ports the command needs, run it, and always close them."""
    connection = SyntaktConnection(backend, config, ParameterTable.load(), open_input=_reads_input(args))
    try:
        control = SyntaktControl(connection)
        return DEVICE_COMMANDS[args.command](args, connection, control)
    finally:
        connection.close()


def _run_live_command(args, live_osc_factory):
    """Open the UDP connection to Live, run the command, and always close it. No MIDI port opens."""
    osc = live_osc_factory(args.host, args.port, args.reply_port)
    try:
        with actions.explain_when_live_is_silent():
            return LIVE_COMMANDS[args.live_command](args, osc)
    finally:
        osc.close()


def _run_command(args, backend, config):
    if args.command in OFFLINE_COMMANDS:
        return OFFLINE_COMMANDS[args.command](args, backend, config)
    return _run_device_command(args, backend, config)


def _run(args, backend, live_osc_factory):
    if args.command == "live":
        return _run_live_command(args, live_osc_factory or UdpLiveOSC)
    return _run_command(args, backend or MidoBackend(), load_config(args.config))


def main(argv: list[str] | None = None, *, backend=None, live_osc_factory=None) -> int:
    """Run one command. live_osc_factory(host, port, reply_port) opens the connection to Live for `live` commands."""
    args = _parser().parse_args(argv)
    result = _run(args, backend, live_osc_factory)
    _output(result, args.json)
    return 0
