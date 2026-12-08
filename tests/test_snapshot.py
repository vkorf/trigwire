import mido
import pytest
import yaml

from trigwire.control import SyntaktControl
from trigwire.device import SyntaktConnection
from trigwire.snapshot import apply, load, save
from tests.fakes import FakeBackend


def test_track_and_full_snapshot_round_trip(tmp_path):
    ctl = SyntaktControl(SyntaktConnection(FakeBackend()))
    ctl.set_machine(2, "BD Modern")
    ctl.set_param("Tune", 8192, 2)
    track_path = tmp_path / "track.yaml"
    save(ctl, track_path, 2)
    data = load(track_path)
    assert data == {"track": 2, "machine": "BD Modern", "parameters": {"BD Modern: Tune": 8192, "Track: Machine Type": 0}}
    ctl2 = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(ctl2, track_path)
    assert ctl2.state.values[2]["BD Modern: Tune"] == 8192

    ctl.set_level(2, 77)
    full_path = tmp_path / "full.yaml"
    save(ctl, full_path)
    ctl3 = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(ctl3, full_path)
    assert ctl3.state.values[2]["Track: Level"] == 77
    assert yaml.safe_load(full_path.read_text())["machines"][2] == "BD Modern"


def test_fx_snapshot_round_trip_and_machine_is_applied_first(tmp_path):
    ctl = SyntaktControl(SyntaktConnection(FakeBackend()))
    ctl.set_param("AFX Synth: Drive", 70, 13)
    path = tmp_path / "fx.yaml"
    save(ctl, path, 13)
    clone = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(clone, path)
    assert clone.state.fx_values["AFX Synth: Drive"] == 70

    ctl2 = SyntaktControl(SyntaktConnection(FakeBackend()))
    ctl2.set_machine(1, "BD Modern")
    ctl2.set_param("Tune", 8192, 1)
    track_path = tmp_path / "machine.yaml"
    save(ctl2, track_path, 1)
    target = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(target, track_path)
    sent = target.connection.output.messages
    machine_cc = next(i for i, msg in enumerate(sent) if msg.type == "control_change" and msg.control == 15)
    tune_cc = next(i for i, msg in enumerate(sent) if msg.type == "control_change" and msg.control == 99)
    assert machine_cc < tune_cc


def test_incoming_fx_nrpn_snapshot_round_trip(tmp_path):
    incoming = [mido.Message("control_change", channel=12, control=control, value=value)
                for control, value in ((99, 1), (98, 29), (6, 0), (38, 91))]
    source = SyntaktControl(SyntaktConnection(FakeBackend(input_messages=incoming)))
    assert source.listen(0) == [{"track": 13, "parameter": "AFX Synth: Drive", "value": 91}]
    path = tmp_path / "incoming-fx.yaml"
    save(source, path, 13)

    restored = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(restored, path)
    assert restored.state.fx_values["AFX Synth: Drive"] == 91


def test_incoming_shared_fx_nrpn_snapshot_round_trip_uses_fx_channel(tmp_path):
    incoming = [mido.Message("control_change", channel=12, control=control, value=value)
                for control, value in ((99, 2), (98, 3), (6, 2), (38, 44))]
    source = SyntaktControl(SyntaktConnection(FakeBackend(input_messages=incoming)))
    assert source.listen(0) == [{"track": 13, "parameter": "Delay: Feedback", "value": 300}]
    path = tmp_path / "shared-incoming-fx.yaml"
    save(source, path, 13)

    restored = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(restored, path)
    assert restored.state.fx_values["Delay: Feedback"] == 300
    sent = restored.connection.output.messages
    assert [(message.channel, message.control, message.value) for message in sent] == [
        (12, 99, 2), (12, 98, 3), (12, 6, 2), (12, 38, 44),
    ]


def test_snapshot_preserves_values_for_shared_cc_contexts(tmp_path):
    ctl = SyntaktControl(SyntaktConnection(FakeBackend()))
    ctl.set_machine(1, "BD Hard")
    ctl.set_param("BD Hard: Tune", 8192, 1)
    ctl.set_param("AFX Synth: Drive", 70, 13)
    path = tmp_path / "shared.yaml"
    save(ctl, path)
    restored = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(restored, path)
    assert restored.state.values[1]["BD Hard: Tune"] == 8192
    assert restored.state.fx_values["AFX Synth: Drive"] == 70


def test_full_snapshot_filter_applies_only_selected_track_and_machine_only_entries(tmp_path):
    path = tmp_path / "full.yaml"
    path.write_text(yaml.safe_dump({
        "tracks": {2: {"Track: Level": 77}},
        "machines": {1: "BD Hard", 2: "BD Modern", 3: "SD Basic"},
        "fx": {"AFX Synth: Drive": 70},
    }), encoding="utf-8")
    target = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(target, path, track=1)
    assert target.state.machines == {1: "BD Hard"}
    assert target.state.values == {1: {"Track: Machine Type": 8}}
    assert target.state.fx_values == {}

    all_tracks = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(all_tracks, path)
    assert all_tracks.state.machines == {1: "BD Hard", 2: "BD Modern", 3: "SD Basic"}
    assert all_tracks.state.values[2]["Track: Level"] == 77
    assert all_tracks.state.fx_values["AFX Synth: Drive"] == 70


