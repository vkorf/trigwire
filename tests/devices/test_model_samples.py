"""Device tests for the Elektron Model:Samples profile, controls, CLI and starter kit."""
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
from trigwire.rpc import ElektronRPC, identify
from trigwire.sysex import IDENTITY_REQUEST, frame_bytes
from tests.fakes import FakeBackend
from tests.test_rpc_helpers import ManualClock, PollByPollInput, sysex_message

DEVICE_KEY = "model_samples"
PORT_NAME = "Elektron Model:Samples"
FX_TRACK = 7
AUTO_CHANNEL = 10
STARTER_KIT = Path(__file__).parents[2] / "presets" / "kits" / "model_samples" / "starter.yaml"
IDENTITY_REPLY = bytes.fromhex("f0 7e 00 06 02 00 20 3c 0d 00 00 00 01 00 00 00 f7")

AUDIO_SECTION_CASES = [
    ("Track: Pan", 1, 10, 64),
    ("Sample: Pitch", 2, 16, 72),
    ("Filter: Cutoff", 3, 74, 80),
    ("Amp: Delay send", 4, 12, 40),
    ("Sequencer: Chance", 5, 14, 100),
    ("Playback: Reverse", 6, 18, 127),
    ("LFO: Depth", 1, 109, 96),
]

FX_PARAMETER_CASES = [
    ("Effects: Delay time", 85, 48),
    ("Effects: Delay feedback", 86, 56),
    ("Effects: Reverb size", 87, 76),
    ("Effects: Reverb tone", 88, 68),
]


def _backend(input_messages=()) -> FakeBackend:
    return FakeBackend(
        inputs=(f"{PORT_NAME} IN",),
        outputs=(f"{PORT_NAME} OUT",),
        input_messages=input_messages,
    )


def _control(backend: FakeBackend | None = None) -> tuple[SyntaktControl, FakeBackend]:
    fake = backend or _backend()
    connection = ElektronConnection(fake, DeviceConfig(device=DEVICE_KEY))
    return SyntaktControl(connection), fake


def _cli(capsys, *argv: str, backend: FakeBackend | None = None):
    assert main(["--device", DEVICE_KEY, *argv, "--json"], backend=backend or _backend()) == 0
    return json.loads(capsys.readouterr().out)


def _cc_bytes(channel: int, cc: int, value: int) -> list[int]:
    return [0xB0 + channel - 1, cc, value]


# Profile metadata


def test_profile_marks_model_samples_as_untested():
    profile = load_profile(DEVICE_KEY)
    assert (profile.hardware_status.status, profile.hardware_status.os_version) == ("untested", None)


def test_profile_has_no_overbridge_plugin_or_machine_parameter():
    profile = load_profile(DEVICE_KEY)
    assert (profile.overbridge_plugin, profile.machine_parameter) == (None, None)


def test_profile_defines_six_audio_tracks_and_fx_track():
    profile = load_profile(DEVICE_KEY)
    assert profile.note_tracks == (1, 2, 3, 4, 5, 6)
    assert profile.fx_track == FX_TRACK
    assert (profile.fx_channel, profile.auto_channel, profile.program_change_channel) == (7, AUTO_CHANNEL, 10)


def test_parameter_table_has_no_nrpn_and_no_machines():
    table = ParameterTable.load(profile=load_profile(DEVICE_KEY))
    assert all(parameter.nrpn is None and parameter.cc is not None for parameter in table.parameters)
    assert table.machines() == []


# Named parameters per CSV section (CC only, no NRPN)


@pytest.mark.parametrize(("name", "track", "cc", "value"), AUDIO_SECTION_CASES)
def test_audio_section_parameter_emits_expected_cc_bytes(name, track, cc, value):
    control, backend = _control()
    control.set_param(name, value, track)
    sent = [message.bytes() for message in backend.opened_output_port.messages]
    assert sent == [_cc_bytes(track, cc, value)]


@pytest.mark.parametrize(("name", "cc", "value"), FX_PARAMETER_CASES)
def test_fx_parameter_emits_expected_cc_bytes_on_fx_channel(name, cc, value):
    control, backend = _control()
    control.set_param(name, value, FX_TRACK)
    sent = [message.bytes() for message in backend.opened_output_port.messages]
    assert sent == [_cc_bytes(7, cc, value)]


# Context scoping for FX vs audio tracks and machines


@pytest.mark.parametrize("name", [case[0] for case in FX_PARAMETER_CASES])
def test_fx_parameter_is_refused_on_audio_tracks(name):
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_param(name, 64, track=1)


def test_audio_parameter_is_refused_on_fx_track():
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_param("Filter: Cutoff", 64, track=FX_TRACK)


def test_set_machine_is_refused_because_model_samples_has_no_machines():
    control, _ = _control()
    with pytest.raises(ValueError, match="no machine parameter"):
        control.set_machine(1, "BD Hard")


# Mute, solo and track level


def test_set_mute_sends_cc_94_on_audio_track():
    control, backend = _control()
    control.set_mute(2, True)
    sent = [message.bytes() for message in backend.opened_output_port.messages]
    assert sent == [_cc_bytes(2, 94, 1)]


def test_set_solo_is_refused_because_solo_is_absent_from_csv():
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_solo(1, True)


