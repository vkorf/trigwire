"""Device-specific tests for the Elektron Model:Cycles profile, using only the fake MIDI backend."""
import json
from pathlib import Path

import mido
import pytest

from trigwire import snapshot
from trigwire.cli import main as cli_main
from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import ElektronConnection
from trigwire.devices import load_profile
from trigwire.params import ParameterTable
from trigwire.pattern import Pattern
from trigwire.player import PatternPlayer
from trigwire.rpc import ElektronRPC, identify
from trigwire.sysex import IDENTITY_REQUEST, frame_bytes, message_from_frame
from tests.fakes import FakeBackend

DEVICE_KEY = "model_cycles"
PORT_NAME = "Elektron Model:Cycles"
REPO_ROOT = Path(__file__).resolve().parents[2]
STARTER_KIT = REPO_ROOT / "presets" / "kits" / "model_cycles" / "starter.yaml"
NRPN_CONTROLLERS = {99, 98, 6, 38}
UNIVERSAL_IDENTITY_REPLY = bytes((0xF0, 0x7E, 0x7F, 0x06, 0x02, 0x00, 0x20, 0x3C, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0xF7))


class _PollSequenceInput:
    """Fake MIDI input yielding one canned message list per poll."""

    def __init__(self, batches):
        self._batches = list(batches)
        self.closed = False

    def iter_pending(self):
        return iter(self._batches.pop(0) if self._batches else ())

    def close(self):
        self.closed = True


def _backend(input_messages=()) -> FakeBackend:
    return FakeBackend(
        inputs=(f"{PORT_NAME} IN",),
        outputs=(f"{PORT_NAME} OUT",),
        input_messages=input_messages,
    )


def _control(backend: FakeBackend | None = None) -> tuple[SyntaktControl, FakeBackend]:
    midi_backend = backend or _backend()
    connection = ElektronConnection(midi_backend, DeviceConfig(device=DEVICE_KEY))
    return SyntaktControl(connection), midi_backend


def _sent_bytes(backend: FakeBackend) -> list[list[int]]:
    return [message.bytes() for message in backend.opened_output_port.messages]


def _cli(capsys, *argv: str) -> object:
    assert cli_main([*argv, "--json"], backend=_backend()) == 0
    return json.loads(capsys.readouterr().out)


# Profile metadata and table properties


def test_profile_is_untested_without_overbridge_or_trigger_table():
    profile = load_profile(DEVICE_KEY)
    assert profile.name == "Model:Cycles"
    assert profile.port_match == PORT_NAME
    assert profile.hardware_status.status == "untested"
    assert profile.hardware_status.os_version is None
    assert profile.overbridge_plugin is None
    assert profile.trigger_table is None


def test_profile_defines_six_audio_tracks_and_fx_track_seven():
    profile = load_profile(DEVICE_KEY)
    assert profile.note_tracks == (1, 2, 3, 4, 5, 6)
    assert profile.fx_track == 7
    assert profile.fx_channel == 7
    assert profile.auto_channel == 10
    assert profile.program_change_channel == 10


def test_all_parameters_are_cc_only_without_nrpn():
    table = ParameterTable.load(profile=load_profile(DEVICE_KEY))
    assert len(table.parameters) == 30
    assert all(param.cc is not None and param.nrpn is None for param in table.parameters)


# Named parameters across all four CSV sections


@pytest.mark.parametrize(
    ("name", "track", "value", "expected_bytes"),
    [
        ("Color", 1, 64, [[0xB0, 16, 64]]),
        ("Track: Decay Time", 2, 80, [[0xB1, 80, 80]]),
        ("Punch", 3, 127, [[0xB2, 66, 127]]),
        ("Playback: Gate", 4, 127, [[0xB3, 67, 127]]),
        ("LFO: Speed", 5, 90, [[0xB4, 102, 90]]),
        ("LFO: Depth", 6, 72, [[0xB5, 109, 72]]),
        ("Delay Time", 7, 48, [[0xB6, 85, 48]]),
        ("FX Parameters: Reverb Size", 7, 100, [[0xB6, 87, 100]]),
    ],
)
def test_named_parameter_resolves_and_emits_cc_bytes(name, track, value, expected_bytes):
    control, backend = _control()
    control.set_param(name, value, track=track)
    assert _sent_bytes(backend) == expected_bytes


# Mute, solo, and level


def test_set_mute_emits_cc_94_on_track_channel():
    control, backend = _control()
    control.set_mute(2, True)
    assert _sent_bytes(backend) == [[0xB1, 94, 1]]


def test_set_solo_is_refused_because_csv_has_no_solo_parameter():
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_solo(1, True)


def test_track_level_parameter_emits_cc_95_on_track_channel():
    control, backend = _control()
    control.set_param("Track Level", 100, track=4)
    assert _sent_bytes(backend) == [[0xB3, 95, 100]]


def test_set_level_shortcut_is_refused_because_csv_names_cc_95_track_level():
    control, _ = _control()
    with pytest.raises(KeyError):
        control.set_level(1, 100)


# Machine selection (CC 70 without CSV value labels or machine-specific sections)


def test_machine_selection_emits_raw_cc_70_and_csv_defines_no_machine_labels():
    table = ParameterTable.load(profile=load_profile(DEVICE_KEY))
    assert table.machines() == []
    control, backend = _control()
    control.set_param("Machine Selection", 3, track=4)
    assert _sent_bytes(backend) == [[0xB3, 70, 3]]


def test_set_machine_by_name_is_refused_without_csv_value_labels():
    control, _ = _control()
    with pytest.raises(ValueError, match="unknown value label"):
        control.set_machine(1, "Kick")


