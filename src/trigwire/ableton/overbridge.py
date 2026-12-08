"""A device's Overbridge plugin in Live: find it, read and write its parameters by name, and build stem tracks.

The plugin name and the tracks come from the device profile (the Syntakt by default). AbletonOSC cannot insert
devices, so the Overbridge plugin must already sit on a track (placed by hand or loaded from a template set). Track
and device indexes are 0-based, as in AbletonOSC.
"""
from __future__ import annotations

import difflib
import math
import re
from dataclasses import dataclass
from numbers import Real

from trigwire.ableton.osc import LiveNotResponding, LiveOSC
from trigwire.devices import DeviceProfile, default_profile

CLOSE_NAME_LIMIT = 5
CLOSE_NAME_CUTOFF = 0.5
NEW_TRACK_AT_END = -1


class PluginNotFound(LookupError):
    """Raised when no track in the Live set holds a device whose name contains the profile's plugin name."""


class ParameterNameError(ValueError):
    """Raised when a parameter name matches none or several of the device's parameters."""


@dataclass(frozen=True)
class OverbridgePlugin:
    track_index: int
    device_index: int
    track_name: str
    device_name: str


SyntaktPlugin = OverbridgePlugin
SyntaktPluginNotFound = PluginNotFound


@dataclass(frozen=True)
class StemTrackReport:
    track_index: int
    name: str
    input_type_set: bool
    input_channel_set: bool
    manual_steps: tuple[str, ...]


@dataclass(frozen=True)
class _Stem:
    track_name: str
    output_label: str
    channel_pattern: re.Pattern


def device_track_name(profile: DeviceProfile, number: int) -> str:
    """The Live track name for one device track, such as "Syntakt T3"."""
    return f"{profile.name} T{number}"


def _track_stem(profile: DeviceProfile, number: int) -> _Stem:
    pattern = re.compile(rf"\b(?:track|t)\s*{number}\b", re.IGNORECASE)
    return _Stem(device_track_name(profile, number), f"Track {number}", pattern)


def stems(profile: DeviceProfile) -> tuple[_Stem, ...]:
    """One stem for the main output and one per track that plays notes."""
    main = _Stem(f"{profile.name} Main", "Main", re.compile(r"\bmain\b", re.IGNORECASE))
    return (main, *(_track_stem(profile, number) for number in profile.note_tracks))


def plugin_name(profile: DeviceProfile) -> str:
    """The Overbridge plugin name of the device; PluginNotFound for a device without one."""
    if profile.overbridge_plugin is None:
        raise PluginNotFound(f"the {profile.name} has no Overbridge plugin")
    return profile.overbridge_plugin


def find_plugin(osc: LiveOSC, profile: DeviceProfile | None = None) -> OverbridgePlugin:
    name = plugin_name(profile or default_profile())
    (num_tracks,) = osc.query("/live/song/get/num_tracks")
    for track_index in range(num_tracks):
        device_names = osc.query("/live/track/get/devices/name", track_index)[1:]
        for device_index, device_name in enumerate(device_names):
            if name.lower() in str(device_name).lower():
                track_name = osc.query("/live/track/get/name", track_index)[1]
                return OverbridgePlugin(track_index, device_index, track_name, device_name)
    raise PluginNotFound(
        f"no {name} Overbridge plugin found on any track. AbletonOSC cannot insert devices: put the {name} "
        "Overbridge plugin on a track by hand or load a template set that has it, then try again."
    )


find_syntakt_plugin = find_plugin


def list_parameters(osc: LiveOSC, track_index: int, device_index: int) -> list[str]:
    _require_index(track_index, "track_index")
    _require_index(device_index, "device_index")
    reply = osc.query("/live/device/get/parameters/name", track_index, device_index)
    return list(reply[2:])


def resolve_parameter(names: list[str], name: str) -> int:
    """Index of `name` in `names`: case-insensitive exact match first, then a unique case-insensitive substring."""
    wanted = name.lower()
    lowered = [candidate.lower() for candidate in names]
    if wanted in lowered:
        return lowered.index(wanted)
    containing = [index for index, candidate in enumerate(lowered) if wanted in candidate]
    if len(containing) == 1:
        return containing[0]
    if containing:
        matches = ", ".join(names[index] for index in containing)
        raise ParameterNameError(f"parameter name {name!r} is ambiguous, it matches: {matches}")
    raise ParameterNameError(f"no parameter named {name!r}. {_close_names_hint(names, name)}")


