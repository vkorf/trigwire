import math

import pytest

from trigwire.ableton.osc import LiveNotResponding
from trigwire.ableton.session import LiveSession, TrackInfo
from tests.ableton.fake_live import FakeLiveOSC

TRACK_NAMES = ["Drums", "Bass", "Pads"]
ROUTING_TYPES = ["Ext. In", "Resampling", "Syntakt"]
ROUTING_CHANNELS = ["1/2", "3/4", "Post FX"]
INVALID_TRACK_INDICES = [-1, 1.0, True, "0", None]
INVALID_TEMPOS = [0, -120.0, math.nan, math.inf, -math.inf, True, "120", None]
INVALID_VOLUMES = [-0.01, 1.01, math.nan, math.inf, True, "0.5", None]


def never_answers(*args):
    raise LiveNotResponding("no reply")


def session_with(replies: dict | None = None) -> tuple[LiveSession, FakeLiveOSC]:
    osc = FakeLiveOSC(replies)
    return LiveSession(osc), osc


def track_reply(value):
    return lambda track_id: (track_id, value)


def track_list_reply(values):
    return lambda track_id: (track_id, *values)


# is_available


def test_is_available_when_live_answers_the_test_query():
    session, osc = session_with({"/live/test": ("ok",)})
    assert session.is_available() is True


def test_is_available_sends_the_test_query_with_the_given_timeout():
    seen = {}
    osc = FakeLiveOSC({"/live/test": ("ok",)})
    original_query = osc.query

    def recording_query(address, *args, timeout=1.0):
        seen["timeout"] = timeout
        return original_query(address, *args, timeout=timeout)

    osc.query = recording_query
    LiveSession(osc).is_available(timeout=0.25)
    assert (osc.addresses(), seen["timeout"]) == (["/live/test"], 0.25)


def test_is_not_available_when_live_does_not_answer():
    session, osc = session_with({"/live/test": never_answers})
    assert session.is_available() is False


# tempo


def test_tempo_reads_the_song_tempo():
    session, osc = session_with({"/live/song/get/tempo": (128.0,)})
    assert session.tempo == 128.0


def test_tempo_read_raises_when_live_does_not_answer():
    session, osc = session_with({"/live/song/get/tempo": never_answers})
    with pytest.raises(LiveNotResponding):
        session.tempo


def test_setting_tempo_sends_it_as_float():
    session, osc = session_with()
    session.tempo = 120
    assert osc.sent == [("/live/song/set/tempo", 120.0)]


@pytest.mark.parametrize("bpm", INVALID_TEMPOS)
def test_setting_invalid_tempo_is_rejected_without_sending(bpm):
    session, osc = session_with()
    with pytest.raises(ValueError, match="tempo"):
        session.tempo = bpm
    assert osc.sent == []


# transport


def test_start_sends_start_playing():
    session, osc = session_with()
    session.start()
    assert osc.sent == [("/live/song/start_playing",)]


def test_stop_sends_stop_playing():
    session, osc = session_with()
    session.stop()
    assert osc.sent == [("/live/song/stop_playing",)]


# metronome and session record


@pytest.mark.parametrize("reply, expected", [((1,), True), ((0,), False)])
def test_metronome_reads_the_song_flag(reply, expected):
    session, osc = session_with({"/live/song/get/metronome": reply})
    assert session.metronome is expected


def test_metronome_read_raises_when_live_does_not_answer():
    session, osc = session_with({"/live/song/get/metronome": never_answers})
    with pytest.raises(LiveNotResponding):
        session.metronome


@pytest.mark.parametrize("enabled, sent_value", [(True, 1), (False, 0)])
def test_setting_metronome_sends_it_as_int(enabled, sent_value):
    session, osc = session_with()
    session.metronome = enabled
    assert osc.sent == [("/live/song/set/metronome", sent_value)]


def test_setting_metronome_to_a_non_bool_is_rejected():
    session, osc = session_with()
    with pytest.raises(ValueError, match="metronome"):
        session.metronome = 1
    assert osc.sent == []


