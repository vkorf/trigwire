import math

import mido
import pytest

from trigwire.device import SyntaktConnection
from trigwire.pattern import Hit, Pattern
from trigwire import player as player_module
from trigwire.player import PatternPlayer, RECORD_PATTERN_INSTRUCTIONS, record_pattern
from tests.fakes import FakeBackend


def test_one_pass_sends_parameters_before_notes_and_is_seeded():
    backend = FakeBackend()
    connection = SyntaktConnection(backend)
    pattern = Pattern.from_dict({"name": "test", "length": 2, "hits": [
        {"step": 0, "track": 1, "locks": [{"name": "Track: Level", "value": 90}]},
        {"step": 1, "track": 2, "probability": 0.2}
    ]})
    PatternPlayer(connection).play(pattern, seed=9, sleep=lambda _: None)
    sent = connection.output.messages
    note_index = next(i for i, message in enumerate(sent) if message.type == "note_on")
    assert sent[note_index - 1].type == "control_change"
    assert sent[note_index].channel == connection.config.auto_channel - 1
    assert sum(message.type == "clock" for message in sent) == 12
    assert len([message for message in sent if message.type == "note_on"]) == 1


def test_player_rejects_missing_incoming_input():
    connection = SyntaktConnection(FakeBackend(inputs=()), open_ports=False)
    pattern = Pattern.from_dict({"name": "x", "length": 1, "hits": []})
    with pytest.raises(RuntimeError, match="incoming clock"):
        PatternPlayer(connection).play(pattern, clock_source="incoming", sleep=lambda _: None)


def test_microtiming_and_probability_are_applied():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "x", "length": 1, "hits": [
        {"step": 0, "track": 1, "probability": 0, "micro": 2}
    ]})
    sleeps = []
    PatternPlayer(connection).play(pattern, seed=1, sleep=sleeps.append)
    assert not any(message.type == "note_on" for message in connection.output.messages)
    assert len(sleeps) == 6


def test_microtiming_schedules_hits_against_clock_ticks():
    for micro, expected_clocks in ((-2, 4), (0, 6), (2, 8)):
        connection = SyntaktConnection(FakeBackend())
        pattern = Pattern.from_dict({"name": "timing", "length": 2, "hits": [
            {"step": 1, "track": 1, "probability": 1.0, "micro": micro}
        ]})
        PatternPlayer(connection).play(pattern, sleep=lambda _: None)
        sent = connection.output.messages
        note_at = next(i for i, msg in enumerate(sent) if msg.type == "note_on")
        assert sum(msg.type == "clock" for msg in sent[:note_at]) == expected_clocks


def test_chromatic_hits_use_track_channel_and_record_pattern_runs_one_pass():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "record", "length": 1, "hits": [
        {"step": 0, "track": 1, "probability": 1.0},
        {"step": 0, "track": 2, "note": 60, "probability": 1.0}
    ]})
    player = PatternPlayer(connection)
    instructions = record_pattern(player, pattern, seed=1, sleep=lambda _: None)
    assert "REC + PLAY" in instructions and "REC + PLAY" in RECORD_PATTERN_INSTRUCTIONS
    assert sum(msg.type == "clock" for msg in connection.output.messages) == 6
    notes = [msg for msg in connection.output.messages if msg.type == "note_on"]
    assert notes[0].channel == connection.config.auto_channel - 1
    assert notes[1].channel == connection.config.track_channels[1] - 1


def test_incoming_clock_burst_advances_across_whole_pattern():
    ticks = [mido.Message("clock") for _ in range(12)]
    connection = SyntaktConnection(FakeBackend(input_messages=ticks))
    pattern = Pattern.from_dict({"name": "external", "length": 2, "hits": [
        {"step": 0, "track": 1, "probability": 1.0},
        {"step": 1, "track": 2, "probability": 1.0}
    ]})
    PatternPlayer(connection).play(pattern, clock_source="incoming", sleep=lambda _: None)
    assert [msg.note for msg in connection.output.messages if msg.type == "note_on"]
    assert len([msg for msg in connection.output.messages if msg.type == "note_on"]) == 2


