"""Input validation and edge cases for SyntaktControl, using fake MIDI ports only."""
import math

import mido
import pytest

from trigwire import control as control_module
from trigwire.config import DeviceConfig
from trigwire.control import SyntaktControl
from trigwire.device import SyntaktConnection
from tests.fakes import FakeBackend


def make(config=None, input_messages=()):
    backend = FakeBackend(input_messages=input_messages)
    ctl = SyntaktControl(SyntaktConnection(backend, config))
    return ctl, backend.opened_output_port.messages


def make_without_input():
    backend = FakeBackend(inputs=())
    return SyntaktControl(SyntaktConnection(backend))


def no_sleep(monkeypatch):
    monkeypatch.setattr(control_module.time, "sleep", lambda seconds: None)


# set_param: addresses


@pytest.mark.parametrize("address", [True, False])
def test_set_param_rejects_bool_address(address):
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.set_param(address, 1, 1)
    assert sent == []


@pytest.mark.parametrize("address", [15.0, None, (1,), (1, 2, 3), ("a", "b"), (True, 5), (1, 2.0), {"cc": 15}])
def test_set_param_rejects_malformed_address(address):
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.set_param(address, 1, 1)
    assert sent == []


def test_set_param_nrpn_tuple_on_fx_track_resolves_fx_parameter():
    ctl, _ = make()
    ctl.set_param((2, 3), 300, 13)
    assert ctl.state.fx_values == {"Delay: Feedback": 300}


def test_set_param_nrpn_list_is_accepted_as_address():
    ctl, _ = make()
    ctl.set_param([2, 3], 300, 13)
    assert ctl.state.fx_values == {"Delay: Feedback": 300}


def test_set_param_nrpn_address_uses_track_machine():
    ctl, _ = make()
    ctl.state.machines[1] = "BD Modern"
    ctl.set_param((1, 5), 100, 1)
    assert ctl.state.values[1] == {"BD Modern: Square Modulation": 100}


def test_set_param_fx_only_nrpn_address_is_rejected_on_track():
    ctl, sent = make()
    with pytest.raises(KeyError):
        ctl.set_param((2, 3), 300, 1)
    assert sent == []


def test_set_param_track_only_cc_is_rejected_on_fx_track():
    ctl, sent = make()
    with pytest.raises(KeyError):
        ctl.set_param(95, 64, 13)
    assert sent == []


def test_set_param_unknown_cc_is_rejected():
    ctl, _ = make()
    with pytest.raises(KeyError):
        ctl.set_param(127, 1, 1)


def test_set_param_fx_name_is_rejected_on_track():
    ctl, _ = make()
    with pytest.raises(KeyError):
        ctl.set_param("AFX Synth: Drive", 70, 1)


def test_set_param_track_name_is_rejected_on_fx_track():
    ctl, _ = make()
    with pytest.raises(KeyError):
        ctl.set_param("Track: Level", 70, 13)


def test_set_param_accepts_parameter_object():
    ctl, _ = make()
    level = ctl.connection.table.find("Track: Level")
    ctl.set_param(level, 90, 3)
    assert ctl.state.values[3] == {"Track: Level": 90}


# set_param: tracks


@pytest.mark.parametrize("track", [0, 14, -1, True, 1.0, "1", None])
def test_set_param_rejects_invalid_track(track):
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.set_param("Track: Level", 90, track)
    assert sent == []


def test_set_param_fx_track_never_records_a_machine():
    ctl, _ = make()
    ctl.set_param(15, 8, 13)
    assert ctl.state.machines == {}


# set_param: values


def test_set_param_raw_value_is_sent_unchanged():
    ctl, _ = make()
    ctl.set_param("BD Modern: Tune", 8192, 1, raw=True)
    assert ctl.state.values[1]["BD Modern: Tune"] == 8192


def test_set_param_knob_scale_converts_fine_parameter():
    ctl, _ = make()
    ctl.set_param("BD Modern: Tune", 64, 1, raw=False)
    assert ctl.state.values[1]["BD Modern: Tune"] == 8192


def test_set_param_knob_scale_accepts_fraction_on_fine_parameter():
    ctl, _ = make()
    ctl.set_param("BD Modern: Tune", 64.5, 1, raw=False)
    assert ctl.state.values[1]["BD Modern: Tune"] == 8256


def test_set_param_knob_scale_rejects_fraction_on_coarse_parameter():
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.set_param("Track: Level", 64.5, 1, raw=False)
    assert sent == []


def test_set_param_raw_rejects_float_value():
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.set_param("Track: Level", 64.0, 1, raw=True)
    assert sent == []


def test_set_param_label_is_case_insensitive():
    ctl, _ = make()
    ctl.set_param("Track: Machine Type", "bd hard", 4)
    assert ctl.state.machines[4] == "BD Hard"


def test_set_param_unknown_label_is_rejected():
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.set_param("Track: Machine Type", "No Such Machine", 4)
    assert sent == []