@pytest.mark.parametrize("reply, expected", [((1,), True), ((0,), False)])
def test_session_record_reads_the_song_flag(reply, expected):
    session, osc = session_with({"/live/song/get/session_record": reply})
    assert session.session_record is expected


def test_session_record_read_raises_when_live_does_not_answer():
    session, osc = session_with({"/live/song/get/session_record": never_answers})
    with pytest.raises(LiveNotResponding):
        session.session_record


@pytest.mark.parametrize("enabled, sent_value", [(True, 1), (False, 0)])
def test_setting_session_record_sends_it_as_int(enabled, sent_value):
    session, osc = session_with()
    session.session_record = enabled
    assert osc.sent == [("/live/song/set/session_record", sent_value)]


def test_setting_session_record_to_a_non_bool_is_rejected():
    session, osc = session_with()
    with pytest.raises(ValueError, match="session_record"):
        session.session_record = "on"
    assert osc.sent == []


# tracks


def test_tracks_lists_index_and_name_of_every_track():
    session, osc = session_with({
        "/live/song/get/num_tracks": (len(TRACK_NAMES),),
        "/live/track/get/name": lambda track_id: (track_id, TRACK_NAMES[track_id]),
    })
    assert session.tracks() == [TrackInfo(0, "Drums"), TrackInfo(1, "Bass"), TrackInfo(2, "Pads")]


def test_tracks_is_empty_for_an_empty_set():
    session, osc = session_with({"/live/song/get/num_tracks": (0,)})
    assert session.tracks() == []


def test_tracks_raises_when_live_does_not_answer():
    session, osc = session_with({"/live/song/get/num_tracks": never_answers})
    with pytest.raises(LiveNotResponding):
        session.tracks()


def test_track_info_is_immutable():
    track = TrackInfo(0, "Drums")
    with pytest.raises(AttributeError):
        track.name = "Bass"


# track creation


@pytest.mark.parametrize("create, address", [
    ("create_midi_track", "/live/song/create_midi_track"),
    ("create_audio_track", "/live/song/create_audio_track"),
])
def test_creating_a_track_at_the_end_returns_the_last_index_and_names_it(create, address):
    session, osc = session_with({"/live/song/get/num_tracks": (4,)})
    new_index = getattr(session, create)("Syntakt T1")
    assert (new_index, osc.sent) == (3, [
        (address, -1),
        ("/live/song/get/num_tracks",),
        ("/live/track/set/name", 3, "Syntakt T1"),
    ])


@pytest.mark.parametrize("create, address", [
    ("create_midi_track", "/live/song/create_midi_track"),
    ("create_audio_track", "/live/song/create_audio_track"),
])
def test_creating_a_track_at_an_index_returns_that_index_and_names_it(create, address):
    session, osc = session_with()
    new_index = getattr(session, create)("Syntakt T2", index=1)
    assert (new_index, osc.sent) == (1, [(address, 1), ("/live/track/set/name", 1, "Syntakt T2")])


@pytest.mark.parametrize("create", ["create_midi_track", "create_audio_track"])
@pytest.mark.parametrize("name", ["", "   ", None, 5])
def test_creating_a_track_without_a_name_is_rejected(create, name):
    session, osc = session_with()
    with pytest.raises(ValueError, match="name"):
        getattr(session, create)(name)
    assert osc.sent == []


@pytest.mark.parametrize("create", ["create_midi_track", "create_audio_track"])
@pytest.mark.parametrize("index", [-2, 1.5, True, "0"])
def test_creating_a_track_at_an_invalid_index_is_rejected(create, index):
    session, osc = session_with()
    with pytest.raises(ValueError, match="index"):
        getattr(session, create)("Syntakt T1", index=index)
    assert osc.sent == []


# arm, mute, solo

FLAG_ACCESSORS = [
    ("arm", "is_armed", "set_arm"),
    ("mute", "is_muted", "set_mute"),
    ("solo", "is_soloed", "set_solo"),
]


