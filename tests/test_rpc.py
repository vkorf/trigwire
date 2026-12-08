import math

import mido
import pytest

from trigwire.rpc import POLL_INTERVAL, ElektronRPC, decode_frame
from trigwire.sysex import UNIVERSAL_WAIT, frame_bytes
from tests.fakes import FakeInput, FakeOutput
from tests.test_rpc_helpers import ManualClock, PollByPollInput, rpc_reply, sysex_message

INVALID_COMMANDS = [-1, 128, True, 1.0, "1", None]
INVALID_TIMEOUTS = [True, math.nan, math.inf, -0.5, "1", None]


def make_client(input_port=None, output=None, *, timeout=0.02, clock=None):
    clock = clock or ManualClock()
    return ElektronRPC(input_port or FakeInput(), output or FakeOutput(), timeout=timeout,
                       monotonic=clock.now, sleep=clock.sleep)


def sent_payload(output, index=0):
    return decode_frame(frame_bytes(output.messages[index]))


def call_ignoring_timeout(client, command):
    try:
        client.call(command)
    except TimeoutError:
        pass


# Request


def test_call_sends_sequence_blank_response_to_command_and_args():
    output = FakeOutput()
    client = make_client(FakeInput([rpc_reply(0, 0x22, b"")]), output)
    client.call(0x22, b"\x81\x02")
    assert sent_payload(output) == bytes([0, 0, 0, 0, 0x22, 0x81, 0x02])


def test_call_increments_the_sequence():
    client = make_client(FakeInput([rpc_reply(0, 1, b"")]))
    client.call(1)
    assert client.sequence == 1


def test_call_uses_the_current_sequence_in_the_request():
    output = FakeOutput()
    client = make_client(FakeInput([rpc_reply(0x1234, 1, b"")]), output)
    client.sequence = 0x1234
    client.call(1)
    assert sent_payload(output)[:2] == b"\x12\x34"


def test_sequence_wraps_after_0xffff():
    client = make_client(FakeInput([rpc_reply(0xFFFF, 1, b"")]))
    client.sequence = 0xFFFF
    client.call(1)
    assert client.sequence == 0


def test_sequence_advances_even_when_the_call_times_out():
    client = make_client()
    call_ignoring_timeout(client, 1)
    assert client.sequence == 1


@pytest.mark.parametrize("command", INVALID_COMMANDS)
def test_call_rejects_invalid_command(command):
    with pytest.raises(ValueError):
        make_client().call(command)


def test_invalid_command_sends_nothing():
    output = FakeOutput()
    with pytest.raises(ValueError):
        make_client(output=output).call(128)
    assert output.messages == []


# Reply matching


def test_call_returns_the_reply_data():
    assert make_client(FakeInput([rpc_reply(0, 1, b"OK")])).call(1) == b"OK"


def test_call_skips_a_reply_to_another_request():
    port = FakeInput([rpc_reply(0, 1, b"wrong", response_to=1), rpc_reply(0, 1, b"OK")])
    assert make_client(port).call(1) == b"OK"


def test_call_skips_a_reply_to_another_command():
    port = FakeInput([rpc_reply(0, 2, b"wrong", response_command=0x82), rpc_reply(0, 1, b"OK")])
    assert make_client(port).call(1) == b"OK"


def test_call_skips_non_sysex_messages():
    port = FakeInput([mido.Message("clock"), rpc_reply(0, 1, b"OK")])
    assert make_client(port).call(1) == b"OK"


def test_call_skips_frames_from_other_protocols():
    other = sysex_message(bytes.fromhex("f0 43 10 4c 00 f7"))
    assert make_client(FakeInput([other, rpc_reply(0, 1, b"OK")])).call(1) == b"OK"


def test_call_skips_frames_with_a_truncated_header():
    short = sysex_message(bytes.fromhex("f0 00 20 3c 10 00 00 00 00 f7"))
    assert make_client(FakeInput([short, rpc_reply(0, 1, b"OK")])).call(1) == b"OK"


def test_call_skips_frames_with_a_lone_mask_byte():
    broken = sysex_message(bytes.fromhex("f0 00 20 3c 10 00 00 f7"))
    assert make_client(FakeInput([broken, rpc_reply(0, 1, b"OK")])).call(1) == b"OK"


def test_call_waits_for_a_reply_that_arrives_on_a_later_poll():
    port = PollByPollInput([[], [], [rpc_reply(0, 1, b"late")]])
    assert make_client(port, timeout=0.1).call(1) == b"late"


# Timeout


def test_call_raises_timeout_without_a_reply():
    with pytest.raises(TimeoutError):
        make_client().call(1)


def test_zero_timeout_returns_an_already_pending_reply():
    assert make_client(FakeInput([rpc_reply(0, 1, b"OK")]), timeout=0).call(1) == b"OK"


def test_zero_timeout_raises_on_empty_input():
    with pytest.raises(TimeoutError):
        make_client(timeout=0).call(1)


def test_call_sleeps_no_longer_than_the_poll_interval():
    clock = ManualClock()
    call_ignoring_timeout(make_client(timeout=0.05, clock=clock), 1)
    assert max(clock.sleeps) <= POLL_INTERVAL


def test_call_caps_the_sleep_to_the_remaining_time():
    clock = ManualClock()
    call_ignoring_timeout(make_client(timeout=POLL_INTERVAL / 4, clock=clock), 1)
    assert clock.sleeps == [POLL_INTERVAL / 4]


@pytest.mark.parametrize("timeout", INVALID_TIMEOUTS)
def test_constructor_rejects_invalid_timeout(timeout):
    with pytest.raises(ValueError):
        make_client(timeout=timeout)


@pytest.mark.parametrize("timeout", INVALID_TIMEOUTS)
def test_call_rejects_an_invalid_timeout_set_later(timeout):
    client = make_client()
    client.timeout = timeout
    with pytest.raises(ValueError):
        client.call(1)


# Universal Wait


def test_call_records_universal_wait_frames():
    client = make_client(FakeInput([sysex_message(UNIVERSAL_WAIT)]))
    call_ignoring_timeout(client, 1)
    assert client.universal_waits == [UNIVERSAL_WAIT]


def test_each_call_starts_without_universal_wait_frames():
    client = make_client(FakeInput([sysex_message(UNIVERSAL_WAIT)]))
    call_ignoring_timeout(client, 1)
    call_ignoring_timeout(client, 1)
    assert client.universal_waits == []
