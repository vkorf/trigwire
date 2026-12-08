"""Validated device configuration loaded from YAML.

The channel defaults are the Syntakt factory MIDI settings (SETTINGS > MIDI CONFIG > CHANNELS);
config/syntakt.yaml documents each key. A user config file may override any subset of the keys;
the keys it leaves out keep these defaults.
"""
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml

TRACK_COUNT = 12
MIDI_CHANNELS = range(1, 17)
VELOCITIES = range(1, 128)
SINGLE_CHANNEL_KEYS = ("fx_channel", "auto_channel", "program_change_channel")


def _is_midi_channel(value: object) -> bool:
    return type(value) is int and value in MIDI_CHANNELS


@dataclass(frozen=True)
class DeviceConfig:
    port_match: str = "Elektron Syntakt"
    track_channels: tuple[int, ...] = tuple(range(1, TRACK_COUNT + 1))
    fx_channel: int = 13
    auto_channel: int = 14
    program_change_channel: int = 14
    default_velocity: int = 100

    def __post_init__(self) -> None:
        self._check_port_match()
        self._check_track_channels()
        self._check_single_channels()
        self._check_default_velocity()

    def _check_port_match(self) -> None:
        if not isinstance(self.port_match, str) or not self.port_match.strip():
            raise ValueError("port_match must be a non-empty string")

    def _check_track_channels(self) -> None:
        if not isinstance(self.track_channels, tuple):
            raise ValueError("track_channels must be a list of 12 MIDI channels")
        if len(self.track_channels) != TRACK_COUNT or len(set(self.track_channels)) != TRACK_COUNT:
            raise ValueError("track_channels must contain 12 unique MIDI channels")
        if not all(_is_midi_channel(channel) for channel in self.track_channels):
            raise ValueError("track_channels values must be MIDI channels 1-16")

    def _check_single_channels(self) -> None:
        for key in SINGLE_CHANNEL_KEYS:
            if not _is_midi_channel(getattr(self, key)):
                raise ValueError(f"{key} values must be MIDI channels 1-16")

    def _check_default_velocity(self) -> None:
        if type(self.default_velocity) is not int or self.default_velocity not in VELOCITIES:
            raise ValueError("default_velocity must be an integer from 1 to 127")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DeviceConfig":
        with Path(path).open(encoding="utf-8") as stream:
            data = yaml.safe_load(stream) or {}
        if not isinstance(data, dict):
            raise ValueError("configuration must be a YAML mapping")
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeviceConfig":
        _check_known_keys(data)
        values = dict(data)
        if "track_channels" in values:
            values["track_channels"] = _track_channels_tuple(values["track_channels"])
        return cls(**values)


def _check_known_keys(data: dict[str, Any]) -> None:
    allowed = {field.name for field in fields(DeviceConfig)}
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"unknown configuration keys: {', '.join(sorted(unknown))}")


def _track_channels_tuple(value: object) -> tuple:
    if not isinstance(value, (list, tuple)):
        raise ValueError("track_channels must be a list of 12 MIDI channels")
    return tuple(value)