@pytest.mark.parametrize("prop, getter, setter", FLAG_ACCESSORS)
@pytest.mark.parametrize("value, expected", [(1, True), (0, False)])
def test_track_flag_reads_the_value_after_the_track_id(prop, getter, setter, value, expected):
    session, osc = session_with({f"/live/track/get/{prop}": track_reply(value)})
    assert (getattr(session, getter)(2), osc.sent) == (expected, [(f"/live/track/get/{prop}", 2)])


@pytest.mark.parametrize("prop, getter, setter", FLAG_ACCESSORS)
@pytest.mark.parametrize("enabled, sent_value", [(True, 1), (False, 0)])
def test_setting_a_track_flag_sends_track_and_value(prop, getter, setter, enabled, sent_value):
    session, osc = session_with()
    getattr(session, setter)(2, enabled)
    assert osc.sent == [(f"/live/track/set/{prop}", 2, sent_value)]


@pytest.mark.parametrize("prop, getter, setter", FLAG_ACCESSORS)
@pytest.mark.parametrize("track_index", INVALID_TRACK_INDICES)
def test_reading_a_track_flag_with_an_invalid_index_is_rejected(prop, getter, setter, track_index):
    session, osc = session_with()
    with pytest.raises(ValueError, match="track index"):
        getattr(session, getter)(track_index)
    assert osc.sent == []


@pytest.mark.parametrize("prop, getter, setter", FLAG_ACCESSORS)
@pytest.mark.parametrize("track_index", INVALID_TRACK_INDICES)
def test_setting_a_track_flag_with_an_invalid_index_is_rejected(prop, getter, setter, track_index):
    session, osc = session_with()
    with pytest.raises(ValueError, match="track index"):
        getattr(session, setter)(track_index, True)
    assert osc.sent == []


@pytest.mark.parametrize("prop, getter, setter", FLAG_ACCESSORS)
def test_setting_a_track_flag_to_a_non_bool_is_rejected(prop, getter, setter):
    session, osc = session_with()
    with pytest.raises(ValueError, match=prop):
        getattr(session, setter)(0, 1)
    assert osc.sent == []


@pytest.mark.parametrize("prop, getter, setter", FLAG_ACCESSORS)
def test_reading_a_track_flag_raises_when_live_does_not_answer(prop, getter, setter):
    session, osc = session_with({f"/live/track/get/{prop}": never_answers})
    with pytest.raises(LiveNotResponding):
        getattr(session, getter)(0)


# volume


def test_volume_reads_the_value_after_the_track_id():
    session, osc = session_with({"/live/track/get/volume": track_reply(0.85)})
    assert (session.volume(1), osc.sent) == (0.85, [("/live/track/get/volume", 1)])


def test_volume_read_with_an_invalid_index_is_rejected():
    session, osc = session_with()
    with pytest.raises(ValueError, match="track index"):
        session.volume(-1)
    assert osc.sent == []


@pytest.mark.parametrize("volume", [0, 0.5, 1])
def test_setting_volume_sends_track_and_float_value(volume):
    session, osc = session_with()
    session.set_volume(1, volume)
    assert osc.sent == [("/live/track/set/volume", 1, float(volume))]


@pytest.mark.parametrize("volume", INVALID_VOLUMES)
def test_setting_an_invalid_volume_is_rejected(volume):
    session, osc = session_with()
    with pytest.raises(ValueError, match="volume"):
        session.set_volume(0, volume)
    assert osc.sent == []


@pytest.mark.parametrize("track_index", INVALID_TRACK_INDICES)
def test_setting_volume_with_an_invalid_index_is_rejected(track_index):
    session, osc = session_with()
    with pytest.raises(ValueError, match="track index"):
        session.set_volume(track_index, 0.5)
    assert osc.sent == []


# input routing


def test_input_routing_types_lists_the_values_after_the_track_id():
    session, osc = session_with({"/live/track/get/available_input_routing_types": track_list_reply(ROUTING_TYPES)})
    assert session.input_routing_types(0) == ROUTING_TYPES