def test_incoming_clock_dispatches_each_tick_once_across_empty_polls():
    class ScriptedInput:
        def __init__(self):
            self.polls = [[], [mido.Message("clock")], [], [mido.Message("clock") for _ in range(5)]]

        def iter_pending(self):
            return iter(self.polls.pop(0) if self.polls else [])

    connection = SyntaktConnection(FakeBackend())
    connection.input = ScriptedInput()
    pattern = Pattern.from_dict({"name": "incremental", "length": 1, "hits": [
        {"step": 0, "track": 1, "probability": 1.0},
        {"step": 0, "track": 2, "probability": 1.0, "micro": 1}
    ]})

    PatternPlayer(connection).play(pattern, clock_source="incoming", sleep=lambda _: None)

    notes = [msg for msg in connection.output.messages if msg.type == "note_on"]
    assert [msg.channel for msg in notes] == [
        connection.config.auto_channel - 1,
        connection.config.auto_channel - 1,
    ]


def test_notes_get_timed_note_offs_and_pattern_tempo_is_used():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "note", "length": 1, "tempo": 60,
                                 "step_length": 0.5,
                                 "hits": [{"step": 0, "track": 1}]})
    sleeps = []
    PatternPlayer(connection).play(pattern, sleep=sleeps.append)
    sent = connection.output.messages
    on = next(i for i, msg in enumerate(sent) if msg.type == "note_on")
    off = next(i for i, msg in enumerate(sent) if msg.type == "note_off")
    assert off > on
    assert len(sleeps) == 6


def test_hit_step_length_overrides_pattern_note_duration():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "lengths", "length": 2, "step_length": 1,
                                 "hits": [{"step": 0, "track": 1, "step_length": 0.25}]})
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    sent = connection.output.messages
    on = next(i for i, msg in enumerate(sent) if msg.type == "note_on")
    off = next(i for i, msg in enumerate(sent) if msg.type == "note_off")
    assert sum(msg.type == "clock" for msg in sent[on:off]) == 2


def test_hit_length_overrides_pattern_note_duration():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "lengths", "length": 2, "step_length": 1,
                                 "hits": [{"step": 0, "track": 1, "length": 0.25}]})
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    sent = connection.output.messages
    on = next(i for i, msg in enumerate(sent) if msg.type == "note_on")
    off = next(i for i, msg in enumerate(sent) if msg.type == "note_off")
    assert sum(msg.type == "clock" for msg in sent[on:off]) == 2


def test_direct_hit_length_overrides_pattern_note_duration():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern(name="lengths", length=2,
                      hits=(Hit(step=0, track=1, length=0.25),), step_length=1)
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    sent = connection.output.messages
    on = next(i for i, msg in enumerate(sent) if msg.type == "note_on")
    off = next(i for i, msg in enumerate(sent) if msg.type == "note_off")
    assert sum(msg.type == "clock" for msg in sent[on:off]) == 2


def test_tempo_controls_internal_clock_interval():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "tempo", "length": 1, "hits": []})
    sleeps = []
    PatternPlayer(connection).play(pattern, bpm=60, sleep=sleeps.append)
    assert sleeps == [1 / 24] * 6


def test_interruption_silences_active_notes():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "interrupt", "length": 2, "hits": [
        {"step": 0, "track": 1}
    ]})
    def interrupt(_):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        PatternPlayer(connection).play(pattern, sleep=interrupt)
    assert [msg.type for msg in connection.output.messages if msg.type.startswith("note_")] == ["note_on", "note_off"]


def test_incoming_clock_timeout_uses_injected_clock():
    connection = SyntaktConnection(FakeBackend())
    now = [0.0]
    def clock():
        now[0] += 0.2
        return now[0]
    pattern = Pattern.from_dict({"name": "timeout", "length": 1, "hits": []})
    with pytest.raises(TimeoutError, match="incoming MIDI clock"):
        PatternPlayer(connection, clock=clock, incoming_timeout=0.5).play(
            pattern, clock_source="incoming", sleep=lambda _: None)


