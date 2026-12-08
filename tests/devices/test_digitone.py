"""Digitone profile behavior using only the fake MIDI backend."""
from pathlib import Path

import pytest

from trigwire.cli import main
from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import ElektronConnection
from trigwire.devices import load_profile
from trigwire.params import ParameterTable, TriggerMap
from trigwire import snapshot
from tests.fakes import FakeBackend

ROOT = Path(__file__).parents[2]
PROFILE_KEY = "digitone"
TABLE = ParameterTable.load(profile=load_profile(PROFILE_KEY))


def make_backend():
    return FakeBackend(inputs=("Elektron Digitone IN",), outputs=("Elektron Digitone OUT",))


def make_control(backend=None):
    backend = backend or make_backend()
    connection = ElektronConnection(backend, DeviceConfig(device=PROFILE_KEY), TABLE)
    return SyntaktControl(connection), backend


@pytest.mark.parametrize(("name", "value", "track", "expected"), [
    ("Mute", 1, 1, [[0xB0, 94, 1]]),
    ("Root", 60, 1, [[0xB0, 3, 60]]),
    ("Algorithm", 64, 1, [[0xB0, 90, 64]]),
    ("A env attack", 12, 1, [[0xB0, 75, 12]]),
    ("Filter frequency", 80, 1, [[0xB0, 23, 80]]),
    ("Amp env reset", 1, 1, [[0xB0, 102, 1]]),
    ("Speed LFO 1", 40, 1, [[0xB0, 28, 40]]),
    ("CC val 1", 90, 5, [[0xB4, 70, 90]]),
    ("Depth", 24, 9, [[0xB8, 3, 24]]),
    ("Delay time", 40, 9, [[0xB8, 15, 40]]),
    ("Predelay", 32, 9, [[0xB8, 21, 32]]),
    ("Master overdrive", 70, 9, [[0xB8, 29, 70]]),
    ("Pattern mute", 1, 1, [[0xB0, 99, 1], [0xB0, 98, 104], [0xB0, 6, 0], [0xB0, 38, 1]]),
])
def test_csv_parameters_resolve_on_track_kind_and_send_expected_bytes(name, value, track, expected):
    control, backend = make_control()
    control.set_param(name, value, track)
    assert [message.bytes() for message in backend.opened_output_port.messages] == expected


def test_track_mute_and_level_are_available_by_csv_parameter_names():
    control, backend = make_control()
    control.set_param("Mute", 1, track=2)
    control.set_param("Track level", 96, track=2)
    assert [message.bytes() for message in backend.opened_output_port.messages] == [[0xB1, 94, 1], [0xB1, 95, 96]]


@pytest.mark.parametrize("method,args", [("set_mute", (1,)), ("set_solo", (1,)), ("set_level", (1, 90))])
def test_generic_mute_solo_and_level_helpers_refuse_names_absent_from_csv(method, args):
    control, _ = make_control()
    with pytest.raises(KeyError):
        getattr(control, method)(*args)


@pytest.mark.parametrize(("track", "channel"), [(1, 1), (5, 5)])
def test_chromatic_note_plays_on_synth_and_midi_track_channels(track, channel):
    control, backend = make_control()
    control.play_note(60, track=track, velocity=90, duration=0)
    message = backend.opened_output_port.messages[0]
    assert (message.type, message.channel, message.note, message.velocity) == ("note_on", channel - 1, 60, 90)


def test_trigger_is_refused_without_a_trigger_map():
    control, _ = make_control()
    assert TriggerMap.load(profile=control.profile).triggers == ()
    with pytest.raises(KeyError):
        control.trigger(1)


def test_fx_parameter_is_rejected_on_synth_track():
    control, _ = make_control()
    with pytest.raises(KeyError, match="not available"):
        control.set_param("Depth", 20, track=1)


def test_digitone_starter_kit_applies_on_fake_backend():
    control, backend = make_control()
    snapshot.apply(control, ROOT / "presets" / "kits" / "digitone" / "starter.yaml")
    assert backend.opened_output_port.messages


def test_cli_find_params_returns_digitone_parameters(capsys):
    backend = make_backend()
    assert main(["--device", "digitone", "find_params", "harmonics", "--json"], backend=backend) == 0
    assert "Harmonics" in capsys.readouterr().out

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("digitone")
    table = ParameterTable.load(profile=profile)
    sections = {parameter.section for parameter in table.parameters}
    kinds = {track.kind for track in profile.tracks}
    unreachable = [
        section for section in sections
        if not (
            profile.contexts.is_global(section)
            or any(section in profile.contexts.track_kinds.get(kind, ()) for kind in kinds)
            or (
                profile.contexts.machine_track_kind in kinds
                and profile.contexts.machine_in_section(section) in table.machines()
            )
        )
    ]
    assert unreachable == []
