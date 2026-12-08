import math

import pytest

from trigwire.ableton.osc import LiveNotResponding
from trigwire.ableton.overbridge import (
    ParameterNameError,
    StemTrackReport,
    SyntaktPlugin,
    SyntaktPluginNotFound,
    find_syntakt_plugin,
    get_parameter,
    list_parameters,
    resolve_parameter,
    set_parameter,
    stem_tracks,
)
from tests.ableton.fake_live import FakeLiveOSC

PARAMETERS = ["Device On", "T1 Filter Frequency", "T1 Filter Resonance", "T2 Filter Frequency", "T1 Level"]
OVERBRIDGE_CHANNELS = ["1/2-Main", *(f"{n + 2}-Track {n}" for n in range(1, 13)), "15/16-FX"]
STEM_NAMES = ["Syntakt Main", *(f"Syntakt T{n}" for n in range(1, 13))]


def live_with_tracks(tracks: dict[str, list[str]], **extra) -> FakeLiveOSC:
    """A fake Live set: track names mapped to their device names, in track order."""
    track_names = list(tracks)
    return FakeLiveOSC({
        "/live/song/get/num_tracks": (len(track_names),),
        "/live/track/get/devices/name": lambda track: (track, *tracks[track_names[track]]),
        "/live/track/get/name": lambda track: (track, track_names[track]),
        **extra,
    })


def live_with_device_parameters(**extra) -> FakeLiveOSC:
    return FakeLiveOSC({
        "/live/device/get/parameters/name": lambda track, device: (track, device, *PARAMETERS),
        "/live/device/get/parameter/value": lambda track, device, param: (track, device, param, param / 10),
        **extra,
    })


def live_without_answer(*args):
    raise LiveNotResponding("no reply")


def sent_to(live: FakeLiveOSC, address: str) -> list[tuple]:
    return [message[1:] for message in live.sent if message[0] == address]


# find_syntakt_plugin


def test_find_syntakt_plugin_returns_the_first_device_named_syntakt():
    live = live_with_tracks({"Drums": ["Drum Rack"], "Syntakt OB": ["EQ Eight", "Syntakt"], "Bass": ["Syntakt"]})

    assert find_syntakt_plugin(live) == SyntaktPlugin(1, 1, "Syntakt OB", "Syntakt")


def test_find_syntakt_plugin_matches_the_name_case_insensitively():
    live = live_with_tracks({"Elektron": ["Overbridge SYNTAKT"]})

    assert find_syntakt_plugin(live).device_name == "Overbridge SYNTAKT"


def test_find_syntakt_plugin_without_the_plugin_explains_it_must_be_placed_by_hand():
    live = live_with_tracks({"Drums": ["Drum Rack"], "Empty": []})

    with pytest.raises(SyntaktPluginNotFound, match="AbletonOSC cannot insert devices"):
        find_syntakt_plugin(live)


def test_find_syntakt_plugin_not_found_is_a_lookup_error():
    live = live_with_tracks({})

    with pytest.raises(LookupError):
        find_syntakt_plugin(live)


# list_parameters


def test_list_parameters_returns_the_names_after_the_track_and_device_ids():
    live = live_with_device_parameters()

    assert list_parameters(live, 2, 1) == PARAMETERS


def test_list_parameters_queries_the_given_device():
    live = live_with_device_parameters()

    list_parameters(live, 2, 1)

    assert live.sent == [("/live/device/get/parameters/name", 2, 1)]


@pytest.mark.parametrize("track_index, device_index", [(-1, 0), (0, -1), (1.0, 0), (0, "1"), (True, 0)])
def test_list_parameters_rejects_invalid_indexes(track_index, device_index):
    live = live_with_device_parameters()

    with pytest.raises(ValueError, match="non-negative integer"):
        list_parameters(live, track_index, device_index)


# resolve_parameter


def test_resolve_parameter_prefers_a_case_insensitive_exact_match():
    names = ["Level", "T1 Level"]

    assert resolve_parameter(names, "level") == 0


def test_resolve_parameter_accepts_a_unique_substring():
    assert resolve_parameter(PARAMETERS, "t2 filter") == 3


def test_resolve_parameter_with_an_ambiguous_substring_lists_the_matches():
    with pytest.raises(ParameterNameError, match="ambiguous.*T1 Filter Frequency, T1 Filter Resonance"):
        resolve_parameter(PARAMETERS, "T1 Filter")


def test_resolve_parameter_with_an_unknown_name_suggests_close_names():
    with pytest.raises(ParameterNameError, match="Close names: T1 Level"):
        resolve_parameter(PARAMETERS, "T1 Levl")


def test_resolve_parameter_with_nothing_close_says_so():
    with pytest.raises(ParameterNameError, match="No close names found"):
        resolve_parameter(PARAMETERS, "Swing")


# get_parameter


def test_get_parameter_returns_the_value_of_the_resolved_parameter():
    live = live_with_device_parameters()

    assert get_parameter(live, 2, 1, "t1 level") == pytest.approx(0.4)


def test_get_parameter_queries_the_resolved_parameter_index():
    live = live_with_device_parameters()

    get_parameter(live, 2, 1, "Resonance")

    assert sent_to(live, "/live/device/get/parameter/value") == [(2, 1, 2)]


def test_get_parameter_with_an_unknown_name_raises():
    live = live_with_device_parameters()

    with pytest.raises(ParameterNameError):
        get_parameter(live, 2, 1, "Swing")


# set_parameter


def test_set_parameter_sends_the_value_as_float_and_returns_the_index():
    live = live_with_device_parameters()

    assert set_parameter(live, 2, 1, "device on", 1) == 0
    assert sent_to(live, "/live/device/set/parameter/value") == [(2, 1, 0, 1.0)]


