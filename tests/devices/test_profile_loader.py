"""Loading profiles: lookup by key, and validation errors that name the file and the field."""
import re

import pytest

from trigwire.devices import ProfileError, all_profiles, load_profile, read_profile
from tests.devices.conftest import SECOND_KEY, copy_device, syntakt_profile_data


def _with_track(index: int, **changes):
    def change(data):
        data["tracks"][index] = {**data["tracks"][index], **changes}
    return change


def _set(field: str, value):
    def change(data):
        data[field] = value
    return change


def _set_in(field: str, key: str, value):
    def change(data):
        data[field] = {**data[field], key: value}
    return change


def _drop(field: str):
    def change(data):
        del data[field]
    return change


def _drop_os_version(data):
    data["hardware_status"] = {"status": "tested"}


def _midi_track_kind_without_midi_tracks(data):
    data["contexts"]["track_kinds"]["midi"] = ["MIDI"]


def _machine_section_without_placeholder(data):
    data["contexts"]["machine_sections"]["section"] = "Synth"


BROKEN_PROFILES = [
    ("key", _set("key", "digitakt")),
    ("profile", _set("tempo", 120)),
    ("parameter_table", _set("parameter_table", "missing.csv")),
    ("trigger_table", _set("trigger_table", "../syntakt.csv")),
    ("tracks[0].channel", _with_track(0, channel=17)),
    ("tracks[1].kind", _with_track(1, kind="drum")),
    ("tracks[2].number", _with_track(2, number=0)),
    ("tracks", _with_track(1, channel=1)),
    ("fx_channel", _set("fx_channel", 16)),
    ("fx_channel", _set("fx_channel", True)),
    ("auto_channel", _set("auto_channel", 3)),
    ("program_change_channel", _set("program_change_channel", 0)),
    ("contexts.track_kinds.midi", _midi_track_kind_without_midi_tracks),
    ("contexts.machine_sections.section", _machine_section_without_placeholder),
    ("on_device_only", _set("on_device_only", "settings")),
    ("hardware_status.status", _set_in("hardware_status", "status", "maybe")),
    ("hardware_status.os_version", _drop_os_version),
]


def _broken_profile_path(tmp_path, change):
    data = syntakt_profile_data()
    change(data)
    return copy_device(tmp_path, "syntakt", data)


@pytest.mark.parametrize(("field", "change"), BROKEN_PROFILES)
def test_validation_error_names_the_field(tmp_path, field, change):
    with pytest.raises(ProfileError, match=re.escape(f": {field}: ")):
        read_profile(_broken_profile_path(tmp_path, change))


@pytest.mark.parametrize(("field", "change"), BROKEN_PROFILES)
def test_validation_error_names_the_file(tmp_path, field, change):
    path = _broken_profile_path(tmp_path, change)
    with pytest.raises(ProfileError) as error:
        read_profile(path)
    assert str(path) in str(error.value)


def test_missing_field_is_named(tmp_path):
    with pytest.raises(ProfileError, match="profile: missing fields: name"):
        read_profile(_broken_profile_path(tmp_path, _drop("name")))


def test_validation_error_is_a_value_error():
    assert issubclass(ProfileError, ValueError)


def test_unknown_device_lists_the_known_devices(data_dir):
    with pytest.raises(ValueError, match="known devices: syntakt, testakt"):
        load_profile("rytm")


def test_device_key_cannot_leave_the_data_folder(data_dir):
    with pytest.raises(ValueError, match="unknown device"):
        load_profile("../syntakt")


def test_all_profiles_finds_every_profile_in_the_data_folder(data_dir):
    assert [profile.key for profile in all_profiles()] == ["syntakt", SECOND_KEY]


def test_syntakt_is_tested_on_os_1_42():
    assert load_profile("syntakt").hardware_status.describe() == "tested (OS 1.42)"


def test_syntakt_fx_track_is_13():
    assert load_profile("syntakt").fx_track == 13


def test_syntakt_note_tracks_are_1_to_12():
    assert load_profile("syntakt").note_tracks == tuple(range(1, 13))


def test_syntakt_machine_parameter_is_the_machine_type():
    assert load_profile("syntakt").machine_parameter == "Track: Machine Type"


def test_syntakt_overbridge_plugin_is_named_syntakt():
    assert load_profile("syntakt").overbridge_plugin == "Syntakt"


@pytest.mark.parametrize("kind", ["bus", "send", "mix"])
def test_non_note_track_kinds_load_with_scoped_sections(tmp_path, kind):
    data = syntakt_profile_data()
    data["key"] = f"{kind}akt"
    data["tracks"] = [{"number": 1, "kind": kind, "channel": 1}]
    data.pop("fx_channel", None)
    data["contexts"] = {"track_kinds": {kind: ["Track"]}}
    path = copy_device(tmp_path, f"{kind}akt", data)
    profile = read_profile(path)

    assert profile.track(1).plays_notes is False
    assert profile.note_tracks == ()
    assert profile.track_reaches(1, "Track")
    assert not profile.track_reaches(1, "FX: Delay")
    with pytest.raises(ValueError):
        profile.require_note_track(1)
