"""Elektron USB MIDI RPC framing and device queries."""
import time

from .sysex import (
    IDENTITY_REQUEST,
    MAX_DATA_BYTE,
    SYSEX_END,
    SYSEX_START,
    UNIVERSAL_WAIT,
    frame_bytes,
    message_from_frame,
    request_identity,
    request_identity_and_receive,
    validate_timeout,
)

PREFIX = bytes((0x00, 0x20, 0x3C, 0x10, 0x00))
FRAME_START = bytes((SYSEX_START,)) + PREFIX
FRAME_END = bytes((SYSEX_END,))
GROUP_SIZE = 7
SEQUENCE_MODULO = 0x10000
REPLY_FLAG = 0x80
REPLY_HEADER_LENGTH = 5
POLL_INTERVAL = 0.005
PING = 1
SOFTWARE_VERSION = 2
DEVICE_UID = 3
BUILD_LENGTH = 4


def _group_mask(group: bytes) -> int:
    return sum(((byte >> 7) & 1) << (6 - index) for index, byte in enumerate(group))


def _restore_high_bits(mask: int, group: bytes) -> bytes:
    return bytes(byte | (((mask >> (6 - index)) & 1) << 7) for index, byte in enumerate(group))


def _validate_packed(data: bytes) -> None:
    if any(byte > MAX_DATA_BYTE for byte in data):
        raise ValueError("packed data bytes must be from 0 to 127")
    if len(data) % (GROUP_SIZE + 1) == 1:
        raise ValueError("packed data ends with a mask byte and no data")


def pack7(data: bytes) -> bytes:
    """Pack 8-bit bytes into 7-bit SysEx data: one high-bit mask byte before each group of seven."""
    data = bytes(data)
    out = bytearray()
    for start in range(0, len(data), GROUP_SIZE):
        group = data[start:start + GROUP_SIZE]
        out.append(_group_mask(group))
        out.extend(byte & MAX_DATA_BYTE for byte in group)
    return bytes(out)


def unpack7(data: bytes) -> bytes:
    """Reverse pack7. Raises ValueError on bytes above 0x7F or a lone trailing mask byte."""
    data = bytes(data)
    _validate_packed(data)
    out = bytearray()
    for start in range(0, len(data), GROUP_SIZE + 1):
        mask = data[start]
        group = data[start + 1:start + 1 + GROUP_SIZE]
        out.extend(_restore_high_bits(mask, group))
    return bytes(out)


def encode_frame(payload: bytes) -> bytes:
    return FRAME_START + pack7(payload) + FRAME_END


def decode_frame(frame: bytes) -> bytes:
    frame = bytes(frame)
    if not frame.startswith(FRAME_START) or not frame.endswith(FRAME_END):
        raise ValueError("invalid Elektron RPC frame")
    return unpack7(frame[len(FRAME_START):-1])


def _validate_command(command) -> None:
    if type(command) is not int or not 0 <= command <= MAX_DATA_BYTE:
        raise ValueError("RPC command must be an integer from 0 to 127")


def _request_payload(sequence: int, command: int, args: bytes) -> bytes:
    no_response_to = bytes(2)
    return sequence.to_bytes(2, "big") + no_response_to + bytes((command,)) + bytes(args)


def _is_reply_to(reply: bytes, sequence: int, command: int) -> bool:
    if len(reply) < REPLY_HEADER_LENGTH:
        return False
    responds_to = int.from_bytes(reply[2:4], "big")
    return responds_to == sequence and reply[4] == command | REPLY_FLAG


def _decoded_or_none(frame: bytes) -> bytes | None:
    try:
        return decode_frame(frame)
    except ValueError:
        return None


def _text_until_nul(data: bytes, errors: str = "strict") -> str:
    return data.split(b"\0", 1)[0].decode("ascii", errors)


def _require_length(data: bytes, minimum: int, what: str) -> None:
    if len(data) < minimum:
        raise ValueError(f"truncated {what} reply: {len(data)} bytes, expected at least {minimum}")


class ElektronRPC:
    """Request and reply transactions over the Elektron USB MIDI RPC protocol.

    universal_waits holds the Universal Wait frames seen during the last call.
    """

    def __init__(self, input_port, output_port, *, timeout=1.0, monotonic=None, sleep=None):
        validate_timeout(timeout)
        self.input = input_port
        self.output = output_port
        self.timeout = timeout
        self.monotonic = monotonic or time.monotonic
        self.sleep = sleep or time.sleep
        self.sequence = 0
        self.universal_waits = []

    def call(self, command: int, args: bytes = b"") -> bytes:
        """Send one command and return the reply data. The port is polled at least once."""
        _validate_command(command)
        validate_timeout(self.timeout)
        self.universal_waits = []
        sequence = self._next_sequence()
        self.output.send(message_from_frame(encode_frame(_request_payload(sequence, command, args))))
        deadline = self.monotonic() + self.timeout
        while True:
            reply = self._poll_reply(sequence, command)
            if reply is not None:
                return reply[REPLY_HEADER_LENGTH:]
            remaining = deadline - self.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Elektron RPC command {command:#x} timed out")
            self.sleep(min(POLL_INTERVAL, remaining))

    def _next_sequence(self) -> int:
        sequence = self.sequence
        self.sequence = (sequence + 1) % SEQUENCE_MODULO
        return sequence

    def _poll_reply(self, sequence: int, command: int) -> bytes | None:
        for message in self.input.iter_pending():
            if message.type != "sysex":
                continue
            frame = frame_bytes(message)
            if frame == UNIVERSAL_WAIT:
                self.universal_waits.append(frame)
                continue
            reply = _decoded_or_none(frame)
            if reply is not None and _is_reply_to(reply, sequence, command):
                return reply
        return None

    def ping(self) -> dict:
        data = self.call(PING)
        _require_length(data, 2, "ping")
        capability_count = data[1]
        name_start = 2 + capability_count
        _require_length(data, name_start, "ping")
        return {
            "device_id": data[0],
            "capabilities": list(data[2:name_start]),
            "name": _text_until_nul(data[name_start:], "replace"),
        }

    def software_version(self) -> dict:
        data = self.call(SOFTWARE_VERSION)
        version_start = BUILD_LENGTH + 1
        _require_length(data, version_start, "software version")
        return {
            "build": data[:BUILD_LENGTH].decode("ascii"),
            "version": _text_until_nul(data[version_start:]),
        }

    def device_uid(self) -> bytes:
        return self.call(DEVICE_UID)


def _universal_identity_report(result: dict) -> dict:
    return {
        "protocol": "universal-identity",
        "request": IDENTITY_REQUEST.hex(),
        "fallback": True,
        "status": result["status"],
        "replies": [frame.hex() for frame in result["frames"]],
    }


def _universal_identity(client: ElektronRPC, output_port) -> dict:
    if client.universal_waits:
        request_identity(output_port)
        return {"status": "universal-wait", "frames": list(client.universal_waits)}
    return request_identity_and_receive(output_port, client.input, client.timeout,
                                        monotonic=client.monotonic, sleep=client.sleep)


def _elektron_identity(client: ElektronRPC) -> dict:
    result = client.ping()
    result.update(client.software_version())
    result["protocol"] = "elektron-rpc"
    return result


def identify(client: ElektronRPC, output_port=None) -> dict:
    """Identify over Elektron RPC, falling back to a Universal Identity request."""
    try:
        return _elektron_identity(client)
    except (TimeoutError, ValueError):
        return _universal_identity_report(_universal_identity(client, output_port or client.output))
