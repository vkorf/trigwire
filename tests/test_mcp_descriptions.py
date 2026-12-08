"""MCP tool descriptions state units, the hardware or Live effect, and what stays on-device only."""
import asyncio

import pytest

from trigwire.mcp_server import create_server
from tests.fakes import FakeBackend

READ_ONLY_TOOLS = [
    "list_devices", "list_ports", "status", "find_params", "get_state", "listen",
    "snapshot_save", "sysex_receive", "identify",
]
REQUIRED_UNITS = {
    "set_param": ["0-127 knob scale", "fractions", "14-bit", "raw=true", "track 1-12", "FX track 13"],
    "get_state": ["track 1-12", "FX track 13"],
    "listen": ["seconds"],
    "set_mute": ["track 1-12"],
    "set_solo": ["track 1-12"],
    "set_level": ["track 1-12", "level 0-127"],
    "set_machine": ["track 1-12"],
    "select_pattern": ["pattern 1-16", "bank A-H"],
    "set_tempo": ["BPM", "24 per quarter note"],
    "trigger": ["track 1-12", "velocity 0-127"],
    "play_note": ["MIDI note 0-127", "track 1-12", "velocity 0-127", "seconds"],
    "play_pattern": ["BPM"],
    "record_pattern": ["BPM"],
    "snapshot_save": ["track 1-12", "FX track 13"],
    "snapshot_apply": ["track 1-12", "FX track 13"],
    "sysex_receive": ["seconds"],
}
LIVE_READ_ONLY_TOOLS = [
    "live_status", "live_pull_clip", "live_overbridge_parameters", "live_get_overbridge_parameter",
]
ON_DEVICE_STEPS = {
    "listen": "SEND CC/NRPN",
    "record_pattern": "REC + PLAY",
    "sysex_receive": "SETTINGS > SYSEX DUMP",
    "play_pattern": "direct step editing is on-device only",
}


def _descriptions() -> dict[str, str]:
    server = create_server(backend=FakeBackend())
    descriptions = {tool.name: tool.description for tool in asyncio.run(server.list_tools())}
    server._elektron_connection.close()
    return descriptions


ALL_DESCRIPTIONS = _descriptions()
DESCRIPTIONS = {name: text for name, text in ALL_DESCRIPTIONS.items() if not name.startswith("live_")}
LIVE_DESCRIPTIONS = {name: text for name, text in ALL_DESCRIPTIONS.items() if name.startswith("live_")}


@pytest.mark.parametrize("name", sorted(DESCRIPTIONS))
def test_description_names_the_device(name):
    assert "Elektron device" in DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(DESCRIPTIONS))
def test_description_states_the_hardware_effect(name):
    assert "Hardware effect:" in DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(DESCRIPTIONS))
def test_description_states_what_is_on_device_only(name):
    assert "Settings menus and direct step editing are on-device only." in DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(ALL_DESCRIPTIONS))
def test_description_has_no_em_dash(name):
    assert "\u2014" not in ALL_DESCRIPTIONS[name]


@pytest.mark.parametrize("name", READ_ONLY_TOOLS)
def test_read_only_tool_says_it_does_not_change_hardware(name):
    assert "Hardware effect: none" in DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(set(DESCRIPTIONS) - set(READ_ONLY_TOOLS)))
def test_hardware_tool_does_not_claim_to_be_read_only(name):
    assert "Hardware effect: none" not in DESCRIPTIONS[name]


@pytest.mark.parametrize(
    ("name", "unit"),
    [(name, unit) for name, units in REQUIRED_UNITS.items() for unit in units],
)
def test_description_states_the_unit(name, unit):
    assert unit in DESCRIPTIONS[name]


@pytest.mark.parametrize(("name", "step"), sorted(ON_DEVICE_STEPS.items()))
def test_description_names_the_on_device_step_it_needs(name, step):
    assert step in DESCRIPTIONS[name]


def test_there_are_11_live_tools():
    assert len(LIVE_DESCRIPTIONS) == 11


@pytest.mark.parametrize("name", sorted(LIVE_DESCRIPTIONS))
def test_live_description_names_the_syntakt(name):
    assert "Syntakt" in LIVE_DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(LIVE_DESCRIPTIONS))
def test_live_description_needs_ableton_live_with_abletonosc(name):
    assert "Needs Ableton Live running with AbletonOSC enabled" in LIVE_DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(LIVE_DESCRIPTIONS))
def test_live_description_states_the_live_effect(name):
    assert "Live effect:" in LIVE_DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(LIVE_DESCRIPTIONS))
def test_live_description_says_overbridge_parameters_need_configure(name):
    assert "parameters appear in Live only after Configure" in LIVE_DESCRIPTIONS[name]


@pytest.mark.parametrize("name", LIVE_READ_ONLY_TOOLS)
def test_live_read_only_tool_says_it_changes_nothing(name):
    assert "Live effect: none" in LIVE_DESCRIPTIONS[name]


@pytest.mark.parametrize("name", sorted(set(LIVE_DESCRIPTIONS) - set(LIVE_READ_ONLY_TOOLS)))
def test_live_tool_that_changes_live_does_not_claim_to_be_read_only(name):
    assert "Live effect: none" not in LIVE_DESCRIPTIONS[name]


def test_push_pattern_says_the_syntakt_sequencer_is_not_written():
    assert "direct step editing is on-device only" in LIVE_DESCRIPTIONS["live_push_pattern"]
