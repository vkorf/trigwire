"""A second profile (a Syntakt copy with another key and port name) works end to end through the CLI and MCP."""
import asyncio
import json

import pytest

from trigwire.cli import load_config, main
from trigwire.mcp_server import MCPServer, create_server
from trigwire.mcp_server import main as mcp_main
from tests.devices.conftest import SECOND_KEY, SECOND_PORT
from tests.fakes import FakeBackend


@pytest.fixture
def second_backend() -> FakeBackend:
    return FakeBackend(inputs=(f"{SECOND_PORT} IN",), outputs=(f"{SECOND_PORT} OUT",))


@pytest.fixture
def pattern_path(tmp_path):
    path = tmp_path / "pattern.json"
    path.write_text(json.dumps({"name": "One step", "length": 1, "hits": [{"step": 0, "track": 1, "note": 60}]}))
    return path


def _cli(capsys, *argv, backend=None):
    assert main([*argv, "--json"], backend=backend or FakeBackend()) == 0
    return json.loads(capsys.readouterr().out)


def _call(server, name: str, arguments: dict | None = None):
    result = asyncio.run(server.call_tool(name, arguments or {}))
    assert result.is_error is False, result
    return result


def _tool(server, name: str, arguments: dict | None = None) -> dict:
    return json.loads(_call(server, name, arguments).content[0].text)


def _list_tool(server, name: str) -> list:
    return _call(server, name).structured_content["result"]


@pytest.fixture
def silent_identify(monkeypatch):
    """Answer identify at once, so the tests do not wait for RPC timeouts."""
    def answer(client, output_port=None):
        return {"name": "Testakt"}
    monkeypatch.setattr("trigwire.cli.identify", answer)
    monkeypatch.setattr("trigwire.mcp_server.identify", answer)


# list_devices on the shipped data


def test_cli_list_devices_reports_the_syntakt_as_tested_on_os_1_42(capsys):
    devices = {device["key"]: device for device in _cli(capsys, "list_devices")}
    assert (devices["syntakt"]["hardware_status"], devices["syntakt"]["os_version"]) == ("tested", "1.42")


def test_cli_status_names_the_device(capsys):
    assert _cli(capsys, "status")["profile"] == {"key": "syntakt", "name": "Syntakt"}


# CLI with --device


def test_cli_list_devices_reports_the_second_device_as_untested(data_dir, capsys):
    devices = {device["key"]: device for device in _cli(capsys, "list_devices")}
    assert devices[SECOND_KEY]["hardware_status"] == "untested"


def test_cli_status_names_the_chosen_device(data_dir, capsys, second_backend):
    status = _cli(capsys, "--device", SECOND_KEY, "status", backend=second_backend)
    assert (status["profile"]["key"], status["port_match"]) == (SECOND_KEY, SECOND_PORT)


def test_cli_device_opens_the_profile_port(data_dir, capsys, second_backend):
    _cli(capsys, "--device", SECOND_KEY, "set_param", "Track: Level", "100", backend=second_backend)
    assert second_backend.opened_output == f"{SECOND_PORT} OUT"


def test_cli_device_plays_a_pattern(data_dir, capsys, second_backend, pattern_path):
    _cli(capsys, "--device", SECOND_KEY, "play_pattern", str(pattern_path), "--bpm", "960", backend=second_backend)
    notes = [m for m in second_backend.opened_output_port.messages if m.type == "note_on"]
    assert [(m.channel, m.note) for m in notes] == [(0, 60)]


def test_cli_device_flag_overrides_the_configuration(data_dir, capsys, tmp_path, second_backend):
    config = tmp_path / "config.yaml"
    config.write_text("device: syntakt\n")
    status = _cli(capsys, "--config", str(config), "--device", SECOND_KEY, "status", backend=second_backend)
    assert status["profile"]["key"] == SECOND_KEY


def test_cli_configuration_chooses_the_device(data_dir, capsys, tmp_path, second_backend):
    config = tmp_path / "config.yaml"
    config.write_text(f"device: {SECOND_KEY}\n")
    assert _cli(capsys, "--config", str(config), "status", backend=second_backend)["profile"]["key"] == SECOND_KEY


def test_cli_identify_names_the_chosen_device(data_dir, capsys, second_backend, silent_identify):
    identity = _cli(capsys, "--device", SECOND_KEY, "identify", backend=second_backend)
    assert identity["profile"] == {"key": SECOND_KEY, "name": "Testakt"}


# MCP with device


@pytest.fixture
def second_server(data_dir, second_backend):
    server = create_server(load_config(None, SECOND_KEY), backend=second_backend)
    yield server
    server._elektron_connection.close()


def test_mcp_status_names_the_chosen_device(second_server):
    assert _tool(second_server, "status")["profile"] == {"key": SECOND_KEY, "name": "Testakt"}


def test_mcp_list_devices_lists_both_devices(second_server):
    assert [device["key"] for device in _list_tool(second_server, "list_devices")] == ["syntakt", SECOND_KEY]


def test_mcp_device_opens_the_profile_port(second_server, second_backend):
    _tool(second_server, "set_param", {"parameter": "Track: Level", "value": 90})
    assert second_backend.opened_output == f"{SECOND_PORT} OUT"


def test_mcp_device_plays_a_pattern(second_server, second_backend, pattern_path):
    _tool(second_server, "play_pattern", {"path": str(pattern_path), "bpm": 960})
    notes = [m for m in second_backend.opened_output_port.messages if m.type == "note_on"]
    assert [(m.channel, m.note) for m in notes] == [(0, 60)]


def test_mcp_identify_names_the_chosen_device(second_server, silent_identify):
    assert _tool(second_server, "identify")["profile"]["key"] == SECOND_KEY


def test_mcp_descriptions_name_the_chosen_device(second_server):
    descriptions = {tool.name: tool.description for tool in asyncio.run(second_server.list_tools())}
    assert "Testakt T<n>" in descriptions["live_push_pattern"]


def test_mcp_main_device_flag_chooses_the_device(data_dir, monkeypatch, second_backend):
    monkeypatch.setattr("trigwire.mcp_server.MidoBackend", lambda: second_backend)
    seen = {}

    def run(self, transport):
        seen.update(_tool(self, "status")["profile"])

    monkeypatch.setattr(MCPServer, "run", run)
    mcp_main(["--device", SECOND_KEY])
    assert seen["key"] == SECOND_KEY