def test_set_param_explicit_machine_overrides_state_machine():
    ctl, _ = make()
    ctl.state.machines[1] = "BD Hard"
    ctl.set_param("Tune", 8192, 1, machine="BD Modern")
    assert ctl.state.values[1] == {"BD Modern: Tune": 8192}


# Custom channel mappings


def test_set_param_uses_configured_track_channel():
    config = DeviceConfig(track_channels=(4, 7, 1, 2, 3, 5, 6, 8, 9, 10, 11, 12), fx_channel=16)
    ctl, sent = make(config)
    ctl.set_param("Track: Level", 90, 2)
    assert (sent[0].channel, sent[0].control, sent[0].value) == (6, 95, 90)


def test_set_param_uses_configured_fx_channel():
    config = DeviceConfig(fx_channel=16)
    ctl, sent = make(config)
    ctl.set_param("AFX Synth: Drive", 70, 13)
    assert {message.channel for message in sent} == {15}


def test_play_note_uses_configured_track_channel():
    config = DeviceConfig(track_channels=(4, 7, 1, 2, 3, 5, 6, 8, 9, 10, 11, 12))
    ctl, sent = make(config)
    ctl.play_note(60, track=2, duration=0)
    assert sent[0].channel == 6


# Notes and triggers


@pytest.mark.parametrize("duration", [-0.1, math.nan, math.inf, -math.inf, True, "0.1", None])
def test_play_note_rejects_invalid_duration(duration):
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.play_note(60, duration=duration)
    assert sent == []


@pytest.mark.parametrize("track", [0, 13, True, "1"])
def test_play_note_rejects_invalid_track(track):
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.play_note(60, track=track, duration=0)
    assert sent == []


def test_play_note_zero_duration_sends_only_note_on():
    ctl, sent = make()
    ctl.play_note(60, duration=0)
    assert [message.type for message in sent] == ["note_on"]


def test_play_note_with_duration_sends_note_off(monkeypatch):
    no_sleep(monkeypatch)
    ctl, sent = make()
    ctl.play_note(60, duration=0.5)
    assert [(message.type, message.note) for message in sent] == [("note_on", 60), ("note_off", 60)]


def test_play_note_sends_note_off_when_sleep_is_interrupted(monkeypatch):
    def interrupted_sleep(seconds):
        raise KeyboardInterrupt
    monkeypatch.setattr(control_module.time, "sleep", interrupted_sleep)
    ctl, sent = make()
    with pytest.raises(KeyboardInterrupt):
        ctl.play_note(60, duration=0.5)
    assert [message.type for message in sent] == ["note_on", "note_off"]


@pytest.mark.parametrize("track", [0, 13, True])
def test_trigger_rejects_invalid_track(track):
    ctl, sent = make()
    with pytest.raises(ValueError):
        ctl.trigger(track)
    assert sent == []


def test_trigger_uses_default_velocity():
    ctl, sent = make()
    ctl.trigger(1)
    assert sent[0].velocity == ctl.connection.config.default_velocity


# Panic


def test_panic_sends_all_notes_off_once_per_distinct_channel():
    config = DeviceConfig(fx_channel=13, auto_channel=13)
    ctl, sent = make(config)
    ctl.panic()
    assert [message.channel + 1 for message in sent] == list(range(1, 14))


def test_panic_keeps_configured_channel_order():
    config = DeviceConfig(track_channels=(12, *range(1, 12)), fx_channel=16, auto_channel=12)
    ctl, sent = make(config)
    ctl.panic()
    assert [message.channel + 1 for message in sent] == [12, *range(1, 12), 16]


# Listen


@pytest.mark.parametrize("duration", [-1, math.nan, math.inf, True, None, "1"])
def test_listen_rejects_invalid_duration(duration):
    ctl, _ = make()
    with pytest.raises(ValueError):
        ctl.listen(duration)


def test_listen_requires_open_input():
    ctl = make_without_input()
    with pytest.raises(RuntimeError):
        ctl.listen(0)


def test_listen_ignores_messages_on_unmapped_channels():
    incoming = [mido.Message("control_change", channel=15, control=95, value=64)]
    ctl, _ = make(input_messages=incoming)
    assert ctl.listen(0) == []


def test_listen_uses_configured_channels():
    incoming = [mido.Message("control_change", channel=6, control=95, value=64)]
    config = DeviceConfig(track_channels=(4, 7, 1, 2, 3, 5, 6, 8, 9, 10, 11, 12))
    ctl, _ = make(config, incoming)
    assert ctl.listen(0) == [{"track": 2, "parameter": "Track: Level", "value": 64}]


# State queries


@pytest.mark.parametrize("track", [0, 14, True, "1"])
def test_get_state_rejects_invalid_track(track):
    ctl, _ = make()
    with pytest.raises(ValueError):
        ctl.get_state(track)
