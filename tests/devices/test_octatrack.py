"""Octatrack profile lookup stays within the public MIDI table contexts."""

from trigwire.devices import load_profile
from trigwire.params import ParameterTable
from tests.fakes import FakeBackend
from trigwire.config import DeviceConfig
from trigwire.device import ElektronConnection
from trigwire.control import SyntaktControl
from trigwire import snapshot
from pathlib import Path


def test_octatrack_has_eight_audio_and_eight_midi_tracks():
    profile = load_profile("octatrack")
    assert [track.kind for track in profile.tracks] == ["audio"] * 8 + ["midi"] * 8
    assert profile.auto_channel is None
    assert profile.hardware_status.status == "untested"


def test_octatrack_audio_parameter_sends_its_table_cc():
    profile = load_profile("octatrack")
    table = ParameterTable.load(profile=profile)
    backend = FakeBackend(inputs=("Elektron Octatrack IN",), outputs=("Elektron Octatrack OUT",))
    connection = ElektronConnection(backend, DeviceConfig(device="octatrack"), table)
    control = SyntaktControl(connection)

    control.set_param("Playback: Pitch", 73, track=1)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [[0xB0, 16, 73]]


def test_octatrack_midi_track_parameter_resolves_in_midi_context():
    profile = load_profile("octatrack")
    table = ParameterTable.load(profile=profile)

    backend = FakeBackend(inputs=("Elektron Octatrack IN",), outputs=("Elektron Octatrack OUT",))
    connection = ElektronConnection(backend, DeviceConfig(device="octatrack"), table)
    control = SyntaktControl(connection)
    control.set_param("MIDI: MIDI Track 1 Mute", 1, track=9)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [[0xB8, 112, 1]]


def test_octatrack_starter_snapshot_applies_to_fake_backend():
    profile = load_profile("octatrack")
    table = ParameterTable.load(profile=profile)
    backend = FakeBackend(inputs=("Elektron Octatrack IN",), outputs=("Elektron Octatrack OUT",))
    control = SyntaktControl(ElektronConnection(backend, DeviceConfig(device="octatrack"), table))

    snapshot.apply(control, Path("presets/kits/octatrack/starter.yaml"))

    assert backend.opened_output_port.messages

def test_every_csv_section_is_reachable_from_a_profile_track_or_global_context():
    profile = load_profile("octatrack")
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
