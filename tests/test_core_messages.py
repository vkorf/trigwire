"""Message builders: byte layout and boundary validation."""
import pytest

from trigwire import messages
from trigwire.midi_io import find_port


@pytest.mark.parametrize("channel", [1, 16])
def test_cc_accepts_channel_bounds(channel):
    assert messages.cc(channel, 0, 0).channel == channel - 1


@pytest.mark.parametrize("channel", [0, 17, 1.0, True, "1"])
def test_cc_rejects_invalid_channel(channel):
    with pytest.raises(ValueError):
        messages.cc(channel, 1, 1)


@pytest.mark.parametrize("value", [-1, 128, 1.0, True])
def test_cc_rejects_invalid_value(value):
    with pytest.raises(ValueError):
        messages.cc(1, 1, value)


@pytest.mark.parametrize("control", [-1, 128])
def test_cc_rejects_invalid_control(control):
    with pytest.raises(ValueError):
        messages.cc(1, control, 1)


def test_cc_bytes():
    assert messages.cc(2, 74, 127).bytes() == [0xB1, 74, 127]


def test_nrpn_max_value_splits_into_two_7_bit_halves():
    assert [m.value for m in messages.nrpn(1, 1, 1, 16383)][2:] == [127, 127]


def test_nrpn_zero_value():
    assert [m.value for m in messages.nrpn(1, 1, 1, 0)][2:] == [0, 0]


@pytest.mark.parametrize("value", [-1, 16384, 1.5, True])
def test_nrpn_rejects_invalid_value(value):
    with pytest.raises(ValueError):
        messages.nrpn(1, 1, 1, value)


@pytest.mark.parametrize("msb, lsb", [(128, 0), (0, 128), (-1, 0)])
def test_nrpn_rejects_invalid_address(msb, lsb):
    with pytest.raises(ValueError):
        messages.nrpn(1, msb, lsb, 0)


def test_nrpn_rejects_invalid_channel():
    with pytest.raises(ValueError):
        messages.nrpn(0, 1, 1, 0)


def test_note_on_default_velocity_is_100():
    assert messages.note_on(1, 60).velocity == 100


@pytest.mark.parametrize("note", [-1, 128])
def test_note_on_rejects_invalid_note(note):
    with pytest.raises(ValueError):
        messages.note_on(1, note)


def test_note_off_default_velocity_is_0():
    assert messages.note_off(1, 60).velocity == 0


@pytest.mark.parametrize("program", [-1, 128])
def test_program_change_rejects_invalid_program(program):
    with pytest.raises(ValueError):
        messages.program_change(1, program)


def test_sysex_accepts_empty_data():
    assert messages.sysex([]).data == ()


def test_sysex_rejects_bool_byte():
    with pytest.raises(ValueError):
        messages.sysex([True])


def test_sysex_accepts_generator():
    assert messages.sysex(value for value in (1, 2)).data == (1, 2)


def test_all_notes_off_uses_channel():
    assert messages.all_notes_off(10).bytes() == [0xB9, 123, 0]


def test_describe_drops_time():
    assert "time" not in messages.describe(messages.cc(1, 1, 1))


def test_describe_channelless_message_has_no_channel():
    assert messages.describe(messages.clock()) == {"type": "clock"}


def test_describe_note_on_fields():
    assert messages.describe(messages.note_on(10, 36, 90)) == {"type": "note_on", "channel": 10, "note": 36, "velocity": 90}


def test_find_port_rejects_multiple_matches():
    with pytest.raises(LookupError, match="multiple"):
        find_port(["Syntakt A", "Syntakt B"], "syntakt")


def test_find_port_is_case_insensitive():
    assert find_port(["ELEKTRON SYNTAKT"], "elektron syntakt") == "ELEKTRON SYNTAKT"
