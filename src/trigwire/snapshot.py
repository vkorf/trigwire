"""YAML persistence for track and full-device state snapshots.

A track snapshot holds "track", "machine" and "parameters". A full snapshot
holds "tracks" and "machines" (keyed by track number, 1-12 on the Syntakt) and "fx".
"""
from pathlib import Path

import yaml

from .control import SyntaktControl
from .devices import DeviceProfile


def save(control: SyntaktControl, path: str | Path, track: int | None = None) -> None:
    if track is not None:
        control.profile.require_track(track)
    data = _snapshot_data(control, track)
    Path(path).write_text(yaml.safe_dump(data, sort_keys=True), encoding="utf-8")


def load(path: str | Path) -> dict:
    with Path(path).open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    if not isinstance(data, dict):
        raise ValueError("snapshot must be a YAML mapping")
    return data


def apply(control: SyntaktControl, path: str | Path, track: int | None = None) -> None:
    """Send a snapshot's values; the whole file is validated before anything is sent."""
    profile = control.profile
    if track is not None:
        profile.require_track(track)
    data = load(path)
    if "parameters" in data:
        plan = _track_snapshot_plan(data, track, profile)
    else:
        plan = _full_snapshot_plan(data, track, profile)
    for target, values, machine in plan:
        _apply_track(control, target, values, machine)


def _snapshot_data(control: SyntaktControl, track: int | None) -> dict:
    if control.profile.is_fx_track(track):
        return {"track": track, "machine": None, "parameters": control.get_state(track)}
    return control.get_state(track)


def _track_snapshot_plan(data: dict, track: int | None, profile: DeviceProfile) -> list[tuple[int, dict, str | None]]:
    target = track if track is not None else data.get("track")
    if target is None:
        raise ValueError(f"track snapshot requires a target track {profile.track_range}")
    profile.require_track(target)
    parameters = _mapping(data.get("parameters"), "parameters")
    machine = _machine_name(data.get("machine"))
    return [(target, parameters, machine)]


def _full_snapshot_plan(data: dict, track: int | None, profile: DeviceProfile) -> list[tuple[int, dict, str | None]]:
    tracks = _by_audio_track(_mapping(data.get("tracks", {}), "tracks"), "tracks", profile)
    machines = _by_audio_track(_mapping(data.get("machines", {}), "machines"), "machines", profile)
    fx = _mapping(data.get("fx", {}), "fx")
    # A machine assignment is worth applying even for a track with no saved values.
    targets = sorted(set(tracks) | set(machines))
    plan = [_audio_track_entry(target, tracks, machines) for target in targets]
    plan.extend(_fx_entry(fx, profile))
    if track is None:
        return plan
    return [entry for entry in plan if entry[0] == track]


def _fx_entry(fx: dict, profile: DeviceProfile) -> list[tuple[int, dict, None]]:
    if profile.fx_track is not None:
        return [(profile.fx_track, fx, None)]
    if fx:
        raise ValueError(f"snapshot fx values need an FX track, which the {profile.name} does not have")
    return []


def _audio_track_entry(track: int, tracks: dict, machines: dict) -> tuple[int, dict, str | None]:
    values = _mapping(tracks.get(track, {}), f"tracks.{track}")
    machine = _machine_name(machines.get(track))
    return track, values, machine


def _mapping(value, where: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"snapshot {where} must be a mapping")
    return value


def _machine_name(machine) -> str | None:
    if machine is not None and not isinstance(machine, str):
        raise ValueError("snapshot machine must be a machine name")
    return machine


def _by_audio_track(section: dict, where: str, profile: DeviceProfile) -> dict:
    """Re-key a section by integer track number, accepting keys such as 1 or "1"."""
    result = {}
    for key, value in section.items():
        number = _audio_track_number(key, where, profile)
        if number in result:
            raise ValueError(f"snapshot {where} lists track {number} twice")
        result[number] = value
    return result


def _audio_track_number(key, where: str, profile: DeviceProfile) -> int:
    numbers = [track.number for track in profile.channel_tracks]
    number = int(key) if isinstance(key, str) and key.isdigit() else key
    if type(number) is not int or number not in numbers:
        raise ValueError(f"snapshot {where} keys must be track numbers {profile.channel_track_range}: {key!r}")
    return number


def _apply_track(control: SyntaktControl, track: int, values: dict, machine: str | None) -> None:
    """Set the machine first, so machine-specific parameter names resolve on the right machine."""
    if control.profile.is_fx_track(track):
        _set_values(control, track, values, None)
        return
    machine_parameter = control.profile.machine_parameter
    _apply_machine(control, track, values, machine)
    other_values = {name: value for name, value in values.items() if name != machine_parameter}
    _set_values(control, track, other_values, machine)


def _apply_machine(control: SyntaktControl, track: int, values: dict, machine: str | None) -> None:
    machine_parameter = control.profile.machine_parameter
    if machine_parameter in values:
        control.set_param(machine_parameter, values[machine_parameter], track, machine=machine)
    elif machine:
        control.set_machine(track, machine)


def _set_values(control: SyntaktControl, track: int, values: dict, machine: str | None) -> None:
    for name, value in values.items():
        control.set_param(name, value, track, machine=machine)