def test_lock_values_are_on_the_knob_scale():
    backend = FakeBackend()
    connection = SyntaktConnection(backend)
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [
        {"step": 0, "track": 1, "locks": [{"name": "Filter: Frequency", "value": 64.5}]}]})
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    data = [m.value for m in connection.output.messages if m.type == "control_change" and m.control in (6, 38)]
    assert data == [8256 >> 7, 8256 & 0x7F]


def test_repeats_play_the_pattern_that_many_times():
    backend = FakeBackend()
    connection = SyntaktConnection(backend)
    pattern = Pattern.from_dict({"name": "t", "length": 2, "hits": [{"step": 0, "track": 1}]})
    PatternPlayer(connection).play(pattern, repeats=3, sleep=lambda _: None)
    assert sum(m.type == "note_on" for m in connection.output.messages) == 3


def test_wait_for_start_holds_until_midi_start():
    backend = FakeBackend(input_messages=[mido.Message("clock"), mido.Message("start")] + [mido.Message("clock")] * 6)
    connection = SyntaktConnection(backend)
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [{"step": 0, "track": 1}]})
    PatternPlayer(connection).play(pattern, clock_source="incoming", wait_for_start=True, sleep=lambda _: None)
    assert sum(m.type == "note_on" for m in connection.output.messages) == 1


def test_wait_for_start_times_out_without_start():
    now = iter(range(0, 1000, 10))
    backend = FakeBackend(input_messages=[mido.Message("clock")])
    connection = SyntaktConnection(backend)
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [{"step": 0, "track": 1}]})
    player = PatternPlayer(connection, clock=lambda: next(now))
    with pytest.raises(TimeoutError):
        player.play(pattern, clock_source="incoming", wait_for_start=True, start_timeout=30, sleep=lambda _: None)


def test_incoming_clock_ticks_carry_over_into_the_next_pass():
    backend = FakeBackend(input_messages=[mido.Message("start")] + [mido.Message("clock")] * 12)
    connection = SyntaktConnection(backend)
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [{"step": 0, "track": 1}]})
    PatternPlayer(connection).play(pattern, clock_source="incoming", wait_for_start=True, repeats=2, sleep=lambda _: None)
    assert sum(m.type == "note_on" for m in connection.output.messages) == 2


def control_changes(connection):
    return [(m.channel, m.control, m.value) for m in connection.output.messages if m.type == "control_change"]


def play_lock(name, *, machines=None, track=3):
    connection = SyntaktConnection(FakeBackend())
    data = {"name": "locks", "length": 1, "hits": [
        {"step": 0, "track": track, "locks": [{"name": name, "value": 40}]}]}
    if machines is not None:
        data["machines"] = machines
    PatternPlayer(connection).play(Pattern.from_dict(data), sleep=lambda _: None)
    return connection


def test_machines_map_lets_locks_use_short_machine_parameter_names():
    connection = play_lock("Decay", machines={"3": "PC Carbon"})
    channel = connection.config.track_channels[2] - 1
    assert (channel, 20, 40) in control_changes(connection)


def test_short_machine_parameter_name_without_machines_map_is_rejected():
    with pytest.raises(KeyError, match="Decay"):
        play_lock("Decay")


def test_full_machine_parameter_name_still_works_with_machines_map():
    connection = play_lock("PC Carbon: Decay", machines={"3": "PC Carbon"})
    channel = connection.config.track_channels[2] - 1
    assert (channel, 20, 40) in control_changes(connection)


def test_global_parameter_still_works_with_machines_map():
    with_machine = play_lock("Track: Level", machines={"3": "PC Carbon"})
    without_machine = play_lock("Track: Level")
    assert control_changes(with_machine) == control_changes(without_machine)


def test_machines_map_only_applies_to_its_own_track():
    with pytest.raises(KeyError, match="Decay"):
        play_lock("Decay", machines={"4": "PC Carbon"}, track=3)


