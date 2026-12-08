"""One-pass MIDI playback for validated patterns on an Elektron device."""
from __future__ import annotations

import math
import random
import time
from collections import Counter
from typing import Any, Callable

from . import messages
from .device import ElektronConnection
from .params import TriggerMap
from .pattern import Hit, Pattern


RECORD_PATTERN_INSTRUCTIONS = """To record this pass into the device's sequencer, arm live recording on the device with REC + PLAY before playback. This player sends MIDI clock, notes, and parameter changes for one pass. Step editing and SETTINGS menus remain on-device only, and the player cannot write sequencer steps or guarantee that the device records them."""

TICKS_PER_STEP = 6
DEFAULT_BPM = 120
START_POLL_SECONDS = 0.001
CLOCK_SOURCES = ("internal", "incoming")

NoteKey = tuple[int, int]


def _is_finite_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _require_positive_seconds(value: Any, name: str) -> None:
    if not _is_finite_number(value) or value <= 0:
        raise ValueError(f"{name} must be a positive, finite number of seconds")


def _require_non_negative_seconds(value: Any, name: str) -> None:
    if not _is_finite_number(value) or value < 0:
        raise ValueError(f"{name} must be a non-negative, finite number of seconds")


def _require_repeats(repeats: Any) -> None:
    if type(repeats) is not int or repeats < 1:
        raise ValueError("repeats must be a positive integer")


def _require_clock_source(clock_source: str) -> None:
    if clock_source not in CLOCK_SOURCES:
        raise ValueError("clock_source must be internal or incoming")


def _resolve_bpm(pattern: Pattern, bpm: float | None) -> float:
    """Pick the explicit bpm, then the pattern tempo, then the default."""
    if bpm is None:
        bpm = pattern.tempo if pattern.tempo is not None else DEFAULT_BPM
    if not _is_finite_number(bpm) or bpm <= 0:
        raise ValueError("bpm must be positive")
    return float(bpm)


def _schedule_by_tick(pattern: Pattern) -> dict[int, list[Hit]]:
    """Place each hit on its clock tick, shifted by micro timing and never before the first tick."""
    scheduled: dict[int, list[Hit]] = {}
    for hit in pattern.hits:
        tick = max(0, hit.step * TICKS_PER_STEP + hit.micro)
        scheduled.setdefault(tick, []).append(hit)
    return scheduled


def _note_duration_ticks(hit: Hit, pattern: Pattern) -> int:
    length = hit.step_length if hit.step_length is not None else pattern.step_length
    return max(1, round(length * TICKS_PER_STEP))


def _last_start_index(pending: list) -> int | None:
    starts = [index for index, message in enumerate(pending) if message.type == "start"]
    return starts[-1] if starts else None


class _PassPlayback:
    """Notes sounding during one pass: sends hits on their tick and releases them when their length runs out."""

    def __init__(self, player: "PatternPlayer", pattern: Pattern, rng: random.Random):
        self.player = player
        self.pattern = pattern
        self.rng = rng
        self.scheduled = _schedule_by_tick(pattern)
        self.clock_ticks = pattern.length * TICKS_PER_STEP
        self.total_ticks = max(self.clock_ticks, max(self.scheduled, default=-1) + 1)
        self.note_offs: dict[int, list[NoteKey]] = {}
        self.active: Counter = Counter()

    def dispatch(self, tick: int) -> None:
        self._release_due(tick)
        for hit in self.scheduled.get(tick, ()):
            self._start(hit, tick)

    def release_all(self) -> None:
        for (channel, note), count in list(self.active.items()):
            for _ in range(count):
                self.player.connection.send(messages.note_off(channel + 1, note))

    def _start(self, hit: Hit, tick: int) -> None:
        machine = self.pattern.machines.get(hit.track)
        if not self.player._send_hit(hit, self.rng, self.active, machine=machine):
            return
        release_tick = tick + _note_duration_ticks(hit, self.pattern)
        self.note_offs.setdefault(release_tick, []).append(self.player._note_key(hit))

    def _release_due(self, tick: int) -> None:
        for channel, note in self.note_offs.pop(tick, ()):
            self.player.connection.send(messages.note_off(channel + 1, note))
            self.active[(channel, note)] -= 1
            if self.active[(channel, note)] <= 0:
                del self.active[(channel, note)]


