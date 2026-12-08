"""High-level Syntakt controls built on the validated core connection."""
from __future__ import annotations

import math
import time

from . import messages
from .device import SyntaktConnection
from .params import Parameter, TriggerMap
from .state import FX_TRACK, SyntaktState, is_fx_parameter, require_track, scope_to_track

BANKS = "ABCDEFGH"
PATTERNS_PER_BANK = 16
LISTEN_POLL_SECONDS = 0.005


def _require_audio_track(track) -> None:
    if type(track) is not int or not 1 <= track <= 12:
        raise ValueError("track must be 1-12")


def _require_duration(duration) -> None:
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
        raise ValueError("duration must be a finite number of seconds, zero or more")


def _is_cc_address(address) -> bool:
    return type(address) is int


def _is_nrpn_address(address) -> bool:
    return isinstance(address, (tuple, list)) and len(address) == 2 and all(type(byte) is int for byte in address)


def _require_on_track(parameter: Parameter, track: int) -> None:
    if track == FX_TRACK and not is_fx_parameter(parameter):
        raise KeyError(f"parameter not available on FX track: {parameter.name}")
    if track != FX_TRACK and is_fx_parameter(parameter):
        raise KeyError(f"parameter not available on track {track}: {parameter.name}")


def _labelled_value(parameter: Parameter, label: str) -> int:
    numbers = {text.casefold(): number for number, text in parameter.value_labels.items()}
    if label.casefold() not in numbers:
        raise ValueError(f"unknown value label for {parameter.name}: {label}")
    return numbers[label.casefold()]


def _raw_value(parameter: Parameter, value: int | float | str, raw: bool) -> int:
    if isinstance(value, str):
        return _labelled_value(parameter, value)
    if raw:
        return value
    return parameter.raw_from_midi_scale(value)


class SyntaktControl:
    """Control parameters, tracks, patterns, transport, and MIDI notes."""

    def __init__(self, connection: SyntaktConnection, state: SyntaktState | None = None):
        self.connection = connection
        self.state = state or SyntaktState()
        self.triggers = TriggerMap.load()

    def set_param(self, parameter, value: int | float | str, track: int = 1, *, machine: str | None = None, raw: bool = True) -> None:
        """Set a parameter. With raw=False a number is on the 0-127 knob scale (see Parameter.raw_from_midi_scale)."""
        require_track(track)
        if machine is None and track != FX_TRACK:
            machine = self.state.machines.get(track)
        resolved = self._resolve(parameter, track, machine)
        raw_value = _raw_value(resolved, value, raw)
        self.connection.send_parameter(resolved, raw_value, track, machine=machine)
        self.state.remember(resolved, raw_value, track)

    def set_mute(self, track: int, muted: bool = True):
        self.set_param("Track: Mute", int(muted), track)

    def set_solo(self, track: int, solo: bool = True):
        self.set_param("Track: Solo", int(solo), track)

    def set_level(self, track: int, level: int):
        self.set_param("Track: Level", level, track)

    def set_machine(self, track: int, machine: str):
        self.set_param("Track: Machine Type", machine, track)

    def select_pattern(self, pattern: int, bank: str = "A") -> None:
        if not isinstance(bank, str) or len(bank) != 1 or bank.upper() not in BANKS:
            raise ValueError("bank must be A-H")
        if type(pattern) is not int or not 1 <= pattern <= PATTERNS_PER_BANK:
            raise ValueError("pattern must be 1-16")
        # Program Change numbers patterns from zero across the eight banks.
        program = BANKS.index(bank.upper()) * PATTERNS_PER_BANK + pattern - 1
        self.connection.send(messages.program_change(self.connection.config.program_change_channel, program))

    def transport(self, action: str) -> None:
        self.connection.send(messages.transport(action))

    def trigger(self, track: int, velocity: int | None = None) -> None:
        _require_audio_track(track)
        note = self.triggers.find(f"Track {track}").note_min
        self.connection.send(messages.note_on(self.connection.config.auto_channel, note, self._velocity(velocity)))

    def play_note(self, note: int, track: int = 1, velocity: int | None = None, duration: float = 0.1) -> None:
        """Play a note on a track's channel; a zero duration leaves the note held."""
        _require_audio_track(track)
        _require_duration(duration)
        channel = self.connection.config.track_channels[track - 1]
        self.connection.send(messages.note_on(channel, note, self._velocity(velocity)))
        if duration == 0:
            return
        try:
            time.sleep(duration)
        finally:
            self.connection.send(messages.note_off(channel, note))

    def panic(self) -> None:
        for channel in self._panic_channels():
            self.connection.send(messages.all_notes_off(channel))

    def get_state(self, track: int | None = None) -> dict:
        return self.state.get(track)

    def listen(self, duration: float = 1.0) -> list[dict]:
        _require_duration(duration)
        if self.connection.input is None:
            raise RuntimeError("MIDI input is not open")
        captured = []
        end = time.monotonic() + duration
        while True:
            captured.extend(self._receive_pending())
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(LISTEN_POLL_SECONDS, remaining))
        return captured

    def _resolve(self, parameter, track: int, machine: str | None) -> Parameter:
        if isinstance(parameter, Parameter):
            resolved = parameter
        elif isinstance(parameter, str):
            resolved = self.connection.table.resolve(parameter, machine=machine)
        else:
            resolved = self._resolve_address(parameter, track, machine)
        _require_on_track(resolved, track)
        return resolved

    def _resolve_address(self, address, track: int, machine: str | None) -> Parameter:
        scoped = scope_to_track(self._parameters_at(address), track, machine)
        if len(scoped) != 1:
            raise KeyError(f"parameter not found or ambiguous: {address}")
        return scoped[0]

    def _parameters_at(self, address) -> list[Parameter]:
        parameters = self.connection.table.parameters
        if _is_cc_address(address):
            return [p for p in parameters if p.cc == address]
        if _is_nrpn_address(address):
            return [p for p in parameters if p.nrpn == tuple(address)]
        raise ValueError(f"parameter must be a name, a CC number or an (MSB, LSB) NRPN pair: {address!r}")

    def _velocity(self, velocity: int | None) -> int:
        if velocity is None:
            return self.connection.config.default_velocity
        return velocity

    def _panic_channels(self) -> list[int]:
        config = self.connection.config
        all_channels = (*config.track_channels, config.fx_channel, config.auto_channel)
        return list(dict.fromkeys(all_channels))

    def _receive_pending(self) -> list[dict]:
        config = self.connection.config
        captured = []
        for message in self.connection.input.iter_pending():
            for track, name, value in self.state.receive(message, self.connection.table, config.track_channels, config.fx_channel):
                captured.append({"track": track, "parameter": name, "value": value})
        return captured