@pytest.mark.parametrize("value", [True, math.nan, math.inf, -math.inf, "0.5", None])
def test_set_parameter_rejects_values_that_are_not_finite_numbers(value):
    live = live_with_device_parameters()

    with pytest.raises(ValueError, match="finite number"):
        set_parameter(live, 2, 1, "Device On", value)


def test_set_parameter_with_an_invalid_value_sends_nothing():
    live = live_with_device_parameters()

    with pytest.raises(ValueError):
        set_parameter(live, 2, 1, "Device On", math.nan)

    assert live.sent == []


def test_set_parameter_with_an_ambiguous_name_sends_nothing():
    live = live_with_device_parameters()

    with pytest.raises(ParameterNameError):
        set_parameter(live, 2, 1, "Filter", 0.5)

    assert sent_to(live, "/live/device/set/parameter/value") == []


# stem_tracks


def live_for_stems(types: list[str] | None, channels: list[str] | None) -> FakeLiveOSC:
    """A Live set with the plugin on track 1 of 2. None for `types` or `channels` means Live never answers that query."""
    return live_with_tracks(
        {"Drums": ["Drum Rack"], "Syntakt": ["Syntakt"]},
        **{
            "/live/track/get/available_input_routing_types": routing_reply(types),
            "/live/track/get/available_input_routing_channels": routing_reply(channels),
        },
    )


def routing_reply(options: list[str] | None):
    if options is None:
        return live_without_answer
    return lambda track: (track, *options)


def test_stem_tracks_creates_thirteen_named_audio_tracks_at_the_end():
    live = live_for_stems(["Ext. In", "2-Syntakt"], OVERBRIDGE_CHANNELS)

    reports = stem_tracks(live)

    assert sent_to(live, "/live/song/create_audio_track") == [(-1,)] * 13
    assert sent_to(live, "/live/track/set/name") == [(2 + n, name) for n, name in enumerate(STEM_NAMES)]
    assert [(report.track_index, report.name) for report in reports] == list(enumerate(STEM_NAMES, start=2))


def test_stem_tracks_with_full_routing_sets_type_and_channel_for_every_track():
    live = live_for_stems(["Ext. In", "2-Syntakt"], OVERBRIDGE_CHANNELS)

    reports = stem_tracks(live)

    assert all(report.input_type_set and report.input_channel_set and not report.manual_steps for report in reports)


def test_stem_tracks_routes_each_track_to_the_plugin_track():
    live = live_for_stems(["Ext. In", "2-Syntakt"], OVERBRIDGE_CHANNELS)

    stem_tracks(live)

    assert sent_to(live, "/live/track/set/input_routing_type") == [(2 + n, "2-Syntakt") for n in range(13)]


def test_stem_tracks_routes_each_track_to_its_overbridge_output():
    live = live_for_stems(["Syntakt"], OVERBRIDGE_CHANNELS)

    stem_tracks(live)

    expected = [(2, "1/2-Main"), *((2 + n, f"{n + 2}-Track {n}") for n in range(1, 13))]
    assert sent_to(live, "/live/track/set/input_routing_channel") == expected


def test_stem_tracks_matches_short_t_channel_names_without_confusing_t1_and_t12():
    live = live_for_stems(["Syntakt"], ["Main", "T12", "T1"])

    stem_tracks(live)

    assert sent_to(live, "/live/track/set/input_routing_channel") == [(2, "Main"), (3, "T1"), (14, "T12")]


def test_stem_tracks_with_partial_channels_lists_the_missing_ones_as_manual_steps():
    live = live_for_stems(["Syntakt"], ["1/2-Main", "3-Track 1"])

    reports = stem_tracks(live)

    assert reports[0].manual_steps == ()
    assert reports[2] == StemTrackReport(
        4, "Syntakt T2", True, False,
        ("set the input channel of 'Syntakt T2' to the Overbridge output 'Track 2'",),
    )


def test_stem_tracks_without_the_plugin_track_in_routing_types_leaves_both_steps_manual():
    live = live_for_stems(["Ext. In", "Resampling"], OVERBRIDGE_CHANNELS)

    reports = stem_tracks(live)

    assert reports[0] == StemTrackReport(
        2, "Syntakt Main", False, False,
        (
            "set Audio From of 'Syntakt Main' to the track 'Syntakt'",
            "set the input channel of 'Syntakt Main' to the Overbridge output 'Main'",
        ),
    )


def test_stem_tracks_without_a_plugin_routing_type_does_not_set_any_routing():
    live = live_for_stems(["Ext. In"], OVERBRIDGE_CHANNELS)

    stem_tracks(live)

    assert sent_to(live, "/live/track/set/input_routing_type") == []
    assert sent_to(live, "/live/track/set/input_routing_channel") == []


def test_stem_tracks_when_routing_queries_get_no_answer_reports_every_track_as_manual():
    live = live_for_stems(None, None)

    reports = stem_tracks(live)

    assert all(not report.input_type_set and len(report.manual_steps) == 2 for report in reports)


def test_stem_tracks_when_only_channel_queries_get_no_answer_keeps_the_type_set():
    live = live_for_stems(["Syntakt"], None)

    reports = stem_tracks(live)

    assert all(report.input_type_set and not report.input_channel_set for report in reports)


def test_stem_tracks_without_the_plugin_creates_no_tracks():
    live = live_with_tracks({"Drums": ["Drum Rack"]})

    with pytest.raises(SyntaktPluginNotFound):
        stem_tracks(live)

    assert sent_to(live, "/live/song/create_audio_track") == []
