"""Device profiles: what trigwire knows about one Elektron device, read from data/<key>/profile.yaml.

A profile names the device's tables, tracks, MIDI channels and limits. Code reads the profile instead of assuming a
device, so a new device needs a profile and its tables, not new code. docs/DEVICES.md describes every field.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

import yaml

# The folder holding one sub-folder per device. Tests may point it elsewhere; every lookup reads it at call time.
DATA_DIR = Path(__file__).resolve().parent / "data"
PROFILE_FILE = "profile.yaml"
DEFAULT_DEVICE = "syntakt"
KEY_PATTERN = re.compile(r"[a-z0-9_]+")
MIDI_CHANNELS = range(1, 17)
FX_KIND = "fx"
# Track kinds, and whether a track of that kind plays notes (chromatic notes, triggers and pattern hits).
TRACK_KINDS_PLAYING_NOTES = {"audio": True, "synth": True, "midi": True, "bus": False, "send": False, "mix": False, "fx": False, "mixer": False}
HARDWARE_STATUSES = ("tested", "untested")
MACHINE_PLACEHOLDER = "{machine}"

PROFILE_FIELDS = {
    "key", "name", "port_match", "parameter_table", "trigger_table", "tracks", "fx_channel", "auto_channel",
    "program_change_channel", "machine_parameter", "contexts", "overbridge_plugin", "on_device_only",
    "hardware_status",
}
REQUIRED_PROFILE_FIELDS = {
    "key", "name", "port_match", "parameter_table", "tracks", "contexts", "on_device_only", "hardware_status",
}
TRACK_FIELDS = {"number", "kind", "channel"}
CONTEXT_FIELDS = {"track_kinds", "global", "machine_sections"}
MACHINE_SECTION_FIELDS = {"track_kind", "section"}
HARDWARE_STATUS_FIELDS = {"status", "os_version"}


class ProfileError(ValueError):
    """A profile.yaml breaks a rule; the message names the file and the field."""


@dataclass(frozen=True)
class DeviceTrack:
    number: int
    kind: str
    channel: int

    @property
    def plays_notes(self) -> bool:
        return TRACK_KINDS_PLAYING_NOTES[self.kind]


@dataclass(frozen=True)
class HardwareStatus:
    status: str
    os_version: str | None = None

    def describe(self) -> str:
        if self.os_version is None:
            return self.status
        return f"{self.status} (OS {self.os_version})"


@dataclass(frozen=True)
class Contexts:
    """Which parameter table sections each track kind addresses.

    track_kinds maps a kind to its sections. machine_section names the sections of one machine, such as
    "Synth: {machine}", which belong to tracks of machine_track_kind. Global sections belong to no track kind.
    """

    track_kinds: Mapping[str, tuple[str, ...]]
    global_sections: tuple[str, ...] = ()
    machine_track_kind: str | None = None
    machine_section: str | None = None

    def machine_in_section(self, section: str) -> str | None:
        """The machine name a machine section names ("BD Hard" for "Synth: BD Hard"), else None."""
        if self.machine_section is None:
            return None
        prefix, _, suffix = self.machine_section.partition(MACHINE_PLACEHOLDER)
        fits = len(section) > len(prefix) + len(suffix) and section.startswith(prefix) and section.endswith(suffix)
        return section[len(prefix):len(section) - len(suffix)] if fits else None

    def kind_reaches(self, kind: str, section: str) -> bool:
        if section in self.track_kinds.get(kind, ()):
            return True
        return kind == self.machine_track_kind and self.machine_in_section(section) is not None

    def is_global(self, section: str) -> bool:
        return section in self.global_sections


@dataclass(frozen=True)
class DeviceProfile:
    key: str
    name: str
    folder: Path
    port_match: str
    parameter_table: str
    tracks: tuple[DeviceTrack, ...]
    contexts: Contexts
    hardware_status: HardwareStatus
    on_device_only: tuple[str, ...] = ()
    trigger_table: str | None = None
    fx_channel: int | None = None
    auto_channel: int | None = None
    program_change_channel: int | None = None
    machine_parameter: str | None = None
    overbridge_plugin: str | None = None

    @property
    def parameter_table_path(self) -> Path:
        return self.folder / self.parameter_table

    @property
    def trigger_table_path(self) -> Path | None:
        return None if self.trigger_table is None else self.folder / self.trigger_table

    @property
    def fx_track(self) -> int | None:
        """The number of the FX track, or None when the device has none."""
        return next((track.number for track in self.tracks if track.kind == FX_KIND), None)

    @property
    def channel_tracks(self) -> tuple[DeviceTrack, ...]:
        """Every track except the FX track, in order: the tracks configured by track_channels."""
        return tuple(track for track in self.tracks if track.kind != FX_KIND)

    @property
    def note_tracks(self) -> tuple[int, ...]:
        return tuple(track.number for track in self.tracks if track.plays_notes)

    @property
    def track_range(self) -> str:
        """The valid track numbers in words, such as "1-12 or 13 for FX"."""
        if self.fx_track is None:
            return self.channel_track_range
        return f"{self.channel_track_range} or {self.fx_track} for FX"

    @property
    def channel_track_range(self) -> str:
        return _numbers_text(track.number for track in self.channel_tracks)

    @property
    def note_track_range(self) -> str:
        return _numbers_text(self.note_tracks)

    def is_fx_track(self, number: object) -> bool:
        return self.fx_track is not None and number == self.fx_track

    def has_track(self, number: object) -> bool:
        return type(number) is int and any(track.number == number for track in self.tracks)

    def track(self, number: int) -> DeviceTrack:
        self.require_track(number)
        return next(track for track in self.tracks if track.number == number)

    def require_track(self, number: object) -> None:
        if not self.has_track(number):
            raise ValueError(f"track must be {self.track_range}")

    def require_note_track(self, number: object) -> None:
        if type(number) is not int or number not in self.note_tracks:
            raise ValueError(f"track must be {self.note_track_range}")

    def plays_machines(self, number: int) -> bool:
        """True when the track's machine is chosen with the machine parameter."""
        if self.machine_parameter is None:
            return False
        return self.track(number).kind == self.contexts.machine_track_kind

    def track_reaches(self, number: int, section: str) -> bool:
        """True when the track addresses parameters of this section."""
        return self.contexts.kind_reaches(self.track(number).kind, section)

    def accepts_on_track(self, number: int, section: str) -> bool:
        """True when a parameter of this section may be sent on the track: its own sections, or a global one."""
        return self.track_reaches(number, section) or self.contexts.is_global(section)

    def identity(self) -> dict:
        return {"key": self.key, "name": self.name}

    def summary(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "port_match": self.port_match,
            "tracks": self.track_range,
            "hardware_status": self.hardware_status.status,
            "os_version": self.hardware_status.os_version,
            "on_device_only": list(self.on_device_only),
        }


