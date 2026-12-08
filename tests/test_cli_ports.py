"""Which CLI commands open the device's input port."""
import mido
import pytest

from trigwire.cli import main
from tests.fakes import FakeBackend

ONE_STEP_OF_CLOCK = [mido.Message("clock")] * 6


@pytest.fixture
def pattern(tmp_path):
    path = tmp_path / "pattern.json"
    path.write_text('{"name":"One step","length":1,"hits":[]}')
    return str(path)


def test_play_pattern_with_internal_clock_leaves_input_closed(capsys, pattern):
    backend = FakeBackend()
    main(["play_pattern", pattern], backend=backend)
    assert backend.opened_input is None


def test_play_pattern_with_incoming_clock_opens_input(capsys, pattern):
    backend = FakeBackend(input_messages=ONE_STEP_OF_CLOCK)
    main(["play_pattern", pattern, "--clock-source", "incoming"], backend=backend)
    assert backend.opened_input is not None


def test_play_pattern_waiting_for_start_opens_input(capsys, pattern):
    backend = FakeBackend(input_messages=[mido.Message("start"), *ONE_STEP_OF_CLOCK])
    main(["play_pattern", pattern, "--clock-source", "incoming", "--wait-for-start"], backend=backend)
    assert backend.opened_input is not None


def test_wait_for_start_alone_opens_input(capsys, pattern):
    backend = FakeBackend(input_messages=[mido.Message("start")])
    main(["play_pattern", pattern, "--wait-for-start"], backend=backend)
    assert backend.opened_input is not None


def test_record_pattern_with_incoming_clock_opens_input(capsys, pattern):
    backend = FakeBackend(input_messages=ONE_STEP_OF_CLOCK)
    main(["record_pattern", pattern, "--clock-source", "incoming"], backend=backend)
    assert backend.opened_input is not None


def test_record_pattern_with_internal_clock_leaves_input_closed(capsys, pattern):
    backend = FakeBackend()
    main(["record_pattern", pattern], backend=backend)
    assert backend.opened_input is None


def test_sysex_send_leaves_input_closed(capsys, tmp_path):
    frame = tmp_path / "frame.syx"
    frame.write_bytes(bytes([0xF0, 0x00, 0x20, 0x3C, 1, 0xF7]))
    backend = FakeBackend()
    main(["sysex_send", str(frame)], backend=backend)
    assert backend.opened_input is None


def test_sysex_receive_opens_input(capsys, tmp_path):
    backend = FakeBackend(input_messages=[mido.Message("sysex", data=(0, 32, 60, 2))])
    main(["sysex_receive", str(tmp_path / "dump.syx"), "--timeout", "0.01"], backend=backend)
    assert backend.opened_input is not None


def test_offline_command_opens_no_port(capsys):
    backend = FakeBackend()
    main(["find_params", "Track: Level"], backend=backend)
    assert (backend.opened_input, backend.opened_output) == (None, None)


def test_successful_command_closes_the_output_port(capsys):
    backend = FakeBackend()
    main(["panic"], backend=backend)
    assert backend.opened_output_port.closed


def test_successful_reading_command_closes_the_input_port(capsys):
    backend = FakeBackend()
    main(["listen", "--duration", "0"], backend=backend)
    assert backend.opened_input_port.closed
