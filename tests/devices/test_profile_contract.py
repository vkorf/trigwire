"""Rules every device profile keeps. Each test runs once per profile found under src/trigwire/data/."""
import pytest

from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import ElektronConnection
from trigwire.devices import MIDI_CHANNELS, all_profiles
from trigwire.params import MIDI_SCALE_MAX, ParameterTable, TriggerMap
from trigwire.pattern import Pattern
from trigwire.player import PatternPlayer
from trigwire import snapshot
from tests.fakes import FakeBackend

PROFILES = all_profiles()
TABLES = {profile.key: ParameterTable.load(profile=profile) for profile in PROFILES}
PARAMETERS = [(profile, parameter) for profile in PROFILES for parameter in TABLES[profile.key].parameters]
SECTIONS = sorted({(profile.key, parameter.section) for profile, parameter in PARAMETERS})
PROFILES_BY_KEY = {profile.key: profile for profile in PROFILES}
NOTES = range(0, 128)


def _profile_id(profile) -> str:
    return profile.key


def _parameter_id(case) -> str:
    profile, parameter = case
    return f"{profile.key}|{parameter.section}|{parameter.name}"


def _backend(profile) -> FakeBackend:
    return FakeBackend(inputs=(f"{profile.port_match} IN",), outputs=(f"{profile.port_match} OUT",))


def _connection(profile, backend=None) -> ElektronConnection:
    return ElektronConnection(backend or _backend(profile), DeviceConfig(device=profile.key), TABLES[profile.key])


def _track_for(profile, section: str) -> int:
    """A track whose context holds the section; the first track for a global section."""
    reaching = [track.number for track in profile.tracks if profile.track_reaches(track.number, section)]
    return reaching[0] if reaching else profile.tracks[0].number


def _expected_bytes(parameter, value: int, channel: int) -> list[list[int]]:
    status = 0xB0 + channel - 1
    if parameter.nrpn is not None and (parameter.cc is None or parameter.is_fine):
        msb, lsb = parameter.nrpn
        return [[status, 99, msb], [status, 98, lsb], [status, 6, value >> 7], [status, 38, value & 0x7F]]
    return [[status, parameter.cc, value]]


def _highest(parameter) -> int:
    return parameter.max if parameter.max is not None else MIDI_SCALE_MAX


def _sent_bytes(profile, parameter, value: int, track: int) -> list[list[int]]:
    backend = _backend(profile)
    _connection(profile, backend).send_parameter(parameter, value, track=track)
    return [message.bytes() for message in backend.opened_output_port.messages]


def _section_is_covered(profile, section: str) -> bool:
    contexts = profile.contexts
    kinds = {track.kind for track in profile.tracks}
    if contexts.is_global(section) or any(section in contexts.track_kinds.get(kind, ()) for kind in kinds):
        return True
    machine = contexts.machine_in_section(section)
    return contexts.machine_track_kind in kinds and machine in TABLES[profile.key].machines()


# Profile


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_profile_key_is_its_folder_name(profile):
    assert profile.key == profile.folder.name


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_profile_parameter_table_loads(profile):
    assert TABLES[profile.key].parameters


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_hardware_status_is_set(profile):
    assert profile.hardware_status.status in ("tested", "untested")


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_profile_names_what_stays_on_device(profile):
    assert profile.on_device_only


# Channels


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_track_channels_are_unique(profile):
    channels = [track.channel for track in profile.tracks]
    assert len(set(channels)) == len(channels)


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_every_channel_is_1_to_16(profile):
    channels = [track.channel for track in profile.tracks]
    channels += [channel for channel in (profile.auto_channel, profile.program_change_channel) if channel is not None]
    assert all(channel in MIDI_CHANNELS for channel in channels)


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_auto_channel_is_no_track_channel(profile):
    assert profile.auto_channel not in {track.channel for track in profile.tracks}


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_default_config_maps_every_track_to_its_profile_channel(profile):
    config = DeviceConfig(device=profile.key)
    assert [config.channel_for(track.number) for track in profile.tracks] == [track.channel for track in profile.tracks]


# Sections


