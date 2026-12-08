"""Ableton Live session control through AbletonOSC: tempo, transport, tracks and track inputs.

Track indices are 0-based, as in AbletonOSC. Track queries reply with the track index first, then the value.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from trigwire.ableton.osc import DEFAULT_TIMEOUT_S, LiveNotResponding, LiveOSC

APPEND_AT_END = -1


@dataclass(frozen=True)
class TrackInfo:
    index: int
    name: str


class LiveSession:
    def __init__(self, osc: LiveOSC):
        self._osc = osc

    def is_available(self, timeout: float = DEFAULT_TIMEOUT_S) -> bool:
        try:
            self._osc.query("/live/test", timeout=timeout)
        except LiveNotResponding:
            return False
        return True

    @property
    def tempo(self) -> float:
        return float(self._osc.query("/live/song/get/tempo")[0])

    @tempo.setter
    def tempo(self, bpm: float) -> None:
        _require_positive_finite("tempo", bpm)
        self._osc.send("/live/song/set/tempo", float(bpm))

    def start(self) -> None:
        self._osc.send("/live/song/start_playing")

    def stop(self) -> None:
        self._osc.send("/live/song/stop_playing")

    @property
    def metronome(self) -> bool:
        return self._song_flag("metronome")

    @metronome.setter
    def metronome(self, enabled: bool) -> None:
        self._set_song_flag("metronome", enabled)

    @property
    def session_record(self) -> bool:
        return self._song_flag("session_record")

    @session_record.setter
    def session_record(self, enabled: bool) -> None:
        self._set_song_flag("session_record", enabled)

    def track_count(self) -> int:
        return int(self._osc.query("/live/song/get/num_tracks")[0])

    def tracks(self) -> list[TrackInfo]:
        return [TrackInfo(index, self._track_name(index)) for index in range(self.track_count())]

    def create_midi_track(self, name: str, index: int = APPEND_AT_END) -> int:
        return self._create_track("/live/song/create_midi_track", name, index)

    def create_audio_track(self, name: str, index: int = APPEND_AT_END) -> int:
        return self._create_track("/live/song/create_audio_track", name, index)

    def is_armed(self, track_index: int) -> bool:
        return self._track_flag("arm", track_index)

    def set_arm(self, track_index: int, armed: bool) -> None:
        self._set_track_flag("arm", track_index, armed)

    def is_muted(self, track_index: int) -> bool:
        return self._track_flag("mute", track_index)

    def set_mute(self, track_index: int, muted: bool) -> None:
        self._set_track_flag("mute", track_index, muted)

    def is_soloed(self, track_index: int) -> bool:
        return self._track_flag("solo", track_index)

    def set_solo(self, track_index: int, soloed: bool) -> None:
        self._set_track_flag("solo", track_index, soloed)

    def volume(self, track_index: int) -> float:
        return float(self._track_value("volume", track_index))

    def set_volume(self, track_index: int, volume: float) -> None:
        _require_track_index(track_index)
        _require_unit_interval("volume", volume)
        self._osc.send("/live/track/set/volume", track_index, float(volume))

    def input_routing_types(self, track_index: int) -> list[str]:
        return self._routing_options("input", "types", track_index)

    def input_routing_channels(self, track_index: int) -> list[str]:
        return self._routing_options("input", "channels", track_index)

    def set_input_routing_type(self, track_index: int, routing_type: str) -> None:
        self._set_routing("input", "type", track_index, routing_type)

    def set_input_routing_channel(self, track_index: int, channel: str) -> None:
        self._set_routing("input", "channel", track_index, channel)

    def output_routing_types(self, track_index: int) -> list[str]:
        return self._routing_options("output", "types", track_index)

    def output_routing_channels(self, track_index: int) -> list[str]:
        return self._routing_options("output", "channels", track_index)

    def set_output_routing_type(self, track_index: int, routing_type: str) -> None:
        """Where the track sends to, for example a track holding the Syntakt Overbridge plugin."""
        self._set_routing("output", "type", track_index, routing_type)

    def set_output_routing_channel(self, track_index: int, channel: str) -> None:
        """For a MIDI track routed to the Syntakt plugin, the channel such as "10-Syntakt" picks the Syntakt track."""
        self._set_routing("output", "channel", track_index, channel)

    def _routing_options(self, direction: str, kind: str, track_index: int) -> list[str]:
        return self._track_values(f"available_{direction}_routing_{kind}", track_index)

    def _set_routing(self, direction: str, kind: str, track_index: int, value: str) -> None:
        available = self._routing_options(direction, f"{kind}s", track_index)
        _require_available(f"{direction} routing {kind}", value, available)
        self._osc.send(f"/live/track/set/{direction}_routing_{kind}", track_index, value)

    def _song_flag(self, prop: str) -> bool:
        return bool(self._osc.query(f"/live/song/get/{prop}")[0])

    def _set_song_flag(self, prop: str, enabled: bool) -> None:
        _require_bool(prop, enabled)
        self._osc.send(f"/live/song/set/{prop}", int(enabled))

    def _track_name(self, track_index: int) -> str:
        return str(self._track_value("name", track_index))

    def _track_flag(self, prop: str, track_index: int) -> bool:
        return bool(self._track_value(prop, track_index))

    def _set_track_flag(self, prop: str, track_index: int, enabled: bool) -> None:
        _require_track_index(track_index)
        _require_bool(prop, enabled)
        self._osc.send(f"/live/track/set/{prop}", track_index, int(enabled))

    def _track_value(self, prop: str, track_index: int):
        return self._track_values(prop, track_index)[0]

    def _track_values(self, prop: str, track_index: int) -> list:
        _require_track_index(track_index)
        reply = self._osc.query(f"/live/track/get/{prop}", track_index)
        return list(reply[1:])

    def _create_track(self, address: str, name: str, index: int) -> int:
        _require_track_name(name)
        _require_insert_index(index)
        self._osc.send(address, index)
        new_index = self.track_count() - 1 if index == APPEND_AT_END else index
        self._osc.send("/live/track/set/name", new_index, name)
        return new_index


def _is_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_real_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_bool(label: str, value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be True or False, got {value!r}")


def _require_track_index(track_index: object) -> None:
    if not _is_integer(track_index) or track_index < 0:
        raise ValueError(f"track index must be an integer >= 0, got {track_index!r}")


def _require_insert_index(index: object) -> None:
    if not _is_integer(index) or index < APPEND_AT_END:
        raise ValueError(f"track insert index must be an integer >= -1 (-1 appends at the end), got {index!r}")


def _require_track_name(name: object) -> None:
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"track name must be a non-empty string, got {name!r}")


def _require_positive_finite(label: str, value: object) -> None:
    if not _is_real_number(value) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be a finite number > 0, got {value!r}")


def _require_unit_interval(label: str, value: object) -> None:
    if not _is_real_number(value) or not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{label} must be a finite number from 0.0 to 1.0, got {value!r}")


def _require_available(label: str, requested: str, available: list[str]) -> None:
    if requested not in available:
        raise ValueError(f"{label} {requested!r} is not available; available: {', '.join(map(repr, available))}")
