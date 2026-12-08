from dataclasses import replace
from pathlib import Path

import pytest

from trigwire.ableton.clips import (
    ClipNote,
    clip_to_hits,
    pattern_length_beats,
    pattern_to_clips,
    read_clip,
    write_clip,
)
from trigwire.pattern import Hit, Pattern
from tests.ableton.fake_live import FakeLiveOSC

PATTERNS_DIR = Path(__file__).parents[2] / "patterns"
SHIPPED_PATTERNS = sorted(PATTERNS_DIR.glob("*.json"))
TRIPLETS = PATTERNS_DIR / "goa-145-triplets.json"


def live_with_slot(has_clip: bool, notes: tuple = ()) -> FakeLiveOSC:
    return FakeLiveOSC({
        "/live/clip_slot/get/has_clip": lambda track, slot: (track, slot, has_clip),
        "/live/clip/get/notes": lambda track, slot: (track, slot, *notes),
    })


def live_storing_clips() -> FakeLiveOSC:
    """A fake Live whose clip slots remember the clips and notes written to them."""
    live = FakeLiveOSC()

    def messages_for_slot(track, slot):
        return [message for message in live.sent if message[1:3] == (track, slot)]

    def has_clip(track, slot):
        changes = [message[0] for message in messages_for_slot(track, slot)
                   if message[0] in ("/live/clip_slot/create_clip", "/live/clip_slot/delete_clip")]
        return (track, slot, bool(changes) and changes[-1] == "/live/clip_slot/create_clip")

    def notes(track, slot):
        added = [message[3:] for message in messages_for_slot(track, slot) if message[0] == "/live/clip/add/notes"]
        return (track, slot, *(added[-1] if added else ()))

    live.replies = {"/live/clip_slot/get/has_clip": has_clip, "/live/clip/get/notes": notes}
    return live


def pattern_with(*hits: Hit, length: int = 16, step_length: float = 1.0) -> Pattern:
    return Pattern("test", length, hits, step_length=step_length)


def always_playing(pattern: Pattern) -> Pattern:
    return replace(pattern, hits=tuple(replace(hit, probability=1.0) for hit in pattern.hits))


def hit_key(hit: Hit, default_note: int = 60) -> tuple:
    note = hit.note if hit.note is not None else default_note
    return (hit.track, hit.step, hit.micro, note, hit.velocity, hit.step_length)


def round_trip(pattern: Pattern, seed: int | None = None) -> list[Hit]:
    live = live_storing_clips()
    hits = []
    for track, notes in pattern_to_clips(pattern, seed=seed).items():
        write_clip(live, track - 1, 0, notes, pattern_length_beats(pattern))
        hits.extend(clip_to_hits(read_clip(live, track - 1, 0), track, length=pattern.length))
    return hits


def expected_hits(pattern: Pattern) -> list[Hit]:
    return [replace(hit, step_length=hit.step_length or pattern.step_length) for hit in pattern.hits]


# ClipNote

def test_clip_note_keeps_its_values():
    note = ClipNote(36, 1.5, 0.25, 100)

    assert (note.pitch, note.start, note.duration, note.velocity, note.mute) == (36, 1.5, 0.25, 100, False)


@pytest.mark.parametrize("fields", [
    {"pitch": 128},
    {"pitch": -1},
    {"pitch": 60.0},
    {"start": -0.1},
    {"start": float("inf")},
    {"duration": 0.0},
    {"duration": float("nan")},
    {"velocity": 0},
    {"velocity": 128},
    {"mute": 1},
])
def test_clip_note_rejects_invalid_values(fields):
    values = {"pitch": 60, "start": 0.0, "duration": 0.25, "velocity": 100, **fields}

    with pytest.raises(ValueError):
        ClipNote(**values)


# pattern_to_clips

def test_pattern_length_beats_counts_four_steps_per_beat():
    assert pattern_length_beats(pattern_with(length=64)) == 16.0


def test_pattern_to_clips_groups_notes_by_track():
    pattern = pattern_with(Hit(0, 1), Hit(4, 2), Hit(8, 1))

    clips = pattern_to_clips(pattern)

    assert {track: [note.start for note in notes] for track, notes in clips.items()} == {1: [0.0, 2.0], 2: [1.0]}


def test_pattern_to_clips_converts_step_and_micro_to_beats():
    clips = pattern_to_clips(pattern_with(Hit(5, 1, micro=2)))

    assert clips[1][0].start == pytest.approx(5 / 4 + 2 / 24)


def test_pattern_to_clips_clamps_an_early_first_note_to_zero():
    clips = pattern_to_clips(pattern_with(Hit(0, 1, micro=-3)))

    assert clips[1][0].start == 0.0


def test_pattern_to_clips_uses_the_hit_step_length_for_duration():
    clips = pattern_to_clips(pattern_with(Hit(0, 1, step_length=16.0)))

    assert clips[1][0].duration == 4.0


