"""Device-specific tests for the Elektron Analog Four MKII profile, using only the fake MIDI backend."""
from __future__ import annotations

import json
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

DEVICE_KEY = "analog_four_mk2"
PORT_MATCH = "Elektron Analog Four MKII"
STARTER_KIT = Path(__file__).resolve().parents[2] / "presets" / "kits" / DEVICE_KEY / "starter.yaml"


def _backend() -> FakeBackend:
    return FakeBackend(inputs=(f"{PORT_MATCH} IN",), outputs=(f"{PORT_MATCH} OUT",))


def _control(backend: FakeBackend | None = None) -> tuple[SyntaktControl, FakeBackend]:
    fake = backend or _backend()
    connection = ElektronConnection(fake, DeviceConfig(device=DEVICE_KEY))
    return SyntaktControl(connection), fake


def _cc_bytes(channel: int, control: int, value: int) -> list[list[int]]:
    return [[0xB0 + channel - 1, control, value]]


def _nrpn_bytes(channel: int, msb: int, lsb: int, value: int) -> list[list[int]]:
    status = 0xB0 + channel - 1
    return [
        [status, 99, msb],
        [status, 98, lsb],
        [status, 6, value >> 7],
        [status, 38, value & 0x7F],
    ]


def _sent(backend: FakeBackend) -> list[list[int]]:
    return [message.bytes() for message in backend.opened_output_port.messages]


def _cli(capsys, *argv: str, backend: FakeBackend | None = None):
    assert main([*argv, "--json"], backend=backend or _backend()) == 0
    return json.loads(capsys.readouterr().out)


# Profile metadata and defaults


def test_profile_identity_and_untested_status():
    profile = load_profile(DEVICE_KEY)
    assert profile.name == "Analog Four MKII"
    assert profile.port_match == PORT_MATCH
    assert profile.overbridge_plugin == "Analog Four MKII"
    assert profile.hardware_status.status == "untested"
    assert profile.hardware_status.os_version is None


def test_profile_tracks_and_factory_channels():
    profile = load_profile(DEVICE_KEY)
    assert [(t.number, t.kind, t.channel) for t in profile.tracks] == [
        (1, "synth", 1),
        (2, "synth", 2),
        (3, "synth", 3),
        (4, "synth", 4),
        (5, "fx", 5),
        (6, "midi", 6),
    ]
    assert profile.fx_track == 5
    assert profile.fx_channel == 5
    assert profile.auto_channel == 9
    assert profile.program_change_channel == 9
    assert profile.note_tracks == (1, 2, 3, 4, 6)


# Named parameters across every CSV section


SECTION_CASES = [
    ("Performance: Parameter A", 1, 64, _cc_bytes(1, 3, 64)),
    ("Modulation: Modwheel", 1, 90, _cc_bytes(1, 1, 90)),
    ("Track: Level", 2, 100, _cc_bytes(2, 95, 100)),
    ("OSC1: Level", 1, 110, _cc_bytes(1, 69, 110)),
    ("OSC1: Pitch", 1, 8192, _nrpn_bytes(1, 1, 0, 8192)),
    ("OSC1: Linear Detune", 1, 70, _nrpn_bytes(1, 1, 2, 70)),
    ("OSC2: Level", 2, 85, _cc_bytes(2, 78, 85)),
    ("OSC2: Pitch", 2, 10000, _nrpn_bytes(2, 1, 20, 10000)),
    ("OSC: Sync Amount", 3, 96, _cc_bytes(3, 84, 96)),
    ("OSC: Sync Mode", 3, 2, _nrpn_bytes(3, 1, 31, 2)),
    ("Noise: Level", 4, 50, _cc_bytes(4, 77, 50)),
    ("Filter 1: Frequency", 1, 60, _cc_bytes(1, 18, 60)),
    ("Filter 2: Type", 1, 2, _nrpn_bytes(1, 1, 47, 2)),
    ("Amp: Pan", 4, 48, _cc_bytes(4, 10, 48)),
    ("Filter Env: Attack", 1, 12, _cc_bytes(1, 108, 12)),
    ("CV Env1: Attack", 6, 15, _cc_bytes(6, 108, 15)),
    ("LFO1: Speed", 2, 80, _cc_bytes(2, 116, 80)),
    ("CV LFO1: Speed", 6, 96, _cc_bytes(6, 116, 96)),
    ("Ext In: Left Delay", 5, 40, _cc_bytes(5, 13, 40)),
    ("Ext In: Left Chorus", 5, 32, _nrpn_bytes(5, 2, 0, 32)),
    ("Chorus: Depth", 5, 75, _cc_bytes(5, 71, 75)),
    ("Delay: Feedback", 5, 55, _cc_bytes(5, 82, 55)),
    ("Reverb: Decay Time", 5, 64, _cc_bytes(5, 88, 64)),
    ("FX LFO1: Speed", 5, 92, _cc_bytes(5, 116, 92)),
    ("CV A: Value", 6, 64, _cc_bytes(6, 14, 64)),
    ("CV A: Coarse Tune", 6, 72, _nrpn_bytes(6, 3, 0, 72)),
]


@pytest.mark.parametrize(("name", "track", "value", "expected"), SECTION_CASES, ids=lambda v: str(v))
def test_named_parameter_resolves_and_emits_expected_midi(name, track, value, expected):
    control, backend = _control()
    control.set_param(name, value, track=track)
    assert _sent(backend) == expected


