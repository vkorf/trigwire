"""MIDI clock generation and following helpers."""
import math
import time

from . import messages

TICKS_PER_QUARTER_NOTE = 24
MINIMUM_WINDOW = 2


def _is_whole_number(value) -> bool:
    return type(value) is int


def _validate_bpm(bpm) -> None:
    if isinstance(bpm, bool) or not isinstance(bpm, (int, float)):
        raise ValueError("BPM must be a number")
    if not math.isfinite(bpm) or bpm <= 0:
        raise ValueError("BPM must be positive and finite")


def _validate_tick_count(count) -> None:
    if not _is_whole_number(count) or count < 0:
        raise ValueError("tick count must be a non-negative integer")


def _validate_window(window) -> None:
    if not _is_whole_number(window) or window < MINIMUM_WINDOW:
        raise ValueError(f"window must be an integer of at least {MINIMUM_WINDOW}")


class ClockSender:
    """Send 24 MIDI clock ticks per quarter note using an injectable clock."""

    def __init__(self, output, bpm: float, *, monotonic=time.monotonic, sleep=time.sleep):
        _validate_bpm(bpm)
        self.output = output
        self.bpm = float(bpm)
        self.monotonic = monotonic
        self.sleep = sleep

    @property
    def interval(self) -> float:
        return 60.0 / (self.bpm * TICKS_PER_QUARTER_NOTE)

    def tick(self, count: int = 1) -> None:
        _validate_tick_count(count)
        for _ in range(count):
            self.output.send(messages.clock())

    def run(self, ticks: int) -> None:
        """Send a finite number of ticks against absolute deadlines."""
        _validate_tick_count(ticks)
        deadline = self.monotonic()
        for _ in range(ticks):
            self.output.send(messages.clock())
            deadline += self.interval
            self._sleep_until(deadline)

    def _sleep_until(self, deadline: float) -> None:
        delay = deadline - self.monotonic()
        if delay > 0:
            self.sleep(delay)


class ClockFollower:
    """Estimate BPM from incoming MIDI clock ticks over a sliding window.

    A timestamp earlier than the previous tick means the timeline restarted,
    so the window starts over from that tick.
    """

    def __init__(self, *, monotonic=time.monotonic, window: int = TICKS_PER_QUARTER_NOTE):
        _validate_window(window)
        self.monotonic = monotonic
        self.window = window
        self._times = []

    def feed(self, message, timestamp: float | None = None) -> float | None:
        if getattr(message, "type", None) == "clock":
            self._record(self.monotonic() if timestamp is None else timestamp)
        return self.bpm

    def _record(self, timestamp: float) -> None:
        if self._times and timestamp < self._times[-1]:
            self._times = []
        self._times.append(timestamp)
        self._times = self._times[-self.window:]

    @property
    def bpm(self) -> float | None:
        if len(self._times) < 2:
            return None
        elapsed = self._times[-1] - self._times[0]
        if elapsed <= 0:
            return None
        intervals = len(self._times) - 1
        return 60.0 * intervals / (TICKS_PER_QUARTER_NOTE * elapsed)
