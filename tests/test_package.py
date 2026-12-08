import re
import tomllib
from pathlib import Path

import pytest
import yaml

import trigwire

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "trigwire" / "data" / "syntakt"
PUBLIC_DOCS = [
    "README.md",
    "LICENSE",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    "pyproject.toml",
    "docs/SETTINGS.md",
    "docs/VERIFY.md",
    "docs/HARDWARE-LOG.md",
    "docs/ABLETON.md",
    ".github/workflows/tests.yml",
]
PERSONAL_PATH = re.compile(r"/Users/[A-Za-z]|/home/[A-Za-z]|[A-Za-z]:\\Users\\")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
EXTERNAL_GEAR_BRANDS = re.compile(r"\b(Nord|Clavia|Focusrite|MOTU|RME|Behringer|Roland|Korg|Arturia)\b")
EM_DASH = "\u2014"


def project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_package_imports() -> None:
    assert trigwire.__doc__


def test_syntakt_parameter_table_is_present() -> None:
    assert (DATA / "syntakt.csv").is_file() and (DATA / "syntakt.triggers.csv").is_file()


def test_description_does_not_name_one_operating_system() -> None:
    assert "Mac" not in project()["description"]


def test_readme_is_the_package_readme() -> None:
    assert project()["readme"] == "README.md"


def test_license_is_mit() -> None:
    assert project()["license"] == "MIT"


def test_requires_python_312_or_newer() -> None:
    assert project()["requires-python"] == ">=3.12"


def test_classifiers_cover_macos_linux_and_windows() -> None:
    classifiers = project()["classifiers"]
    assert {"Operating System :: MacOS", "Operating System :: POSIX :: Linux", "Operating System :: Microsoft :: Windows"} <= set(classifiers)


def test_keywords_name_the_syntakt() -> None:
    assert "syntakt" in project()["keywords"]


def test_project_urls_point_at_the_repository_or_the_site() -> None:
    homes = ("https://github.com/vkorf/trigwire", "https://trigwire.korf.us")
    assert all(url.startswith(homes) for url in project()["urls"].values())


def test_runtime_dependencies_are_unchanged() -> None:
    names = {re.split(r"[<>=]", requirement)[0] for requirement in project()["dependencies"]}
    assert names == {"mido", "python-rtmidi", "pyyaml", "mcp", "python-osc"}


def test_mcp_dependency_stays_on_major_version_2() -> None:
    assert "mcp>=2.3,<3" in project()["dependencies"]


def test_console_scripts_are_kept() -> None:
    assert project()["scripts"] == {"trigwire": "trigwire.cli:main", "trigwire-mcp": "trigwire.mcp_server:main"}


def test_license_file_is_mit() -> None:
    assert read("LICENSE").startswith("MIT License")


@pytest.mark.parametrize("relative_path", ["CONTRIBUTING.md", "docs/HARDWARE-LOG.md", ".github/workflows/tests.yml"])
def test_public_file_is_present(relative_path: str) -> None:
    assert (ROOT / relative_path).is_file()


def test_workflow_matrix_covers_linux_and_macos() -> None:
    assert set(workflow()["jobs"]["tests"]["strategy"]["matrix"]["os"]) == {"ubuntu-latest", "macos-latest"}


def test_workflow_matrix_covers_python_312_and_313() -> None:
    assert set(workflow()["jobs"]["tests"]["strategy"]["matrix"]["python-version"]) == {"3.12", "3.13"}


def test_workflow_runs_the_test_suite() -> None:
    commands = [step.get("run", "") for step in workflow()["jobs"]["tests"]["steps"]]
    assert "uv run pytest -q" in commands


def test_readme_states_the_dual_license() -> None:
    readme = read("README.md")
    assert "MIT" in readme and "CC-BY-SA-4.0" in readme and "pencilresearch/midi" in readme


def test_readme_links_the_settings_checklist() -> None:
    assert "docs/SETTINGS.md" in read("README.md")


def test_readme_links_the_ableton_guide() -> None:
    assert "docs/ABLETON.md" in read("README.md")


def test_readme_does_not_claim_there_is_no_json_switch() -> None:
    assert "no `--json` switch" not in read("README.md")


@pytest.mark.parametrize("relative_path", PUBLIC_DOCS)
def test_public_file_has_no_personal_path(relative_path: str) -> None:
    assert not PERSONAL_PATH.search(read(relative_path))


@pytest.mark.parametrize("relative_path", PUBLIC_DOCS)
def test_public_file_has_no_email_address(relative_path: str) -> None:
    assert not EMAIL.search(read(relative_path))


@pytest.mark.parametrize("relative_path", PUBLIC_DOCS)
def test_public_file_names_no_external_gear_brand(relative_path: str) -> None:
    assert not EXTERNAL_GEAR_BRANDS.search(read(relative_path))


@pytest.mark.parametrize("relative_path", PUBLIC_DOCS)
def test_public_file_has_no_em_dash(relative_path: str) -> None:
    assert EM_DASH not in read(relative_path)


def test_parameter_tables_ship_inside_the_package() -> None:
    package = ROOT / "src" / "trigwire"
    assert DATA.is_relative_to(package) and (DATA / "syntakt.csv").is_file()