def test_full_snapshot_fx_filter_restores_only_fx_values(tmp_path):
    path = tmp_path / "fx-filter.yaml"
    path.write_text(yaml.safe_dump({
        "tracks": {1: {"Track: Level": 77}},
        "machines": {1: "BD Hard"},
        "fx": {"AFX Synth: Drive": 70},
    }), encoding="utf-8")
    target = SyntaktControl(SyntaktConnection(FakeBackend()))
    apply(target, path, track=13)
    assert target.state.values == {}
    assert target.state.machines == {}
    assert target.state.fx_values == {"AFX Synth: Drive": 70}


# Malformed snapshot structures


def write_yaml(tmp_path, data):
    path = tmp_path / "snapshot.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def fresh_control():
    return SyntaktControl(SyntaktConnection(FakeBackend()))


@pytest.mark.parametrize("parameters", [[1, 2], "Track: Level", 5])
def test_apply_rejects_non_mapping_track_parameters(tmp_path, parameters):
    path = write_yaml(tmp_path, {"track": 1, "parameters": parameters})
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


@pytest.mark.parametrize("section", ["tracks", "machines", "fx"])
def test_apply_rejects_non_mapping_full_section(tmp_path, section):
    path = write_yaml(tmp_path, {section: ["not", "a", "mapping"]})
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


@pytest.mark.parametrize("key", ["x", 0, 13, 14, True, 1.5])
def test_apply_rejects_invalid_track_key(tmp_path, key):
    path = tmp_path / "bad-key.yaml"
    path.write_text(yaml.safe_dump({"tracks": {key: {"Track: Level": 77}}}), encoding="utf-8")
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


def test_apply_rejects_invalid_machine_key(tmp_path):
    path = write_yaml(tmp_path, {"machines": {"one": "BD Hard"}})
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


def test_apply_rejects_duplicate_track_keys(tmp_path):
    path = tmp_path / "duplicate.yaml"
    path.write_text("tracks:\n  1: {'Track: Level': 70}\n  '1': {'Track: Level': 80}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


def test_apply_rejects_non_mapping_track_values(tmp_path):
    path = write_yaml(tmp_path, {"tracks": {1: [77]}})
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


@pytest.mark.parametrize("machine", [5, ["BD Hard"]])
def test_apply_rejects_non_string_machine_in_full_snapshot(tmp_path, machine):
    path = write_yaml(tmp_path, {"machines": {1: machine}})
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


def test_apply_rejects_non_string_machine_in_track_snapshot(tmp_path):
    path = write_yaml(tmp_path, {"track": 1, "machine": 5, "parameters": {}})
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


def test_apply_validates_whole_snapshot_before_sending(tmp_path):
    path = tmp_path / "partly-bad.yaml"
    path.write_text(yaml.safe_dump({"tracks": {1: {"Track: Level": 77}, "x": {"Track: Level": 1}}}), encoding="utf-8")
    target = fresh_control()
    with pytest.raises(ValueError):
        apply(target, path)
    assert target.connection.output.messages == []


@pytest.mark.parametrize("track", [0, 14, True, "1"])
def test_apply_rejects_invalid_track_filter(tmp_path, track):
    path = write_yaml(tmp_path, {"fx": {"AFX Synth: Drive": 70}})
    with pytest.raises(ValueError):
        apply(fresh_control(), path, track)


def test_apply_track_snapshot_without_track_requires_target(tmp_path):
    path = write_yaml(tmp_path, {"parameters": {"Track: Level": 77}})
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


def test_apply_rejects_non_mapping_file(tmp_path):
    path = write_yaml(tmp_path, ["a", "b"])
    with pytest.raises(ValueError):
        apply(fresh_control(), path)


@pytest.mark.parametrize("track", [0, 14, True])
def test_save_rejects_invalid_track(tmp_path, track):
    with pytest.raises(ValueError):
        save(fresh_control(), tmp_path / "out.yaml", track)


# Application order and targeting


def test_apply_track_snapshot_to_another_track(tmp_path):
    path = write_yaml(tmp_path, {"track": 1, "machine": "BD Hard", "parameters": {"Track: Level": 77}})
    target = fresh_control()
    apply(target, path, track=5)
    assert target.state.values == {5: {"Track: Machine Type": 8, "Track: Level": 77}}


def test_apply_full_snapshot_sets_machine_before_machine_parameters(tmp_path):
    path = write_yaml(tmp_path, {"tracks": {1: {"Tune": 8192}}, "machines": {1: "BD Modern"}})
    target = fresh_control()
    apply(target, path)
    assert target.state.values[1] == {"Track: Machine Type": 0, "BD Modern: Tune": 8192}


def test_apply_track_snapshot_machine_parameter_wins_over_machine_field(tmp_path):
    path = write_yaml(tmp_path, {"track": 1, "machine": "BD Modern", "parameters": {"Track: Machine Type": 8}})
    target = fresh_control()
    apply(target, path)
    assert target.state.machines == {1: "BD Hard"}


def test_apply_empty_file_changes_nothing(tmp_path):
    path = tmp_path / "empty.yaml"
    path.write_text("", encoding="utf-8")
    target = fresh_control()
    apply(target, path)
    assert target.connection.output.messages == []


def test_save_fx_track_snapshot_shape(tmp_path):
    ctl = fresh_control()
    ctl.set_param("AFX Synth: Drive", 70, 13)
    path = tmp_path / "fx.yaml"
    save(ctl, path, 13)
    assert load(path) == {"track": 13, "machine": None, "parameters": {"AFX Synth: Drive": 70}}