def test_input_routing_channels_lists_the_values_after_the_track_id():
    session, osc = session_with({"/live/track/get/available_input_routing_channels": track_list_reply(ROUTING_CHANNELS)})
    assert session.input_routing_channels(0) == ROUTING_CHANNELS


@pytest.mark.parametrize("listing", ["input_routing_types", "input_routing_channels"])
def test_listing_input_routing_with_an_invalid_index_is_rejected(listing):
    session, osc = session_with()
    with pytest.raises(ValueError, match="track index"):
        getattr(session, listing)(-1)
    assert osc.sent == []


def test_setting_an_available_input_routing_type_sends_it():
    session, osc = session_with({"/live/track/get/available_input_routing_types": track_list_reply(ROUTING_TYPES)})
    session.set_input_routing_type(2, "Syntakt")
    assert osc.sent[-1] == ("/live/track/set/input_routing_type", 2, "Syntakt")


def test_setting_a_missing_input_routing_type_names_the_available_ones():
    session, osc = session_with({"/live/track/get/available_input_routing_types": track_list_reply(ROUTING_TYPES)})
    with pytest.raises(ValueError, match="'Ext. In', 'Resampling', 'Syntakt'"):
        session.set_input_routing_type(2, "Overbridge")


def test_setting_a_missing_input_routing_type_sends_nothing():
    session, osc = session_with({"/live/track/get/available_input_routing_types": track_list_reply(ROUTING_TYPES)})
    with pytest.raises(ValueError):
        session.set_input_routing_type(2, "Overbridge")
    assert osc.addresses() == ["/live/track/get/available_input_routing_types"]


def test_setting_an_available_input_routing_channel_sends_it():
    session, osc = session_with({"/live/track/get/available_input_routing_channels": track_list_reply(ROUTING_CHANNELS)})
    session.set_input_routing_channel(2, "3/4")
    assert osc.sent[-1] == ("/live/track/set/input_routing_channel", 2, "3/4")


def test_setting_a_missing_input_routing_channel_names_the_available_ones():
    session, osc = session_with({"/live/track/get/available_input_routing_channels": track_list_reply(ROUTING_CHANNELS)})
    with pytest.raises(ValueError, match="'1/2', '3/4', 'Post FX'"):
        session.set_input_routing_channel(2, "5/6")


def test_setting_a_missing_input_routing_channel_sends_nothing():
    session, osc = session_with({"/live/track/get/available_input_routing_channels": track_list_reply(ROUTING_CHANNELS)})
    with pytest.raises(ValueError):
        session.set_input_routing_channel(2, "5/6")
    assert osc.addresses() == ["/live/track/get/available_input_routing_channels"]


@pytest.mark.parametrize("setter", ["set_input_routing_type", "set_input_routing_channel"])
def test_setting_input_routing_with_an_invalid_index_is_rejected(setter):
    session, osc = session_with()
    with pytest.raises(ValueError, match="track index"):
        getattr(session, setter)(-1, "Syntakt")
    assert osc.sent == []


def test_output_routing_types_lists_the_values_after_the_track_id():
    live = FakeLiveOSC({"/live/track/get/available_output_routing_types": (5, "1-Syntakt", "No Output")})
    assert LiveSession(live).output_routing_types(5) == ["1-Syntakt", "No Output"]


def test_setting_an_available_output_routing_channel_sends_it():
    live = FakeLiveOSC({"/live/track/get/available_output_routing_channels": (5, "Track In", "10-Syntakt")})
    LiveSession(live).set_output_routing_channel(5, "10-Syntakt")
    assert live.sent[-1] == ("/live/track/set/output_routing_channel", 5, "10-Syntakt")


def test_setting_a_missing_output_routing_type_names_the_available_ones():
    live = FakeLiveOSC({"/live/track/get/available_output_routing_types": (5, "1-Syntakt")})
    with pytest.raises(ValueError, match="1-Syntakt"):
        LiveSession(live).set_output_routing_type(5, "9-Nothing")