@pytest.mark.parametrize("timeout", [True, 0, -1, math.nan, math.inf, "2"])
def test_player_rejects_invalid_incoming_timeout(timeout):
    with pytest.raises(ValueError, match="incoming_timeout"):
        PatternPlayer(SyntaktConnection(FakeBackend()), incoming_timeout=timeout)


@pytest.mark.parametrize("timeout", [True, -1, math.nan, math.inf, None])
def test_play_rejects_invalid_start_timeout(timeout):
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": []})
    with pytest.raises(ValueError, match="start_timeout"):
        PatternPlayer(connection).play(pattern, start_timeout=timeout, sleep=lambda _: None)


@pytest.mark.parametrize("bpm", [0, -1, math.nan, math.inf, True])
def test_play_rejects_invalid_bpm(bpm):
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": []})
    with pytest.raises(ValueError, match="bpm"):
        PatternPlayer(connection).play(pattern, bpm=bpm, sleep=lambda _: None)


@pytest.mark.parametrize("repeats", [0, -1, 1.0, True])
def test_play_rejects_invalid_repeats(repeats):
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": []})
    with pytest.raises(ValueError, match="repeats"):
        PatternPlayer(connection).play(pattern, repeats=repeats, sleep=lambda _: None)


def test_play_rejects_unknown_clock_source():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": []})
    with pytest.raises(ValueError, match="clock_source"):
        PatternPlayer(connection).play(pattern, clock_source="tape", sleep=lambda _: None)


def test_play_rejects_non_pattern():
    with pytest.raises(TypeError, match="Pattern"):
        PatternPlayer(SyntaktConnection(FakeBackend())).play({"name": "t"}, sleep=lambda _: None)


def test_zero_start_timeout_still_polls_for_a_start_already_waiting():
    backend = FakeBackend(input_messages=[mido.Message("start")] + [mido.Message("clock")] * 6)
    connection = SyntaktConnection(backend)
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [{"step": 0, "track": 1}]})
    PatternPlayer(connection, clock=lambda: 0.0).play(
        pattern, clock_source="incoming", wait_for_start=True, start_timeout=0, sleep=lambda _: None)
    assert sum(m.type == "note_on" for m in connection.output.messages) == 1


def test_wait_for_start_never_sleeps_past_the_deadline():
    now = [0.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": []})
    player = PatternPlayer(connection, clock=lambda: now[0])
    with pytest.raises(TimeoutError, match="MIDI Start"):
        player.play(pattern, clock_source="incoming", wait_for_start=True, start_timeout=0.0004, sleep=sleep)
    assert sleeps == [pytest.approx(0.0004)]


def test_wait_for_start_requires_an_open_input():
    connection = SyntaktConnection(FakeBackend(inputs=()), open_ports=False)
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": []})
    with pytest.raises(RuntimeError, match="MIDI Start"):
        PatternPlayer(connection).play(pattern, wait_for_start=True, sleep=lambda _: None)


def test_empty_pattern_sends_only_clock():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 2, "hits": []})
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    assert {m.type for m in connection.output.messages} == {"clock"}


def test_negative_micro_on_first_step_plays_at_the_start():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [{"step": 0, "track": 1, "micro": -3}]})
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    assert connection.output.messages[0].type == "note_on"


def test_note_longer_than_the_pattern_is_released_when_the_pass_ends():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [{"step": 0, "track": 1, "step_length": 2}]})
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    assert [m.type for m in connection.output.messages][-1] == "note_off"


def test_every_note_on_gets_a_note_off():
    connection = SyntaktConnection(FakeBackend())
    pattern = Pattern.from_dict({"name": "t", "length": 1, "hits": [
        {"step": 0, "track": 1, "step_length": 4}, {"step": 0, "track": 1}]})
    PatternPlayer(connection).play(pattern, sleep=lambda _: None)
    types = [m.type for m in connection.output.messages if m.type.startswith("note_")]
    assert types.count("note_on") == types.count("note_off") == 2


def test_player_docstrings_do_not_name_a_host_os():
    docs = " ".join(filter(None, [player_module.__doc__, PatternPlayer.__doc__, PatternPlayer.play.__doc__]))
    assert "Mac" not in docs
