"""In-memory mirror of known Syntakt parameter values."""
from __future__ import annotations

from dataclasses import dataclass, field

from .params import Parameter, ParameterTable

FX_TRACK = 13
MACHINE_PARAMETER = "Track: Machine Type"
FX_SECTION_PREFIXES = ("FX:", "Analog FX:")
NON_TRACK_SECTION_PREFIXES = (*FX_SECTION_PREFIXES, "MIDI")
NRPN_FIELDS = {99: "msb", 98: "lsb", 6: "data_msb", 38: "data_lsb"}


def require_track(track) -> None:
    """Raise ValueError unless track is an audio track (1-12) or the FX track (13)."""
    if type(track) is not int or not 1 <= track <= FX_TRACK:
        raise ValueError("track must be 1-12 or 13 for FX")


def is_fx_parameter(parameter: Parameter) -> bool:
    return parameter.section.startswith(FX_SECTION_PREFIXES)


def _plays_machine(parameter: Parameter, machine: str | None) -> bool:
    return bool(parameter.machine and machine and parameter.machine.casefold() == machine.casefold())


def scope_to_track(candidates, track: int, machine: str | None) -> list[Parameter]:
    """Keep the candidates that a track (or the FX track) can address, preferring the active machine."""
    if track == FX_TRACK:
        return [p for p in candidates if is_fx_parameter(p)]
    track_parameters = [p for p in candidates if not p.section.startswith(NON_TRACK_SECTION_PREFIXES)]
    machine_parameters = [p for p in track_parameters if _plays_machine(p, machine)]
    if machine_parameters:
        return machine_parameters
    return [p for p in track_parameters if p.machine is None]


def _track_for_channel(channel: int, channels: tuple[int, ...], fx_channel: int) -> int | None:
    if channel == fx_channel:
        return FX_TRACK
    if channel in channels:
        return channels.index(channel) + 1
    return None


@dataclass
class SyntaktState:
    """Values known from this process's sends and incoming MIDI feedback."""

    values: dict[int, dict[str, int]] = field(default_factory=dict)
    fx_values: dict[str, int] = field(default_factory=dict)
    machines: dict[int, str] = field(default_factory=dict)
    _nrpn: dict[int, dict[str, int]] = field(default_factory=dict, repr=False)

    def set(self, parameter: str, value: int, track: int | None = None) -> None:
        if track == FX_TRACK:
            self.fx_values[parameter] = value
        elif track is not None:
            self.values.setdefault(track, {})[parameter] = value

    def remember(self, parameter: Parameter, value: int, track: int) -> None:
        """Store a sent or received value and follow machine changes on audio tracks."""
        self.set(parameter.name, value, track)
        if self._names_machine(parameter, value, track):
            self.machines[track] = parameter.value_labels[value]

    def get(self, track: int | None = None) -> dict:
        if track is None:
            return self._everything()
        require_track(track)
        if track == FX_TRACK:
            return dict(self.fx_values)
        return {"track": track, "machine": self.machines.get(track), "parameters": dict(self.values.get(track, {}))}

    def receive(self, message, table: ParameterTable, channels: tuple[int, ...], fx_channel: int) -> list[tuple[int | None, str, int]]:
        """Decode feedback CCs and standard NRPN sequences; return captured values."""
        if message.type != "control_change":
            return []
        channel = message.channel + 1
        track = _track_for_channel(channel, channels, fx_channel)
        if track is None:
            return []
        if message.control in NRPN_FIELDS:
            return self._receive_nrpn_byte(channel, message.control, message.value, table, track)
        candidates = [p for p in table.parameters if p.cc == message.control]
        return self._record_unique(candidates, message.value, track)

    def _everything(self) -> dict:
        tracks = {number: dict(values) for number, values in self.values.items()}
        return {"tracks": tracks, "fx": dict(self.fx_values), "machines": dict(self.machines)}

    @staticmethod
    def _names_machine(parameter: Parameter, value: int, track: int) -> bool:
        return parameter.name == MACHINE_PARAMETER and track != FX_TRACK and value in parameter.value_labels

    def _receive_nrpn_byte(self, channel: int, control: int, value: int, table: ParameterTable, track: int) -> list:
        self._buffer_nrpn(channel, control, value)
        if not self._nrpn_complete(channel):
            return []
        address, nrpn_value = self._pop_nrpn(channel)
        candidates = [p for p in table.parameters if p.nrpn == address]
        return self._record_unique(candidates, nrpn_value, track)

    def _buffer_nrpn(self, channel: int, control: int, value: int) -> None:
        pending = self._nrpn.setdefault(channel, {})
        if control == 99:
            pending.clear()
        elif control == 98:
            self._restart_nrpn_keeping_msb(pending)
        pending[NRPN_FIELDS[control]] = value

    @staticmethod
    def _restart_nrpn_keeping_msb(pending: dict[str, int]) -> None:
        msb = pending.get("msb")
        pending.clear()
        if msb is not None:
            pending["msb"] = msb

    def _nrpn_complete(self, channel: int) -> bool:
        return len(self._nrpn[channel]) == len(NRPN_FIELDS)

    def _pop_nrpn(self, channel: int) -> tuple[tuple[int, int], int]:
        pending = self._nrpn.pop(channel)
        address = (pending["msb"], pending["lsb"])
        return address, pending["data_msb"] * 128 + pending["data_lsb"]

    def _record_unique(self, candidates, value: int, track: int) -> list[tuple[int, str, int]]:
        scoped = scope_to_track(candidates, track, self.machines.get(track))
        if len(scoped) != 1:
            return []
        parameter = scoped[0]
        self.remember(parameter, value, track)
        return [(track, parameter.name, value)]


StateMirror = SyntaktState