def test_pattern_to_clips_falls_back_to_the_pattern_step_length():
    clips = pattern_to_clips(pattern_with(Hit(0, 1), step_length=2.0))

    assert clips[1][0].duration == 0.5


def test_pattern_to_clips_keeps_the_hit_note_and_velocity():
    clips = pattern_to_clips(pattern_with(Hit(0, 8, note=48, velocity=70)))

    assert (clips[8][0].pitch, clips[8][0].velocity, clips[8][0].mute) == (48, 70, False)


def test_pattern_to_clips_uses_the_default_note_for_hits_without_one():
    clips = pattern_to_clips(pattern_with(Hit(0, 1)), default_note=36)

    assert clips[1][0].pitch == 36


def test_pattern_to_clips_drops_hits_with_zero_probability():
    clips = pattern_to_clips(pattern_with(Hit(0, 1, probability=0.0), Hit(4, 2)))

    assert list(clips) == [2]


def test_pattern_to_clips_gives_the_same_notes_for_the_same_seed():
    pattern = pattern_with(*(Hit(step, 1, probability=0.5) for step in range(16)))

    assert pattern_to_clips(pattern, seed=7) == pattern_to_clips(pattern, seed=7)


def test_pattern_to_clips_rolls_probability_per_hit():
    pattern = pattern_with(*(Hit(step, 1, probability=0.5) for step in range(16)))

    kept = len(pattern_to_clips(pattern, seed=7)[1])

    assert 0 < kept < 16


def test_pattern_to_clips_sends_nothing_to_live():
    assert pattern_to_clips(pattern_with()) == {}


# write_clip

def test_write_clip_creates_the_clip_and_adds_notes_on_an_empty_slot():
    live = live_with_slot(has_clip=False)

    write_clip(live, 2, 1, [ClipNote(36, 0.5, 0.25, 90)], 4.0)

    assert live.sent[1:] == [
        ("/live/clip_slot/create_clip", 2, 1, 4.0),
        ("/live/clip/add/notes", 2, 1, 36, 0.5, 0.25, 90, False),
    ]


def test_write_clip_asks_whether_the_slot_has_a_clip_first():
    live = live_with_slot(has_clip=False)

    write_clip(live, 2, 1, [], 4.0)

    assert live.sent[0] == ("/live/clip_slot/get/has_clip", 2, 1)


def test_write_clip_deletes_an_existing_clip_before_creating():
    live = live_with_slot(has_clip=True)

    write_clip(live, 0, 0, [], 4.0)

    assert live.addresses()[1:3] == ["/live/clip_slot/delete_clip", "/live/clip_slot/create_clip"]


def test_write_clip_sets_the_name_when_given():
    live = live_with_slot(has_clip=False)

    write_clip(live, 0, 3, [], 4.0, name="Kick")

    assert ("/live/clip/set/name", 0, 3, "Kick") in live.sent


def test_write_clip_sends_no_notes_for_an_empty_clip():
    live = live_with_slot(has_clip=False)

    write_clip(live, 0, 0, [], 4.0)

    assert "/live/clip/add/notes" not in live.addresses()


def test_write_clip_sends_all_notes_in_one_message():
    live = live_with_slot(has_clip=False)
    notes = [ClipNote(36, 0.0, 0.25, 100), ClipNote(38, 1.0, 0.5, 80, mute=True)]

    write_clip(live, 0, 0, notes, 4.0)

    assert live.sent[-1] == ("/live/clip/add/notes", 0, 0, 36, 0.0, 0.25, 100, False, 38, 1.0, 0.5, 80, True)


def test_write_clip_sends_the_length_as_a_float():
    live = live_with_slot(has_clip=False)

    write_clip(live, 0, 0, [], 16)

    assert type(live.sent[1][3]) is float


@pytest.mark.parametrize("track_index, slot, length_beats", [
    (-1, 0, 4.0),
    (0, -1, 4.0),
    (0, 0, 0.0),
    (0, 0, -4.0),
    (0, 0, float("inf")),
    (0, 0, float("nan")),
])
def test_write_clip_rejects_invalid_arguments_before_talking_to_live(track_index, slot, length_beats):
    live = live_with_slot(has_clip=False)

    with pytest.raises(ValueError):
        write_clip(live, track_index, slot, [], length_beats)
    assert live.sent == []


def test_write_clip_rejects_notes_that_are_not_clip_notes():
    live = live_with_slot(has_clip=False)

    with pytest.raises(ValueError):
        write_clip(live, 0, 0, [(36, 0.0, 0.25, 100, False)], 4.0)
    assert live.sent == []


# read_clip

def test_read_clip_returns_the_notes_in_the_slot():
    live = live_with_slot(has_clip=True, notes=(36, 0.0, 0.25, 100.0, False, 38, 1.0, 0.5, 80.0, True))

    notes = read_clip(live, 1, 2)

    assert notes == [ClipNote(36, 0.0, 0.25, 100), ClipNote(38, 1.0, 0.5, 80, mute=True)]