# FX context and track-kind isolation


@pytest.mark.parametrize("fx_param", ["Delay Time", "Delay Feedback", "Reverb Size", "Reverb Tone"])
def test_fx_parameters_are_refused_on_audio_tracks(fx_param):
    control, _ = _control()
    with pytest.raises(KeyError, match="not available on track 1"):
        control.set_param(fx_param, 64, track=1)


@pytest.mark.parametrize("track_param", ["Color", "Punch", "LFO: Speed"])
def test_audio_track_parameters_are_refused_on_fx_track(track_param):
    control, _ = _control()
    with pytest.raises(KeyError, match="not available on FX track"):
        control.set_param(track_param, 64, track=7)


def test_incoming_feedback_routes_fx_cc_only_on_fx_channel():
    control, _ = _control()
    config = control.connection.config
    table = control.connection.table
    fx_on_audio = mido.Message("control_change", channel=0, control=85, value=40)
    fx_on_fx = mido.Message("control_change", channel=6, control=85, value=48)
    track_on_audio = mido.Message("control_change", channel=0, control=16, value=64)

    assert control.state.receive(fx_on_audio, table, config.track_channels, config.fx_channel) == []
    assert control.state.receive(fx_on_fx, table, config.track_channels, config.fx_channel) == [(7, "Delay Time", 48)]
    assert control.state.receive(track_on_audio, table, config.track_channels, config.fx_channel) == [(1, "Color", 64)]


# Triggers (absent from device profile)


def test_trigger_is_refused_without_a_trigger_table():
    control, _ = _control()
    with pytest.raises(KeyError, match="trigger not found"):
        control.trigger(1)


def test_pattern_hit_without_note_is_refused_without_a_trigger_table():
    control, _ = _control()
    pattern = Pattern.from_dict(
        {"name": "Triggerless", "length": 4, "hits": [{"step": 0, "track": 1}]},
        control.profile,
    )
    with pytest.raises(KeyError, match="trigger not found"):
        PatternPlayer(control.connection).play(pattern, sleep=lambda _: None)


# Chromatic notes on all six audio tracks


@pytest.mark.parametrize("track", [1, 2, 3, 4, 5, 6])
def test_chromatic_note_plays_on_each_of_the_six_tracks(track):
    control, backend = _control()
    control.play_note(60 + track, track=track, velocity=96, duration=0)
    assert _sent_bytes(backend) == [[0x90 + track - 1, 60 + track, 96]]


def test_chromatic_note_is_refused_on_fx_track():
    control, _ = _control()
    with pytest.raises(ValueError, match="1-6"):
        control.play_note(60, track=7, duration=0)


# Identify fallback (no Elektron RPC)


def test_identify_falls_back_to_universal_identity_request_when_rpc_is_unanswered():
    control, backend = _control()
    client = ElektronRPC(
        control.connection.input,
        control.connection.output,
        timeout=0.0,
        monotonic=lambda: 0.0,
        sleep=lambda _: None,
    )
    result = identify(client)
    assert result["protocol"] == "universal-identity"
    assert result["fallback"] is True
    assert result["request"] == IDENTITY_REQUEST.hex()
    assert frame_bytes(backend.opened_output_port.messages[-1]) == IDENTITY_REQUEST


def test_identify_fallback_captures_universal_identity_reply():
    control, _ = _control()
    reply_input = _PollSequenceInput([[], [message_from_frame(UNIVERSAL_IDENTITY_REPLY)]])
    client = ElektronRPC(
        reply_input,
        control.connection.output,
        timeout=0.0,
        monotonic=lambda: 0.0,
        sleep=lambda _: None,
    )
    result = identify(client)
    assert result["protocol"] == "universal-identity"
    assert result["fallback"] is True
    assert result["status"] == "identity"
    assert result["replies"] == [UNIVERSAL_IDENTITY_REPLY.hex()]


# Searching parameters (library and CLI)


def test_parameter_search_finds_model_cycles_parameters():
    table = ParameterTable.load(profile=load_profile(DEVICE_KEY))
    names = {param.name for param in table.search("Delay")}
    assert names == {"Delay Send", "Delay Time", "Delay Feedback"}


def test_cli_find_params_for_model_cycles_returns_device_parameters(capsys):
    results = _cli(capsys, "--device", DEVICE_KEY, "find_params", "Color")
    assert [(item["section"], item["name"], item["cc"]) for item in results] == [("Track", "Color", 16)]


def test_cli_list_devices_reports_model_cycles_as_untested(capsys):
    devices = {item["key"]: item for item in _cli(capsys, "list_devices")}
    assert devices[DEVICE_KEY]["name"] == "Model:Cycles"
    assert devices[DEVICE_KEY]["hardware_status"] == "untested"
    assert devices[DEVICE_KEY]["os_version"] is None


# Starter kit


def test_starter_kit_applies_cleanly_on_fake_backend():
    control, backend = _control()
    snapshot.apply(control, STARTER_KIT)

    sent = backend.opened_output_port.messages
    assert sent
    assert all(message.type == "control_change" for message in sent)
    assert not any(message.control in NRPN_CONTROLLERS for message in sent)

    state = control.get_state()
    assert sorted(state["tracks"]) == [1, 2, 3, 4, 5, 6]
    assert [state["tracks"][track]["Machine Selection"] for track in range(1, 7)] == [0, 1, 2, 3, 4, 5]
    assert state["fx"] == {
        "Delay Time": 48,
        "Delay Feedback": 58,
        "Reverb Size": 82,
        "Reverb Tone": 56,
    }

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("model_cycles")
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