def test_value_label_resolves_for_waveform_and_filter_type():
    control, backend = _control()
    control.set_param("OSC1: Waveform", "Pulse", track=1)
    control.set_param("Filter 2: Type", "Bandpass", track=1)
    assert _sent(backend) == _cc_bytes(1, 70, 2) + _nrpn_bytes(1, 1, 47, 2)


# Track mute, level, and missing solo


def test_set_mute_sends_cc_94_on_synth_track():
    control, backend = _control()
    control.set_mute(1, True)
    control.set_mute(1, False)
    assert _sent(backend) == _cc_bytes(1, 94, 1) + _cc_bytes(1, 94, 0)


def test_set_level_sends_cc_95_on_synth_track():
    control, backend = _control()
    control.set_level(3, 96)
    assert _sent(backend) == _cc_bytes(3, 95, 96)


def test_set_solo_is_refused_because_table_has_no_solo_parameter():
    control, _ = _control()
    with pytest.raises(KeyError, match="Track: Solo"):
        control.set_solo(1, True)


@pytest.mark.parametrize("track", [5, 6])
def test_set_mute_and_level_are_refused_on_fx_and_cv_tracks(track):
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_mute(track, True)
    with pytest.raises(KeyError):
        control.set_level(track, 100)


# Triggers and machines


def test_trigger_is_refused_because_profile_has_no_trigger_table():
    profile = load_profile(DEVICE_KEY)
    assert profile.trigger_table is None
    control, _ = _control()
    with pytest.raises(KeyError, match="Track 1"):
        control.trigger(1)


def test_set_machine_is_refused_because_analog_four_has_no_machines():
    profile = load_profile(DEVICE_KEY)
    assert profile.machine_parameter is None
    assert ParameterTable.load(profile=profile).machines() == []
    control, _ = _control()
    with pytest.raises(ValueError, match="no machine parameter"):
        control.set_machine(1, "Saw")


# Chromatic notes and pattern selection


@pytest.mark.parametrize("track", [1, 2, 3, 4, 6])
def test_play_note_sends_chromatic_note_on_synth_and_cv_tracks(track):
    control, backend = _control()
    control.play_note(60, track=track, velocity=110, duration=0)
    messages = backend.opened_output_port.messages
    assert [(m.type, m.channel, m.note, m.velocity) for m in messages] == [("note_on", track - 1, 60, 110)]


def test_play_note_is_refused_on_fx_track():
    control, _ = _control()
    with pytest.raises(ValueError, match="track must be"):
        control.play_note(60, track=5, duration=0)


def test_select_pattern_uses_program_change_channel_9():
    control, backend = _control()
    control.select_pattern(3, bank="B")
    messages = backend.opened_output_port.messages
    assert [(m.type, m.channel, m.program) for m in messages] == [("program_change", 8, 18)]


# Context scoping: FX, synth, and CV isolation


@pytest.mark.parametrize("parameter", [
    "Ext In: Left Delay",
    "Chorus: Depth",
    "Delay: Time",
    "Reverb: Decay Time",
    "FX LFO1: Speed",
])
def test_fx_parameters_send_on_fx_channel_and_are_refused_elsewhere(parameter):
    control, backend = _control()
    control.set_param(parameter, 32, track=5)
    assert all(message.channel == 4 for message in backend.opened_output_port.messages)

    for non_fx_track in (1, 2, 3, 4, 6):
        with pytest.raises(KeyError, match=f"track {non_fx_track}"):
            control.set_param(parameter, 32, track=non_fx_track)


@pytest.mark.parametrize("wrong_track", [5, 6])
def test_synth_parameters_are_refused_on_fx_and_cv_tracks(wrong_track):
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_param("Filter 1: Frequency", 64, track=wrong_track)


@pytest.mark.parametrize("wrong_track", [1, 5])
def test_cv_parameters_are_refused_on_synth_and_fx_tracks(wrong_track):
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_param("CV A: Value", 64, track=wrong_track)


# Starter kit preset


def test_starter_kit_applies_cleanly_on_fake_backend():
    control, backend = _control()
    snapshot.apply(control, STARTER_KIT)

    channels_used = {message.channel + 1 for message in backend.opened_output_port.messages}
    assert channels_used == {1, 2, 3, 4, 5, 6}

    state = control.get_state()
    assert sorted(state["tracks"]) == [1, 2, 3, 4, 6]
    assert state["tracks"][1]["OSC1: Pitch"] == 8192
    assert state["tracks"][1]["Filter 1: Frequency"] == 48
    assert state["tracks"][6]["CV A: Source"] == 5
    assert state["fx"]["Delay: PingPong"] == 1
    assert state["fx"]["Reverb: Mix Volume"] == 68


# CLI and table discovery


def test_table_search_returns_analog_four_parameters():
    table = ParameterTable.load(profile=load_profile(DEVICE_KEY))
    names = {param.name for param in table.search("Pulsewidth")}
    assert {"OSC1: Pulsewidth", "OSC2: Pulsewidth"} <= names


def test_cli_find_params_returns_analog_four_parameters(capsys):
    results = _cli(capsys, "--device", DEVICE_KEY, "find_params", "Chorus")
    names = {entry["name"] for entry in results}
    assert "Chorus: Pre-Delay" in names
    assert "Amp: Chorus Send" in names


def test_cli_list_devices_includes_analog_four_mk2_as_untested(capsys):
    devices = {entry["key"]: entry for entry in _cli(capsys, "list_devices")}
    assert DEVICE_KEY in devices
    assert devices[DEVICE_KEY]["name"] == "Analog Four MKII"
    assert devices[DEVICE_KEY]["hardware_status"] == "untested"
    assert devices[DEVICE_KEY]["os_version"] is None

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("analog_four_mk2")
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
