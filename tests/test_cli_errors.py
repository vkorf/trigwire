"""CLI errors reach the caller and never leave a MIDI port open."""
import pytest

from trigwire import cli
from tests.fakes import FakeBackend


def test_invalid_value_raises_value_error(capsys):
    with pytest.raises(ValueError):
        cli.main(["set_level", "1", "999"], backend=FakeBackend())


def test_invalid_value_closes_the_output_port(capsys):
    backend = FakeBackend()
    with pytest.raises(ValueError):
        cli.main(["set_level", "1", "999"], backend=backend)
    assert backend.opened_output_port.closed


def test_unknown_parameter_closes_the_output_port(capsys):
    backend = FakeBackend()
    with pytest.raises(KeyError):
        cli.main(["set_param", "No Such Parameter", "1"], backend=backend)
    assert backend.opened_output_port.closed


def test_reading_command_error_closes_the_input_port(capsys, tmp_path):
    backend = FakeBackend()
    with pytest.raises(TimeoutError):
        cli.main(["sysex_receive", str(tmp_path / "dump.syx"), "--timeout", "0"], backend=backend)
    assert backend.opened_input_port.closed


def test_missing_pattern_file_raises_file_not_found(capsys, tmp_path):
    with pytest.raises(FileNotFoundError):
        cli.main(["play_pattern", str(tmp_path / "missing.json")], backend=FakeBackend())


def test_missing_pattern_file_closes_the_output_port(capsys, tmp_path):
    backend = FakeBackend()
    with pytest.raises(OSError):
        cli.main(["play_pattern", str(tmp_path / "missing.json")], backend=backend)
    assert backend.opened_output_port.closed


def test_control_setup_error_closes_the_output_port(capsys, monkeypatch):
    class BrokenControl:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("control setup failed")

    monkeypatch.setattr(cli, "SyntaktControl", BrokenControl)
    backend = FakeBackend()
    with pytest.raises(RuntimeError):
        cli.main(["panic"], backend=backend)
    assert backend.opened_output_port.closed


def test_failed_command_prints_nothing_to_stdout(capsys):
    with pytest.raises(ValueError):
        cli.main(["set_level", "1", "999"], backend=FakeBackend())
    assert capsys.readouterr().out == ""
