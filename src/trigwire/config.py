"""Validated device configuration loaded from YAML.

`device` picks a device profile (src/trigwire/data/<key>/profile.yaml). The port name and channel defaults come from
that profile, which holds the device's factory MIDI settings; config/syntakt.yaml documents each key. A user config
file may override any subset of the keys; the keys it leaves out keep the profile's defaults.
"""
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml

from .devices import DEFAULT_DEVICE, DeviceProfile, load_profile

MIDI_CHANNELS = range(1, 17)
VELOCITIES = range(1, 128)
SINGLE_CHANNEL_KEYS = ("fx_channel", "auto_channel", "program_change_channel")
PROFILE_DEFAULT_KEYS = ("port_match", *SINGLE_CHANNEL_KEYS)


class _FromProfile:
    """Default of a key whose value comes from the device profile."""

    def __repr__(self) -> str:
        return "<from the device profile>"


FROM_PROFILE: Any = _FromProfile()


def _is_midi_channel(value: object) -> bool:
    return type(value) is int and value in MIDI_CHANNELS


@dataclass(frozen=True)
class DeviceConfig:
    device: str = DEFAULT_DEVICE
    port_match: str = FROM_PROFILE
    track_channels: tuple[int, ...] = FROM_PROFILE
    fx_channel: int = FROM_PROFILE
    auto_channel: int = FROM_PROFILE
    program_change_channel: int = FROM_PROFILE
    default_velocity: int = 100

    def __post_init__(self) -> None:
        self._fill_profile_defaults()
        self._check_port_match()
        self._check_track_channels()
        self._check_single_channels()
        self._check_default_velocity()

    @property
    def profile(self) -> DeviceProfile:
        return load_profile(self.device)

    def channel_for(self, track: int) -> int:
        """The MIDI channel of a track: the FX channel for the FX track, else its entry in track_channels."""
        profile = self.profile
        profile.require_track(track)
        if profile.is_fx_track(track):
            return self.fx_channel
        numbers = [channel_track.number for channel_track in profile.channel_tracks]
        return self.track_channels[numbers.index(track)]

    def _fill_profile_defaults(self) -> None:
        profile = self.profile
        for key in PROFILE_DEFAULT_KEYS:
            if getattr(self, key) is FROM_PROFILE:
                object.__setattr__(self, key, getattr(profile, key))
        if self.track_channels is FROM_PROFILE:
            object.__setattr__(self, "track_channels", tuple(track.channel for track in profile.channel_tracks))

    def _check_port_match(self) -> None:
        if not isinstance(self.port_match, str) or not self.port_match.strip():
            raise ValueError("port_match must be a non-empty string")

    def _check_track_channels(self) -> None:
        count = len(self.profile.channel_tracks)
        if not isinstance(self.track_channels, tuple):
            raise ValueError(f"track_channels must be a list of {count} MIDI channels")
        if len(self.track_channels) != count or len(set(self.track_channels)) != count:
            raise ValueError(f"track_channels must contain {count} unique MIDI channels")
        if not all(_is_midi_channel(channel) for channel in self.track_channels):
            raise ValueError("track_channels values must be MIDI channels 1-16")

    def _check_single_channels(self) -> None:
        profile = self.profile
        for key in SINGLE_CHANNEL_KEYS:
            value = getattr(self, key)
            device_lacks_it = value is None and getattr(profile, key) is None
            if not device_lacks_it and not _is_midi_channel(value):
                raise ValueError(f"{key} values must be MIDI channels 1-16")

    def _check_default_velocity(self) -> None:
        if type(self.default_velocity) is not int or self.default_velocity not in VELOCITIES:
            raise ValueError("default_velocity must be an integer from 1 to 127")

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DeviceConfig":
        return cls.from_dict(read_config_file(path))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeviceConfig":
        _check_known_keys(data)
        values = dict(data)
        if "track_channels" in values:
            values["track_channels"] = _track_channels_tuple(values["track_channels"])
        return cls(**values)


def read_config_file(path: str | Path) -> dict[str, Any]:
    """The keys of a YAML configuration file, unchecked."""
    with Path(path).open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    if not isinstance(data, dict):
        raise ValueError("configuration must be a YAML mapping")
    return data


def _check_known_keys(data: dict[str, Any]) -> None:
    allowed = {field.name for field in fields(DeviceConfig)}
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"unknown configuration keys: {', '.join(sorted(unknown))}")


def _track_channels_tuple(value: object) -> tuple:
    if not isinstance(value, (list, tuple)):
        raise ValueError("track_channels must be a list of MIDI channels")
    return tuple(value)
