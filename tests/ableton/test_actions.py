import json

import pytest

from trigwire.ableton.actions import (
    LIVE_SETUP_HINT,
    create_stem_tracks,
    explain_when_live_is_silent,
    fire_clip,
    get_overbridge_parameter,
    live_status,
    live_transport,
    overbridge_parameters,
    plugin_missing_step,
    pull_clip,
    push_pattern,
    set_live_tempo,
    set_overbridge_parameter,
    stop_clip,
)
from trigwire.ableton.osc import LiveNotResponding
from trigwire.ableton.overbridge import ParameterNameError, SyntaktPluginNotFound
from trigwire.devices import load_profile
from trigwire.pattern import Pattern
from tests.ableton.fake_live import FakeLiveOSC

PARAMETERS = ("Device On", "T1 Filter Frequency", "T1 Level")
SYNTAKT_CHANNELS = tuple(f"{n}-Syntakt" for n in range(1, 13))
INVALID_INDEXES = [-1, 1.0, True, "0", None]


def never_answers(*args):
    raise LiveNotResponding("no reply")


class FakeLiveSet(FakeLiveOSC):
    """A fake Live set with named tracks and devices. Created tracks are appended, as Live does."""

    def __init__(self, tracks: dict[str, list[str]] | None = None, routing_types=None, routing_channels=SYNTAKT_CHANNELS,
                 **replies):
        self.track_names = list(tracks or {})
        self.devices = [list(devices) for devices in (tracks or {}).values()]
        routing_types = routing_types or [f"{index + 1}-{name}" for index, name in enumerate(self.track_names)]
        super().__init__({
            "/live/song/get/num_tracks": lambda: (len(self.track_names),),
            "/live/track/get/name": lambda track: (track, self.track_names[track]),
            "/live/track/get/devices/name": lambda track: (track, *self.devices[track]),
            "/live/device/get/parameters/name": lambda track, device: (track, device, *PARAMETERS),
            "/live/device/get/parameter/value": lambda track, device, param: (track, device, param, 0.5),
            "/live/clip_slot/get/has_clip": lambda track, slot: (track, slot, False),
            "/live/track/get/available_output_routing_types": lambda track: (track, *routing_types),
            "/live/track/get/available_output_routing_channels": lambda track: (track, *routing_channels),
            "/live/track/get/available_input_routing_types": lambda track: (track,),
            "/live/track/get/available_input_routing_channels": lambda track: (track,),
            **replies,
        })

    def send(self, address, *args):
        super().send(address, *args)
        if address in ("/live/song/create_midi_track", "/live/song/create_audio_track"):
            self.track_names.append("new")
            self.devices.append([])
        if address == "/live/track/set/name":
            self.track_names[args[0]] = args[1]

    def sent_to(self, address: str) -> list[tuple]:
        return [message[1:] for message in self.sent if message[0] == address]


def pattern_file(tmp_path, hits: list[dict], name: str = "Pulse", length: int = 16):
    path = tmp_path / "pattern.json"
    path.write_text(json.dumps({"name": name, "length": length, "hits": hits}))
    return path


def live_with_plugin(**replies) -> FakeLiveSet:
    return FakeLiveSet({"Syntakt": ["Syntakt"]}, **replies)


def live_with_clip(notes: tuple, length_beats=4.0, name="Groove") -> FakeLiveOSC:
    return FakeLiveOSC({
        "/live/clip_slot/get/has_clip": lambda track, slot: (track, slot, True),
        "/live/clip/get/notes": lambda track, slot: (track, slot, *notes),
        "/live/clip/get/length": lambda track, slot: (track, slot, length_beats),
        "/live/clip/get/name": lambda track, slot: (track, slot, name),
    })


# explain_when_live_is_silent


def test_silent_live_error_says_what_to_check():
    with pytest.raises(LiveNotResponding, match="AbletonOSC is selected as a Control Surface"):
        with explain_when_live_is_silent():
            never_answers()


def test_silent_live_error_keeps_the_original_message():
    with pytest.raises(LiveNotResponding, match="no reply"):
        with explain_when_live_is_silent():
            never_answers()


def test_setup_hint_names_the_default_ports():
    assert "11000" in LIVE_SETUP_HINT and "11001" in LIVE_SETUP_HINT


