"""Pure MIDI message constructors. Channels in this API are 1-based."""
from typing import Iterable

import mido

NRPN_VALUE_MAX = 16383
NRPN_PARAMETER_MSB_CC = 99
NRPN_PARAMETER_LSB_CC = 98
DATA_ENTRY_MSB_CC = 6
DATA_ENTRY_LSB_CC = 38
ALL_NOTES_OFF_CC = 123
TRANSPORT_ACTIONS = ("start", "stop", "continue")


def _channel(channel: int) -> int:
    if type(channel) is not int or not 1 <= channel <= 16:
        raise ValueError("channel must be from 1 to 16")
    return channel - 1


def _data(value: int, name: str = "value") -> int:
    if type(value) is not int or not 0 <= value <= 127:
        raise ValueError(f"{name} must be from 0 to 127")
    return value


def _nrpn_value(value: int) -> int:
    if type(value) is not int or not 0 <= value <= NRPN_VALUE_MAX:
        raise ValueError(f"NRPN value must be from 0 to {NRPN_VALUE_MAX}")
    return value


def cc(channel: int, control: int, value: int) -> mido.Message:
    return mido.Message("control_change", channel=_channel(channel), control=_data(control, "control"), value=_data(value))


def nrpn(channel: int, msb: int, lsb: int, value: int) -> list[mido.Message]:
    """Build ordered CC 99, CC 98, CC 6, CC 38 messages for a 14-bit value."""
    value = _nrpn_value(value)
    controls = (
        (NRPN_PARAMETER_MSB_CC, _data(msb, "NRPN MSB")),
        (NRPN_PARAMETER_LSB_CC, _data(lsb, "NRPN LSB")),
        (DATA_ENTRY_MSB_CC, value >> 7),
        (DATA_ENTRY_LSB_CC, value & 127),
    )
    return [cc(channel, control, data) for control, data in controls]


def note_on(channel: int, note: int, velocity: int = 100) -> mido.Message:
    return mido.Message("note_on", channel=_channel(channel), note=_data(note, "note"), velocity=_data(velocity, "velocity"))


def note_off(channel: int, note: int, velocity: int = 0) -> mido.Message:
    return mido.Message("note_off", channel=_channel(channel), note=_data(note, "note"), velocity=_data(velocity, "velocity"))


def program_change(channel: int, program: int) -> mido.Message:
    return mido.Message("program_change", channel=_channel(channel), program=_data(program, "program"))


def transport(action: str) -> mido.Message:
    if not isinstance(action, str) or action.lower() not in TRANSPORT_ACTIONS:
        raise ValueError("action must be start, stop, or continue")
    return mido.Message(action.lower())


def clock() -> mido.Message:
    return mido.Message("clock")


def sysex(data: Iterable[int]) -> mido.Message:
    values = tuple(data)
    if any(type(v) is not int or not 0 <= v <= 127 for v in values):
        raise ValueError("SysEx data must contain only 7-bit bytes")
    return mido.Message("sysex", data=values)


def all_notes_off(channel: int) -> mido.Message:
    return cc(channel, ALL_NOTES_OFF_CC, 0)


def describe(message: mido.Message) -> dict:
    """Message fields as a dict with a 1-based channel, without mido's time field."""
    result = {"type": message.type}
    result.update({key: getattr(message, key) for key in message.dict() if key not in ("type", "time")})
    if "channel" in result:
        result["channel"] += 1
    return result
