"""Digitakt II profile behavior on the fake MIDI backend only."""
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


PROFILE = load_profile("digitakt2")
TABLE = ParameterTable.load(profile=PROFILE)


def _backend():
    return FakeBackend(inputs=("Elektron Digitakt II IN",), outputs=("Elektron Digitakt II OUT",))


def _control(backend):
    return SyntaktControl(ElektronConnection(backend, DeviceConfig(device="digitakt2"), TABLE))


def test_set_param_resolves_each_audio_section_and_sends_cc_or_nrpn_bytes():
    backend = _backend()
    control = _control(backend)
    control.set_param("Track: Level", 88, track=1)
    control.set_param("Trig: Velocity", 90, track=1)
    control.set_param("Source: Sample Level", 64, track=1)
    control.set_param("Filter: Attack Time", 65, track=1)
    control.set_param("Amp: Attack Time", 66, track=1)
    control.set_param("Track: Overdrive", 67, track=1)
    control.set_param("LFO 1: Multiplier", 5, track=1)
    control.set_param("Pulse Gen 1", 9, track=1)
    control.set_param("Pattern Mute", 1, track=1)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [
        [0xB0, 95, 88],
        [0xB0, 4, 90],
        [0xB0, 23, 64],
        [0xB0, 70, 65],
        [0xB0, 79, 66],
        [0xB0, 57, 67],
        [0xB0, 103, 5],
        [0xB0, 99, 3], [0xB0, 98, 8], [0xB0, 6, 0], [0xB0, 38, 9],
        [0xB0, 110, 1],
    ]


def test_set_param_sends_nrpn_for_source_sample():
    backend = _backend()
    _control(backend).set_param("Source: Sample", 300, track=1)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [
        [0xB0, 99, 1], [0xB0, 98, 3], [0xB0, 6, 2], [0xB0, 38, 44]
    ]


def test_set_param_sends_nrpn_for_fourteen_bit_lfo_speed():
    backend = _backend()
    _control(backend).set_param("LFO 1: Speed", 300, track=1)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [
        [0xB0, 99, 1], [0xB0, 98, 42], [0xB0, 6, 2], [0xB0, 38, 44]
    ]


def test_set_param_resolves_midi_and_global_mixer_sections():
    backend = _backend()
    control = _control(backend)
    control.set_param("CC Value 9", 70, track=9)
    control.set_param("Compressor: Threshold", 71, track=1)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [
        [0xB8, 99, 1], [0xB8, 98, 60], [0xB8, 6, 0], [0xB8, 38, 70],
        [0xB0, 111, 71]
    ]


@pytest.mark.parametrize(
    ("parameter", "track"),
    [("Source: Sample Level", 9), ("CC Value 1", 1)],
)
def test_set_param_rejects_parameters_for_the_wrong_track_kind(parameter, track):
    backend = _backend()
    control = _control(backend)

    with pytest.raises(KeyError):
        control.set_param(parameter, 64, track=track)

    assert backend.opened_output_port.messages == []


def test_high_level_mute_and_level_send_expected_cc_bytes():
    backend = _backend()
    control = _control(backend)
    control.set_mute(1, True)
    control.set_level(1, 88)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [
        [0xB0, 94, 1], [0xB0, 95, 88]
    ]


def test_high_level_solo_is_rejected_without_sending_messages():
    backend = _backend()

    with pytest.raises(KeyError):
        _control(backend).set_solo(1)

    assert backend.opened_output_port.messages == []


def test_trigger_is_rejected_without_sending_messages():
    backend = _backend()

    with pytest.raises(KeyError):
        _control(backend).trigger(1)

    assert backend.opened_output_port.messages == []


def test_audio_and_midi_tracks_play_chromatic_notes():
    backend = _backend()
    control = _control(backend)
    control.play_note(60, track=1, velocity=90)
    control.play_note(64, track=9, velocity=90)
    assert [(message.channel, message.note) for message in backend.opened_output_port.messages
            if message.type == "note_on"] == [(0, 60), (8, 64)]


def test_starter_kit_applies_to_fake_backend():
    backend = _backend()
    control = _control(backend)
    kit = Path(__file__).parents[2] / "presets" / "kits" / "digitakt2" / "starter.yaml"
    snapshot.apply(control, kit)
    assert backend.opened_output_port.messages


def test_find_params_cli_returns_digitakt_ii_parameter(capsys):
    assert main(["--device", "digitakt2", "find_params", "Sample Level", "--json"], backend=_backend()) == 0
    assert '"Source: Sample Level"' in capsys.readouterr().out


def test_profile_uses_sixteen_sequential_factory_channel_assumptions():
    assert [(track.number, track.channel) for track in PROFILE.tracks] == [(number, number) for number in range(1, 17)]
    assert PROFILE.hardware_status.status == "untested"
    assert PROFILE.auto_channel is None

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("digitakt2")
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
