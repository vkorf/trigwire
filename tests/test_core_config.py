"""DeviceConfig: factory defaults, documented YAML, and user overrides of any subset."""
from dataclasses import fields
from pathlib import Path

import pytest

from trigwire.config import DeviceConfig

ROOT = Path(__file__).resolve().parents[1]
SHIPPED_CONFIG = ROOT / "config" / "syntakt.yaml"
KEYS = [field.name for field in fields(DeviceConfig)]
# Choosing another device also changes the defaults its profile gives, so it is tested on its own.
SETTING_KEYS = [key for key in KEYS if key != "device"]
OVERRIDES = {
    "port_match": "Syntakt USB",
    "track_channels": [16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5],
    "fx_channel": 1,
    "auto_channel": 2,
    "program_change_channel": 3,
    "default_velocity": 64,
}


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "user.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_shipped_yaml_equals_defaults():
    assert DeviceConfig.from_yaml(SHIPPED_CONFIG) == DeviceConfig()


@pytest.mark.parametrize("key", KEYS)
def test_shipped_yaml_documents_every_key_with_a_comment(key):
    lines = SHIPPED_CONFIG.read_text(encoding="utf-8").splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith(f"{key}:"))
    assert lines[index - 1].startswith("#")


def test_factory_track_channels_are_1_to_12():
    assert DeviceConfig().track_channels == tuple(range(1, 13))


def test_factory_fx_channel_is_13():
    assert DeviceConfig().fx_channel == 13


def test_factory_auto_channel_is_14():
    assert DeviceConfig().auto_channel == 14


def test_factory_program_change_channel_is_the_auto_channel():
    assert DeviceConfig().program_change_channel == DeviceConfig().auto_channel


@pytest.mark.parametrize("key", SETTING_KEYS)
def test_single_key_override_changes_only_that_key(key):
    config = DeviceConfig.from_dict({key: OVERRIDES[key]})
    changed = [name for name in KEYS if getattr(config, name) != getattr(DeviceConfig(), name)]
    assert changed == [key]


def test_all_keys_can_be_overridden_together():
    config = DeviceConfig.from_dict(OVERRIDES)
    assert config.track_channels == tuple(OVERRIDES["track_channels"])


def test_partial_yaml_keeps_other_defaults(tmp_path):
    config = DeviceConfig.from_yaml(_write(tmp_path, "fx_channel: 16\n"))
    assert config == DeviceConfig(fx_channel=16)


def test_empty_yaml_gives_defaults(tmp_path):
    assert DeviceConfig.from_yaml(_write(tmp_path, "")) == DeviceConfig()


def test_yaml_list_root_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        DeviceConfig.from_yaml(_write(tmp_path, "- 1\n- 2\n"))


def test_unknown_key_is_rejected():
    with pytest.raises(ValueError, match="unknown configuration keys: tempo"):
        DeviceConfig.from_dict({"tempo": 120})


@pytest.mark.parametrize("port_match", ["", "   ", None, 5])
def test_invalid_port_match_is_rejected(port_match):
    with pytest.raises(ValueError):
        DeviceConfig(port_match=port_match)


def test_duplicate_track_channels_are_rejected():
    with pytest.raises(ValueError):
        DeviceConfig(track_channels=(1,) * 12)


def test_thirteen_track_channels_are_rejected():
    with pytest.raises(ValueError):
        DeviceConfig(track_channels=tuple(range(1, 14)))


def test_track_channel_17_is_rejected():
    with pytest.raises(ValueError):
        DeviceConfig(track_channels=tuple(range(6, 18)))


def test_track_channel_bool_is_rejected():
    with pytest.raises(ValueError):
        DeviceConfig(track_channels=(True,) + tuple(range(2, 13)))


@pytest.mark.parametrize("key", ["fx_channel", "auto_channel", "program_change_channel"])
@pytest.mark.parametrize("value", [0, 17, 1.0, True, "13"])
def test_invalid_single_channel_is_rejected(key, value):
    with pytest.raises(ValueError):
        DeviceConfig(**{key: value})


@pytest.mark.parametrize("key", ["fx_channel", "auto_channel", "program_change_channel"])
@pytest.mark.parametrize("value", [1, 16])
def test_single_channel_bounds_are_accepted(key, value):
    assert getattr(DeviceConfig(**{key: value}), key) == value


@pytest.mark.parametrize("velocity", [0, 128, 100.0, True])
def test_invalid_default_velocity_is_rejected(velocity):
    with pytest.raises(ValueError):
        DeviceConfig(default_velocity=velocity)


@pytest.mark.parametrize("velocity", [1, 127])
def test_default_velocity_bounds_are_accepted(velocity):
    assert DeviceConfig(default_velocity=velocity).default_velocity == velocity


def test_factory_device_is_the_syntakt():
    assert DeviceConfig().device == "syntakt"


def test_factory_port_match_comes_from_the_profile():
    assert DeviceConfig().port_match == DeviceConfig().profile.port_match


def test_unknown_device_is_rejected():
    with pytest.raises(ValueError, match="unknown device 'tr-8'"):
        DeviceConfig(device="tr-8")


def test_fx_track_channel_is_the_fx_channel():
    assert DeviceConfig(fx_channel=16).channel_for(13) == 16


def test_track_channel_follows_track_channels():
    assert DeviceConfig(track_channels=tuple(range(5, 17))).channel_for(2) == 6


def test_channel_for_rejects_a_track_the_device_lacks():
    with pytest.raises(ValueError, match="track must be 1-12 or 13 for FX"):
        DeviceConfig().channel_for(14)