@pytest.mark.parametrize(("key", "section"), SECTIONS, ids=lambda value: str(value))
def test_section_is_reachable_from_a_track_kind_or_global(key, section):
    assert _section_is_covered(PROFILES_BY_KEY[key], section)


# Parameters


@pytest.mark.parametrize("case", PARAMETERS, ids=_parameter_id)
def test_parameter_has_a_midi_address(case):
    _, parameter = case
    assert parameter.cc is not None or parameter.nrpn is not None


@pytest.mark.parametrize("case", PARAMETERS, ids=_parameter_id)
@pytest.mark.parametrize("bound", ["min", "max"])
def test_parameter_bound_is_sent_as_expected_bytes(case, bound):
    profile, parameter = case
    value = (parameter.min or 0) if bound == "min" else _highest(parameter)
    track = _track_for(profile, parameter.section)
    channel = DeviceConfig(device=profile.key).channel_for(track)
    assert _sent_bytes(profile, parameter, value, track) == _expected_bytes(parameter, value, channel)


@pytest.mark.parametrize("case", PARAMETERS, ids=_parameter_id)
def test_parameter_one_past_max_is_rejected(case):
    profile, parameter = case
    connection = _connection(profile)
    with pytest.raises(ValueError):
        connection.send_parameter(parameter, _highest(parameter) + 1, track=_track_for(profile, parameter.section))


# Triggers


TRIGGERS = [
    (profile, trigger)
    for profile in PROFILES
    for trigger in TriggerMap.load(profile=profile).triggers
]


def _trigger_id(case) -> str:
    profile, trigger = case
    return f"{profile.key}|{trigger.name}"


@pytest.mark.parametrize("case", TRIGGERS, ids=_trigger_id)
def test_trigger_notes_are_midi_notes_in_order(case):
    _, trigger = case
    assert trigger.note_min in NOTES and trigger.note_max in NOTES and trigger.note_min <= trigger.note_max


@pytest.mark.parametrize("case", TRIGGERS, ids=_trigger_id)
def test_trigger_default_note_lies_in_its_range(case):
    _, trigger = case
    assert trigger.default is None or trigger.note_min <= trigger.default <= trigger.note_max


@pytest.mark.parametrize("case", TRIGGERS, ids=_trigger_id)
def test_trigger_channel_is_the_auto_channel_or_a_midi_channel(case):
    profile, trigger = case
    if trigger.channel == "auto":
        assert profile.auto_channel is not None
    else:
        assert int(trigger.channel) in MIDI_CHANNELS


# Snapshot and pattern


def _default_values(profile, track: int) -> list:
    """Parameters the track addresses outside any machine, with a default value inside their range."""
    return [
        parameter for parameter in TABLES[profile.key].parameters
        if profile.track_reaches(track, parameter.section) and parameter.machine is None
        and parameter.default is not None and parameter.accepts_raw(parameter.default)
    ]


def _control_with_defaults(profile) -> SyntaktControl:
    control = SyntaktControl(_connection(profile))
    for track in (profile.tracks[0].number, profile.fx_track):
        if track is None:
            continue
        for parameter in _default_values(profile, track):
            control.set_param(parameter, parameter.default, track)
    return control


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_snapshot_of_default_values_round_trips(profile, tmp_path):
    saved = _control_with_defaults(profile)
    path = tmp_path / "defaults.yaml"
    snapshot.save(saved, path)
    restored = SyntaktControl(_connection(profile))
    snapshot.apply(restored, path)
    assert restored.get_state() == saved.get_state()


@pytest.mark.parametrize("profile", PROFILES, ids=_profile_id)
def test_one_bar_pattern_on_the_first_track_plays_on_the_fake_backend(profile):
    track = profile.note_tracks[0]
    pattern = Pattern.from_dict({
        "name": "One bar",
        "length": 16,
        "hits": [{"step": step, "track": track, "note": 60} for step in range(0, 16, 4)],
    }, profile)
    backend = _backend(profile)
    PatternPlayer(_connection(profile, backend)).play(pattern, sleep=lambda _: None)
    channel = DeviceConfig(device=profile.key).channel_for(track) - 1
    notes = [m for m in backend.opened_output_port.messages if m.type == "note_on"]
    assert [(m.channel, m.note) for m in notes] == [(channel, 60)] * 4