def test_track_level_parameter_sends_cc_95_on_audio_track():
    control, backend = _control()
    control.set_param("Track: Track level", 105, track=3)
    sent = [message.bytes() for message in backend.opened_output_port.messages]
    assert sent == [_cc_bytes(3, 95, 105)]


def test_set_level_raises_key_error_for_csv_track_level_name_mismatch():
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_level(3, 105)


# Triggers through the auto channel


@pytest.mark.parametrize(("track", "expected_note"), [(1, 0), (2, 1), (3, 2), (4, 3), (5, 4), (6, 5)])
def test_trigger_fires_on_auto_channel_with_trigger_table_note(track, expected_note):
    control, backend = _control()
    control.trigger(track, velocity=110)
    messages = backend.opened_output_port.messages
    assert len(messages) == 1
    assert (messages[0].type, messages[0].channel, messages[0].note, messages[0].velocity) == (
        "note_on", AUTO_CHANNEL - 1, expected_note, 110,
    )


def test_trigger_refuses_fx_track():
    control, _ = _control()
    with pytest.raises(ValueError):
        control.trigger(FX_TRACK)


# Chromatic notes on tracks 1-6


@pytest.mark.parametrize("track", [1, 2, 3, 4, 5, 6])
def test_play_note_sends_chromatic_note_on_track_channel(track):
    control, backend = _control()
    control.play_note(36, track=track, velocity=96, duration=0)
    messages = backend.opened_output_port.messages
    assert len(messages) == 1
    assert (messages[0].type, messages[0].channel, messages[0].note, messages[0].velocity) == (
        "note_on", track - 1, 36, 96,
    )


def test_play_note_releases_note_when_duration_is_nonzero(monkeypatch):
    monkeypatch.setattr("trigwire.control.time.sleep", lambda _: None)
    control, backend = _control()
    control.play_note(48, track=4, velocity=90, duration=0.05)
    summary = [(message.type, message.channel, message.note) for message in backend.opened_output_port.messages]
    assert summary == [("note_on", 3, 48), ("note_off", 3, 48)]


def test_play_note_refuses_fx_track():
    control, _ = _control()
    with pytest.raises(ValueError):
        control.play_note(36, track=FX_TRACK, duration=0)


# Identify fallback (no Elektron RPC)


def test_identify_falls_back_to_universal_identity_request_when_rpc_is_silent():
    clock = ManualClock()
    backend = _backend()
    connection = ElektronConnection(backend, DeviceConfig(device=DEVICE_KEY))
    input_port = PollByPollInput([[], [sysex_message(IDENTITY_REPLY)]])
    client = ElektronRPC(input_port, connection.output, timeout=0, monotonic=clock.now, sleep=clock.sleep)

    result = identify(client, connection.output)

    assert result["protocol"] == "universal-identity"
    assert result["fallback"] is True
    assert result["status"] == "identity"
    assert result["replies"] == [IDENTITY_REPLY.hex()]
    assert frame_bytes(backend.opened_output_port.messages[-1]) == IDENTITY_REQUEST


def test_cli_identify_reports_universal_identity_fallback_for_model_samples(capsys, monkeypatch):
    def fast_rpc(input_port, output_port):
        clock = ManualClock()
        return ElektronRPC(input_port, output_port, timeout=0, monotonic=clock.now, sleep=clock.sleep)

    monkeypatch.setattr("trigwire.cli.ElektronRPC", fast_rpc)
    backend = _backend()
    result = _cli(capsys, "identify", backend=backend)

    assert result["profile"] == {"key": DEVICE_KEY, "name": "Model:Samples"}
    assert result["protocol"] == "universal-identity"
    assert result["fallback"] is True
    assert frame_bytes(backend.opened_output_port.messages[-1]) == IDENTITY_REQUEST


# Parameter search (table and CLI)


def test_cli_find_params_returns_model_samples_parameters(capsys):
    results = _cli(capsys, "find_params", "cutoff")
    assert [(entry["section"], entry["name"], entry["cc"]) for entry in results] == [("Filter", "Cutoff", 74)]


def test_cli_find_params_delay_returns_send_and_effects_parameters(capsys):
    results = _cli(capsys, "find_params", "delay")
    names = {(entry["section"], entry["name"], entry["cc"]) for entry in results}
    assert names == {
        ("Amp", "Delay send", 12),
        ("Effects", "Delay time", 85),
        ("Effects", "Delay feedback", 86),
    }


# Starter kit preset


def test_starter_kit_applies_cleanly_on_fake_backend():
    control, backend = _control()
    snapshot.apply(control, STARTER_KIT)

    messages = backend.opened_output_port.messages
    assert messages
    assert all(message.type == "control_change" for message in messages)
    assert all(message.control not in (98, 99) for message in messages)

    state = control.get_state()
    assert sorted(state["tracks"]) == [1, 2, 3, 4, 5, 6]
    assert state["machines"] == {}
    assert state["fx"] == {
        "Delay time": 48,
        "Delay feedback": 56,
        "Reverb size": 76,
        "Reverb tone": 68,
    }


def test_starter_kit_has_no_em_dashes():
    assert "\N{EM DASH}" not in STARTER_KIT.read_text(encoding="utf-8")

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("model_samples")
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
