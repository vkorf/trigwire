"""Ableton Live operations shared by the CLI and the MCP server. Each one takes a `LiveOSC` and returns plain data.

Track and slot indexes are 0-based, as in AbletonOSC. Device tracks are numbered as on the device (1-12 on the
Syntakt); the device profile (the Syntakt by default) names the tracks and the Overbridge plugin.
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
from trigwire.ableton.overbridge import OverbridgePlugin, PluginNotFound, device_track_name, find_plugin, plugin_name
from trigwire.ableton.session import LiveSession
from trigwire.devices import DeviceProfile, default_profile
from trigwire.pattern import Hit, Pattern

TRANSPORT_ACTIONS = ("start", "stop")
MIN_PULLED_PATTERN_STEPS = 16
LIVE_SETUP_HINT = (
    "Check that Ableton Live is running, that AbletonOSC is selected as a Control Surface in Live's settings "
    f"(Link, Tempo & MIDI), and that UDP reaches it: by default host {LIVE_HOST}, port {LIVE_PORT} to Live and "
    f"port {REPLY_PORT} for its replies."
)


@contextmanager
def explain_when_live_is_silent() -> Iterator[None]:
    """Re-raise LiveNotResponding with what to check, so the person or agent knows how to fix it."""
    try:
        yield
    except LiveNotResponding as error:
        raise LiveNotResponding(f"{error}. {LIVE_SETUP_HINT}") from error


def plugin_missing_step(profile: DeviceProfile) -> str:
    return (
        f"put the {profile.name} Overbridge plugin on a track by hand (AbletonOSC cannot insert devices), "
        f"then route the {profile.name} tracks to it"
    )


def routing_channel(profile: DeviceProfile, device_track: int) -> str:
    """The plugin's MIDI input channel for one device track, as Live lists it, such as "3-Syntakt"."""
    return f"{device_track}-{plugin_name(profile)}"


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
                 routing: bool = True, profile: DeviceProfile | None = None) -> dict:
    """Write a pattern into new MIDI tracks, one per device track with hits, each routed to the Overbridge plugin."""
    profile = profile or default_profile()
    _require_index("slot", slot)
    pattern = Pattern.from_json(Path(pattern_path), profile)
    clips = pattern_to_clips(pattern, seed=seed)
    plugin = _plugin_or_none(osc, profile) if routing and clips else None
    session = LiveSession(osc)
    tracks = [_push_track(osc, session, pattern, slot, number, notes, profile) for number, notes in clips.items()]
    if routing:
        tracks = [_route_track(session, plugin, track, profile) for track in tracks]
    return {
        "pattern": pattern.name,
        "slot": slot,
        "length_beats": pattern_length_beats(pattern),
        "tracks": tracks,
        "manual_steps": _manual_routing_steps(plugin, tracks, profile) if routing else [],
    }


def pull_clip(osc: LiveOSC, track: int, slot: int, syntakt_track: int, profile: DeviceProfile | None = None) -> dict:
    """The clip in a Live slot as pattern JSON data for one device track, ready for `Pattern.from_dict`."""
    profile = profile or default_profile()
    hits = clip_to_hits(read_clip(osc, track, slot), syntakt_track, profile=profile)
    data = {
        "name": _clip_name(osc, track, slot),
        "length": _pulled_length(_clip_length_steps(osc, track, slot), hits),
        "hits": [_hit_data(hit) for hit in hits],
    }
    Pattern.from_dict(data, profile)
    return data


def fire_clip(osc: LiveOSC, track: int, slot: int) -> None:
    _require_clip_address(track, slot)
    osc.send("/live/clip/fire", track, slot)


def stop_clip(osc: LiveOSC, track: int, slot: int) -> None:
    _require_clip_address(track, slot)
    osc.send("/live/clip/stop", track, slot)


def _push_track(osc: LiveOSC, session: LiveSession, pattern: Pattern, slot: int, device_track: int,
                notes: list[ClipNote], profile: DeviceProfile) -> dict:
    name = device_track_name(profile, device_track)
    track_index = session.create_midi_track(name)
    write_clip(osc, track_index, slot, notes, pattern_length_beats(pattern), name=pattern.name)
    return {
        "syntakt_track": device_track,
        "track_index": track_index,
        "name": name,
        "clip": {"slot": slot, "name": pattern.name, "notes": len(notes)},
    }


def _plugin_or_none(osc: LiveOSC, profile: DeviceProfile) -> OverbridgePlugin | None:
    try:
        return find_plugin(osc, profile)
    except PluginNotFound:
        return None


def _route_track(session: LiveSession, plugin: OverbridgePlugin | None, track: dict, profile: DeviceProfile) -> dict:
    routing_type = _plugin_routing_type(session, plugin, track["track_index"]) if plugin else None
    if routing_type is not None:
        session.set_output_routing_type(track["track_index"], routing_type)
    channel = _plugin_channel(session, track, profile) if routing_type is not None else None
    if channel is not None:
        session.set_output_routing_channel(track["track_index"], channel)
    return {**track, "output_routing_type": routing_type, "output_routing_channel": channel}


def _plugin_routing_type(session: LiveSession, plugin: OverbridgePlugin, track_index: int) -> str | None:
    """Live lists a track as a routing target by its name, or by its 1-based number and name such as "1-Syntakt"."""
    wanted = {plugin.track_name, f"{plugin.track_index + 1}-{plugin.track_name}"}
    return next((option for option in session.output_routing_types(track_index) if option in wanted), None)


def _plugin_channel(session: LiveSession, track: dict, profile: DeviceProfile) -> str | None:
    channel = routing_channel(profile, track["syntakt_track"])
    return channel if channel in session.output_routing_channels(track["track_index"]) else None


def _manual_routing_steps(plugin: OverbridgePlugin | None, tracks: list[dict], profile: DeviceProfile) -> list[str]:
    if tracks and plugin is None:
        return [plugin_missing_step(profile)]
    steps = []
    for track in tracks:
        if track["output_routing_type"] is None:
            steps.append(f"set MIDI To of '{track['name']}' to the track '{plugin.track_name}'")
        if track["output_routing_channel"] is None:
            channel = routing_channel(profile, track["syntakt_track"])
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


def overbridge_parameters(osc: LiveOSC, profile: DeviceProfile | None = None) -> dict:
    plugin = find_plugin(osc, profile)
    parameters = overbridge.list_parameters(osc, plugin.track_index, plugin.device_index)
    return {**asdict(plugin), "parameters": parameters}


def get_overbridge_parameter(osc: LiveOSC, name: str, profile: DeviceProfile | None = None) -> dict:
    plugin = find_plugin(osc, profile)
    value = overbridge.get_parameter(osc, plugin.track_index, plugin.device_index, name)
    return {"parameter": name, "value": value}


def set_overbridge_parameter(osc: LiveOSC, name: str, value: float, profile: DeviceProfile | None = None) -> dict:
    plugin = find_plugin(osc, profile)
    index = overbridge.set_parameter(osc, plugin.track_index, plugin.device_index, name, value)
    return {"parameter": name, "index": index, "value": float(value)}


def create_stem_tracks(osc: LiveOSC, profile: DeviceProfile | None = None) -> list[dict]:
    reports = overbridge.stem_tracks(osc, profile)
    return [{**asdict(report), "manual_steps": list(report.manual_steps)} for report in reports]


# Validation


def _require_index(label: str, value: object) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be an integer >= 0, got {value!r}")


def _require_clip_address(track: object, slot: object) -> None:
    _require_index("track", track)
    _require_index("slot", slot)
