"""Shared fakes for the clock, SysEx and RPC tests. Hardware-free; holds no tests."""
import mido

from trigwire.rpc import encode_frame
from tests.fakes import FakeInput


class ManualClock:
    """A monotonic clock that only moves when sleep is called; records every sleep."""

    def __init__(self, start: float = 0.0):
        self.time = start
        self.sleeps = []

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.time += seconds


class PollByPollInput(FakeInput):
    """Returns one scripted batch of messages per poll, then nothing."""

    def __init__(self, batches):
        super().__init__()
        self.batches = [list(batch) for batch in batches]

    def iter_pending(self):
        if not self.batches:
            return iter([])
        return iter(self.batches.pop(0))


def sysex_message(frame: bytes) -> mido.Message:
    return mido.Message("sysex", data=tuple(frame[1:-1]))


def rpc_reply(sequence: int, command: int, data: bytes, *, response_to=None, response_command=None) -> mido.Message:
    response_to = sequence if response_to is None else response_to
    response_command = command | 0x80 if response_command is None else response_command
    payload = sequence.to_bytes(2, "big") + response_to.to_bytes(2, "big") + bytes([response_command]) + data
    return sysex_message(encode_frame(payload))
