import json
import math

import mido
import pytest

from trigwire.sysex import (
    IDENTITY_REQUEST,
    POLL_INTERVAL,
    UNIVERSAL_WAIT,
    frame_bytes,
    is_universal_wait,
    load,
    message_from_frame,
    receive,
    request_identity,
    request_identity_and_receive,
    save,
    send,
)
from tests.fakes import FakeInput, FakeOutput
from tests.test_rpc_helpers import ManualClock, PollByPollInput, sysex_message

ELEKTRON_FRAME = bytes.fromhex("f0 00 20 3c 52 01 7f 00 f7")
OTHER_FRAME = bytes.fromhex("f0 43 10 4c f7")
IDENTITY_REPLY = bytes.fromhex("f0 7e 00 06 02 00 20 3c 0c 00 1e 00 01 00 00 00 f7")
INVALID_TIMEOUTS = [True, False, math.nan, math.inf, -math.inf, -0.1, "1", None]
MALFORMED_FRAMES = [
    b"",
    b"\xf0",
    bytes.fromhex("00 20 3c f7"),
    bytes.fromhex("f0 00 20 3c"),
    bytes.fromhex("f0 00 80 3c f7"),
    bytes.fromhex("f0 00 f0 3c f7"),
]


def receive_with(input_port, timeout, clock=None):
    clock = clock or ManualClock()
    return receive(input_port, timeout, monotonic=clock.now, sleep=clock.sleep)


# Frames


def test_frame_bytes_wraps_data_in_start_and_end():
    assert frame_bytes(sysex_message(ELEKTRON_FRAME)) == ELEKTRON_FRAME


def test_frame_bytes_rejects_non_sysex():
    with pytest.raises(ValueError):
        frame_bytes(mido.Message("clock"))


def test_message_from_frame_round_trips():
    assert frame_bytes(message_from_frame(ELEKTRON_FRAME)) == ELEKTRON_FRAME


def test_message_from_frame_accepts_empty_data():
    assert message_from_frame(b"\xf0\xf7").data == ()


@pytest.mark.parametrize("frame", MALFORMED_FRAMES)
def test_message_from_frame_rejects_malformed_frame(frame):
    with pytest.raises(ValueError):
        message_from_frame(frame)


# Persistence


def test_save_then_load_preserves_all_bytes(tmp_path):
    path = tmp_path / "dump.syx"
    save(ELEKTRON_FRAME, path)
    assert load(path) == ELEKTRON_FRAME


def test_save_writes_metadata_next_to_the_dump(tmp_path):
    path = tmp_path / "dump.syx"
    meta = save(ELEKTRON_FRAME, path)
    assert json.loads((tmp_path / "dump.syx.json").read_text()) == meta


def test_save_reports_size_and_elektron_header(tmp_path):
    meta = save(ELEKTRON_FRAME, tmp_path / "dump.syx")
    assert (meta["bytes"], meta["elektron"]) == (len(ELEKTRON_FRAME), True)


def test_save_marks_other_manufacturers_as_not_elektron(tmp_path):
    assert save(OTHER_FRAME, tmp_path / "other.syx")["elektron"] is False


def test_save_rejects_malformed_frame_without_writing(tmp_path):
    path = tmp_path / "bad.syx"
    with pytest.raises(ValueError):
        save(b"\x00\x01", path)
    assert list(tmp_path.iterdir()) == []


def test_load_rejects_malformed_file(tmp_path):
    path = tmp_path / "bad.syx"
    path.write_bytes(b"not sysex")
    with pytest.raises(ValueError):
        load(path)


def test_send_writes_the_frame_to_the_port():
    output = FakeOutput()
    send(output, ELEKTRON_FRAME)
    assert frame_bytes(output.messages[0]) == ELEKTRON_FRAME


def test_send_rejects_malformed_frame():
    with pytest.raises(ValueError):
        send(FakeOutput(), bytes.fromhex("f0 80 f7"))


# Receive


def test_receive_returns_a_pending_frame():
    assert receive_with(FakeInput([sysex_message(UNIVERSAL_WAIT)]), 0.02) == [UNIVERSAL_WAIT]


