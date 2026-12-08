"""Every parameter in the Syntakt table, at its minimum and maximum, goes out as the right MIDI bytes."""
import pytest

from trigwire.device import SyntaktConnection
from trigwire.params import ParameterTable
from tests.fakes import FakeBackend

TABLE = ParameterTable.load()
FX_TRACK = 13
FX_CHANNEL = 13


def _track_for(parameter) -> int:
    return FX_TRACK if parameter.section.startswith(("FX:", "Analog FX:")) else 1


def _expected_bytes(parameter, value: int, channel: int) -> list[list[int]]:
    status = 0xB0 + channel - 1
    if parameter.nrpn is not None and (parameter.cc is None or parameter.is_fine):
        msb, lsb = parameter.nrpn
        return [[status, 99, msb], [status, 98, lsb], [status, 6, value >> 7], [status, 38, value & 0x7F]]
    return [[status, parameter.cc, value]]


def _sent_bytes(parameter, value: int) -> list[list[int]]:
    backend = FakeBackend()
    connection = SyntaktConnection(backend)
    connection.send_parameter(parameter, value, track=_track_for(parameter))
    return [message.bytes() for message in backend.opened_output_port.messages]


SENDABLE = [p for p in TABLE.parameters if p.cc is not None or p.nrpn is not None]


@pytest.mark.parametrize("parameter", SENDABLE, ids=lambda p: f"{p.section}|{p.name}")
@pytest.mark.parametrize("bound", ["min", "max"])
def test_parameter_bound_is_sent_as_expected_bytes(parameter, bound):
    value = (parameter.min or 0) if bound == "min" else parameter.max
    channel = FX_CHANNEL if _track_for(parameter) == FX_TRACK else 1
    assert _sent_bytes(parameter, value) == _expected_bytes(parameter, value, channel)


@pytest.mark.parametrize("parameter", SENDABLE, ids=lambda p: f"{p.section}|{p.name}")
def test_parameter_one_past_max_is_rejected(parameter):
    backend = FakeBackend()
    connection = SyntaktConnection(backend)
    with pytest.raises(ValueError):
        connection.send_parameter(parameter, parameter.max + 1, track=_track_for(parameter))


def test_every_parameter_has_a_midi_address():
    assert len(SENDABLE) == len(TABLE.parameters)