def get_parameter(osc: LiveOSC, track_index: int, device_index: int, name: str) -> float:
    param_index = resolve_parameter(list_parameters(osc, track_index, device_index), name)
    reply = osc.query("/live/device/get/parameter/value", track_index, device_index, param_index)
    return reply[3]


def set_parameter(osc: LiveOSC, track_index: int, device_index: int, name: str, value: float) -> int:
    _require_finite_number(value)
    param_index = resolve_parameter(list_parameters(osc, track_index, device_index), name)
    osc.send("/live/device/set/parameter/value", track_index, device_index, param_index, float(value))
    return param_index


def stem_tracks(osc: LiveOSC, profile: DeviceProfile | None = None) -> list[StemTrackReport]:
    """Create one audio track per Overbridge output and route each to the plugin as far as AbletonOSC allows."""
    profile = profile or default_profile()
    plugin = find_plugin(osc, profile)
    (first_new_index,) = osc.query("/live/song/get/num_tracks")
    return [_create_stem_track(osc, first_new_index + offset, stem, plugin)
            for offset, stem in enumerate(stems(profile))]


def _create_stem_track(osc: LiveOSC, track_index: int, stem: _Stem, plugin: OverbridgePlugin) -> StemTrackReport:
    osc.send("/live/song/create_audio_track", NEW_TRACK_AT_END)
    osc.send("/live/track/set/name", track_index, stem.track_name)
    input_type_set = _set_input_type(osc, track_index, plugin.track_name)
    input_channel_set = input_type_set and _set_input_channel(osc, track_index, stem.channel_pattern)
    manual_steps = _manual_steps(stem, plugin, input_type_set, input_channel_set)
    return StemTrackReport(track_index, stem.track_name, input_type_set, input_channel_set, manual_steps)


def _set_input_type(osc: LiveOSC, track_index: int, plugin_track_name: str) -> bool:
    types = _available_routing(osc, "/live/track/get/available_input_routing_types", track_index)
    routing_type = _plugin_routing_type(types, plugin_track_name)
    if routing_type is None:
        return False
    osc.send("/live/track/set/input_routing_type", track_index, routing_type)
    return True


def _set_input_channel(osc: LiveOSC, track_index: int, channel_pattern: re.Pattern) -> bool:
    channels = _available_routing(osc, "/live/track/get/available_input_routing_channels", track_index)
    channel = next((channel for channel in channels if channel_pattern.search(channel)), None)
    if channel is None:
        return False
    osc.send("/live/track/set/input_routing_channel", track_index, channel)
    return True


def _available_routing(osc: LiveOSC, address: str, track_index: int) -> list[str]:
    try:
        reply = osc.query(address, track_index)
    except LiveNotResponding:
        return []
    return [str(option) for option in reply[1:]]


def _plugin_routing_type(types: list[str], plugin_track_name: str) -> str | None:
    wanted = plugin_track_name.lower()
    exact = [option for option in types if option.lower() == wanted]
    containing = [option for option in types if wanted in option.lower()]
    return next(iter(exact + containing), None)


def _manual_steps(stem: _Stem, plugin: OverbridgePlugin, input_type_set: bool, input_channel_set: bool) -> tuple[str, ...]:
    steps = []
    if not input_type_set:
        steps.append(f"set Audio From of '{stem.track_name}' to the track '{plugin.track_name}'")
    if not input_channel_set:
        steps.append(f"set the input channel of '{stem.track_name}' to the Overbridge output '{stem.output_label}'")
    return tuple(steps)


def _close_names_hint(names: list[str], name: str) -> str:
    lowered = {candidate.lower(): candidate for candidate in names}
    close = difflib.get_close_matches(name.lower(), lowered, n=CLOSE_NAME_LIMIT, cutoff=CLOSE_NAME_CUTOFF)
    if not close:
        return "No close names found; list the parameters to see them all."
    return "Close names: " + ", ".join(lowered[candidate] for candidate in close)


def _require_index(value: int, label: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a non-negative integer, got {value!r}")


def _require_finite_number(value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(f"parameter value must be a finite number, got {value!r}")
