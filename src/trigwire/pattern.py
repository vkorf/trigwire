"""Validated JSON pattern data for the MIDI player.

Hit tracks are checked against a device profile (the Syntakt unless another is given). Patterns describe MIDI
playback only. Step editing and SETTINGS menus are available on the device itself and cannot be controlled here.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .devices import DeviceProfile, default_profile

MAX_PATTERN_LENGTH = 256
MAX_MICRO_TICKS = 5
HIT_FIELDS = {"step", "track", "note", "velocity", "probability", "micro", "step_length", "length", "locks"}
REQUIRED_HIT_FIELDS = {"step", "track"}
PATTERN_FIELDS = {"name", "length", "hits", "tempo", "step_length", "machines"}
REQUIRED_PATTERN_FIELDS = {"name", "length", "hits"}


def _is_int(value: Any) -> bool:
    return type(value) is int


def _is_number(value: Any) -> bool:
    return type(value) in (int, float)


def _is_positive_finite(value: Any) -> bool:
    return _is_number(value) and math.isfinite(value) and value > 0


def _is_non_empty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _require_fields(data: Any, allowed: set[str], required: set[str], message: str) -> None:
    if not isinstance(data, dict):
        raise ValueError(message)
    if set(data) - allowed or not required <= set(data):
        raise ValueError(message)


def _positive_float(value: Any, message: str) -> float:
    if not _is_positive_finite(value):
        raise ValueError(message)
    return float(value)


def _optional_positive_float(value: Any, message: str) -> float | None:
    if value is None:
        return None
    return _positive_float(value, message)


def _track_from_key(key: Any, profile: DeviceProfile) -> int:
    """Read a machines-map key: an int track, or its decimal string as JSON object keys are strings."""
    track = int(key) if isinstance(key, str) and key.isascii() and key.isdigit() else key
    if not _is_int(track) or track not in profile.note_tracks:
        raise ValueError(f"machines keys must be tracks {profile.note_track_range}, got {key!r}")
    return track


def _machines_from_data(data: Any, profile: DeviceProfile) -> dict[int, str]:
    if not isinstance(data, dict):
        raise ValueError("machines must map tracks to machine names")
    machines: dict[int, str] = {}
    for key, name in data.items():
        track = _track_from_key(key, profile)
        if track in machines:
            raise ValueError(f"machines lists track {track} more than once")
        if not _is_non_empty_text(name):
            raise ValueError(f"machine name for track {track} must be non-empty text")
        machines[track] = name.strip()
    return machines


@dataclass(frozen=True)
class ParameterLock:
    """A parameter value sent before the step's note, on the 0-127 knob scale (fractions for fine parameters)."""
    name: str
    value: int | float

    @classmethod
    def from_dict(cls, data: Any) -> "ParameterLock":
        _require_fields(data, {"name", "value"}, {"name", "value"}, "parameter lock requires name and value")
        name = data["name"]
        value = data["value"]
        if not _is_non_empty_text(name):
            raise ValueError("parameter lock name must be non-empty")
        if not _is_number(value):
            raise ValueError("parameter lock value must be a number")
        if not math.isfinite(value):
            raise ValueError("parameter lock value must be finite")
        return cls(name, value)


@dataclass(frozen=True)
class Hit:
    step: int
    track: int
    note: int | None = None
    velocity: int = 100
    probability: float = 1.0
    micro: int = 0
    locks: tuple[ParameterLock, ...] = ()
    step_length: float | None = None
    length: float | None = None

    def __post_init__(self) -> None:
        # Keep the public aliases in sync, including for direct construction.
        if self.step_length is None and self.length is not None:
            object.__setattr__(self, "step_length", self.length)
        elif self.length is None and self.step_length is not None:
            object.__setattr__(self, "length", self.step_length)
        elif self.step_length is not None and self.length is not None and self.step_length != self.length:
            raise ValueError("length and step_length must match")

    @classmethod
    def from_dict(cls, data: Any, length: int, profile: DeviceProfile | None = None) -> "Hit":
        _require_fields(data, HIT_FIELDS, REQUIRED_HIT_FIELDS,
                        "hit requires step and track and may only use known fields")
        step_length = _hit_step_length(data)
        return cls(
            step=_hit_step(data["step"], length),
            track=_hit_track(data["track"], profile or default_profile()),
            note=_hit_note(data.get("note")),
            velocity=_hit_velocity(data.get("velocity", 100)),
            probability=_hit_probability(data.get("probability", 1.0)),
            micro=_hit_micro(data.get("micro", 0)),
            locks=_hit_locks(data.get("locks", [])),
            step_length=step_length,
            length=step_length,
        )


