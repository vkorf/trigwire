import pytest

from trigwire.params import ParameterTable

TABLE = ParameterTable.load()


def test_fine_parameter_maps_knob_scale_to_raw():
    assert TABLE.find("Filter: Frequency").raw_from_midi_scale(127) == 16256


def test_fine_parameter_takes_fractions():
    assert TABLE.find("Filter: Frequency").raw_from_midi_scale(64.5) == 8256


def test_fine_parameter_rejects_values_below_its_range():
    with pytest.raises(ValueError):
        TABLE.find("BD Hard: Tune").raw_from_midi_scale(10)


def test_coarse_parameter_keeps_whole_values():
    assert TABLE.find("Track: Level").raw_from_midi_scale(90) == 90


def test_coarse_parameter_rejects_fractions():
    with pytest.raises(ValueError):
        TABLE.find("Track: Level").raw_from_midi_scale(90.5)


def test_search_knows_cutoff_as_filter_frequency():
    assert "Filter: Frequency" in [p.name for p in TABLE.search("cutoff")]
