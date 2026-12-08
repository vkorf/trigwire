"""Convert Syntakt patterns to Ableton Live MIDI clips and back, through AbletonOSC.

Time in a clip is counted in beats. A Syntakt step is a sixteenth note (a quarter of a beat), and a micro timing
offset is counted in MIDI clock ticks (24 per beat, so 6 per step).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Sequence

from trigwire.ableton.osc import LiveOSC
from trigwire.pattern import Hit, Pattern

STEPS_PER_BEAT = 4
TICKS_PER_BEAT = 24
TICKS_PER_STEP = TICKS_PER_BEAT // STEPS_PER_BEAT
FIRST_TRACK = 1
LAST_TRACK = 12
NOTE_FIELDS = 5
REPLY_HEADER_FIELDS = 2


@dataclass(frozen=True)
class ClipNote:
    """One note in a Live MIDI clip, with start and duration in beats."""
    pitch: int
    start: float
    duration: float
    velocity: int
    mute: bool = False

    def __post_init__(self) -> None:
        if type(self.pitch) is not int or not 0 <= self.pitch <= 127:
            raise ValueError("clip note pitch must be a MIDI note from 0 to 127")
        if not _is_number(self.start) or not math.isfinite(self.start) or self.start < 0:
            raise ValueError("clip note start must be a finite number of beats, 0 or more")
        if not _is_number(self.duration) or not math.isfinite(self.duration) or self.duration <= 0:
            raise ValueError("clip note duration must be a positive finite number of beats")
        if type(self.velocity) is not int or not 1 <= self.velocity <= 127:
            raise ValueError("clip note velocity must be from 1 to 127")
        if type(self.mute) is not bool:
            raise ValueError("clip note mute must be True or False")


def pattern_length_beats(pattern: Pattern) -> float:
    return pattern.length / STEPS_PER_BEAT


def pattern_to_clips(pattern: Pattern, *, seed: int | None = None, default_note: int = 60) -> dict[int, list[ClipNote]]:
    """Notes per Syntakt track (1-12) for the hits that pass their probability roll."""
    clips: dict[int, list[ClipNote]] = {}
    for hit in _hits_that_play(pattern, random.Random(seed)):
        clips.setdefault(hit.track, []).append(_hit_to_note(hit, pattern.step_length, default_note))
    return dict(sorted(clips.items()))


def write_clip(osc: LiveOSC, track_index: int, slot: int, notes: Sequence[ClipNote], length_beats: float,
               name: str | None = None) -> None:
    """Replace whatever is in the clip slot with a new MIDI clip holding these notes."""
    _check_slot(track_index, slot)
    _check_clip_length(length_beats)
    _check_notes(notes)
    if _slot_has_clip(osc, track_index, slot):
        osc.send("/live/clip_slot/delete_clip", track_index, slot)
    osc.send("/live/clip_slot/create_clip", track_index, slot, float(length_beats))
    if name is not None:
        osc.send("/live/clip/set/name", track_index, slot, name)
    if notes:
        osc.send("/live/clip/add/notes", track_index, slot, *_flatten_notes(notes))


def read_clip(osc: LiveOSC, track_index: int, slot: int) -> list[ClipNote]:
    """The notes of the MIDI clip in the slot. Raises LookupError when the slot is empty."""
    _check_slot(track_index, slot)
    if not _slot_has_clip(osc, track_index, slot):
        raise LookupError(f"no clip in track {track_index}, slot {slot}")
    reply = osc.query("/live/clip/get/notes", track_index, slot)
    return _parse_notes(reply[REPLY_HEADER_FIELDS:])


def clip_to_hits(notes: Sequence[ClipNote], track: int, *, length: int | None = None) -> list[Hit]:
    """Hits on one Syntakt track, each note snapped to its nearest step plus a micro timing offset. Muted notes are skipped."""
    if type(track) is not int or not FIRST_TRACK <= track <= LAST_TRACK:
        raise ValueError(f"track must be {FIRST_TRACK}-{LAST_TRACK}")
    if length is not None and (type(length) is not int or length < 1):
        raise ValueError("length must be 1 or more steps")
    hits = [_note_to_hit(note, track) for note in notes if not note.mute]
    if length is not None:
        _check_hits_fit(hits, length)
    return hits


def _hits_that_play(pattern: Pattern, rng: random.Random) -> list[Hit]:
    return [hit for hit in pattern.hits if hit.probability >= 1.0 or rng.random() < hit.probability]


def _hit_to_note(hit: Hit, pattern_step_length: float, default_note: int) -> ClipNote:
    start = max(0.0, hit.step / STEPS_PER_BEAT + hit.micro / TICKS_PER_BEAT)
    step_length = hit.step_length if hit.step_length is not None else pattern_step_length
    pitch = hit.note if hit.note is not None else default_note
    return ClipNote(pitch, start, step_length / STEPS_PER_BEAT, hit.velocity)


def _note_to_hit(note: ClipNote, track: int) -> Hit:
    ticks = round(note.start * TICKS_PER_BEAT)
    step = round(ticks / TICKS_PER_STEP)
    micro = ticks - step * TICKS_PER_STEP
    return Hit(step=step, track=track, note=note.pitch, velocity=note.velocity, micro=micro,
               step_length=note.duration * STEPS_PER_BEAT)


def _check_hits_fit(hits: Sequence[Hit], length: int) -> None:
    for hit in hits:
        if hit.step >= length:
            raise ValueError(f"a note lands on step {hit.step}, past the pattern length of {length} steps")


def _slot_has_clip(osc: LiveOSC, track_index: int, slot: int) -> bool:
    _track, _clip, has_clip = osc.query("/live/clip_slot/get/has_clip", track_index, slot)
    return bool(has_clip)


def _flatten_notes(notes: Sequence[ClipNote]) -> list:
    values: list = []
    for note in notes:
        values.extend((note.pitch, float(note.start), float(note.duration), note.velocity, note.mute))
    return values


def _parse_notes(values: Sequence) -> list[ClipNote]:
    if len(values) % NOTE_FIELDS:
        raise ValueError(f"Live sent {len(values)} note values, not a multiple of {NOTE_FIELDS}")
    return [_parse_note(values[index:index + NOTE_FIELDS]) for index in range(0, len(values), NOTE_FIELDS)]


def _parse_note(values: Sequence) -> ClipNote:
    pitch, start, duration, velocity, mute = values
    return ClipNote(int(pitch), float(start), float(duration), round(velocity), bool(mute))


def _check_slot(track_index: int, slot: int) -> None:
    if type(track_index) is not int or track_index < 0:
        raise ValueError("track_index must be 0 or more")
    if type(slot) is not int or slot < 0:
        raise ValueError("slot must be 0 or more")


def _check_clip_length(length_beats: float) -> None:
    if not _is_number(length_beats) or not math.isfinite(length_beats) or length_beats <= 0:
        raise ValueError("length_beats must be a positive finite number")


def _check_notes(notes: Sequence[ClipNote]) -> None:
    if not all(isinstance(note, ClipNote) for note in notes):
        raise ValueError("notes must be ClipNote values")


def _is_number(value: object) -> bool:
    return type(value) in (int, float)
