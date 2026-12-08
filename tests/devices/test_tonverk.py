"""Tonverk partial profile: audio tracks 1-8 with their table parameters."""

from pathlib import Path

from tests.fakes import FakeBackend
from trigwire import snapshot
from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import ElektronConnection
from trigwire.devices import load_profile
from trigwire.params import ParameterTable


def _control() -> tuple[SyntaktControl, FakeBackend]:
    table = ParameterTable.load(profile=load_profile("tonverk"))
    backend = FakeBackend(inputs=("Elektron Tonverk IN",), outputs=("Elektron Tonverk OUT",))
    return SyntaktControl(ElektronConnection(backend, DeviceConfig(device="tonverk"), table)), backend


def test_tonverk_has_eight_untested_audio_tracks():
    profile = load_profile("tonverk")
    assert [track.kind for track in profile.tracks] == ["audio"] * 8
    assert profile.hardware_status.status == "untested"


def test_tonverk_filter_parameter_sends_its_table_cc_on_the_track_channel():
    control, backend = _control()

    control.set_param("Filter: Parameter A", 90, track=3)

    assert [message.bytes() for message in backend.opened_output_port.messages] == [[0xB2, 70, 90]]


def test_tonverk_starter_kit_applies_to_fake_backend():
    control, backend = _control()

    snapshot.apply(control, Path("presets/kits/tonverk/starter.yaml"))

    assert backend.opened_output_port.messages