def _numbers_text(numbers) -> str:
    """"1-12" for a run of numbers, else the numbers listed, such as "1, 3, 5"."""
    numbers = sorted(numbers)
    if numbers and numbers == list(range(numbers[0], numbers[-1] + 1)) and len(numbers) > 1:
        return f"{numbers[0]}-{numbers[-1]}"
    return ", ".join(str(number) for number in numbers)


# Lookup


def load_profile(key: str) -> DeviceProfile:
    """The profile of one device by key, such as "syntakt". Raises ValueError for an unknown key."""
    path = DATA_DIR / str(key) / PROFILE_FILE
    if not isinstance(key, str) or not KEY_PATTERN.fullmatch(key) or not path.is_file():
        raise ValueError(f"unknown device {key!r}; known devices: {', '.join(device_keys())}")
    return read_profile(path)


def all_profiles() -> list[DeviceProfile]:
    return [read_profile(path) for path in _profile_paths()]


def device_keys() -> list[str]:
    return [path.parent.name for path in _profile_paths()]


def default_profile() -> DeviceProfile:
    return load_profile(DEFAULT_DEVICE)


def _profile_paths() -> list[Path]:
    return sorted(DATA_DIR.glob(f"*/{PROFILE_FILE}"))


@cache
def read_profile(path: Path) -> DeviceProfile:
    """Read and validate one profile.yaml. Raises ProfileError naming the file and the field that breaks a rule."""
    return _ProfileReader(path).profile()


