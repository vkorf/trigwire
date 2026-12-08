"""Invalid input to the core modules is rejected with ValueError, never a stray TypeError or AttributeError."""
import math

import pytest

from trigwire import messages
from trigwire.config import DeviceConfig
from trigwire.params import ParameterTable

TABLE = ParameterTable.load()


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_fine_knob_scale_rejects_non_finite_floats(value):
    with pytest.raises(ValueError):
        TABLE.find("Filter: Frequency").raw_from_midi_scale(value)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_coarse_knob_scale_rejects_non_finite_floats(value):
    with pytest.raises(ValueError):
        TABLE.find("Track: Level").raw_from_midi_scale(value)


def test_coarse_knob_scale_rejects_value_above_max():
    with pytest.raises(ValueError):
        TABLE.find("Track: Level").raw_from_midi_scale(128)


def test_coarse_knob_scale_rejects_negative_value():
    with pytest.raises(ValueError):
        TABLE.find("Track: Level").raw_from_midi_scale(-1)


def test_coarse_knob_scale_rejects_value_above_a_small_max():
    with pytest.raises(ValueError):
        TABLE.find("Track: Mute").raw_from_midi_scale(2)


def test_coarse_knob_scale_accepts_whole_float():
    assert TABLE.find("Track: Level").raw_from_midi_scale(90.0) == 90


def test_coarse_knob_scale_returns_int_for_whole_float():
    assert type(TABLE.find("Track: Level").raw_from_midi_scale(90.0)) is int


def test_knob_scale_rejects_bool():
    with pytest.raises(ValueError):
        TABLE.find("Track: Mute").raw_from_midi_scale(True)


def test_knob_scale_rejects_string():
    with pytest.raises(ValueError):
        TABLE.find("Track: Level").raw_from_midi_scale("90")


def test_fine_knob_scale_rejects_value_above_max():
    with pytest.raises(ValueError):
        TABLE.find("Filter: Frequency").raw_from_midi_scale(128)


@pytest.mark.parametrize("query", [True, False])
def test_resolve_rejects_bool(query):
    with pytest.raises(ValueError):
        TABLE.resolve(query)


@pytest.mark.parametrize("query", [None, 1.5, (1,), (1, 2, 3), {"cc": 1}, ("a", "b")])
def test_resolve_rejects_unsupported_query_kinds(query):
    with pytest.raises(ValueError):
        TABLE.resolve(query)


def test_resolve_rejects_nrpn_pair_with_bool():
    with pytest.raises(ValueError):
        TABLE.resolve((True, 100))


def test_resolve_accepts_nrpn_pair_as_list():
    assert TABLE.resolve([1, 100]).name == "Track: Level"


def test_resolve_by_cc():
    assert TABLE.resolve(95).name == "Track: Level"


def test_resolve_unknown_cc_raises_key_error():
    with pytest.raises(KeyError):
        TABLE.resolve(127)


def test_resolve_unknown_name_raises_key_error():
    with pytest.raises(KeyError):
        TABLE.resolve("no such parameter")


@pytest.mark.parametrize("channels", [5, None, 1.0])
def test_config_rejects_non_sequence_track_channels(channels):
    with pytest.raises(ValueError):
        DeviceConfig.from_dict({"track_channels": channels})


def test_config_rejects_string_track_channels():
    with pytest.raises(ValueError):
        DeviceConfig.from_dict({"track_channels": "123456789abc"})


def test_config_accepts_track_channels_as_list():
    assert DeviceConfig.from_dict({"track_channels": list(range(16, 4, -1))}).track_channels == tuple(range(16, 4, -1))


@pytest.mark.parametrize("action", [None, 1, b"start", ["start"]])
def test_transport_rejects_non_string_action(action):
    with pytest.raises(ValueError):
        messages.transport(action)


def test_transport_rejects_unknown_action():
    with pytest.raises(ValueError):
        messages.transport("pause")


def test_transport_ignores_case():
    assert messages.transport("STOP").type == "stop"


def test_transport_continue():
    assert messages.transport("continue").type == "continue"
