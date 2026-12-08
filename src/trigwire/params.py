"""Typed access to a device's parameter and trigger CSV files, named by its device profile (Syntakt by default)."""
import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .devices import DeviceProfile, default_profile

MIDI_SCALE_MAX = 127
SEARCH_SYNONYMS = {"cutoff": "frequency", "volume": "level", "pitch": "tune"}
FINE_STEPS_PER_UNIT = 128
LABEL_PATTERN = re.compile(r"\s*(\d+)\s*:\s*(.*?)\s*$")

ParameterQuery = str | int | tuple[int, int]


def _optional_int(value: str | None) -> int | None:
    if value in (None, ""):
        return None
    return int(value)


def _first_int(row: dict[str, str], *keys: str) -> int | None:
    for key in keys:
        if row.get(key) not in (None, ""):
            return _optional_int(row[key])
    return None


def _labels(text: str) -> dict[int, str]:
    result = {}
    for part in text.split(";"):
        match = LABEL_PATTERN.match(part)
        if match:
            result[int(match.group(1))] = match.group(2)
    return result


def _is_plain_int(value: object) -> bool:
    return type(value) is int


def _same_name(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


@dataclass(frozen=True)
class Parameter:
    section: str
    name: str
    description: str
    cc: int | None
    nrpn_msb: int | None
    nrpn_lsb: int | None
    min: int | None
    max: int | None
    default: int | None
    value_labels: dict[int, str]
    machine: str | None = None

    @property
    def nrpn(self) -> tuple[int, int] | None:
        if self.nrpn_msb is None or self.nrpn_lsb is None:
            return None
        return (self.nrpn_msb, self.nrpn_lsb)

    @property
    def is_fine(self) -> bool:
        """True for 14-bit parameters, whose raw range goes past 127."""
        return self.max is not None and self.max > MIDI_SCALE_MAX

    @property
    def local_name(self) -> str:
        """The name after the last colon, as in "Tune" for "BD Hard: Tune"."""
        return self.name.rsplit(":", 1)[-1].strip()

    def accepts_raw(self, raw: int) -> bool:
        """True when raw lies inside this parameter's documented range."""
        low = self.min if self.min is not None else 0
        high = self.max if self.max is not None else MIDI_SCALE_MAX
        return low <= raw <= high

    def raw_from_midi_scale(self, value: float) -> int:
        """Raw value for a value on the 0-127 knob scale; fine parameters take fractions (64.5)."""
        self._check_knob_value(value)
        raw = self._scale_to_raw(value)
        if not self.accepts_raw(raw):
            raise ValueError(f"{self.name} value must be between {self._knob_low():g} and {self._knob_high():g}")
        return raw

    def _check_knob_value(self, value: float) -> None:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{self.name} value must be a finite number")
        if not self.is_fine and value != int(value):
            raise ValueError(f"{self.name} takes whole values on the 0-127 knob scale")

    def _scale_to_raw(self, value: float) -> int:
        if self.is_fine:
            return round(value * FINE_STEPS_PER_UNIT)
        return int(value)

    def _knob_low(self) -> float:
        low = self.min or 0
        return low / FINE_STEPS_PER_UNIT if self.is_fine else low

    def _knob_high(self) -> float:
        high = self.max if self.max is not None else MIDI_SCALE_MAX
        return high / FINE_STEPS_PER_UNIT if self.is_fine else high

    def query_names(self) -> tuple[str, ...]:
        """Names a text query may use: the CSV name, "section: name", and "section: name" without a repeated leaf.

        CSV names sometimes repeat the last section component, as in section "FX: Delay" and name "Delay: Time".
        """
        section_leaf = self.section.rsplit(":", 1)[-1].strip()
        name_without_leaf = self.name
        if self.name.casefold().startswith(section_leaf.casefold() + ":"):
            name_without_leaf = self.name[len(section_leaf) + 1:].strip()
        return (self.name, f"{self.section}: {self.name}", f"{self.section}: {name_without_leaf}")

    def belongs_to(self, machine: str) -> bool:
        return self.machine is not None and _same_name(self.machine, machine)


def _machine_names(rows: list[dict[str, str]], machine_parameter: str | None) -> set[str]:
    machine_row = next((row for row in rows if row["parameter_name"] == machine_parameter), None)
    if machine_row is None:
        return set()
    return set(_labels(machine_row.get("usage") or "").values())


def _machine_of(section: str, machines: set[str], profile: DeviceProfile) -> str | None:
    machine = profile.contexts.machine_in_section(section)
    return machine if machine in machines else None


def _parameter_from_row(row: dict[str, str], machines: set[str], profile: DeviceProfile) -> Parameter:
    section = (row.get("section") or "").strip() or "General"
    return Parameter(
        section=section,
        name=row["parameter_name"],
        description=row.get("parameter_description") or "",
        cc=_optional_int(row.get("cc_msb")),
        nrpn_msb=_optional_int(row.get("nrpn_msb")),
        nrpn_lsb=_optional_int(row.get("nrpn_lsb")),
        min=_first_int(row, "nrpn_min_value", "cc_min_value"),
        max=_first_int(row, "nrpn_max_value", "cc_max_value"),
        default=_first_int(row, "nrpn_default_value", "cc_default_value"),
        value_labels=_labels(row.get("usage") or ""),
        machine=_machine_of(section, machines, profile),
    )


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _nrpn_pair(query: object) -> tuple[int, int] | None:
    if not isinstance(query, (tuple, list)) or len(query) != 2:
        return None
    if not all(_is_plain_int(part) for part in query):
        return None
    return (query[0], query[1])


class ParameterTable:
    def __init__(self, parameters: list[Parameter], profile: DeviceProfile | None = None):
        self.parameters = tuple(parameters)
        self.profile = profile or default_profile()

    @classmethod
    def load(cls, path: str | Path | None = None, *, profile: DeviceProfile | None = None) -> "ParameterTable":
        """The profile's parameter table, or the table at path read with the profile's machine sections."""
        profile = profile or default_profile()
        rows = _read_rows(Path(path) if path else profile.parameter_table_path)
        machines = _machine_names(rows, profile.machine_parameter)
        return cls([_parameter_from_row(row, machines, profile) for row in rows], profile)

    def find(self, name: str) -> Parameter:
        matches = [p for p in self.parameters if _same_name(p.name, name)]
        return _single(matches, "parameter", name)

    def search(self, query: str) -> list[Parameter]:
        term = query.casefold()
        terms = {term, SEARCH_SYNONYMS.get(term, term)}
        return [p for p in self.parameters if any(_mentions(p, t) for t in terms)]

    def by_section(self, section: str) -> list[Parameter]:
        return [p for p in self.parameters if _same_name(p.section, section)]

    def machines(self) -> list[str]:
        machine_parameter = self.profile.machine_parameter
        machine_type = next((p for p in self.parameters if p.name == machine_parameter), None)
        if machine_type is None:
            return []
        return list(machine_type.value_labels.values())

    def machine_params(self, machine: str) -> list[Parameter]:
        return [p for p in self.parameters if p.belongs_to(machine)]

    def resolve(self, name_or_cc_or_nrpn: ParameterQuery, machine: str | None = None) -> Parameter:
        """One parameter for a name, CC number or (MSB, LSB) NRPN pair, optionally scoped to a machine.

        Raises ValueError for a query of any other kind and KeyError when nothing or more than one matches.
        """
        candidates = self._candidates(name_or_cc_or_nrpn, machine)
        if machine:
            candidates = _scope_to_machine(candidates, machine)
        return _single(candidates, "parameter", name_or_cc_or_nrpn)

    def _candidates(self, query: object, machine: str | None) -> list[Parameter]:
        if isinstance(query, str):
            return self._candidates_by_name(query, machine)
        if _is_plain_int(query):
            return [p for p in self.parameters if p.cc == query]
        pair = _nrpn_pair(query)
        if pair is None:
            raise ValueError(f"parameter must be a name, a CC number or an (MSB, LSB) NRPN pair, not {query!r}")
        return [p for p in self.parameters if p.nrpn == pair]

    def _candidates_by_name(self, name: str, machine: str | None) -> list[Parameter]:
        """Exact local name on the machine first (machine names such as "BD FM" hold parameter words),
        then an exact query name, then a substring of one."""
        query = name.casefold()
        if machine:
            local_matches = [p for p in self.machine_params(machine) if p.local_name.casefold() == query]
            if local_matches:
                return local_matches
        exact = [p for p in self.parameters if any(n.casefold() == query for n in p.query_names())]
        if exact:
            return exact
        return [p for p in self.parameters if any(query in n.casefold() for n in p.query_names())]


def _mentions(parameter: Parameter, term: str) -> bool:
    fields = (parameter.name, parameter.section, parameter.description)
    return any(term in field.casefold() for field in fields)


def _scope_to_machine(candidates: list[Parameter], machine: str) -> list[Parameter]:
    """Keep the machine's own parameters; global parameters stay available in a machine context."""
    on_machine = [p for p in candidates if p.belongs_to(machine)]
    if on_machine:
        return on_machine
    return [p for p in candidates if p.machine is None]


def _single(matches: list, kind: str, query: object):
    if len(matches) != 1:
        raise KeyError(f"{kind} not found or ambiguous: {query}")
    return matches[0]


@dataclass(frozen=True)
class Trigger:
    section: str
    name: str
    description: str
    channel: str
    note_min: int
    note_max: int
    default: int | None


def _trigger_from_row(row: dict[str, str]) -> Trigger:
    return Trigger(
        section=row["section"],
        name=row["sound_name"],
        description=row["sound_description"],
        channel=row["midi_channel"],
        note_min=int(row["note_number_min_value"]),
        note_max=int(row["note_number_max_value"]),
        default=_optional_int(row["note_number_default_value"]),
    )


class TriggerMap:
    def __init__(self, triggers: Iterable[Trigger]):
        self.triggers = tuple(triggers)

    @classmethod
    def load(cls, path: str | Path | None = None, *, profile: DeviceProfile | None = None) -> "TriggerMap":
        """The profile's trigger table, or the table at path; empty for a device without one."""
        table_path = Path(path) if path else (profile or default_profile()).trigger_table_path
        if table_path is None:
            return cls(())
        return cls([_trigger_from_row(row) for row in _read_rows(table_path)])

    def find(self, name: str) -> Trigger:
        matches = [t for t in self.triggers if _same_name(t.name, name)]
        return _single(matches, "trigger", name)