# Reading and validation


class _ProfileReader:
    def __init__(self, path: Path):
        self.path = path
        self.folder = path.parent

    def fail(self, field: str, problem: str) -> ProfileError:
        return ProfileError(f"{self.path}: {field}: {problem}")

    def profile(self) -> DeviceProfile:
        data = self._mapping(_read_yaml(self.path), "profile")
        self._check_fields(data, PROFILE_FIELDS, REQUIRED_PROFILE_FIELDS, "profile")
        tracks = self._tracks(data["tracks"])
        return DeviceProfile(
            key=self._key(data["key"]),
            name=self._text(data["name"], "name"),
            folder=self.folder,
            port_match=self._text(data["port_match"], "port_match"),
            parameter_table=self._table(data["parameter_table"], "parameter_table"),
            trigger_table=self._optional(data, "trigger_table", self._table),
            tracks=tracks,
            fx_channel=self._fx_channel(data.get("fx_channel"), tracks),
            auto_channel=self._auto_channel(data.get("auto_channel"), tracks),
            program_change_channel=self._optional(data, "program_change_channel", self._channel),
            machine_parameter=self._optional(data, "machine_parameter", self._text),
            contexts=self._contexts(data["contexts"], tracks, "machine_parameter" in data),
            overbridge_plugin=self._optional(data, "overbridge_plugin", self._text),
            on_device_only=self._texts(data["on_device_only"], "on_device_only"),
            hardware_status=self._hardware_status(data["hardware_status"]),
        )

    # Shapes

    def _mapping(self, value: Any, field: str) -> dict:
        if not isinstance(value, dict):
            raise self.fail(field, "must be a mapping")
        return value

    def _check_fields(self, data: dict, allowed: set[str], required: set[str], field: str) -> None:
        unknown = sorted(str(name) for name in set(data) - allowed)
        if unknown:
            raise self.fail(field, f"unknown fields: {', '.join(unknown)}")
        missing = sorted(required - set(data))
        if missing:
            raise self.fail(field, f"missing fields: {', '.join(missing)}")

    def _optional(self, data: dict, field: str, read):
        return read(data[field], field) if field in data else None

    def _text(self, value: Any, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise self.fail(field, "must be non-empty text")
        return value

    def _texts(self, value: Any, field: str) -> tuple[str, ...]:
        if not isinstance(value, list):
            raise self.fail(field, "must be a list of text")
        return tuple(self._text(item, f"{field}[{index}]") for index, item in enumerate(value))

    def _channel(self, value: Any, field: str) -> int:
        if type(value) is not int or value not in MIDI_CHANNELS:
            raise self.fail(field, "must be a MIDI channel 1-16")
        return value

    # Fields

    def _key(self, value: Any) -> str:
        key = self._text(value, "key")
        if key != self.folder.name:
            raise self.fail("key", f"must match the folder name {self.folder.name!r}")
        return key

    def _table(self, value: Any, field: str) -> str:
        name = self._text(value, field)
        if Path(name).name != name or not (self.folder / name).is_file():
            raise self.fail(field, f"no file named {name!r} in {self.folder}")
        return name

    def _tracks(self, value: Any) -> tuple[DeviceTrack, ...]:
        if not isinstance(value, list) or not value:
            raise self.fail("tracks", "must be a non-empty list")
        tracks = tuple(self._track(item, f"tracks[{index}]") for index, item in enumerate(value))
        self._check_unique([track.number for track in tracks], "tracks", "track numbers")
        self._check_unique([track.channel for track in tracks], "tracks", "track channels")
        if sum(track.kind == FX_KIND for track in tracks) > 1:
            raise self.fail("tracks", "at most one track may be of kind fx")
        return tracks

    def _track(self, value: Any, field: str) -> DeviceTrack:
        data = self._mapping(value, field)
        self._check_fields(data, TRACK_FIELDS, TRACK_FIELDS, field)
        number = data["number"]
        if type(number) is not int or number < 1:
            raise self.fail(f"{field}.number", "must be a whole number from 1")
        if data["kind"] not in TRACK_KINDS_PLAYING_NOTES:
            raise self.fail(f"{field}.kind", f"must be one of {', '.join(TRACK_KINDS_PLAYING_NOTES)}")
        return DeviceTrack(number, data["kind"], self._channel(data["channel"], f"{field}.channel"))

    def _check_unique(self, values: list, field: str, what: str) -> None:
        if len(set(values)) != len(values):
            raise self.fail(field, f"{what} must be unique")

    def _fx_channel(self, value: Any, tracks: tuple[DeviceTrack, ...]) -> int | None:
        fx_track = next((track for track in tracks if track.kind == FX_KIND), None)
        if fx_track is None and value is None:
            return None
        if fx_track is None:
            raise self.fail("fx_channel", "needs a track of kind fx")
        if value is None or self._channel(value, "fx_channel") != fx_track.channel:
            raise self.fail("fx_channel", f"must be the FX track's channel {fx_track.channel}")
        return value

    def _auto_channel(self, value: Any, tracks: tuple[DeviceTrack, ...]) -> int | None:
        if value is None:
            return None
        channel = self._channel(value, "auto_channel")
        if channel in {track.channel for track in tracks}:
            raise self.fail("auto_channel", f"channel {channel} is already a track channel")
        return channel

    def _contexts(self, value: Any, tracks: tuple[DeviceTrack, ...], has_machine_parameter: bool) -> Contexts:
        data = self._mapping(value, "contexts")
        self._check_fields(data, CONTEXT_FIELDS, {"track_kinds"}, "contexts")
        kinds = {track.kind for track in tracks}
        machine_kind, machine_section = self._machine_sections(data.get("machine_sections"), kinds,
                                                               has_machine_parameter)
        return Contexts(
            track_kinds=self._track_kinds(data["track_kinds"], kinds),
            global_sections=self._texts(data.get("global", []), "contexts.global"),
            machine_track_kind=machine_kind,
            machine_section=machine_section,
        )

    def _track_kinds(self, value: Any, kinds: set[str]) -> Mapping[str, tuple[str, ...]]:
        data = self._mapping(value, "contexts.track_kinds")
        for kind in data:
            if kind not in kinds:
                raise self.fail(f"contexts.track_kinds.{kind}", "no track has this kind")
        sections = {kind: self._texts(items, f"contexts.track_kinds.{kind}") for kind, items in data.items()}
        return MappingProxyType(sections)

    def _machine_sections(self, value: Any, kinds: set[str], has_machine_parameter: bool) -> tuple:
        field = "contexts.machine_sections"
        if value is None:
            return None, None
        if not has_machine_parameter:
            raise self.fail(field, "needs machine_parameter")
        data = self._mapping(value, field)
        self._check_fields(data, MACHINE_SECTION_FIELDS, MACHINE_SECTION_FIELDS, field)
        if data["track_kind"] not in kinds:
            raise self.fail(f"{field}.track_kind", "no track has this kind")
        section = self._text(data["section"], f"{field}.section")
        if MACHINE_PLACEHOLDER not in section:
            raise self.fail(f"{field}.section", f"must contain {MACHINE_PLACEHOLDER}")
        return data["track_kind"], section

    def _hardware_status(self, value: Any) -> HardwareStatus:
        data = self._mapping(value, "hardware_status")
        self._check_fields(data, HARDWARE_STATUS_FIELDS, {"status"}, "hardware_status")
        status = data["status"]
        if status not in HARDWARE_STATUSES:
            raise self.fail("hardware_status.status", f"must be one of {', '.join(HARDWARE_STATUSES)}")
        os_version = data.get("os_version")
        if status == "tested":
            return HardwareStatus(status, self._text(os_version, "hardware_status.os_version"))
        if os_version is not None:
            raise self.fail("hardware_status.os_version", "only a tested device names the OS it was tested with")
        return HardwareStatus(status)


def _read_yaml(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as stream:
            return yaml.safe_load(stream)
    except yaml.YAMLError as error:
        raise ProfileError(f"{path}: not valid YAML: {error}") from error