def test_other_errors_pass_through_unchanged():
    with pytest.raises(ValueError, match="^bad$"):
        with explain_when_live_is_silent():
            raise ValueError("bad")


# live_status


def test_live_status_reports_tempo_playing_and_tracks():
    live = FakeLiveSet({"Drums": [], "Bass": []}, **{
        "/live/song/get/tempo": (122.0,),
        "/live/song/get/is_playing": (1,),
    })
    assert live_status(live) == {
        "available": True,
        "tempo": 122.0,
        "playing": True,
        "tracks": [{"index": 0, "name": "Drums"}, {"index": 1, "name": "Bass"}],
    }


def test_live_status_when_live_does_not_answer_is_unavailable():
    live = FakeLiveOSC({"/live/song/get/tempo": never_answers})
    assert live_status(live) == {"available": False, "tempo": None, "playing": None, "tracks": []}


# tempo and transport


def test_set_live_tempo_sends_the_tempo():
    live = FakeLiveOSC({"/live/song/get/tempo": (128.0,)})
    set_live_tempo(live, 128)
    assert ("/live/song/set/tempo", 128.0) in live.sent


def test_set_live_tempo_returns_the_tempo_live_reports():
    live = FakeLiveOSC({"/live/song/get/tempo": (128.0,)})
    assert set_live_tempo(live, 128) == 128.0


def test_set_live_tempo_rejects_a_non_positive_tempo():
    with pytest.raises(ValueError):
        set_live_tempo(FakeLiveOSC(), 0)


@pytest.mark.parametrize(("action", "address"), [("start", "/live/song/start_playing"),
                                                  ("stop", "/live/song/stop_playing")])
def test_live_transport_sends_the_action(action, address):
    live = FakeLiveOSC()
    assert live_transport(live, action) == action
    assert live.sent == [(address,)]


def test_live_transport_rejects_an_unknown_action():
    live = FakeLiveOSC()
    with pytest.raises(ValueError, match="start, stop"):
        live_transport(live, "continue")
    assert live.sent == []


# push_pattern


def test_push_creates_one_midi_track_per_syntakt_track_with_hits(tmp_path):
    live = live_with_plugin()
    path = pattern_file(tmp_path, [{"step": 0, "track": 1}, {"step": 4, "track": 5}, {"step": 8, "track": 1}])
    report = push_pattern(live, path)
    assert [(track["syntakt_track"], track["track_index"], track["name"]) for track in report["tracks"]] == [
        (1, 1, "Syntakt T1"), (5, 2, "Syntakt T5"),
    ]


def test_push_names_the_new_tracks_in_live(tmp_path):
    live = live_with_plugin()
    push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 3}]))
    assert live.track_names == ["Syntakt", "Syntakt T3"]


def test_push_writes_a_clip_named_after_the_pattern_in_the_slot(tmp_path):
    live = live_with_plugin()
    push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 1}], name="Pulse", length=32), slot=2)
    assert live.sent_to("/live/clip_slot/create_clip") == [(1, 2, 8.0)]
    assert live.sent_to("/live/clip/set/name") == [(1, 2, "Pulse")]


def test_push_writes_the_notes_of_each_track(tmp_path):
    live = live_with_plugin()
    push_pattern(live, pattern_file(tmp_path, [{"step": 4, "track": 1, "note": 62, "velocity": 90}]))
    assert live.sent_to("/live/clip/add/notes") == [(1, 0, 62, 1.0, 0.25, 90, False)]


def test_push_routes_each_track_to_the_plugin_track_and_its_channel(tmp_path):
    live = live_with_plugin()
    push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 10}]))
    assert live.sent_to("/live/track/set/output_routing_type") == [(1, "1-Syntakt")]
    assert live.sent_to("/live/track/set/output_routing_channel") == [(1, "10-Syntakt")]


def test_push_reports_the_applied_routing_and_no_manual_steps(tmp_path):
    report = push_pattern(live_with_plugin(), pattern_file(tmp_path, [{"step": 0, "track": 2}]))
    track = report["tracks"][0]
    assert (track["output_routing_type"], track["output_routing_channel"], report["manual_steps"]) == (
        "1-Syntakt", "2-Syntakt", [],
    )