def _hit_step(step: Any, length: int) -> int:
    if not _is_int(step) or not 0 <= step < length:
        raise ValueError("hit step must be within pattern length")
    return step


def _hit_track(track: Any, profile: DeviceProfile) -> int:
    if not _is_int(track) or track not in profile.note_tracks:
        raise ValueError(f"hit track must be {profile.note_track_range}")
    return track


def _hit_note(note: Any) -> int | None:
    if note is not None and (not _is_int(note) or not 0 <= note <= 127):
        raise ValueError("note must be a MIDI note from 0 to 127")
    return note


def _hit_velocity(velocity: Any) -> int:
    if not _is_int(velocity) or not 1 <= velocity <= 127:
        raise ValueError("velocity must be from 1 to 127")
    return velocity


def _hit_probability(probability: Any) -> float:
    if not _is_number(probability) or not 0 <= probability <= 1:
        raise ValueError("probability must be between 0 and 1")
    return float(probability)


def _hit_micro(micro: Any) -> int:
    if not _is_int(micro) or not -MAX_MICRO_TICKS <= micro <= MAX_MICRO_TICKS:
        raise ValueError(f"micro must be between -{MAX_MICRO_TICKS} and {MAX_MICRO_TICKS} clock ticks")
    return micro


def _hit_step_length(data: dict) -> float | None:
    if "length" in data and "step_length" in data:
        raise ValueError("hit may use length or step_length, not both")
    step_length = data.get("length", data.get("step_length"))
    return _optional_positive_float(step_length, "step_length must be positive and finite")


def _hit_locks(locks: Any) -> tuple[ParameterLock, ...]:
    if not isinstance(locks, list):
        raise ValueError("locks must be a list")
    return tuple(ParameterLock.from_dict(lock) for lock in locks)


@dataclass(frozen=True)
class Pattern:
    name: str
    length: int
    hits: tuple[Hit, ...]
    tempo: float | None = None
    step_length: float = 1.0
    # Machine per track, so locks can use short machine parameter names like "Decay".
    machines: dict[int, str] = field(default_factory=dict, hash=False)

    @classmethod
    def from_dict(cls, data: Any, profile: DeviceProfile | None = None) -> "Pattern":
        """A validated pattern whose tracks are tracks of the profile's device (the Syntakt by default)."""
        profile = profile or default_profile()
        _require_fields(data, PATTERN_FIELDS, REQUIRED_PATTERN_FIELDS,
                        "pattern requires name, length, and hits and may only use known fields")
        length = _pattern_length(data["length"])
        return cls(
            name=_pattern_name(data["name"]),
            length=length,
            hits=_pattern_hits(data["hits"], length, profile),
            tempo=_optional_positive_float(data.get("tempo"), "tempo must be positive"),
            step_length=_positive_float(data.get("step_length", 1.0), "step_length must be positive"),
            machines=_machines_from_data(data.get("machines", {}), profile),
        )

    @classmethod
    def from_json(cls, source: str | bytes | Path, profile: DeviceProfile | None = None) -> "Pattern":
        """Load a pattern from JSON text, UTF-8 bytes, a Path, or a path string."""
        return cls.from_dict(json.loads(_json_text(source)), profile)


def _pattern_name(name: Any) -> str:
    if not _is_non_empty_text(name):
        raise ValueError("pattern name must be non-empty")
    return name


def _pattern_length(length: Any) -> int:
    if not _is_int(length) or not 1 <= length <= MAX_PATTERN_LENGTH:
        raise ValueError(f"pattern length must be 1-{MAX_PATTERN_LENGTH} steps")
    return length


def _pattern_hits(hits: Any, length: int, profile: DeviceProfile) -> tuple[Hit, ...]:
    if not isinstance(hits, list):
        raise ValueError("hits must be a list")
    return tuple(Hit.from_dict(hit, length, profile) for hit in hits)


def _json_text(source: str | bytes | Path) -> str:
    if isinstance(source, Path):
        return source.read_text(encoding="utf-8")
    if isinstance(source, bytes):
        return source.decode("utf-8")
    if _looks_like_json(source):
        return source
    path = Path(source)
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return source


def _looks_like_json(text: str) -> bool:
    return text.lstrip().startswith(("{", "["))
