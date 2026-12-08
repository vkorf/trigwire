"""Every MCP tool runs against the fake backend, and ports open only for hardware tools."""
import asyncio

import mido
import pytest

from trigwire.mcp_server import create_server
from tests.fakes import FakeBackend

TOOL_NAMES = [
    "list_devices", "list_ports", "status", "find_params", "set_param", "get_state", "listen",
    "set_mute", "set_solo", "set_level", "set_machine", "select_pattern",
    "transport", "set_tempo", "trigger", "play_note", "play_pattern",
    "record_pattern", "snapshot_save", "snapshot_apply", "sysex_receive",
    "sysex_send", "identify", "panic",
]
OFFLINE_TOOLS = {"list_devices", "list_ports", "status", "find_params", "get_state"}
FRAME = bytes([0xF0, 0x00, 0x20, 0x3C, 1, 0xF7])
INCOMING_FRAME = bytes([0xF0, 0x00, 0x20, 0x3C, 2, 0xF7])


@pytest.fixture
def files(tmp_path):
    pattern = tmp_path / "pattern.json"
    pattern.write_text('{"name":"One step","length":1,"hits":[]}')
    snapshot = tmp_path / "snapshot.yml"
    snapshot.write_text("tracks: {}\n")
    frame = tmp_path / "frame.syx"
    frame.write_bytes(FRAME)
    return tmp_path


def _arguments(files) -> dict[str, dict]:
    return {
        "list_devices": {},
        "list_ports": {},
        "status": {},
        "find_params": {"query": "Track: Level"},
        "set_param": {"parameter": "Track: Level", "value": 100},
        "get_state": {},
        "listen": {"duration": 0},
        "set_mute": {"track": 1, "muted": True},
        "set_solo": {"track": 1, "solo": False},
        "set_level": {"track": 1, "level": 100},
        "set_machine": {"track": 1, "machine": "BD Classic"},
        "select_pattern": {"pattern": 1, "bank": "B"},
        "transport": {"action": "stop"},
        "set_tempo": {"bpm": 120, "ticks": 0},
        "trigger": {"track": 1},
        "play_note": {"note": 60, "duration": 0},
        "play_pattern": {"path": str(files / "pattern.json")},
        "record_pattern": {"path": str(files / "pattern.json"), "clock_source": "internal", "wait_for_start": False},
        "snapshot_save": {"path": str(files / "saved.yml")},
        "snapshot_apply": {"path": str(files / "snapshot.yml")},
        "sysex_receive": {"path": str(files / "dump.syx"), "timeout": 0.01},
        "sysex_send": {"path": str(files / "frame.syx")},
        "identify": {},
        "panic": {},
    }


def _call(server, name: str, arguments: dict):
    return asyncio.run(server.call_tool(name, arguments))


@pytest.fixture
def backend():
    return FakeBackend(input_messages=[mido.Message("sysex", data=INCOMING_FRAME[1:-1])])


@pytest.fixture
def server(backend):
    server = create_server(backend=backend)
    yield server
    server._elektron_connection.close()


def test_there_are_24_tools():
    assert len(set(TOOL_NAMES)) == 24


def test_every_tool_has_arguments_for_the_smoke_call(files):
    assert set(_arguments(files)) == set(TOOL_NAMES)


def test_server_lists_exactly_these_midi_tools(server):
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert {name for name in names if not name.startswith("live_")} == set(TOOL_NAMES)


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_tool_runs_without_error(server, files, name):
    result = _call(server, name, _arguments(files)[name])
    assert result.is_error is False


@pytest.mark.parametrize("name", sorted(OFFLINE_TOOLS))
def test_offline_tool_opens_no_port(server, backend, files, name):
    _call(server, name, _arguments(files)[name])
    assert backend.opened_output is None


@pytest.mark.parametrize("name", sorted(set(TOOL_NAMES) - OFFLINE_TOOLS))
def test_hardware_tool_opens_the_output_port(server, backend, files, name):
    _call(server, name, _arguments(files)[name])
    assert backend.opened_output is not None


def test_ports_open_only_once_across_tool_calls(server, backend):
    _call(server, "panic", {})
    _call(server, "transport", {"action": "stop"})
    assert len(backend.output_ports) == 1


def test_creating_the_server_opens_no_port(server, backend):
    assert (backend.opened_input, backend.opened_output) == (None, None)


def test_set_param_uses_the_knob_scale_by_default(server, backend):
    _call(server, "set_param", {"parameter": "Filter: Frequency", "value": 127})
    data_entry = [m.value for m in backend.opened_output_port.messages if m.type == "control_change" and m.control == 6]
    assert data_entry == [127]


def test_set_param_raw_sends_the_raw_value(server, backend):
    _call(server, "set_param", {"parameter": "Filter: Frequency", "value": 127, "raw": True})
    data_entry = [m.value for m in backend.opened_output_port.messages if m.type == "control_change" and m.control == 6]
    assert data_entry == [0]


def test_select_pattern_sends_bank_and_pattern_as_program_change(server, backend):
    _call(server, "select_pattern", {"pattern": 2, "bank": "B"})
    programs = [m.program for m in backend.opened_output_port.messages if m.type == "program_change"]
    assert programs == [17]


def test_hardware_tool_error_is_reported(server):
    with pytest.raises(Exception, match="Error executing tool"):
        _call(server, "set_level", {"track": 1, "level": 999})


def test_single_frame_sysex_receive_keeps_the_given_path(server, files):
    _call(server, "sysex_receive", {"path": str(files / "dump.syx"), "timeout": 0.01})
    assert (files / "dump.syx").read_bytes() == INCOMING_FRAME