def test_receive_collects_frames_from_several_polls():
    port = PollByPollInput([[sysex_message(ELEKTRON_FRAME)], [], [sysex_message(OTHER_FRAME)]])
    assert receive_with(port, 0.05) == [ELEKTRON_FRAME, OTHER_FRAME]


def test_receive_keeps_frames_from_one_poll_in_order():
    port = FakeInput([sysex_message(ELEKTRON_FRAME), sysex_message(OTHER_FRAME)])
    assert receive_with(port, 0.02) == [ELEKTRON_FRAME, OTHER_FRAME]


def test_receive_extends_the_deadline_after_each_frame():
    two_quiet_polls = [[]] * 2
    port = PollByPollInput([*two_quiet_polls, [sysex_message(ELEKTRON_FRAME)],
                            *two_quiet_polls, [sysex_message(OTHER_FRAME)]])
    assert receive_with(port, 0.035) == [ELEKTRON_FRAME, OTHER_FRAME]


def test_receive_stops_after_a_quiet_timeout():
    quiet_polls = [[]] * 5
    port = PollByPollInput([[sysex_message(ELEKTRON_FRAME)], *quiet_polls, [sysex_message(OTHER_FRAME)]])
    assert receive_with(port, 0.02) == [ELEKTRON_FRAME]


def test_receive_ignores_non_sysex_messages():
    port = FakeInput([mido.Message("clock"), sysex_message(ELEKTRON_FRAME)])
    assert receive_with(port, 0.02) == [ELEKTRON_FRAME]


def test_receive_with_zero_timeout_returns_already_pending_frames():
    assert receive_with(FakeInput([sysex_message(ELEKTRON_FRAME)]), 0) == [ELEKTRON_FRAME]


def test_receive_with_zero_timeout_raises_on_empty_input():
    with pytest.raises(TimeoutError):
        receive_with(FakeInput(), 0)


def test_receive_raises_when_nothing_arrives():
    with pytest.raises(TimeoutError):
        receive_with(FakeInput(), 0.05)


def test_receive_sleeps_no_longer_than_the_poll_interval():
    clock = ManualClock()
    with pytest.raises(TimeoutError):
        receive_with(FakeInput(), 0.05, clock)
    assert max(clock.sleeps) <= POLL_INTERVAL


def test_receive_caps_the_sleep_to_the_remaining_time():
    clock = ManualClock()
    with pytest.raises(TimeoutError):
        receive_with(FakeInput(), POLL_INTERVAL / 4, clock)
    assert clock.sleeps == [POLL_INTERVAL / 4]


@pytest.mark.parametrize("timeout", INVALID_TIMEOUTS)
def test_receive_rejects_invalid_timeout(timeout):
    with pytest.raises(ValueError):
        receive_with(FakeInput([sysex_message(ELEKTRON_FRAME)]), timeout)


# Identity


def test_request_identity_sends_the_universal_identity_request():
    output = FakeOutput()
    request_identity(output)
    assert frame_bytes(output.messages[0]) == IDENTITY_REQUEST


def test_is_universal_wait_matches_the_wait_frame():
    assert is_universal_wait(UNIVERSAL_WAIT)


def test_is_universal_wait_rejects_other_frames():
    assert not is_universal_wait(IDENTITY_REPLY)


def identity_exchange(input_port, output=None):
    clock = ManualClock()
    return request_identity_and_receive(output or FakeOutput(), input_port, 0.01,
                                        monotonic=clock.now, sleep=clock.sleep)


def test_identity_exchange_sends_the_request():
    output = FakeOutput()
    identity_exchange(FakeInput(), output)
    assert frame_bytes(output.messages[0]) == IDENTITY_REQUEST


def test_identity_exchange_returns_the_identity_reply():
    result = identity_exchange(FakeInput([sysex_message(IDENTITY_REPLY)]))
    assert result == {"status": "identity", "frames": [IDENTITY_REPLY]}


def test_identity_exchange_reports_universal_wait():
    result = identity_exchange(FakeInput([sysex_message(UNIVERSAL_WAIT)]))
    assert result == {"status": "universal-wait", "frames": [UNIVERSAL_WAIT]}


def test_identity_exchange_reports_timeout():
    assert identity_exchange(FakeInput()) == {"status": "timeout", "frames": []}
