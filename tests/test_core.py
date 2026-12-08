import csv
from pathlib import Path

import mido
import pytest

from trigwire.config import DeviceConfig
from trigwire.params import ParameterTable, Trigger, TriggerMap
from trigwire import messages
from trigwire.device import SyntaktConnection
from trigwire.midi_io import find_port
from tests.fakes import FakeBackend, FakeInput

ROOT = Path(__file__).resolve().parents[1]

def test_config_defaults_and_yaml():
    cfg = DeviceConfig.from_yaml(ROOT / "config/syntakt.yaml")
    assert cfg == DeviceConfig()
    assert cfg.track_channels == tuple(range(1, 13))

@pytest.mark.parametrize("kwargs", [{"fx_channel": 0}, {"default_velocity": 128}, {"track_channels": (1,)}])
def test_config_rejects_invalid_values(kwargs):
    with pytest.raises(ValueError):
        DeviceConfig(**kwargs)

def test_parameter_csv_fully_loaded_and_machine_aware():
    table = ParameterTable.load()
    with (ROOT / "src/trigwire/data/syntakt/syntakt.csv").open() as f:
        count = sum(1 for _ in csv.DictReader(f))
    assert len(table.parameters) == count
    machines = table.machines()
    assert machines and all(table.machine_params(name) for name in machines)
    assert table.resolve("BD Modern: Tune").nrpn == table.resolve("BD Hard: Tune").nrpn
    assert table.resolve("BD Modern: Tune").name != table.resolve("BD Hard: Tune").name
    assert table.search("Decay") and table.by_section("Amp")

def test_machine_scoped_resolution_selects_requested_machine():
    table = ParameterTable.load()
    modern = table.resolve("Tune", machine="BD Modern")
    hard = table.resolve("Tune", machine="BD Hard")
    assert modern.name == "BD Modern: Tune"
    assert hard.name == "BD Hard: Tune"

def test_machine_scope_applies_to_address_resolution_and_rejects_wrong_machine():
    table = ParameterTable.load()
    modern = table.resolve(table.resolve("BD Modern: Tune").nrpn, machine="BD Modern")
    hard = table.resolve(table.resolve("BD Hard: Tune").nrpn, machine="BD Hard")
    assert modern.name == "BD Modern: Tune"
    assert hard.name == "BD Hard: Tune"
    with pytest.raises(KeyError):
        table.resolve("BD Modern: Tune", machine="BD Hard")

def test_machine_short_name_prefers_exact_local_name_and_keeps_global_parameters():
    table = ParameterTable.load()
    assert table.resolve("Tune", machine="BD FM").name == "BD FM: Tune"
    assert table.resolve("Track: Level", machine="BD FM").name == "Track: Level"

def test_fx_parameter_resolves_using_full_section_name():
    table = ParameterTable.load()
    expected = table.find("Delay: Time")
    assert table.resolve("FX: Delay: Time") == expected

def test_nrpn_hand_computed_byte_sequences():
    table = ParameterTable.load()
    cases = [
        (1, table.resolve("FX: Delay: Feedback"), 300, [(0xB0, 99, 2), (0xB0, 98, 3), (0xB0, 6, 2), (0xB0, 38, 44)]),
        (2, table.resolve("LFO1: Speed"), 14336, [(0xB1, 99, 1), (0xB1, 98, 32), (0xB1, 6, 112), (0xB1, 38, 0)]),
        (16, table.resolve("Track: Level"), 100, [(0xBF, 99, 1), (0xBF, 98, 100), (0xBF, 6, 0), (0xBF, 38, 100)]),
    ]
    for channel, param, value, expected in cases:
        assert param.nrpn is not None
        msgs = messages.nrpn(channel, *param.nrpn, value)
        assert [tuple(m.bytes()) for m in msgs] == expected

def test_fake_backend_seeds_input_and_exposes_opened_fakes():
    source = [mido.Message("note_on", note=60, velocity=90)]
    backend = FakeBackend(input_messages=source)
    conn = SyntaktConnection(backend)
    assert backend.opened_input_port is conn.input
    assert backend.opened_output_port is conn.output
    assert list(conn.input.iter_pending()) == source

