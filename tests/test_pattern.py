import json
from pathlib import Path

import pytest

from trigwire.pattern import Hit, Pattern


def test_load_json_pattern_and_example():
    pattern = Pattern.from_json('{"name":"x","length":2,"hits":[{"step":1,"track":2}]}')
    assert pattern.name == "x"
    assert (pattern.hits[0].velocity, pattern.hits[0].probability) == (100, 1)
    example = Path(__file__).parents[1] / "patterns/examples/basic.json"
    assert Pattern.from_json(example).length == 16


@pytest.mark.parametrize("field,value", [("step", 4), ("track", 13), ("note", 128),
                                           ("velocity", 0), ("probability", 2), ("micro", 6)])
def test_reject_invalid_hit_values(field, value):
    hit = {"step": 0, "track": 1, field: value}
    with pytest.raises(ValueError):
        Pattern.from_dict({"name": "bad", "length": 4, "hits": [hit]})


def test_reject_unknown_fields_and_invalid_locks():
    with pytest.raises(ValueError):
        Pattern.from_dict({"name": "x", "length": 1, "hits": [], "loop": True})
    with pytest.raises(ValueError):
        Pattern.from_dict({"name": "x", "length": 1, "hits": [{"step": 0, "track": 1, "locks": [{"name": "", "value": 2}]}]})


def test_pattern_tempo_and_step_length_are_optional_and_validated():
    pattern = Pattern.from_dict({"name": "x", "length": 1, "hits": [], "tempo": 98, "step_length": 0.5})
    assert (pattern.tempo, pattern.step_length) == (98, 0.5)
    for field in ("tempo", "step_length"):
        with pytest.raises(ValueError):
            Pattern.from_dict({"name": "x", "length": 1, "hits": [], field: 0})


def test_hit_step_length_is_optional_and_positive():
    hit = Pattern.from_dict({"name": "x", "length": 1,
                             "hits": [{"step": 0, "track": 1, "step_length": 0.25}]}).hits[0]
    assert hit.step_length == 0.25
    for value in (0, -1, float("inf")):
        with pytest.raises(ValueError):
            Pattern.from_dict({"name": "x", "length": 1,
                               "hits": [{"step": 0, "track": 1, "step_length": value}]})


def test_hit_length_is_accepted_and_validated():
    hit = Pattern.from_dict({"name": "x", "length": 1,
                             "hits": [{"step": 0, "track": 1, "length": 0.25}]}).hits[0]
    assert hit.length == hit.step_length == 0.25
    for value in (0, -1, float("inf")):
        with pytest.raises(ValueError):
            Pattern.from_dict({"name": "x", "length": 1,
                               "hits": [{"step": 0, "track": 1, "length": value}]})
    with pytest.raises(ValueError, match="not both"):
        Pattern.from_dict({"name": "x", "length": 1,
                           "hits": [{"step": 0, "track": 1, "length": 0.5, "step_length": 0.25}]})


def test_direct_hit_construction_keeps_length_aliases_consistent():
    by_length = Hit(step=0, track=1, length=0.25)
    by_step_length = Hit(step=0, track=1, step_length=0.5)
    assert by_length.length == by_length.step_length == 0.25
    assert by_step_length.length == by_step_length.step_length == 0.5
    with pytest.raises(ValueError, match="must match"):
        Hit(step=0, track=1, length=0.25, step_length=0.5)


def pattern_with(**fields):
    return Pattern.from_dict({"name": "x", "length": 1, "hits": [], **fields})


def pattern_with_lock(value):
    return pattern_with(hits=[{"step": 0, "track": 1, "locks": [{"name": "Track: Level", "value": value}]}])


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_lock_rejects_non_finite_values(value):
    with pytest.raises(ValueError, match="finite"):
        pattern_with_lock(value)


@pytest.mark.parametrize("value", [True, "64", None])
def test_lock_rejects_non_numeric_values(value):
    with pytest.raises(ValueError, match="number"):
        pattern_with_lock(value)


def test_lock_keeps_integer_and_fractional_values():
    locks = pattern_with(hits=[{"step": 0, "track": 1, "locks": [
        {"name": "Track: Level", "value": 90}, {"name": "Filter: Frequency", "value": 64.5}]}]).hits[0].locks
    assert [lock.value for lock in locks] == [90, 64.5]


@pytest.mark.parametrize("field,value", [("step", True), ("track", 1.0), ("velocity", 100.0),
                                           ("probability", float("nan")), ("micro", -6), ("note", -1)])
def test_reject_wrongly_typed_or_out_of_range_hit_values(field, value):
    with pytest.raises(ValueError):
        pattern_with(hits=[{"step": 0, "track": 1, field: value}])


@pytest.mark.parametrize("data", [[], {"name": "x", "length": 1}, {"name": " ", "length": 1, "hits": []},
                                  {"name": "x", "length": 0, "hits": []}, {"name": "x", "length": 257, "hits": []},
                                  {"name": "x", "length": 1, "hits": {}}])
def test_reject_invalid_pattern_shapes(data):
    with pytest.raises(ValueError):
        Pattern.from_dict(data)


def test_tempo_rejects_bool():
    with pytest.raises(ValueError):
        pattern_with(tempo=True)


def test_from_json_reads_bytes():
    assert Pattern.from_json(b'{"name":"x","length":1,"hits":[]}').name == "x"


def test_from_json_reads_a_path_string(tmp_path):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"name": "file", "length": 1, "hits": []}), encoding="utf-8")
    assert Pattern.from_json(str(path)).name == "file"


def test_machines_default_to_empty():
    assert pattern_with().machines == {}


def test_machines_from_json_use_integer_track_keys():
    pattern = Pattern.from_json('{"name":"x","length":1,"hits":[],"machines":{"10":"SY Raw"}}')
    assert pattern.machines == {10: "SY Raw"}


def test_machines_accept_integer_track_keys():
    assert pattern_with(machines={3: "PC Carbon"}).machines == {3: "PC Carbon"}


@pytest.mark.parametrize("machines", [
    ["SY Raw"],
    {True: "SY Raw"},
    {0: "SY Raw"},
    {13: "SY Raw"},
    {"13": "SY Raw"},
    {"1.5": "SY Raw"},
    {"ten": "SY Raw"},
    {1.0: "SY Raw"},
])
def test_machines_reject_invalid_track_keys(machines):
    with pytest.raises(ValueError, match="track"):
        pattern_with(machines=machines)


def test_machines_reject_duplicate_normalized_tracks():
    with pytest.raises(ValueError, match="more than once"):
        pattern_with(machines={"10": "SY Raw", 10: "SY Bits"})


@pytest.mark.parametrize("name", ["", "  ", None, 5])
def test_machines_reject_blank_or_non_string_names(name):
    with pytest.raises(ValueError, match="machine name"):
        pattern_with(machines={"1": name})


def test_pattern_with_machines_stays_hashable():
    assert hash(pattern_with(machines={"1": "BD Hard"})) == hash(pattern_with(machines={"1": "BD Hard"}))


def test_pattern_step_length_rejects_null():
    with pytest.raises(ValueError):
        pattern_with(step_length=None)
