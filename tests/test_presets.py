"""Every shipped pattern and kit loads and runs against the fake MIDI backend."""
from pathlib import Path

import pytest

from trigwire import snapshot
from trigwire.control import SyntaktControl
from trigwire.device import SyntaktConnection
from trigwire.pattern import Pattern
from trigwire.player import PatternPlayer
from tests.fakes import FakeBackend

ROOT = Path(__file__).parents[1]
PATTERN_FILES = sorted((ROOT / "patterns").rglob("*.json"))
KIT_FILES = sorted((ROOT / "presets" / "kits").glob("*.yaml"))


def test_patterns_are_found():
    assert ROOT / "patterns" / "examples" / "basic.json" in PATTERN_FILES


def test_kits_are_found():
    assert KIT_FILES


@pytest.mark.parametrize("path", PATTERN_FILES, ids=lambda path: path.name)
def test_pattern_plays_on_fake_backend(path):
    connection = SyntaktConnection(FakeBackend())
    PatternPlayer(connection).play(Pattern.from_json(path), seed=1, sleep=lambda _: None)
    assert any(message.type == "note_on" for message in connection.output.messages)


@pytest.mark.parametrize("path", PATTERN_FILES, ids=lambda path: path.name)
def test_pattern_releases_every_note(path):
    connection = SyntaktConnection(FakeBackend())
    PatternPlayer(connection).play(Pattern.from_json(path), seed=1, sleep=lambda _: None)
    types = [message.type for message in connection.output.messages]
    assert types.count("note_on") == types.count("note_off")


@pytest.mark.parametrize("path", KIT_FILES, ids=lambda path: path.name)
def test_kit_applies_on_fake_backend(path):
    control = SyntaktControl(SyntaktConnection(FakeBackend()))
    snapshot.apply(control, path)
    assert control.connection.output.messages


@pytest.mark.parametrize("path", KIT_FILES, ids=lambda path: path.name)
def test_kit_sets_its_machines(path):
    control = SyntaktControl(SyntaktConnection(FakeBackend()))
    snapshot.apply(control, path)
    expected = {int(track): name for track, name in snapshot.load(path).get("machines", {}).items()}
    assert {track: control.state.machines.get(track) for track in expected} == expected


@pytest.mark.parametrize("path", PATTERN_FILES + KIT_FILES, ids=lambda path: path.name)
def test_preset_text_has_no_owner_gear_or_em_dashes(path):
    text = path.read_text(encoding="utf-8")
    for forbidden in ("Nord", "\N{EM DASH}"):
        assert forbidden not in text
