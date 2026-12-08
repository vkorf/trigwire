"""In-memory mirror of known parameter values of an Elektron device."""
from __future__ import annotations

from dataclasses import dataclass, field

from .devices import DeviceProfile, default_profile
from .params import Parameter, ParameterTable

NRPN_FIELDS = {99: "msb", 98: "lsb", 6: "data_msb", 38: "data_lsb"}


def _plays_machine(parameter: Parameter, machine: str | None) -> bool:
    return bool(parameter.machine and machine and parameter.machine.casefold() == machine.casefold())


def scope_to_track(candidates, track: int, machine: str | None, profile: DeviceProfile | None = None) -> list[Parameter]:
    """Keep the candidates whose section the track addresses, preferring the active machine's parameters."""
    profile = profile or default_profile()
    track_parameters = [p for p in candidates if profile.track_reaches(track, p.section)]
    machine_parameters = [p for p in track_parameters if _plays_machine(p, machine)]
    if machine_parameters:
        return machine_parameters
    return [p for p in track_parameters if p.machine is None]


def _track_for_channel(channel: int, channels: tuple[int, ...], fx_channel: int | None,
                       profile: DeviceProfile) -> int | None:
    if profile.fx_track is not None and channel == fx_channel:
        return profile.fx_track
    if channel in channels:
        return profile.channel_tracks[channels.index(channel)].number
    return None


@dataclass
class SyntaktState:
    """Values known from this process's sends and incoming MIDI feedback."""

    values: dict[int, dict[str, int]] = field(default_factory=dict)
    fx_values: dict[str, int] = field(default_factory=dict)
    machines: dict[int, str] = field(default_factory=dict)
    _nrpn: dict[int, dict[str, int]] = field(default_factory=dict, repr=False)
    profile: DeviceProfile = field(default_factory=default_profile, repr=False, compare=False)

    def set(self, parameter: str, value: int, track: int | None = None) -> None:
        if self.profile.is_fx_track(track):
            self.fx_values[parameter] = value
        elif track is not None:
            self.values.setdefault(track, {})[parameter] = value

    def remember(self, parameter: Parameter, value: int, track: int, table: ParameterTable | None = None) -> None:
        """Store a sent or received value and follow machine changes on audio tracks."""
        name = parameter.name
        if table is not None and sum(item.name.casefold() == name.casefold() for item in table.parameters) > 1:
            name = f"{parameter.section}: {parameter.name}"
        self.set(name, value, track)
        if self._names_machine(parameter, value, track):
            self.machines[track] = parameter.value_labels[value]

    def get(self, track: int | None = None) -> dict:
        if track is None:
            return self._everything()
        self.profile.require_track(track)
        if self.profile.is_fx_track(track):
            return dict(self.fx_values)
        return {"track": track, "machine": self.machines.get(track), "parameters": dict(self.values.get(track, {}))}

    def receive(self, message, table: ParameterTable, channels: tuple[int, ...],
                fx_channel: int | None) -> list[tuple[int | None, str, int]]:
        """Decode feedback CCs and standard NRPN sequences; return captured values."""
        if message.type != "control_change":
            return []
        channel = message.channel + 1
        track = _track_for_channel(channel, channels, fx_channel, self.profile)
        if track is None:
            return []
        if message.control in NRPN_FIELDS:
            return self._receive_nrpn_byte(channel, message.control, message.value, table, track)
        candidates = [p for p in table.parameters if p.cc == message.control]
        return self._record_unique(candidates, message.value, track, table)

    def _everything(self) -> dict:
        tracks = {number: dict(values) for number, values in self.values.items()}
        return {"tracks": tracks, "fx": dict(self.fx_values), "machines": dict(self.machines)}

    def _names_machine(self, parameter: Parameter, value: int, track: int) -> bool:
        is_machine_parameter = parameter.name == self.profile.machine_parameter
        return is_machine_parameter and self.profile.plays_machines(track) and value in parameter.value_labels

    def _receive_nrpn_byte(self, channel: int, control: int, value: int, table: ParameterTable, track: int) -> list:
        self._buffer_nrpn(channel, control, value)
        if not self._nrpn_complete(channel):
            return []
        address, nrpn_value = self._pop_nrpn(channel)
        candidates = [p for p in table.parameters if p.nrpn == address]
        return self._record_unique(candidates, nrpn_value, track, table)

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

    def _record_unique(self, candidates, value: int, track: int, table: ParameterTable) -> list[tuple[int, str, int]]:
        scoped = scope_to_track(candidates, track, self.machines.get(track), self.profile)
        if len(scoped) != 1:
            return []
        parameter = scoped[0]
        self.remember(parameter, value, track, table)
        return [(track, parameter.name, value)]


StateMirror = SyntaktState
