"""Data files: attribution, license, and the shape of the loaded tables."""
from pathlib import Path

import pytest

from trigwire.params import Parameter, ParameterTable, TriggerMap

DATA = Path(__file__).resolve().parents[1] / "src" / "trigwire" / "data" / "syntakt"
SOURCE = (DATA / "SOURCE.md").read_text(encoding="utf-8")
LICENSE = (DATA / "LICENSE").read_text(encoding="utf-8")
TABLE = ParameterTable.load()
EM_DASH = chr(0x2014)


def test_source_credits_pencilresearch_repository():
    assert "https://github.com/pencilresearch/midi" in SOURCE


@pytest.mark.parametrize("path", ["Elektron/Syntakt.csv", "Elektron/Syntakt.triggers.csv"])
def test_source_names_upstream_file(path):
    assert path in SOURCE


def test_source_says_files_are_unmodified():
    assert "unmodified" in SOURCE


def test_source_names_license():
    assert "CC-BY-SA-4.0" in SOURCE


def test_source_has_no_private_project_reference():
    assert "home-music-studio" not in SOURCE


def test_license_names_cc_by_sa_4():
    assert "CC-BY-SA-4.0" in LICENSE


def test_license_links_legal_code():
    assert "https://creativecommons.org/licenses/by-sa/4.0/legalcode" in LICENSE


@pytest.mark.parametrize("name", ["SOURCE.md", "LICENSE", "syntakt.csv", "syntakt.triggers.csv"])
def test_data_files_have_no_em_dash(name):
    assert EM_DASH not in (DATA / name).read_text(encoding="utf-8")


def test_every_parameter_min_is_not_above_max():
    assert all(p.min <= p.max for p in TABLE.parameters)


def test_every_default_lies_in_range():
    assert all(p.accepts_raw(p.default) for p in TABLE.parameters if p.default is not None)


def test_machine_parameters_carry_their_machine_prefix():
    assert all(p.name.startswith(p.machine + ":") for p in TABLE.parameters if p.machine)


def test_every_machine_has_a_name_without_surrounding_space():
    assert all(name == name.strip() for name in TABLE.machines())


def test_find_ignores_case():
    assert TABLE.find("track: level").name == "Track: Level"


def test_find_rejects_unknown_name():
    with pytest.raises(KeyError):
        TABLE.find("Nope")


def test_search_by_synonym_volume_finds_level():
    assert "Track: Level" in [p.name for p in TABLE.search("volume")]


def test_by_section_ignores_case():
    assert TABLE.by_section("amp") == TABLE.by_section("Amp")


def test_machine_params_unknown_machine_is_empty():
    assert TABLE.machine_params("Theremin") == []


def test_machines_empty_without_machine_type_row():
    assert ParameterTable([]).machines() == []


def test_nrpn_is_none_without_lsb():
    parameter = Parameter("s", "n", "", None, 1, None, 0, 127, None, {})
    assert parameter.nrpn is None


def test_local_name_is_text_after_last_colon():
    assert TABLE.find("BD Hard: Tune").local_name == "Tune"


def test_query_names_include_section_without_repeated_leaf():
    assert "FX: Delay: Time" in TABLE.find("Delay: Time").query_names()


def test_resolve_substring_name():
    assert TABLE.resolve("Track: Lev").name == "Track: Level"


def test_resolve_ambiguous_name_raises_key_error():
    with pytest.raises(KeyError, match="ambiguous"):
        TABLE.resolve("Tune")


def test_load_custom_path(tmp_path):
    header = "section,parameter_name,cc_msb,cc_min_value,cc_max_value\n"
    path = tmp_path / "custom.csv"
    path.write_text(header + "Track,Track: Level,95,0,127\n", encoding="utf-8")
    assert ParameterTable.load(path).find("Track: Level").cc == 95


@pytest.mark.parametrize("section", ["", "   "])
def test_blank_parameter_sections_use_general(tmp_path, section):
    path = tmp_path / "blank-section.csv"
    path.write_text(
        "section,parameter_name,cc_msb,cc_min_value,cc_max_value\n"
        f'"{section}",Oscillator Freq,18,0,127\n',
        encoding="utf-8",
    )

    parameter = ParameterTable.load(path).find("Oscillator Freq")

    assert parameter.section == "General"
    assert parameter.query_names() == ("Oscillator Freq", "General: Oscillator Freq", "General: Oscillator Freq")


def test_trigger_map_loads_custom_path(tmp_path):
    header = "section,sound_name,sound_description,midi_channel,note_number_min_value,note_number_max_value,note_number_default_value\n"
    path = tmp_path / "triggers.csv"
    path.write_text(header + "Fixed track,Track 1,,auto,0,0,\n", encoding="utf-8")
    assert TriggerMap.load(path).find("track 1").default is None