def test_trigger_csv_loaded():
    triggers = TriggerMap.load()
    assert len(triggers.triggers) == 13
    assert triggers.find("Track 12").note_min == 11
    with pytest.raises(KeyError):
        triggers.find("missing trigger")

def test_trigger_duplicate_name_reports_ambiguity():
    item = Trigger("section", "same", "", "auto", 0, 0, 0)
    with pytest.raises(KeyError, match="ambiguous"):
        TriggerMap([item, item]).find("same")

def test_message_builders_and_validation():
    assert messages.cc(1, 7, 100).dict()["channel"] == 0
    assert [(m.control, m.value) for m in messages.nrpn(3, 1, 5, 300)] == [(99,1),(98,5),(6,2),(38,44)]
    assert messages.note_on(16, 60, 100).channel == 15
    assert messages.note_off(1, 60).type == "note_off"
    assert messages.program_change(2, 8).program == 8
    assert messages.transport("start").type == "start"
    assert messages.clock().type == "clock"
    assert messages.sysex([0, 32, 60]).data == (0,32,60)
    assert messages.all_notes_off(1).control == 123
    assert messages.describe(messages.cc(1, 2, 3))["value"] == 3
    assert messages.describe(messages.cc(1, 2, 3))["channel"] == 1
    for action in (lambda: messages.cc(0, 1, 1), lambda: messages.nrpn(1, 0, 0, 16384), lambda: messages.sysex([128])):
        with pytest.raises(ValueError):
            action()

def test_find_port():
    assert find_port(["Other", "Elektron Syntakt MIDI"], "syntakt") == "Elektron Syntakt MIDI"
    with pytest.raises(LookupError):
        find_port([], "Syntakt")

def test_connection_opens_fake_ports_and_sends_validated_param():
    backend = FakeBackend()
    conn = SyntaktConnection(backend)
    param = conn.table.find("Track: Level")
    conn.send_parameter(param, 90, track=2)
    sent = backend.opened_output
    assert sent and backend.opened_input
    assert conn.output.messages[0].type == "control_change"
    assert conn.output.messages[0].channel == 1
    before = len(conn.output.messages)
    with pytest.raises(ValueError):
        conn.send_parameter(param, 128)
    assert len(conn.output.messages) == before

def test_send_parameter_resolves_names_and_emits_nrpn():
    backend = FakeBackend()
    conn = SyntaktConnection(backend)
    conn.send_parameter("Delay: Feedback", 300)
    assert [(m.control, m.value) for m in conn.output.messages] == [(99, 2), (98, 3), (6, 2), (38, 44)]
    assert all(m.channel == 0 for m in conn.output.messages)

def test_fx_track_uses_fx_channel():
    backend = FakeBackend()
    conn = SyntaktConnection(backend)
    conn.send_parameter("FX: Delay: Time", 50, track=13)
    assert conn.output.messages[0].channel == 12
    assert [(m.control, m.value) for m in conn.output.messages] == [(21, 50)]

def test_fx_full_name_sends_on_fx_channel():
    conn = SyntaktConnection(FakeBackend())
    conn.send_parameter("FX: Delay: Time", 50, track=13)
    assert conn.output.messages[0].channel == 12


def test_connection_close_closes_both_fake_ports():
    backend = FakeBackend()
    conn = SyntaktConnection(backend)
    input_port, output_port = conn.input, conn.output
    conn.close()
    assert input_port.closed and output_port.closed
    assert conn.input is conn.output is None

def test_connection_closes_output_if_input_port_selection_fails():
    backend = FakeBackend(inputs=("Other MIDI",))
    with pytest.raises(LookupError):
        SyntaktConnection(backend)
    assert backend.output_ports[0].closed

def test_connection_close_attempts_both_ports_if_one_close_fails():
    backend = FakeBackend()
    conn = SyntaktConnection(backend)
    input_port, output_port = conn.input, conn.output
    def fail_close():
        raise RuntimeError("close failed")
    input_port.close = fail_close
    with pytest.raises(RuntimeError, match="close failed"):
        conn.close()
    assert output_port.closed
    assert conn.input is conn.output is None

def test_fake_input_drains_pending_messages():
    source = [mido.Message("note_on", note=60, velocity=90)]
    fake = FakeInput(source)
    assert list(fake.iter_pending()) == source
    assert list(fake.iter_pending()) == []