class PatternPlayer:
    """Play one pattern pass using the host computer's clock or incoming MIDI clock.

    Internal mode sends MIDI clock at the requested tempo. External mode waits
    for clock messages on the connection input. A six tick interval is one
    sixteen-step sequencer step at 24 MIDI clocks per quarter note.
    """

    def __init__(self, connection: ElektronConnection, *, trigger_map: TriggerMap | None = None,
                 clock=time.monotonic, incoming_timeout: float = 2.0):
        _require_positive_seconds(incoming_timeout, "incoming_timeout")
        self.connection = connection
        self.trigger_map = trigger_map or TriggerMap.load(profile=connection.profile)
        self.clock = clock
        self.incoming_timeout = incoming_timeout

    def _send_hit(self, hit: Hit, rng: random.Random, active: Counter, *, machine: str | None = None) -> bool:
        """Roll the hit's probability; if it plays, send its locks then its note and count the note as active."""
        if rng.random() >= hit.probability:
            return False
        self._send_locks(hit, machine)
        channel, note = self._note_key(hit)
        self.connection.send(messages.note_on(channel + 1, note, hit.velocity))
        active[(channel, note)] += 1
        return True

    def _send_locks(self, hit: Hit, machine: str | None) -> None:
        for lock in hit.locks:
            parameter = self.connection.table.resolve(lock.name, machine=machine)
            value = parameter.raw_from_midi_scale(lock.value)
            self.connection.send_parameter(parameter, value, track=hit.track, machine=machine)

    def _note_key(self, hit: Hit) -> NoteKey:
        """Zero-based channel and note: chromatic hits use the track channel, trigger hits the auto channel."""
        if hit.note is not None:
            return self.connection.config.channel_for(hit.track) - 1, hit.note
        trigger = self.trigger_map.find(f"Track {hit.track}")
        note = trigger.default if trigger.default is not None else trigger.note_min
        return self.connection.config.auto_channel - 1, note

    def play(self, pattern: Pattern, *, bpm: float | None = None, seed: int | None = None,
             clock_source: str = "internal", sleep=time.sleep, repeats: int = 1,
             wait_for_start: bool = False, start_timeout: float = 120.0) -> None:
        """Play the pattern `repeats` times. Internal clock is generated by the host computer.

        With incoming clock and wait_for_start, playback starts on the device's MIDI Start, so step 1 lands on the
        first step of the device's pattern (needed for live recording).
        """
        _require_repeats(repeats)
        _require_non_negative_seconds(start_timeout, "start_timeout")
        rng = random.Random(seed)
        backlog = self._wait_for_start(start_timeout, sleep) if wait_for_start else []
        for _ in range(repeats):
            backlog = self._play_once(pattern, bpm=bpm, rng=rng, clock_source=clock_source, sleep=sleep,
                                      backlog=backlog)

    def _wait_for_start(self, timeout: float, sleep) -> list:
        """Wait for MIDI Start; return the messages that arrived after it in the same batch.

        The input is polled at least once, so a Start already waiting is found even with a zero timeout.
        """
        if self.connection.input is None:
            raise RuntimeError("waiting for MIDI Start requires an open MIDI input")
        deadline = self.clock() + timeout
        while True:
            pending = list(self.connection.input.iter_pending())
            start_index = _last_start_index(pending)
            if start_index is not None:
                return pending[start_index + 1:]
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise TimeoutError("timed out waiting for MIDI Start from the device")
            sleep(min(START_POLL_SECONDS, remaining))

    def _play_once(self, pattern: Pattern, *, bpm: float | None, rng: random.Random, clock_source: str, sleep,
                   backlog: list) -> list:
        """Play one pass; return incoming messages already read but not yet used (clock ticks past the pass)."""
        self._check_pass_inputs(pattern, clock_source)
        tick_seconds = 60 / _resolve_bpm(pattern, bpm) / 4 / TICKS_PER_STEP
        playback = _PassPlayback(self, pattern, rng)
        try:
            playback.dispatch(0)
            if clock_source == "incoming":
                return self._follow_incoming_clock(playback, tick_seconds, sleep, backlog)
            self._send_internal_clock(playback, tick_seconds, sleep)
            return backlog
        finally:
            playback.release_all()

    def _check_pass_inputs(self, pattern: Pattern, clock_source: str) -> None:
        if not isinstance(pattern, Pattern):
            raise TypeError("pattern must be a Pattern")
        _require_clock_source(clock_source)
        if clock_source == "incoming" and self.connection.input is None:
            raise RuntimeError("incoming clock requires an open MIDI input")

    def _send_internal_clock(self, playback: _PassPlayback, tick_seconds: float, sleep: Callable) -> None:
        """Send clock for the pattern length, then keep time (without clock) for hits nudged past its end."""
        for tick in range(1, playback.total_ticks + 1):
            if tick <= playback.clock_ticks:
                self.connection.send(messages.clock())
            sleep(tick_seconds)
            playback.dispatch(tick)

    def _follow_incoming_clock(self, playback: _PassPlayback, tick_seconds: float, sleep: Callable,
                               backlog: list) -> list:
        """Advance one tick per incoming clock message; return messages read past the last tick of the pass."""
        tick = 0
        last_clock = self.clock()
        while tick < playback.total_ticks:
            pending = backlog + list(self.connection.input.iter_pending())
            backlog = []
            if not any(message.type == "clock" for message in pending):
                waited = self.clock() - last_clock
                if waited >= self.incoming_timeout:
                    raise TimeoutError("timed out waiting for incoming MIDI clock")
                sleep(min(tick_seconds, self.incoming_timeout - waited))
                continue
            for index, message in enumerate(pending):
                if message.type != "clock":
                    continue
                tick += 1
                last_clock = self.clock()
                playback.dispatch(tick)
                if tick >= playback.total_ticks:
                    backlog = pending[index + 1:]
                    break
        return backlog

    def record_pattern(self, pattern: Pattern, **kwargs) -> str:
        """Explain how to arm on-device recording, then play one pattern pass."""
        self.play(pattern, **kwargs)
        return RECORD_PATTERN_INSTRUCTIONS


def record_pattern(player: PatternPlayer, pattern: Pattern, **kwargs) -> str:
    """Explain on-device recording and play one pattern pass."""
    return player.record_pattern(pattern, **kwargs)
