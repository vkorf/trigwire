"""Analog Rytm MKII device profile, starter kit, and CLI behaviour on the fake MIDI backend."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from trigwire import cli, messages, snapshot
from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import ElektronConnection
from trigwire.devices import load_profile
from trigwire.params import ParameterTable, TriggerMap
from tests.fakes import FakeBackend

DEVICE_KEY = "analog_rytm_mk2"
PORT_MATCH = "Elektron Analog Rytm MKII"
ROOT = Path(__file__).parents[2]
STARTER_KIT = ROOT / "presets" / "kits" / DEVICE_KEY / "starter.yaml"
PROFILE_PATH = ROOT / "src" / "trigwire" / "data" / DEVICE_KEY / "profile.yaml"
DOCS_PATH = ROOT / "docs" / "devices" / f"{DEVICE_KEY}.md"


def _backend() -> FakeBackend:
    return FakeBackend(inputs=(f"{PORT_MATCH} IN",), outputs=(f"{PORT_MATCH} OUT",))


def _control(backend: FakeBackend | None = None) -> tuple[SyntaktControl, FakeBackend]:
    fake = backend or _backend()
    connection = ElektronConnection(fake, DeviceConfig(device=DEVICE_KEY))
    return SyntaktControl(connection), fake


def _sent_bytes(backend: FakeBackend) -> list[list[int]]:
    return [message.bytes() for message in backend.opened_output_port.messages]


def _cli_json(capsys, *argv: str, backend: FakeBackend | None = None):
    assert cli.main([*argv, "--json"], backend=backend or _backend()) == 0
    return json.loads(capsys.readouterr().out)


# Profile metadata


def test_profile_metadata_matches_analog_rytm_mk2():
    profile = load_profile(DEVICE_KEY)
    assert profile.name == "Analog Rytm MKII"
    assert profile.port_match == PORT_MATCH
    assert profile.overbridge_plugin == "Analog Rytm MKII"
    assert profile.machine_parameter == "Kit: Track Machine Type"
    assert profile.note_tracks == tuple(range(1, 13))
    assert profile.fx_track == 13
    assert profile.fx_channel == 13
    assert profile.auto_channel == 14
    assert profile.program_change_channel == 14
    assert profile.hardware_status.status == "untested"
    assert profile.hardware_status.os_version is None


# One representative parameter per main CSV section


MAIN_SECTION_CASES = [
    ("Trig", "Trig: Velocity", 1, 100, [0xB0, 4, 100]),
    ("Kit", "Kit: Active Scene", 1, 5, [0xB0, 92, 5]),
    ("Euclidean", "Euclidean: Pulse Generator 1", 2, 8, [0xB1, 86, 8]),
    ("Performance", "Performance: Parameter 1", 1, 64, [0xB0, 35, 64]),
    ("Sample", "Sample: Bit Reduction", 3, 40, [0xB2, 26, 40]),
    ("Filter", "Filter: Frequency", 4, 80, [0xB3, 74, 80]),
    ("Amp", "Amp: Overdrive", 5, 45, [0xB4, 81, 45]),
    ("LFO", "LFO: Speed", 6, 72, [0xB5, 102, 72]),
    ("Synth: General", "General: Parameter 1", 7, 90, [0xB6, 16, 90]),
    ("FX: Delay", "Delay: Feedback", 13, 48, [0xBC, 19, 48]),
    ("FX: Reverb", "Reverb: Decay Time", 13, 60, [0xBC, 25, 60]),
    ("FX: Distortion", "Distortion: Amount", 13, 50, [0xBC, 70, 50]),
    ("FX: Compressor", "Compressor: Threshold", 13, 80, [0xBC, 78, 80]),
]


@pytest.mark.parametrize(
    ("section", "param_name", "track", "value", "expected"),
    MAIN_SECTION_CASES,
    ids=[case[0] for case in MAIN_SECTION_CASES],
)
def test_representative_parameter_per_section_sends_expected_bytes(section, param_name, track, value, expected):
    control, backend = _control()
    parameter = control.connection.table.find(param_name)
    assert parameter.section == section
    control.set_param(param_name, value, track=track)
    assert _sent_bytes(backend) == [expected]


def test_nrpn_address_lookup_resolves_on_audio_and_fx_tracks():
    control, backend = _control()
    control.set_param((1, 20), 64, track=1)
    control.set_param((2, 24), 80, track=13)
    assert _sent_bytes(backend) == [[0xB0, 74, 64], [0xBC, 78, 80]]
    assert control.get_state(1)["parameters"]["Filter: Frequency"] == 64
    assert control.get_state(13)["Compressor: Threshold"] == 80


def test_incoming_nrpn_feedback_updates_audio_and_fx_state():
    profile = load_profile(DEVICE_KEY)
    table = ParameterTable.load(profile=profile)
    control, _ = _control()
    config = control.connection.config
    for msg in messages.nrpn(1, 1, 20, 96) + messages.nrpn(13, 2, 16, 42):
        control.state.receive(msg, table, config.track_channels, config.fx_channel)
    assert control.get_state(1)["parameters"]["Filter: Frequency"] == 96
    assert control.get_state(13)["Distortion: Amount"] == 42


# Mute, solo, and track level (Kit section)


def test_track_mute_parameter_sends_cc_94_with_labels():
    control, backend = _control()
    control.set_param("Kit: Track Mute (seq. mute)", "Mute", track=1)
    control.set_param("Kit: Track Mute (seq. mute)", "Unmute", track=1)
    assert _sent_bytes(backend) == [[0xB0, 94, 1], [0xB0, 94, 0]]


def test_track_solo_parameter_sends_cc_93_with_labels():
    control, backend = _control()
    control.set_param("Kit: Track Solo (seq. mute)", "Solo", track=2)
    control.set_param("Kit: Track Solo (seq. mute)", "Unsolo", track=2)
    assert _sent_bytes(backend) == [[0xB1, 93, 1], [0xB1, 93, 0]]


def test_track_level_parameter_sends_cc_95():
    control, backend = _control()
    control.set_param("Kit: Track Level", 108, track=3)
    assert _sent_bytes(backend) == [[0xB2, 95, 108]]


@pytest.mark.parametrize(
    "param_name",
    ["Kit: Track Mute (seq. mute)", "Kit: Track Solo (seq. mute)", "Kit: Track Level"],
)
def test_mute_solo_and_level_are_refused_on_fx_track(param_name):
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_param(param_name, 1, track=13)


# Triggers through the auto channel from the trigger map


def test_trigger_map_covers_all_12_sound_tracks_and_chromatic_range():
    triggers = TriggerMap.load(profile=load_profile(DEVICE_KEY))
    for track in range(1, 13):
        entry = triggers.find(f"Sound track {track}")
        assert entry.note_min == track - 1
        assert entry.note_max == track - 1
        assert entry.default == track - 1
    chromatic = triggers.find("Chromatic")
    assert chromatic.channel == "auto"
    assert (chromatic.note_min, chromatic.note_max) == (12, 59)


def test_trigger_notes_from_map_send_through_auto_channel():
    control, backend = _control()
    triggers = TriggerMap.load(profile=control.profile)
    auto_channel = control.connection.config.auto_channel
    for track in (1, 6, 12):
        note = triggers.find(f"Sound track {track}").note_min
        control.connection.send(messages.note_on(auto_channel, note, 110))
    assert _sent_bytes(backend) == [
        [0x9D, 0, 110],
        [0x9D, 5, 110],
        [0x9D, 11, 110],
    ]


# Chromatic notes on tracks


def test_chromatic_note_plays_and_releases_on_audio_track(monkeypatch):
    monkeypatch.setattr("trigwire.control.time.sleep", lambda _: None)
    control, backend = _control()
    control.play_note(60, track=6, velocity=95, duration=0.05)
    assert _sent_bytes(backend) == [[0x95, 60, 95], [0x85, 60, 0]]


def test_chromatic_note_is_refused_on_fx_track():
    control, _ = _control()
    with pytest.raises(ValueError):
        control.play_note(60, track=13)


# Machine-specific parameters


def test_set_machine_sends_cc_15_and_records_active_machine():
    control, backend = _control()
    control.set_machine(1, "BD Classic")
    assert _sent_bytes(backend) == [[0xB0, 15, 1]]
    assert control.state.machines[1] == "BD Classic"


def test_machine_specific_parameter_resolves_only_for_its_machine():
    control, backend = _control()
    control.set_machine(11, "CY Ride")
    control.set_param("Cymbal Type", 2, track=11)
    assert _sent_bytes(backend)[-1] == [0xBA, 20, 2]
    with pytest.raises(KeyError):
        control.set_param("Clap Rate", 80, track=11)

    control.set_machine(4, "CP Classic")
    control.set_param("Clap Rate", 80, track=4)
    assert _sent_bytes(backend)[-1] == [0xB3, 20, 80]
    with pytest.raises(KeyError):
        control.set_param("Cymbal Type", 2, track=4)


def test_shared_local_parameter_name_resolves_to_active_machine():
    control, backend = _control()
    control.set_machine(1, "BD Classic")
    control.set_param("Decay", 42, track=1)
    control.set_machine(2, "SD FM")
    control.set_param("Decay", 77, track=2)
    assert _sent_bytes(backend) == [
        [0xB0, 15, 1],
        [0xB0, 18, 42],
        [0xB1, 15, 14],
        [0xB1, 18, 77],
    ]
    assert control.get_state(1)["parameters"]["BD Classic: Decay"] == 42
    assert control.get_state(2)["parameters"]["SD FM: Decay"] == 77


def test_cc_only_sy_dual_vco_parameter_sends_expected_cc():
    control, backend = _control()
    control.set_machine(6, "SY Dual VCO")
    control.set_param("Osc Config", 10, track=6)
    assert _sent_bytes(backend) == [[0xB5, 15, 28], [0xB5, 21, 10]]


def test_machine_parameter_is_refused_on_fx_track():
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_param("BD Classic: Tune", 58, track=13)


def test_selecting_rs_hard_by_raw_value_sends_cc_15_value_4_and_resolves_rs_hard_ccs():
    control, backend = _control()
    control.set_param("Kit: Track Machine Type", 4, track=3)
    assert control.state.machines[3] == "RS Hard"
    control.set_param("Tick Level", 56, track=3)
    control.set_param("Noise Level", 12, track=3)
    assert _sent_bytes(backend) == [
        [0xB2, 15, 4],
        [0xB2, 20, 56],
        [0xB2, 21, 12],
    ]
    assert control.get_state(3)["parameters"]["RS Hard: Tick Level"] == 56
    assert control.get_state(3)["parameters"]["RS Hard: Noise Level"] == 12


# FX parameters only on the FX channel


FX_PARAMETERS = [
    ("Delay: Time", 24, [0xBC, 16, 24]),
    ("Reverb: Predelay", 12, [0xBC, 24, 12]),
    ("Distortion: Symmetry", 64, [0xBC, 71, 64]),
    ("Compressor: Ratio", 2, [0xBC, 82, 2]),
]


@pytest.mark.parametrize(("param_name", "value", "expected"), FX_PARAMETERS, ids=[p[0] for p in FX_PARAMETERS])
def test_fx_parameter_sends_only_on_fx_channel(param_name, value, expected):
    control, backend = _control()
    control.set_param(param_name, value, track=13)
    assert _sent_bytes(backend) == [expected]
    with pytest.raises(KeyError):
        control.set_param(param_name, value, track=1)
    with pytest.raises(KeyError):
        control.set_param(param_name, value, track=12)


@pytest.mark.parametrize(
    "param_name",
    [
        "Filter: Frequency",
        "Sample: Tune",
        "Amp: Volume",
        "LFO: Waveform",
        "Trig: Note",
        "Euclidean: On/Off",
        "Performance: Parameter 1",
    ],
)
def test_audio_track_parameter_is_refused_on_fx_track(param_name):
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_param(param_name, 1, track=13)


# Starter kit preset


def test_starter_kit_applies_cleanly_on_fake_backend():
    control, backend = _control()
    snapshot.apply(control, STARTER_KIT)
    expected_machines = {int(track): name for track, name in snapshot.load(STARTER_KIT)["machines"].items()}
    assert control.state.machines == expected_machines

    machine_param = control.connection.table.find("Kit: Track Machine Type")
    for machine_name in expected_machines.values():
        matching_values = [
            raw_value
            for raw_value, label in machine_param.value_labels.items()
            if label.casefold() == machine_name.casefold()
        ]
        assert len(matching_values) == 1

    sent_messages = backend.opened_output_port.messages
    machine_select_bytes = [
        msg.bytes() for msg in sent_messages if msg.type == "control_change" and msg.control == 15
    ]
    assert machine_select_bytes == [
        [0xB0, 15, 1],
        [0xB1, 15, 3],
        [0xB2, 15, 15],
        [0xB3, 15, 6],
        [0xB4, 15, 7],
        [0xB5, 15, 28],
        [0xB6, 15, 8],
        [0xB7, 15, 8],
        [0xB8, 15, 9],
        [0xB9, 15, 10],
        [0xBA, 15, 25],
        [0xBB, 15, 12],
    ]

    track_3_synth_bytes = [
        msg.bytes()
        for msg in sent_messages
        if msg.type == "control_change" and msg.channel == 2 and 16 <= msg.control <= 23
    ]
    assert track_3_synth_bytes == [
        [0xB2, 17, 96],
        [0xB2, 21, 24],
        [0xB2, 22, 58],
        [0xB2, 23, 0],
        [0xB2, 18, 34],
        [0xB2, 16, 96],
    ]

    channels_used = {msg.channel + 1 for msg in sent_messages if msg.type == "control_change"}
    assert channels_used == set(range(1, 14))


def test_starter_kit_round_trips_through_snapshot(tmp_path):
    control, _ = _control()
    snapshot.apply(control, STARTER_KIT)
    saved_path = tmp_path / "round_trip.yaml"
    snapshot.save(control, saved_path)
    restored, _ = _control()
    snapshot.apply(restored, saved_path)
    assert restored.get_state() == control.get_state()


# CLI integration


def test_cli_find_params_returns_analog_rytm_mk2_parameters(capsys):
    compressor_params = _cli_json(capsys, "--device", DEVICE_KEY, "find_params", "compressor")
    compressor_names = {item["name"] for item in compressor_params}
    assert "Compressor: Threshold" in compressor_names
    assert "Compressor: Sidechain EQ" in compressor_names

    sample_params = _cli_json(capsys, "--device", DEVICE_KEY, "find_params", "sample")
    sample_names = {item["name"] for item in sample_params}
    assert "Sample: Bit Reduction" in sample_names
    assert "Sample: Slot" in sample_names


def test_cli_list_devices_and_status_report_analog_rytm_mk2(capsys):
    devices = {item["key"]: item for item in _cli_json(capsys, "list_devices")}
    assert DEVICE_KEY in devices
    assert devices[DEVICE_KEY]["hardware_status"] == "untested"
    assert devices[DEVICE_KEY]["os_version"] is None

    status = _cli_json(capsys, "--device", DEVICE_KEY, "status")
    assert status["profile"] == {"key": DEVICE_KEY, "name": "Analog Rytm MKII"}
    assert status["port_match"] == PORT_MATCH
    assert status["parameter_count"] == 327


def test_analog_rytm_mk2_files_contain_no_em_dashes():
    for path in (PROFILE_PATH, STARTER_KIT, DOCS_PATH):
        assert "\N{EM DASH}" not in path.read_text(encoding="utf-8")

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("analog_rytm_mk2")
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
