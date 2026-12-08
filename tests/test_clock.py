import math

import mido
import pytest

from trigwire.clock import ClockFollower, ClockSender
from tests.fakes import FakeOutput
from tests.test_rpc_helpers import ManualClock

INVALID_BPMS = [True, False, math.nan, math.inf, -math.inf, 0, -1, -0.5, "120", None]
INVALID_TICK_COUNTS = [-1, 1.5, True, "2", None]
INVALID_WINDOWS = [True, 1, 0, -3, 2.5, "24", None]


def make_sender(bpm=120, clock=None, output=None):
    clock = clock or ManualClock()
    return ClockSender(output or FakeOutput(), bpm, monotonic=clock.now, sleep=clock.sleep)


class SlowOutput(FakeOutput):
    """Each send takes `cost` seconds of the manual clock."""

    def __init__(self, clock, cost):
        super().__init__()
        self.clock = clock
        self.cost = cost

    def send(self, message):
        super().send(message)
        self.clock.time += self.cost


def clock_tick():
    return mido.Message("clock")


# ClockSender


def test_interval_is_one_24th_of_a_beat():
    assert make_sender(bpm=120).interval == pytest.approx(1 / 48)


def test_bpm_is_stored_as_float():
    assert make_sender(bpm=120).bpm == 120.0


@pytest.mark.parametrize("bpm", INVALID_BPMS)
def test_sender_rejects_invalid_bpm(bpm):
    with pytest.raises(ValueError):
        make_sender(bpm=bpm)


def test_run_sends_one_clock_message_per_tick():
    output = FakeOutput()
    make_sender(output=output).run(4)
    assert [message.type for message in output.messages] == ["clock"] * 4


def test_run_waits_one_interval_between_ticks():
    clock = ManualClock()
    make_sender(bpm=120, clock=clock).run(4)
    assert clock.sleeps == pytest.approx([1 / 48] * 4)


def test_run_with_zero_ticks_sends_nothing():
    output = FakeOutput()
    make_sender(output=output).run(0)
    assert output.messages == []


def test_run_subtracts_send_time_from_the_wait():
    clock = ManualClock()
    make_sender(bpm=120, clock=clock, output=SlowOutput(clock, 0.005)).run(3)
    assert clock.sleeps == pytest.approx([1 / 48 - 0.005] * 3)


def test_run_skips_the_wait_when_behind_schedule():
    clock = ManualClock()
    make_sender(bpm=120, clock=clock, output=SlowOutput(clock, 1.0)).run(3)
    assert clock.sleeps == []


@pytest.mark.parametrize("ticks", INVALID_TICK_COUNTS)
def test_run_rejects_invalid_tick_count(ticks):
    with pytest.raises(ValueError):
        make_sender().run(ticks)


def test_tick_sends_one_message_by_default():
    output = FakeOutput()
    make_sender(output=output).tick()
    assert len(output.messages) == 1


def test_tick_sends_count_messages_without_waiting():
    clock = ManualClock()
    output = FakeOutput()
    make_sender(clock=clock, output=output).tick(3)
    assert (len(output.messages), clock.sleeps) == (3, [])


@pytest.mark.parametrize("count", INVALID_TICK_COUNTS)
def test_tick_rejects_invalid_count(count):
    with pytest.raises(ValueError):
        make_sender().tick(count)


# ClockFollower


def test_follower_has_no_estimate_after_one_tick():
    assert ClockFollower().feed(clock_tick(), 0) is None


def test_follower_estimates_bpm_from_two_ticks():
    follower = ClockFollower()
    follower.feed(clock_tick(), 0)
    assert follower.feed(clock_tick(), 1 / 48) == pytest.approx(120)


def test_follower_ignores_non_clock_messages():
    follower = ClockFollower()
    follower.feed(clock_tick(), 0)
    follower.feed(clock_tick(), 1 / 48)
    assert follower.feed(mido.Message("note_on", note=60), 99) == pytest.approx(120)


def test_follower_reads_the_injected_clock_without_timestamp():
    clock = ManualClock()
    follower = ClockFollower(monotonic=clock.now)
    follower.feed(clock_tick())
    clock.sleep(1 / 24)
    assert follower.feed(clock_tick()) == pytest.approx(60)


def test_follower_has_no_estimate_for_equal_timestamps():
    follower = ClockFollower()
    follower.feed(clock_tick(), 1.0)
    assert follower.feed(clock_tick(), 1.0) is None


def test_follower_window_forgets_old_ticks():
    follower = ClockFollower(window=3)
    for timestamp in (0, 1 / 24, 2 / 24):
        follower.feed(clock_tick(), timestamp)
    for step in (1, 2):
        follower.feed(clock_tick(), 2 / 24 + step / 48)
    assert follower.bpm == pytest.approx(120)


def test_follower_restarts_when_timestamps_go_backwards():
    follower = ClockFollower()
    follower.feed(clock_tick(), 10.0)
    follower.feed(clock_tick(), 10.0 + 1 / 48)
    assert follower.feed(clock_tick(), 1.0) is None


def test_follower_estimates_again_after_a_restart():
    follower = ClockFollower()
    follower.feed(clock_tick(), 10.0)
    follower.feed(clock_tick(), 1.0)
    assert follower.feed(clock_tick(), 1.0 + 1 / 24) == pytest.approx(60)


def test_follower_accepts_the_minimum_window():
    assert ClockFollower(window=2).window == 2


@pytest.mark.parametrize("window", INVALID_WINDOWS)
def test_follower_rejects_invalid_window(window):
    with pytest.raises(ValueError):
        ClockFollower(window=window)
