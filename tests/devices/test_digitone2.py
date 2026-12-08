"""Digitone II profile behavior using the fake MIDI backend."""
from pathlib import Path

import mido
import pytest

from trigwire.cli import main
from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import ElektronConnection
from trigwire.devices import load_profile
from trigwire.params import ParameterTable
from trigwire import snapshot
from tests.fakes import FakeBackend

PROFILE = load_profile("digitone2")
TABLE = ParameterTable.load(profile=PROFILE)


def make_control(backend=None):
    backend = backend or FakeBackend(inputs=("Elektron Digitone II IN",), outputs=("Elektron Digitone II OUT",))
    connection = ElektronConnection(backend, DeviceConfig(device="digitone2"), TABLE)
    return SyntaktControl(connection), backend


@pytest.mark.parametrize(("section", "track", "name", "channel", "expected"), [
    ("Track", 1, "Track level", 1, [[0xB0, 95, 12]]),
    ("MIDI", 13, "CC Value 1", 13, [[0xBC, 70, 12]]),
    ("FX", 16, "Track: Delay Send", 16, [[0xBF, 30, 12]]),
    ("Mixer", 16, "Compressor: Threshold", 16, [[0xBF, 111, 12]]),
])
def test_csv_section_parameters_resolve_and_send(section, track, name, channel, expected):
    control, backend = make_control()
    parameter = next(parameter for parameter in TABLE.by_section(section) if parameter.name == name)
    control.set_param(parameter, 12, track)
    assert [message.bytes() for message in backend.opened_output_port.messages] == expected


def test_machine_parameters_resolve_only_for_matching_machine():
    control, backend = make_control()
    control.set_machine(1, "FM Tone")
    parameter = next(p for p in TABLE.by_section("Synth: FM Tone") if p.name == "FM Tone 1: Algorithm")
    control.set_param(parameter, 3, 1)
    assert backend.opened_output_port.messages[-1].bytes() == [0xB0, 40, 3]
    with pytest.raises(KeyError):
        control.set_param("FM Tone 1: Algorithm", 3, 2, machine="Wavetone")


def test_mute_and_level_work_but_solo_is_refused_by_the_table():
    control, backend = make_control()
    control.set_param("Mute", 1, 1)
    control.set_param("Track level", 90, 1)
    assert [m.bytes() for m in backend.opened_output_port.messages] == [[0xB0, 94, 1], [0xB0, 95, 90]]
    with pytest.raises(KeyError):
        control.set_param("Track: Solo", 1, 1)


def test_chromatic_notes_work_on_synth_and_midi_tracks():
    control, backend = make_control()
    control.play_note(60, 1, duration=0)
    control.play_note(64, 13, duration=0)
    assert [(m.channel, m.note) for m in backend.opened_output_port.messages] == [(0, 60), (12, 64)]


def test_trigger_is_refused_without_a_trigger_map():
    control, _ = make_control()
    with pytest.raises(KeyError, match="trigger"):
        control.trigger(1)


def test_fx_parameters_are_scoped_to_fx_channel():
    control, backend = make_control()
    parameter = next(p for p in TABLE.by_section("FX") if p.name == "Delay: Feedback")
    control.set_param(parameter, 30, 16)
    assert [m.bytes() for m in backend.opened_output_port.messages[-4:]] == [
        [0xBF, 99, 2], [0xBF, 98, 3], [0xBF, 6, 0], [0xBF, 38, 30],
    ]
    with pytest.raises(KeyError):
        control.set_param(parameter, 30, 1)


@pytest.mark.parametrize("address", [111, (2, 16)])
def test_mixer_addresses_resolve_on_fx_track(address):
    control, backend = make_control()
    control.set_param(address, 12, 16)
    assert [message.bytes() for message in backend.opened_output_port.messages] == [[0xBF, 111, 12]]


def test_mixer_parameter_is_refused_on_non_fx_track():
    control, _ = make_control()
    with pytest.raises(KeyError, match="not available"):
        control.set_param("Compressor: Threshold", 12, 1)


@pytest.mark.parametrize("messages", [
    [mido.Message("control_change", channel=15, control=111, value=12)],
    [mido.Message("control_change", channel=15, control=99, value=2),
     mido.Message("control_change", channel=15, control=98, value=16),
     mido.Message("control_change", channel=15, control=6, value=0),
     mido.Message("control_change", channel=15, control=38, value=12)],
])
def test_mixer_feedback_resolves_on_fx_channel(messages):
    backend = FakeBackend(
        inputs=("Elektron Digitone II IN",),
        outputs=("Elektron Digitone II OUT",),
        input_messages=messages,
    )
    control, _ = make_control(backend)
    assert control.listen(0) == [{"track": 16, "parameter": "Compressor: Threshold", "value": 12}]
    assert control.get_state(16)["Compressor: Threshold"] == 12


def test_starter_kit_applies_on_fake_backend():
    control, backend = make_control()
    path = Path(__file__).parents[2] / "presets/kits/digitone2/starter.yaml"
    snapshot.apply(control, path)
    assert backend.opened_output_port.messages


def test_cli_find_params_lists_digitone_ii_parameters(capsys):
    assert main(["--device", "digitone2", "find_params", "FM Tone"], backend=FakeBackend()) == 0
    assert "FM Tone" in capsys.readouterr().out

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("digitone2")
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
