"""Digitakt profile behavior against the fake MIDI backend only."""
from pathlib import Path

import pytest

from trigwire import snapshot
from trigwire.cli import main
from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import ElektronConnection
from trigwire.devices import load_profile
from trigwire.params import ParameterTable
from tests.fakes import FakeBackend

ROOT = Path(__file__).parents[2]
PROFILE = load_profile("digitakt")
TABLE = ParameterTable.load(profile=PROFILE)


def control(backend=None):
    backend = backend or FakeBackend(inputs=("Elektron Digitakt IN",), outputs=("Elektron Digitakt OUT",))
    return SyntaktControl(ElektronConnection(backend, DeviceConfig(device="digitakt"), TABLE)), backend


def test_named_parameters_from_each_audio_section_resolve_and_send_expected_bytes():
    ctl, backend = control()
    expected = [
        ("Source tune", 16, 64),
        ("Filter frequency", 74, 64),
        ("Amp volume", 7, 64),
        ("LFO speed", 102, 64),
        ("Trig velocity", 4, 64),
        ("Track level", 95, 64),
    ]
    for name, cc, value in expected:
        ctl.set_param(name, value, track=1)
        assert backend.opened_output_port.messages[-1].bytes() == [0xB0, cc, value]


def test_fine_fx_parameter_sends_nrpn_on_a_track_channel():
    ctl, backend = control()
    ctl.set_param("FX delay time", 72, track=1)
    assert [m.bytes() for m in backend.opened_output_port.messages] == [[0xB0, 85, 72]]


def test_table_track_controls_are_addressable_by_their_actual_names():
    ctl, backend = control()
    for name, cc, value in [("Solo", 93, 1), ("Global mute", 94, 1), ("Track level", 95, 96)]:
        ctl.set_param(name, value, track=1)
        assert backend.opened_output_port.messages[-1].bytes() == [0xB0, cc, value]


@pytest.mark.parametrize("method", ["set_mute", "set_solo"])
def test_high_level_mute_and_solo_refuse_table_name_mismatch(method):
    ctl, backend = control()
    with pytest.raises(KeyError):
        getattr(ctl, method)(1)
    assert backend.opened_output_port.messages == []


def test_trigger_refuses_without_a_trigger_map():
    ctl, backend = control()
    with pytest.raises(KeyError, match="trigger not found"):
        ctl.trigger(1)
    assert backend.opened_output_port.messages == []


@pytest.mark.parametrize(("track", "channel"), [(1, 0), (9, 8), (16, 15)])
def test_chromatic_note_plays_on_audio_and_midi_track_channels(track, channel):
    ctl, backend = control()
    ctl.play_note(60, track=track, duration=0)
    message = backend.opened_output_port.messages[0]
    assert (message.type, message.channel, message.note) == ("note_on", channel, 60)


def test_fx_parameters_are_resolvable_as_shared_global_sections():
    ctl, backend = control()
    ctl.set_param("FX reverb decay time", 72, track=9)
    assert backend.opened_output_port.messages[-1].bytes() == [0xB8, 25, 72]


def test_digitakt_starter_kit_applies_on_fake_backend():
    ctl, backend = control()
    snapshot.apply(ctl, ROOT / "presets/kits/digitakt/starter.yaml")
    assert backend.opened_output_port.messages


def test_find_params_cli_returns_digitakt_parameters(capsys):
    backend = FakeBackend(inputs=("Elektron Digitakt IN",), outputs=("Elektron Digitakt OUT",))
    assert main(["--device", "digitakt", "--json", "find_params", "reverb"], backend=backend) == 0
    assert "FX reverb decay time" in capsys.readouterr().out

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("digitakt")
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
