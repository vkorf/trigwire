import mido
import pytest

from trigwire.control import SyntaktControl
from trigwire.device import SyntaktConnection
from tests.fakes import FakeBackend


def make(input_messages=()):
    backend = FakeBackend(input_messages=input_messages)
    return SyntaktControl(SyntaktConnection(backend)), backend


def test_set_param_machine_aware_and_track_controls():
    ctl, backend = make()
    ctl.set_param("Tune", 8192, 2, machine="BD Modern")
    assert ctl.state.values[2]["BD Modern: Tune"] == 8192
    ctl.set_machine(2, "BD Hard")
    ctl.set_param("BD Hard: Tune", 8192, 2)
    assert ctl.state.machines[2] == "BD Hard"
    assert ctl.state.values[2]["BD Hard: Tune"] == 8192
    ctl.set_mute(2)
    ctl.set_solo(2)
    ctl.set_level(2, 95)
    assert ctl.get_state(2)["parameters"]["Track: Level"] == 95
    assert len(backend.opened_output_port.messages) > 0


def test_set_param_address_uses_track_or_fx_context():
    ctl, backend = make()
    ctl.set_param(15, 70, 13)
    assert ctl.state.fx_values["AFX Synth: Drive"] == 70
    ctl.set_param(15, 8, 2)
    assert ctl.state.values[2]["Track: Machine Type"] == 8
    assert ctl.state.machines[2] == "BD Hard"


def test_patterns_transport_trigger_notes_and_panic():
    ctl, backend = make()
    ctl.select_pattern(3, "B")
    ctl.transport("start")
    ctl.trigger(4, 90)
    ctl.play_note(60, track=2, velocity=80, duration=0)
    ctl.panic()
    sent = backend.opened_output_port.messages
    assert sent[0].type == "program_change" and sent[0].program == 18
    assert sent[1].type == "start"
    assert (sent[2].type, sent[2].channel, sent[2].note, sent[2].velocity) == ("note_on", 13, 3, 90)
    assert (sent[3].channel, sent[3].note) == (1, 60)
    assert sum(m.type == "control_change" and m.control == 123 for m in sent) == 14


@pytest.mark.parametrize("pattern", [0, 17, True])
def test_select_pattern_rejects_invalid_pattern(pattern):
    ctl, _ = make()
    with pytest.raises(ValueError):
        ctl.select_pattern(pattern)


@pytest.mark.parametrize("bank", ["", "AA", "I", 1])
def test_select_pattern_rejects_invalid_bank(bank):
    ctl, _ = make()
    with pytest.raises(ValueError):
        ctl.select_pattern(1, bank)


def test_select_pattern_accepts_lowercase_bank():
    ctl, backend = make()
    ctl.select_pattern(16, "h")
    assert backend.opened_output_port.messages[0].program == 127


def test_control_resolves_shared_address_by_track_context():
    ctl, _ = make()
    ctl.set_param(15, 70, 13)
    ctl.set_param(15, 8, 1)
    assert ctl.state.fx_values["AFX Synth: Drive"] == 70
    assert ctl.state.values[1]["Track: Machine Type"] == 8


def test_control_resolves_duplicate_string_name_by_track_context(monkeypatch):
    ctl, _ = make()
    from trigwire.params import Parameter
    track_parameter = Parameter("Track", "Shared Name", "", 40, None, None, 0, 127, None, {})
    fx_parameter = Parameter("FX: Delay", "Shared Name", "", 41, None, None, 0, 127, None, {})
    monkeypatch.setattr(ctl.connection.table, "_candidates_by_name", lambda name, machine: [track_parameter, fx_parameter])
    ctl.set_param("Shared Name", 90, 1)
    assert ctl.state.values[1]["Shared Name"] == 90
    assert ctl.connection.output.messages[-1].control == 40


def test_control_rejects_ambiguous_string_name_on_track(monkeypatch):
    ctl, _ = make()
    from trigwire.params import Parameter
    candidates = [
        Parameter("Track", "Duplicate", "", None, None, None, 0, 127, None, {}),
        Parameter("Track", "Duplicate", "", 1, None, None, 0, 127, None, {}),
    ]
    monkeypatch.setattr(ctl.connection.table, "_candidates_by_name", lambda name, machine: candidates)
    with pytest.raises(KeyError, match="ambiguous on track 1"):
        ctl.set_param("Duplicate", 90, 1)


def test_zero_velocity_is_preserved():
    ctl, backend = make()
    ctl.trigger(1, 0)
    ctl.play_note(60, track=1, velocity=0, duration=0)
    assert [message.velocity for message in backend.opened_output_port.messages if message.type == "note_on"] == [0, 0]


def test_listen_captures_cc_and_nrpn():
    incoming = [mido.Message("control_change", channel=0, control=95, value=64),
                *[mido.Message("control_change", channel=12, control=c, value=v) for c, v in ((99, 2), (98, 3), (6, 2), (38, 44))]]
    ctl, _ = make(incoming)
    captures = ctl.listen(0)
    assert captures == [{"track": 1, "parameter": "Track: Level", "value": 64}, {"track": 13, "parameter": "Delay: Feedback", "value": 300}]
