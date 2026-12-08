"""SysEx capture, persistence, and identity request helpers."""
import json
import math
import time
from pathlib import Path

import mido

SYSEX_START = 0xF0
SYSEX_END = 0xF7
MAX_DATA_BYTE = 0x7F
ELEKTRON_HEADER = bytes((SYSEX_START, 0x00, 0x20, 0x3C))
IDENTITY_REQUEST = bytes((SYSEX_START, 0x7E, 0x7F, 0x06, 0x01, SYSEX_END))
UNIVERSAL_WAIT = bytes((SYSEX_START, 0x7E, 0x00, 0x7C, 0x00, SYSEX_END))
POLL_INTERVAL = 0.01


def validate_timeout(timeout) -> None:
    """Raise ValueError unless timeout is a finite, non-negative number of seconds."""
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValueError("timeout must be a number of seconds")
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("timeout must be finite and non-negative")


def frame_bytes(message) -> bytes:
    if message.type != "sysex":
        raise ValueError("message must be SysEx")
    return bytes((SYSEX_START, *message.data, SYSEX_END))


def _validate_frame(frame: bytes) -> None:
    if len(frame) < 2 or frame[0] != SYSEX_START or frame[-1] != SYSEX_END:
        raise ValueError("invalid SysEx frame")
    if any(byte > MAX_DATA_BYTE for byte in frame[1:-1]):
        raise ValueError("SysEx data bytes must be from 0 to 127")


def message_from_frame(frame: bytes):
    frame = bytes(frame)
    _validate_frame(frame)
    return mido.Message("sysex", data=tuple(frame[1:-1]))


def _pending_frames(input_port) -> list[bytes]:
    return [frame_bytes(message) for message in input_port.iter_pending() if message.type == "sysex"]


def receive(input_port, timeout: float = 10.0, *, monotonic=time.monotonic, sleep=time.sleep):
    """Collect SysEx messages until no new one arrives within timeout seconds.

    The port is always polled at least once, so timeout=0 still returns frames
    that are already pending.
    """
    validate_timeout(timeout)
    captured = []
    deadline = monotonic() + timeout
    while True:
        frames = _pending_frames(input_port)
        if frames:
            captured.extend(frames)
            deadline = monotonic() + timeout
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        sleep(min(POLL_INTERVAL, remaining))
    if not captured:
        raise TimeoutError("timed out waiting for SysEx")
    return captured


def _metadata(frame: bytes) -> dict:
    return {"bytes": len(frame), "elektron": frame.startswith(ELEKTRON_HEADER), "saved_at": time.time()}


def save(frame: bytes, path: str | Path) -> dict:
    frame = bytes(frame)
    _validate_frame(frame)
    path = Path(path)
    meta = _metadata(frame)
    path.write_bytes(frame)
    path.with_suffix(path.suffix + ".json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def load(path: str | Path) -> bytes:
    frame = Path(path).read_bytes()
    _validate_frame(frame)
    return frame


def send(output_port, frame: bytes) -> None:
    output_port.send(message_from_frame(frame))


def request_identity(output_port) -> None:
    send(output_port, IDENTITY_REQUEST)


def request_identity_and_receive(output_port, input_port, timeout: float = 10.0, *, monotonic=time.monotonic, sleep=time.sleep):
    """Send a Universal Identity request and return replies, Universal Wait, or timeout."""
    request_identity(output_port)
    try:
        frames = receive(input_port, timeout, monotonic=monotonic, sleep=sleep)
    except TimeoutError:
        return {"status": "timeout", "frames": []}
    if any(is_universal_wait(frame) for frame in frames):
        return {"status": "universal-wait", "frames": frames}
    return {"status": "identity", "frames": frames}


def is_universal_wait(frame: bytes) -> bool:
    return bytes(frame) == UNIVERSAL_WAIT
