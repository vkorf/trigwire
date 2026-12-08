import pytest

from trigwire.rpc import ElektronRPC, identify
from trigwire.sysex import IDENTITY_REQUEST, UNIVERSAL_WAIT, frame_bytes
from tests.fakes import FakeInput, FakeOutput
from tests.test_rpc_helpers import ManualClock, PollByPollInput, rpc_reply, sysex_message

CAPABILITIES = bytes.fromhex("01 02 03 04 06 07 09 50 52 51 53 54 55 56 57 58 59 5a 5b 5c 5d 5e")
PING_REPLY = bytes([0x1E, len(CAPABILITIES)]) + CAPABILITIES + b"Syntakt\0"
VERSION_REPLY = b"0097\x001.42\0"
IDENTITY_REPLY = bytes.fromhex("f0 7e 00 06 02 00 20 3c 0c 00 1e 00 01 00 00 00 f7")


def make_client(input_port=None, output=None, *, timeout=0.02):
    clock = ManualClock()
    return ElektronRPC(input_port or FakeInput(), output or FakeOutput(), timeout=timeout,
                       monotonic=clock.now, sleep=clock.sleep)


def client_replying(command, data):
    return make_client(FakeInput([rpc_reply(0, command, data)]))


# Ping


def test_ping_parses_device_capabilities_and_name():
    assert client_replying(1, PING_REPLY).ping() == {
        "device_id": 0x1E, "capabilities": list(CAPABILITIES), "name": "Syntakt"}


def test_ping_name_is_empty_when_missing():
    assert client_replying(1, b"\x1e\x00").ping()["name"] == ""


def test_ping_name_stops_at_the_first_nul():
    assert client_replying(1, b"\x1e\x00Syntakt\0junk").ping()["name"] == "Syntakt"


@pytest.mark.parametrize("data", [b"", b"\x1e", b"\x1e\x03\x01\x02"])
def test_ping_rejects_a_truncated_reply(data):
    with pytest.raises(ValueError):
        client_replying(1, data).ping()


# Software version


def test_software_version_parses_build_and_version():
    assert client_replying(2, VERSION_REPLY).software_version() == {"build": "0097", "version": "1.42"}


def test_software_version_allows_an_empty_version():
    assert client_replying(2, b"0097\0").software_version()["version"] == ""


@pytest.mark.parametrize("data", [b"", b"009", b"0097"])
def test_software_version_rejects_a_truncated_reply(data):
    with pytest.raises(ValueError):
        client_replying(2, data).software_version()


# Device UID


def test_device_uid_returns_the_raw_reply():
    assert client_replying(3, b"UID!").device_uid() == b"UID!"


# Identify over RPC


def test_identify_reports_name_and_os_version():
    replies = [[rpc_reply(0x5D, 1, PING_REPLY, response_to=0)], [rpc_reply(0x5E, 2, VERSION_REPLY, response_to=1)]]
    assert identify(make_client(PollByPollInput(replies))) == {
        "device_id": 0x1E, "capabilities": list(CAPABILITIES), "name": "Syntakt",
        "build": "0097", "version": "1.42", "protocol": "elektron-rpc"}


# Identify fallback


def test_fallback_marks_the_result():
    assert identify(make_client())["fallback"] is True


def test_fallback_reports_the_universal_identity_request():
    result = identify(make_client())
    assert (result["protocol"], result["request"]) == ("universal-identity", IDENTITY_REQUEST.hex())


def test_fallback_reports_timeout_when_nothing_answers():
    assert identify(make_client())["status"] == "timeout"


def test_fallback_sends_identity_request_to_the_client_output():
    output = FakeOutput()
    identify(make_client(output=output))
    assert frame_bytes(output.messages[-1]) == IDENTITY_REQUEST


def test_fallback_sends_identity_request_to_an_explicit_output():
    explicit = FakeOutput()
    identify(make_client(), explicit)
    assert [frame_bytes(message) for message in explicit.messages] == [IDENTITY_REQUEST]


def test_fallback_returns_an_identity_reply():
    silent_ping_poll = []
    port = PollByPollInput([silent_ping_poll, [sysex_message(IDENTITY_REPLY)]])
    result = identify(make_client(port, timeout=0))
    assert (result["status"], result["replies"]) == ("identity", [IDENTITY_REPLY.hex()])


def test_fallback_reports_a_universal_wait_seen_during_ping():
    result = identify(make_client(FakeInput([sysex_message(UNIVERSAL_WAIT)])))
    assert (result["status"], result["replies"]) == ("universal-wait", [UNIVERSAL_WAIT.hex()])


def test_fallback_after_a_truncated_ping_reply():
    assert identify(client_replying(1, b"\x1e"))["fallback"] is True


def test_fallback_after_a_truncated_version_reply():
    replies = [[rpc_reply(0, 1, PING_REPLY)], [rpc_reply(1, 2, b"00")]]
    assert identify(make_client(PollByPollInput(replies)))["fallback"] is True


def test_universal_wait_from_an_earlier_call_is_not_reported():
    client = make_client(FakeInput([sysex_message(UNIVERSAL_WAIT)]))
    with pytest.raises(TimeoutError):
        client.call(1)
    client.input = FakeInput()
    assert identify(client)["status"] == "timeout"