def test_read_clip_queries_the_notes_of_the_slot():
    live = live_with_slot(has_clip=True)

    read_clip(live, 1, 2)

    assert live.sent[-1] == ("/live/clip/get/notes", 1, 2)


def test_read_clip_returns_no_notes_for_an_empty_clip():
    live = live_with_slot(has_clip=True)

    assert read_clip(live, 0, 0) == []


def test_read_clip_raises_when_the_slot_is_empty():
    live = live_with_slot(has_clip=False)

    with pytest.raises(LookupError):
        read_clip(live, 0, 0)


def test_read_clip_rejects_a_reply_with_a_partial_note():
    live = live_with_slot(has_clip=True, notes=(36, 0.0, 0.25, 100.0))

    with pytest.raises(ValueError):
        read_clip(live, 0, 0)


@pytest.mark.parametrize("track_index, slot", [(-1, 0), (0, -1)])
def test_read_clip_rejects_negative_positions_before_talking_to_live(track_index, slot):
    live = live_with_slot(has_clip=True)

    with pytest.raises(ValueError):
        read_clip(live, track_index, slot)
    assert live.sent == []


# clip_to_hits

def test_clip_to_hits_snaps_a_note_to_its_step():
    hits = clip_to_hits([ClipNote(36, 1.25, 0.25, 100)], 3)

    assert hits == [Hit(5, 3, note=36, velocity=100, step_length=1.0)]


@pytest.mark.parametrize("start, step, micro", [
    (5 / 4 + 2 / 24, 5, 2),
    (5 / 4 - 2 / 24, 5, -2),
    (5 / 4 + 1 / 24, 5, 1),
    (5 / 4 - 1 / 24, 5, -1),
])
def test_clip_to_hits_keeps_the_offset_from_the_step_as_micro(start, step, micro):
    hit = clip_to_hits([ClipNote(36, start, 0.25, 100)], 1)[0]

    assert (hit.step, hit.micro) == (step, micro)


def test_clip_to_hits_keeps_micro_within_half_a_step():
    starts = [tick / 24 for tick in range(48)]

    hits = clip_to_hits([ClipNote(36, start, 0.25, 100) for start in starts], 1)

    assert all(-3 <= hit.micro <= 3 for hit in hits)


def test_clip_to_hits_converts_duration_to_step_length():
    hit = clip_to_hits([ClipNote(36, 0.0, 4.0, 100)], 1)[0]

    assert hit.step_length == 16.0


def test_clip_to_hits_skips_muted_notes():
    hits = clip_to_hits([ClipNote(36, 0.0, 0.25, 100, mute=True), ClipNote(38, 1.0, 0.25, 100)], 1)

    assert [hit.note for hit in hits] == [38]


def test_clip_to_hits_accepts_notes_inside_the_length():
    hits = clip_to_hits([ClipNote(36, 3.75, 0.25, 100)], 1, length=16)

    assert hits[0].step == 15


def test_clip_to_hits_rejects_a_note_past_the_length():
    with pytest.raises(ValueError):
        clip_to_hits([ClipNote(36, 4.0, 0.25, 100)], 1, length=16)


@pytest.mark.parametrize("track", [0, 13])
def test_clip_to_hits_rejects_a_track_outside_the_syntakt(track):
    with pytest.raises(ValueError):
        clip_to_hits([], track)


def test_clip_to_hits_rejects_a_length_below_one_step():
    with pytest.raises(ValueError):
        clip_to_hits([], 1, length=0)


# Round trip through Live

def test_write_then_read_returns_the_same_notes():
    live = live_storing_clips()
    notes = [ClipNote(36, 0.0, 0.25, 100), ClipNote(38, 1.5, 0.5, 80, mute=True)]

    write_clip(live, 0, 0, notes, 4.0)

    assert read_clip(live, 0, 0) == notes


@pytest.mark.parametrize("path", SHIPPED_PATTERNS, ids=lambda path: path.name)
def test_shipped_pattern_survives_a_round_trip_through_live(path):
    pattern = always_playing(Pattern.from_json(path))

    hits = round_trip(pattern)

    assert sorted(map(hit_key, hits)) == sorted(map(hit_key, expected_hits(pattern)))


def test_triplet_micro_timing_survives_a_round_trip_through_live():
    pattern = always_playing(Pattern.from_json(TRIPLETS))
    triplet_hits = [hit for hit in pattern.hits if hit.micro != 0]

    hits = round_trip(pattern)

    assert {(hit.track, hit.step, hit.micro) for hit in triplet_hits} <= {(hit.track, hit.step, hit.micro) for hit in hits}


def test_triplet_pattern_has_micro_timing_to_test():
    pattern = Pattern.from_json(TRIPLETS)

    assert {hit.micro for hit in pattern.hits} >= {-2, 2}


def test_round_trip_keeps_only_hits_that_pass_their_probability_roll():
    pattern = Pattern.from_json(TRIPLETS)
    played = pattern_to_clips(pattern, seed=3)

    hits = round_trip(pattern, seed=3)

    assert len(hits) == sum(len(notes) for notes in played.values())