def test_push_routes_to_a_plugin_track_listed_by_its_plain_name(tmp_path):
    live = FakeLiveSet({"Drums": [], "OB": ["Syntakt"]}, routing_types=["Drums", "OB"])
    push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 1}]))
    assert live.sent_to("/live/track/set/output_routing_type") == [(2, "OB")]


def test_push_without_the_plugin_creates_the_clips_and_asks_to_place_it(tmp_path):
    live = FakeLiveSet({"Drums": ["Drum Rack"]})
    report = push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 1}]))
    assert (len(report["tracks"]), report["manual_steps"]) == (1, [plugin_missing_step(load_profile("syntakt"))])


def test_push_without_the_plugin_sets_no_routing(tmp_path):
    live = FakeLiveSet({"Drums": ["Drum Rack"]})
    push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 1}]))
    assert live.sent_to("/live/track/set/output_routing_type") == []


def test_push_when_the_plugin_track_is_not_a_routing_target_asks_to_route_by_hand(tmp_path):
    live = live_with_plugin(routing_types=["No Output"])
    report = push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 4}]))
    assert report["manual_steps"] == [
        "set MIDI To of 'Syntakt T4' to the track 'Syntakt'",
        "set the MIDI To channel of 'Syntakt T4' to '4-Syntakt'",
    ]


def test_push_when_the_channel_is_missing_sets_the_type_and_asks_for_the_channel(tmp_path):
    live = live_with_plugin(routing_channels=("Track In",))
    report = push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 4}]))
    assert live.sent_to("/live/track/set/output_routing_channel") == []
    assert report["manual_steps"] == ["set the MIDI To channel of 'Syntakt T4' to '4-Syntakt'"]


def test_push_without_routing_leaves_routing_alone(tmp_path):
    live = live_with_plugin()
    report = push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 1}]), routing=False)
    assert "/live/track/set/output_routing_type" not in live.addresses()
    assert report["manual_steps"] == []


def test_push_without_routing_does_not_look_for_the_plugin(tmp_path):
    live = live_with_plugin()
    push_pattern(live, pattern_file(tmp_path, [{"step": 0, "track": 1}]), routing=False)
    assert "/live/track/get/devices/name" not in live.addresses()


def test_push_with_a_seed_is_repeatable(tmp_path):
    hits = [{"step": step, "track": 1, "probability": 0.5} for step in range(16)]
    path = pattern_file(tmp_path, hits)
    first = live_with_plugin()
    second = live_with_plugin()
    push_pattern(first, path, seed=7)
    push_pattern(second, path, seed=7)
    assert first.sent_to("/live/clip/add/notes") == second.sent_to("/live/clip/add/notes")


def test_push_of_a_pattern_without_hits_creates_nothing(tmp_path):
    live = live_with_plugin()
    report = push_pattern(live, pattern_file(tmp_path, []))
    assert (report["tracks"], report["manual_steps"], live.sent) == ([], [], [])


def test_push_report_is_json_serializable(tmp_path):
    report = push_pattern(live_with_plugin(), pattern_file(tmp_path, [{"step": 0, "track": 1}]))
    assert json.loads(json.dumps(report)) == report


@pytest.mark.parametrize("slot", INVALID_INDEXES)
def test_push_rejects_an_invalid_slot(tmp_path, slot):
    with pytest.raises(ValueError, match="slot"):
        push_pattern(live_with_plugin(), pattern_file(tmp_path, [{"step": 0, "track": 1}]), slot=slot)


# pull_clip


def test_pull_returns_hits_on_the_syntakt_track():
    live = live_with_clip((60, 1.0, 0.25, 100, False))
    pattern = pull_clip(live, 0, 0, 3)
    assert pattern["hits"] == [{"step": 4, "track": 3, "note": 60, "velocity": 100, "micro": 0, "step_length": 1.0}]


def test_pull_is_named_after_the_clip():
    assert pull_clip(live_with_clip((), name="Groove"), 0, 0, 1)["name"] == "Groove"


def test_pull_of_an_unnamed_clip_is_named_after_its_slot():
    assert pull_clip(live_with_clip((), name=""), 2, 5, 1)["name"] == "Live track 2 slot 5"


def test_pull_takes_the_length_from_the_clip():
    assert pull_clip(live_with_clip((), length_beats=8.0), 0, 0, 1)["length"] == 32


