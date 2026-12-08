"""A temporary data folder: the Syntakt profile and a second profile copied from it with another key and port."""
import shutil
from pathlib import Path

import pytest
import yaml

from trigwire import devices

SYNTAKT_FOLDER = Path(devices.DATA_DIR) / "syntakt"
SECOND_KEY = "testakt"
SECOND_PORT = "Testakt USB"


def syntakt_profile_data() -> dict:
    return yaml.safe_load((SYNTAKT_FOLDER / devices.PROFILE_FILE).read_text(encoding="utf-8"))


def copy_device(data_dir: Path, key: str, profile_data: dict) -> Path:
    """Copy the Syntakt tables into data_dir/key and write profile_data as its profile; return the profile path."""
    folder = data_dir / key
    shutil.copytree(SYNTAKT_FOLDER, folder)
    path = folder / devices.PROFILE_FILE
    path.write_text(yaml.safe_dump(profile_data, sort_keys=False), encoding="utf-8")
    return path


def second_profile_data() -> dict:
    return {
        **syntakt_profile_data(),
        "key": SECOND_KEY,
        "name": "Testakt",
        "port_match": SECOND_PORT,
        "hardware_status": {"status": "untested"},
    }


@pytest.fixture
def data_dir(tmp_path, monkeypatch) -> Path:
    """Point profile lookups at a folder with the Syntakt and a second device."""
    data = tmp_path / "data"
    data.mkdir()
    copy_device(data, "syntakt", syntakt_profile_data())
    copy_device(data, SECOND_KEY, second_profile_data())
    monkeypatch.setattr(devices, "DATA_DIR", data)
    return data
