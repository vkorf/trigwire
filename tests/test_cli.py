import json
import tomllib
from pathlib import Path

import mido

from trigwire import sysex
from trigwire.cli import main, _parser
from tests.fakes import FakeBackend

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def test_json_before_and_after_command_and_human_output(capsys):
    backend = FakeBackend()
    assert main(["--json", "list_ports"], backend=backend) == 0
    assert json.loads(capsys.readouterr().out)["inputs"] == backend.inputs
    assert main(["list_ports", "--json"], backend=backend) == 0
    assert json.loads(capsys.readouterr().out)["outputs"] == backend.outputs
    assert main(["list_ports"], backend=backend) == 0
    assert "\n  \"inputs\"" in capsys.readouterr().out


def test_config_set_param_integer_and_string(capsys, tmp_path):
    config = tmp_path / "device.yml"
    config.write_text("port_match: Elektron Syntakt\n")
    backend = FakeBackend()
    assert main(["--config", str(config), "--json", "set_param", "Track: Level", "100"], backend=backend) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True}
    assert main(["set_param", "Track: Mute", "Muted", "--json"], backend=backend) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_multiframe_sysex_receive_writes_unique_files(capsys, tmp_path, monkeypatch):
    frames = [bytes([0xF0, 0x00, 0x20, 0x3C, n, 0xF7]) for n in (1, 2)]
    monkeypatch.setattr(sysex, "receive", lambda *args: frames)
    backend = FakeBackend()
    base = tmp_path / "dump.syx"
    assert main(["sysex_receive", str(base), "--json"], backend=backend) == 0
    result = json.loads(capsys.readouterr().out)
    paths = [tmp_path / item["path"] for item in result]
    assert [p.name for p in paths] == ["dump-001.syx", "dump-002.syx"]
    assert [p.read_bytes() for p in paths] == frames
    assert all(p.with_suffix(".syx.json").exists() for p in paths)


def test_all_feature8_subcommand_names_and_script_entries():
    names = ["list_devices", "list_ports", "status", "find_params", "set_param", "get_state", "listen", "set_mute", "set_solo", "set_level", "set_machine", "select_pattern", "transport", "set_tempo", "trigger", "play_note", "play_pattern", "record_pattern", "snapshot_save", "snapshot_apply", "sysex_receive", "sysex_send", "identify", "panic", "live"]
    assert _parser()._subparsers._group_actions[0].choices.keys() == dict.fromkeys(names).keys()
    with PYPROJECT.open("rb") as stream:
        scripts = tomllib.load(stream)["project"]["scripts"]
    assert scripts["trigwire"] == "trigwire.cli:main"
    assert scripts["trigwire-mcp"] == "trigwire.mcp_server:main"


def test_cli_subcommand_smoke(capsys, tmp_path):
    pattern = tmp_path / "pattern.json"
    pattern.write_text('{"name":"Smoke","length":1,"hits":[]}')
    snapshot = tmp_path / "snapshot.yml"
    syx = tmp_path / "frame.syx"
    syx.write_bytes(bytes([0xF0, 0x00, 0x20, 0x3C, 1, 0xF7]))
    calls = [
        ["list_ports"], ["status"], ["find_params", "Track: Level"],
        ["set_param", "Track: Level", "100"], ["get_state"], ["listen", "--duration", "0"],
        ["set_mute", "1", "on"], ["set_solo", "1", "off"], ["set_level", "1", "100"],
        ["set_machine", "1", "BD Classic"], ["select_pattern", "1"], ["transport", "stop"],
        ["set_tempo", "120", "--ticks", "0"], ["trigger", "1"], ["play_note", "60", "--duration", "0"],
        ["play_pattern", str(pattern)], ["record_pattern", str(pattern)],
        ["snapshot_save", str(snapshot)], ["snapshot_apply", str(snapshot)],
        ["sysex_receive", str(tmp_path / "receive.syx"), "--timeout", "0.01"],
        ["sysex_send", str(syx)], ["identify"], ["panic"],
    ]
    for call in calls:
        backend = FakeBackend(input_messages=[mido.Message("sysex", data=(0, 32, 60, 2))] if call[0] == "sysex_receive" else ())
        assert main([*call, "--json"], backend=backend) == 0, call
        capsys.readouterr()


def test_set_param_uses_the_knob_scale_unless_raw(capsys):
    backend = FakeBackend()
    assert main(["set_param", "Filter: Frequency", "127"], backend=backend) == 0
    knob = [m.value for m in backend.opened_output_port.messages if m.type == "control_change" and m.control == 6]
    assert main(["set_param", "Filter: Frequency", "127", "--raw"], backend=backend) == 0
    raw = [m.value for m in backend.opened_output_port.messages if m.type == "control_change" and m.control == 6]
    assert (knob, raw[-1]) == ([127], 0)


def test_send_only_commands_leave_the_input_port_closed(capsys):
    backend = FakeBackend()
    assert main(["set_param", "Track: Level", "90"], backend=backend) == 0
    assert backend.opened_input is None


def test_commands_that_read_the_device_open_the_input_port(capsys):
    backend = FakeBackend()
    assert main(["listen", "--duration", "0"], backend=backend) == 0
    assert backend.opened_input is not None
