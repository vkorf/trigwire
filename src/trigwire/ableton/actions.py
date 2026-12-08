"""Ableton Live operations shared by the CLI and the MCP server. Each one takes a `LiveOSC` and returns plain data.

Track and slot indexes are 0-based, as in AbletonOSC. Syntakt tracks are 1-12.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from trigwire.ableton import overbridge
from trigwire.ableton.clips import (
    STEPS_PER_BEAT,
    ClipNote,
    clip_to_hits,
    pattern_length_beats,
    pattern_to_clips,
    read_clip,
    write_clip,
)
from trigwire.ableton.osc import LIVE_HOST, LIVE_PORT, REPLY_PORT, LiveNotResponding, LiveOSC
from trigwire.ableton.overbridge import SyntaktPlugin, SyntaktPluginNotFound, find_syntakt_plugin
from trigwire.ableton.session import LiveSession
from trigwire.pattern import Hit, Pattern

TRANSPORT_ACTIONS = ("start", "stop")
MIN_PULLED_PATTERN_STEPS = 16
LIVE_SETUP_HINT = (
    "Check that Ableton Live is running, that AbletonOSC is selected as a Control Surface in Live's settings "
    f"(Link, Tempo & MIDI), and that UDP reaches it: by default host {LIVE_HOST}, port {LIVE_PORT} to Live and "
    f"port {REPLY_PORT} for its replies."
)
PLUGIN_MISSING_STEP = (
    "put the Syntakt Overbridge plugin on a track by hand (AbletonOSC cannot insert devices), "
    "then route the Syntakt tracks to it"
)


@contextmanager
def explain_when_live_is_silent() -> Iterator[None]:
    """Re-raise LiveNotResponding with what to check, so the person or agent knows how to fix it."""
    try:
        yield
    except LiveNotResponding as error:
        raise LiveNotResponding(f"{error}. {LIVE_SETUP_HINT}") from error


def syntakt_track_name(syntakt_track: int) -> str:
    return f"Syntakt T{syntakt_track}"


def syntakt_routing_channel(syntakt_track: int) -> str:
    return f"{syntakt_track}-Syntakt"


# Song


def live_status(osc: LiveOSC) -> dict:
    """Tempo, transport and tracks; `available` is False, with empty values, when Live does not answer."""
    try:
        return _read_status(osc)
    except LiveNotResponding:
        return {"available": False, "tempo": None, "playing": None, "tracks": []}


def set_live_tempo(osc: LiveOSC, bpm: float) -> float:
    """Set the Live tempo and return the tempo Live reports back."""
    session = LiveSession(osc)
    session.tempo = bpm
    return session.tempo


def live_transport(osc: LiveOSC, action: str) -> str:
    session = LiveSession(osc)
    if action == "start":
        session.start()
    elif action == "stop":
        session.stop()
    else:
        raise ValueError(f"transport action must be one of {', '.join(TRANSPORT_ACTIONS)}, got {action!r}")
    return action


def _read_status(osc: LiveOSC) -> dict:
    session = LiveSession(osc)
    return {
        "available": True,
        "tempo": session.tempo,
        "playing": bool(osc.query("/live/song/get/is_playing")[0]),
        "tracks": [{"index": track.index, "name": track.name} for track in session.tracks()],
    }


# Clips


def push_pattern(osc: LiveOSC, pattern_path: str | Path, slot: int = 0, seed: int | None = None,
                 routing: bool = True) -> dict:
    """Write a pattern into new MIDI tracks, one per Syntakt track with hits, each routed to the Overbridge plugin."""
    _require_index("slot", slot)
    pattern = Pattern.from_json(Path(pattern_path))
    clips = pattern_to_clips(pattern, seed=seed)
    plugin = _plugin_or_none(osc) if routing and clips else None
    session = LiveSession(osc)
    tracks = [_push_track(osc, session, pattern, slot, number, notes) for number, notes in clips.items()]
    if routing:
        tracks = [_route_track(session, plugin, track) for track in tracks]
    return {
        "pattern": pattern.name,
        "slot": slot,
        "length_beats": pattern_length_beats(pattern),
        "tracks": tracks,
        "manual_steps": _manual_routing_steps(plugin, tracks) if routing else [],
    }


def pull_clip(osc: LiveOSC, track: int, slot: int, syntakt_track: int) -> dict:
    """The clip in a Live slot as pattern JSON data for one Syntakt track, ready for `Pattern.from_dict`."""
    hits = clip_to_hits(read_clip(osc, track, slot), syntakt_track)
    data = {
        "name": _clip_name(osc, track, slot),
        "length": _pulled_length(_clip_length_steps(osc, track, slot), hits),
        "hits": [_hit_data(hit) for hit in hits],
    }
    Pattern.from_dict(data)
    return data


def fire_clip(osc: LiveOSC, track: int, slot: int) -> None:
    _require_clip_address(track, slot)
    osc.send("/live/clip/fire", track, slot)


def stop_clip(osc: LiveOSC, track: int, slot: int) -> None:
    _require_clip_address(track, slot)
    osc.send("/live/clip/stop", track, slot)


def _push_track(osc: LiveOSC, session: LiveSession, pattern: Pattern, slot: int, syntakt_track: int,
                notes: list[ClipNote]) -> dict:
    name = syntakt_track_name(syntakt_track)
    track_index = session.create_midi_track(name)
    write_clip(osc, track_index, slot, notes, pattern_length_beats(pattern), name=pattern.name)
    return {
        "syntakt_track": syntakt_track,
        "track_index": track_index,
        "name": name,
        "clip": {"slot": slot, "name": pattern.name, "notes": len(notes)},
    }


def _plugin_or_none(osc: LiveOSC) -> SyntaktPlugin | None:
    try:
        return find_syntakt_plugin(osc)
    except SyntaktPluginNotFound:
        return None


def _route_track(session: LiveSession, plugin: SyntaktPlugin | None, track: dict) -> dict:
    routing_type = _plugin_routing_type(session, plugin, track["track_index"]) if plugin else None
    if routing_type is not None:
        session.set_output_routing_type(track["track_index"], routing_type)
    channel = _syntakt_channel(session, track) if routing_type is not None else None
    if channel is not None:
        session.set_output_routing_channel(track["track_index"], channel)
    return {**track, "output_routing_type": routing_type, "output_routing_channel": channel}


def _plugin_routing_type(session: LiveSession, plugin: SyntaktPlugin, track_index: int) -> str | None:
    """Live lists a track as a routing target by its name, or by its 1-based number and name such as "1-Syntakt"."""
    wanted = {plugin.track_name, f"{plugin.track_index + 1}-{plugin.track_name}"}
    return next((option for option in session.output_routing_types(track_index) if option in wanted), None)


def _syntakt_channel(session: LiveSession, track: dict) -> str | None:
    channel = syntakt_routing_channel(track["syntakt_track"])
    return channel if channel in session.output_routing_channels(track["track_index"]) else None


def _manual_routing_steps(plugin: SyntaktPlugin | None, tracks: list[dict]) -> list[str]:
    if tracks and plugin is None:
        return [PLUGIN_MISSING_STEP]
    steps = []
    for track in tracks:
        if track["output_routing_type"] is None:
            steps.append(f"set MIDI To of '{track['name']}' to the track '{plugin.track_name}'")
        if track["output_routing_channel"] is None:
            channel = syntakt_routing_channel(track["syntakt_track"])
            steps.append(f"set the MIDI To channel of '{track['name']}' to '{channel}'")
    return steps


def _clip_name(osc: LiveOSC, track: int, slot: int) -> str:
    name = str(osc.query("/live/clip/get/name", track, slot)[2])
    return name if name.strip() else f"Live track {track} slot {slot}"


def _clip_length_steps(osc: LiveOSC, track: int, slot: int) -> int | None:
    """The clip length in steps, or None when this AbletonOSC version does not answer the query."""
    try:
        length_beats = osc.query("/live/clip/get/length", track, slot)[2]
    except LiveNotResponding:
        return None
    return round(float(length_beats) * STEPS_PER_BEAT)


def _pulled_length(clip_steps: int | None, hits: list[Hit]) -> int:
    steps_needed_by_hits = max((hit.step + 1 for hit in hits), default=0)
    return max(MIN_PULLED_PATTERN_STEPS, clip_steps or 0, steps_needed_by_hits)


def _hit_data(hit: Hit) -> dict:
    return {
        "step": hit.step,
        "track": hit.track,
        "note": hit.note,
        "velocity": hit.velocity,
        "micro": hit.micro,
        "step_length": hit.step_length,
    }


# Overbridge plugin


def overbridge_parameters(osc: LiveOSC) -> dict:
    plugin = find_syntakt_plugin(osc)
    parameters = overbridge.list_parameters(osc, plugin.track_index, plugin.device_index)
    return {**asdict(plugin), "parameters": parameters}


def get_overbridge_parameter(osc: LiveOSC, name: str) -> dict:
    plugin = find_syntakt_plugin(osc)
    value = overbridge.get_parameter(osc, plugin.track_index, plugin.device_index, name)
    return {"parameter": name, "value": value}


def set_overbridge_parameter(osc: LiveOSC, name: str, value: float) -> dict:
    plugin = find_syntakt_plugin(osc)
    index = overbridge.set_parameter(osc, plugin.track_index, plugin.device_index, name, value)
    return {"parameter": name, "index": index, "value": float(value)}


def create_stem_tracks(osc: LiveOSC) -> list[dict]:
    return [{**asdict(report), "manual_steps": list(report.manual_steps)} for report in overbridge.stem_tracks(osc)]


# Validation


def _require_index(label: str, value: object) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be an integer >= 0, got {value!r}")


def _require_clip_address(track: object, slot: object) -> None:
    _require_index("track", track)
    _require_index("slot", slot)
