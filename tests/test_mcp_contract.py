"""Contract coverage for the MCP and CLI front ends."""
import argparse
import asyncio

import pytest

from trigwire import sysex
from trigwire.cli import _parser
from trigwire.mcp_server import MCPServer, create_server, main
from tests.fakes import FakeBackend

TOOLS = {
    "list_devices", "list_ports", "status", "find_params", "set_param", "get_state", "listen",
    "set_mute", "set_solo", "set_level", "set_machine", "select_pattern",
    "transport", "set_tempo", "trigger", "play_note", "play_pattern",
    "record_pattern", "snapshot_save", "snapshot_apply", "sysex_receive",
    "sysex_send", "identify", "panic",
}
LIVE_TOOLS = {
    "live_status", "live_set_tempo", "live_transport", "live_push_pattern", "live_pull_clip",
    "live_fire_clip", "live_stop_clip", "live_overbridge_parameters", "live_get_overbridge_parameter",
    "live_set_overbridge_parameter", "live_create_stem_tracks",
}
LIVE_COMMANDS = {
    "status", "tempo", "start", "stop", "push", "pull", "fire", "stop-clip", "ob-params", "ob-get", "ob-set",
    "stems",
}
LIMITS = ("on-device only", "SETTINGS", "SYSEX DUMP", "REC + PLAY", "process-local")


def _subcommands(parser: argparse.ArgumentParser) -> dict:
    return next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction)).choices


def test_server_and_cli_have_all_feature_tools_and_commands():
    server = create_server(backend=FakeBackend())
    assert server._elektron_connection.output is None
    tools = asyncio.run(server.list_tools())
    assert {tool.name for tool in tools} == TOOLS | LIVE_TOOLS
    assert set(_subcommands(_parser())) == TOOLS | {"live"}
    server._elektron_connection.close()


def test_cli_live_group_has_every_live_command():
    assert set(_subcommands(_subcommands(_parser())["live"])) == LIVE_COMMANDS



def test_discovery_is_lazy_and_hardware_tool_opens_ports():
    backend = FakeBackend()
    server = create_server(backend=backend)
    assert backend.opened_output_port is None
    async def calls():
        await server.call_tool("list_ports", {})
        await server.call_tool("find_params", {"query": "Track: Level"})
        await server.call_tool("get_state", {})
    asyncio.run(calls())
    assert backend.opened_output_port is None
    asyncio.run(server.call_tool("set_param", {"parameter": "Track: Level", "value": 90}))
    assert backend.opened_output_port is not None
    server._elektron_connection.close()
    assert backend.opened_output_port.closed


def test_each_description_states_hardware_effects_and_device_limits():
    server = create_server(backend=FakeBackend())
    tools = asyncio.run(server.list_tools())
    for tool in tools:
        description = tool.description
        assert "Syntakt" in description or "device" in description
        assert any(limit in description for limit in LIMITS) or "AbletonOSC" in description
    server._elektron_connection.close()


def test_representative_calls_use_track_and_fx_channels():
    backend = FakeBackend()
    server = create_server(backend=backend)
    async def calls():
        await server.call_tool("set_param", {"parameter": "Track: Level", "value": 90, "track": 2})
        await server.call_tool("set_param", {"parameter": "FX: Delay: Time", "value": 20, "track": 13})
        await server.call_tool("set_param", {"parameter": "Track: Machine Type", "value": "BD Hard", "track": 1})
        await server.call_tool("set_mute", {"track": 3, "muted": True})
        await server.call_tool("get_state", {"track": 2})
    asyncio.run(calls())
    sent = backend.opened_output_port.messages
    assert any(m.type == "control_change" and m.channel == 1 for m in sent)
    assert any(m.type == "control_change" and m.channel == 12 for m in sent)
    assert server._elektron_state.values[2]["Track: Level"] == 90
    assert server._elektron_state.machines[1] == "BD Hard"
    assert 3 in server._elektron_state.values
    server._elektron_connection.close()


def test_sysex_receive_frames_use_distinct_numbered_files(tmp_path, monkeypatch):
    backend = FakeBackend()
    server = create_server(backend=backend)
    frames = [bytes((0xF0, 0x00, 0x20, 0x3C, n, 0xF7)) for n in (1, 2)]
    monkeypatch.setattr(sysex, "receive", lambda *_args: frames)
    asyncio.run(server.call_tool("sysex_receive", {"path": str(tmp_path / "dump.syx")}))
    assert (tmp_path / "dump-001.syx").read_bytes() == frames[0]
    assert (tmp_path / "dump-002.syx").read_bytes() == frames[1]
    server._elektron_connection.close()


def test_main_closes_connection_when_server_exits(monkeypatch):
    backend = FakeBackend()
    monkeypatch.setattr("trigwire.mcp_server.MidoBackend", lambda: backend)
    class RunError(Exception):
        pass

    def run(self, transport):
        asyncio.run(self.call_tool("set_param", {"parameter": "Track: Level", "value": 80}))
        raise RunError
    monkeypatch.setattr(MCPServer, "run", run)
    with pytest.raises(RunError):
        main([])
    assert backend.opened_output_port.closed


def test_help_exits_without_touching_hardware(capsys, monkeypatch):
    class NoHardware:
        def __init__(self, *args, **kwargs):
            raise AssertionError("hardware backend must not be constructed for help")
    monkeypatch.setattr("trigwire.mcp_server.MidoBackend", NoHardware)
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "usage: trigwire-mcp" in capsys.readouterr().out