def test_pull_length_is_at_least_16_steps():
    assert pull_clip(live_with_clip((), length_beats=1.0), 0, 0, 1)["length"] == 16


def test_pull_without_a_clip_length_reply_takes_the_length_from_the_hits():
    live = live_with_clip((60, 5.0, 0.25, 100, False))
    live.replies["/live/clip/get/length"] = never_answers
    assert pull_clip(live, 0, 0, 1)["length"] == 21


def test_pull_result_loads_as_a_pattern():
    live = live_with_clip((60, 0.0, 0.25, 100, False, 62, 1.04, 0.5, 80, False))
    pattern = Pattern.from_dict(pull_clip(live, 0, 0, 2))
    assert [(hit.step, hit.micro, hit.note) for hit in pattern.hits] == [(0, 0, 60), (4, 1, 62)]


def test_pull_of_an_empty_slot_raises_lookup_error():
    live = FakeLiveOSC({"/live/clip_slot/get/has_clip": lambda track, slot: (track, slot, False)})
    with pytest.raises(LookupError):
        pull_clip(live, 0, 0, 1)


def test_pull_rejects_an_invalid_syntakt_track():
    with pytest.raises(ValueError, match="track must be 1-12"):
        pull_clip(live_with_clip(()), 0, 0, 13)


# fire_clip and stop_clip


def test_fire_clip_sends_fire():
    live = FakeLiveOSC()
    fire_clip(live, 1, 2)
    assert live.sent == [("/live/clip/fire", 1, 2)]


def test_stop_clip_sends_stop():
    live = FakeLiveOSC()
    stop_clip(live, 1, 2)
    assert live.sent == [("/live/clip/stop", 1, 2)]


@pytest.mark.parametrize("action", [fire_clip, stop_clip])
@pytest.mark.parametrize("index", INVALID_INDEXES)
def test_clip_actions_reject_an_invalid_track(action, index):
    with pytest.raises(ValueError, match="track"):
        action(FakeLiveOSC(), index, 0)


@pytest.mark.parametrize("action", [fire_clip, stop_clip])
@pytest.mark.parametrize("index", INVALID_INDEXES)
def test_clip_actions_reject_an_invalid_slot(action, index):
    with pytest.raises(ValueError, match="slot"):
        action(FakeLiveOSC(), 0, index)


# Overbridge plugin


def test_overbridge_parameters_lists_the_plugin_and_its_parameters():
    live = FakeLiveSet({"Drums": [], "OB": ["EQ Eight", "Syntakt"]})
    assert overbridge_parameters(live) == {
        "track_index": 1,
        "device_index": 1,
        "track_name": "OB",
        "device_name": "Syntakt",
        "parameters": list(PARAMETERS),
    }


def test_get_overbridge_parameter_reads_the_value():
    assert get_overbridge_parameter(live_with_plugin(), "t1 level") == {"parameter": "t1 level", "value": 0.5}


def test_set_overbridge_parameter_sends_the_value_to_the_resolved_parameter():
    live = live_with_plugin()
    set_overbridge_parameter(live, "Filter Frequency", 0.25)
    assert live.sent_to("/live/device/set/parameter/value") == [(0, 0, 1, 0.25)]


def test_set_overbridge_parameter_reports_the_parameter_index():
    report = set_overbridge_parameter(live_with_plugin(), "T1 Level", 1)
    assert report == {"parameter": "T1 Level", "index": 2, "value": 1.0}


def test_overbridge_parameter_with_an_unknown_name_is_rejected():
    with pytest.raises(ParameterNameError):
        get_overbridge_parameter(live_with_plugin(), "Nothing Like It")


def test_overbridge_parameters_without_the_plugin_raise_plugin_not_found():
    with pytest.raises(SyntaktPluginNotFound):
        overbridge_parameters(FakeLiveSet({"Drums": []}))


# create_stem_tracks


def test_create_stem_tracks_reports_thirteen_named_tracks():
    reports = create_stem_tracks(live_with_plugin())
    assert [report["name"] for report in reports] == ["Syntakt Main", *(f"Syntakt T{n}" for n in range(1, 13))]


def test_create_stem_tracks_reports_are_json_serializable():
    reports = create_stem_tracks(live_with_plugin())
    assert json.loads(json.dumps(reports)) == reports
