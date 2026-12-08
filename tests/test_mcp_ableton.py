"""The live_ MCP tools run against a fake Live; the UDP connection opens lazily and MIDI never opens for them."""
import asyncio
import json

import pytest

from mcp.server.mcpserver.exceptions import ToolError

from trigwire.ableton.osc import LiveNotResponding
from trigwire.mcp_server import MCPServer, create_server, main
from tests.fakes import FakeBackend
from tests.test_cli_ableton import PATTERN, ClosableFakeLive, fake_live_set

LIVE_TOOLS = [
    "live_status", "live_set_tempo", "live_transport", "live_push_pattern", "live_pull_clip",
    "live_fire_clip", "live_stop_clip", "live_overbridge_parameters", "live_get_overbridge_parameter",
    "live_set_overbridge_parameter", "live_create_stem_tracks",
]


def never_answers(*args):
    raise LiveNotResponding("no reply")


class CountingFactory:
    def __init__(self, live: ClosableFakeLive):
        self.live = live
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.live


def _arguments(pattern_path) -> dict[str, dict]:
    return {
        "live_status": {},
        "live_set_tempo": {"bpm": 128},
        "live_transport": {"action": "start"},
        "live_push_pattern": {"path": str(pattern_path)},
        "live_pull_clip": {"track": 0, "slot": 0, "syntakt_track": 1},
        "live_fire_clip": {"track": 0, "slot": 0},
        "live_stop_clip": {"track": 0, "slot": 0},
        "live_overbridge_parameters": {},
        "live_get_overbridge_parameter": {"name": "T1 Level"},
        "live_set_overbridge_parameter": {"name": "T1 Level", "value": 0.5},
        "live_create_stem_tracks": {},
    }


def _call(server, name: str, arguments: dict):
    return asyncio.run(server.call_tool(name, arguments))


@pytest.fixture
def pattern_path(tmp_path):
    path = tmp_path / "pattern.json"
    path.write_text(json.dumps(PATTERN))
    return path


@pytest.fixture
def live():
    return fake_live_set()


@pytest.fixture
def factory(live):
    return CountingFactory(live)


@pytest.fixture
def backend():
    return FakeBackend()


@pytest.fixture
def server(backend, factory):
    server = create_server(backend=backend, live_osc_factory=factory)
    yield server
    server._elektron_connection.close()
    server._elektron_live.close()


def test_server_lists_every_live_tool(server):
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert set(LIVE_TOOLS) <= names


def test_every_live_tool_has_arguments_for_the_smoke_call(pattern_path):
    assert set(_arguments(pattern_path)) == set(LIVE_TOOLS)


@pytest.mark.parametrize("name", LIVE_TOOLS)
def test_live_tool_runs_without_error(server, pattern_path, name):
    assert _call(server, name, _arguments(pattern_path)[name]).is_error is False


@pytest.mark.parametrize("name", LIVE_TOOLS)
def test_live_tool_opens_no_midi_port(server, backend, pattern_path, name):
    _call(server, name, _arguments(pattern_path)[name])
    assert (backend.opened_input, backend.opened_output) == (None, None)


def test_creating_the_server_does_not_connect_to_live(server, factory):
    assert factory.calls == 0


def test_midi_tool_does_not_connect_to_live(server, factory):
    _call(server, "panic", {})
    assert factory.calls == 0


def test_first_live_tool_connects_to_live(server, factory):
    _call(server, "live_status", {})
    assert factory.calls == 1


def test_live_connection_opens_only_once(server, factory):
    _call(server, "live_transport", {"action": "start"})
    _call(server, "live_transport", {"action": "stop"})
    assert factory.calls == 1


def test_live_transport_sends_start_to_live(server, live):
    _call(server, "live_transport", {"action": "start"})
    assert live.sent == [("/live/song/start_playing",)]


def test_live_transport_rejects_an_unknown_action(server):
    with pytest.raises(ToolError, match="start, stop"):
        _call(server, "live_transport", {"action": "continue"})


def test_live_tool_without_an_answer_says_what_to_check(server, live):
    live.replies["/live/song/get/tempo"] = never_answers
    with pytest.raises(ToolError, match="AbletonOSC is selected as a Control Surface"):
        _call(server, "live_set_tempo", {"bpm": 120})


def test_live_status_without_an_answer_reports_unavailable(server, live):
    live.replies["/live/song/get/tempo"] = never_answers
    result = _call(server, "live_status", {})
    assert json.loads(result.content[0].text)["available"] is False


def test_live_tool_error_names_the_missing_plugin(server, live):
    live.replies["/live/track/get/devices/name"] = lambda track: (track,)
    with pytest.raises(ToolError, match="no Syntakt Overbridge plugin found"):
        _call(server, "live_overbridge_parameters", {})


def test_live_tool_error_for_a_missing_pattern_file_names_the_file(server, tmp_path):
    with pytest.raises(ToolError, match="missing.json"):
        _call(server, "live_push_pattern", {"path": str(tmp_path / "missing.json")})


def test_closing_the_live_tools_closes_the_connection(server, live):
    _call(server, "live_status", {})
    server._elektron_live.close()
    assert live.closed


def test_closing_unused_live_tools_opens_nothing(server, factory):
    server._elektron_live.close()
    assert factory.calls == 0


def test_main_closes_the_live_connection_when_the_server_exits(monkeypatch, live):
    monkeypatch.setattr("trigwire.mcp_server.MidoBackend", FakeBackend)
    monkeypatch.setattr("trigwire.mcp_server.UdpLiveOSC", lambda: live)

    class RunError(Exception):
        pass

    def run(self, transport):
        asyncio.run(self.call_tool("live_status", {}))
        raise RunError
    monkeypatch.setattr(MCPServer, "run", run)
    with pytest.raises(RunError):
        main([])
    assert live.closed


def test_mcp_help_exits_cleanly(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert (exit_info.value.code, "usage: trigwire-mcp" in capsys.readouterr().out) == (0, True)
