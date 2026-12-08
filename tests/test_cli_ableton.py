"""The `trigwire live` commands run against a fake Live: no UDP socket and no MIDI port opens."""
import json

import pytest

from trigwire import cli
from trigwire.ableton.osc import LIVE_HOST, LIVE_PORT, REPLY_PORT, LiveNotResponding
from trigwire.pattern import Pattern
from tests.ableton.fake_live import FakeLiveOSC

PATTERN = {"name": "Pulse", "length": 16, "hits": [{"step": 0, "track": 1}]}


def never_answers(*args):
    raise LiveNotResponding("no reply")


class ClosableFakeLive(FakeLiveOSC):
    """A fake Live that records how the CLI opened and closed it."""

    def __init__(self, replies=None):
        super().__init__(replies)
        self.opened_with = None
        self.closed = False

    def close(self):
        self.closed = True


def fake_live_set() -> ClosableFakeLive:
    return ClosableFakeLive({
        "/live/song/get/tempo": (120.0,),
        "/live/song/get/is_playing": (0,),
        "/live/song/get/num_tracks": (1,),
        "/live/track/get/name": lambda track: (track, "Syntakt"),
        "/live/track/get/devices/name": lambda track: (track, "Syntakt") if track == 0 else (track,),
        "/live/device/get/parameters/name": lambda track, device: (track, device, "T1 Level"),
        "/live/device/get/parameter/value": lambda track, device, param: (track, device, param, 0.5),
        "/live/clip_slot/get/has_clip": lambda track, slot: (track, slot, True),
        "/live/clip/get/notes": lambda track, slot: (track, slot, 60, 0.0, 0.25, 100, False),
        "/live/clip/get/length": lambda track, slot: (track, slot, 4.0),
        "/live/clip/get/name": lambda track, slot: (track, slot, "Groove"),
        "/live/track/get/available_output_routing_types": lambda track: (track, "1-Syntakt"),
        "/live/track/get/available_output_routing_channels": lambda track: (track, "1-Syntakt"),
        "/live/track/get/available_input_routing_types": lambda track: (track,),
        "/live/track/get/available_input_routing_channels": lambda track: (track,),
    })


def factory_for(live: ClosableFakeLive):
    def open_live(host, port, reply_port):
        live.opened_with = (host, port, reply_port)
        return live
    return open_live


def run_live(live: ClosableFakeLive, *arguments: str) -> int:
    return cli.main(["live", *arguments], live_osc_factory=factory_for(live))


@pytest.fixture
def pattern_path(tmp_path):
    path = tmp_path / "pattern.json"
    path.write_text(json.dumps(PATTERN))
    return path


@pytest.fixture
def no_midi(monkeypatch):
    class NoMidi:
        def __init__(self, *args, **kwargs):
            raise AssertionError("live commands must not touch MIDI")
    monkeypatch.setattr(cli, "MidoBackend", NoMidi)


def smoke_calls(pattern_path) -> list[list[str]]:
    return [
        ["status"], ["tempo", "128"], ["start"], ["stop"], ["push", str(pattern_path)],
        ["pull", "0", "0", "1"], ["fire", "0", "0"], ["stop-clip", "0", "0"],
        ["ob-params"], ["ob-get", "T1 Level"], ["ob-set", "T1 Level", "0.5"], ["stems"],
    ]


def test_live_help_exits_cleanly(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["live", "--help"], live_osc_factory=factory_for(fake_live_set()))
    assert (exit_info.value.code, "usage: trigwire live" in capsys.readouterr().out) == (0, True)


def test_live_help_lists_every_live_command(capsys):
    with pytest.raises(SystemExit):
        cli.main(["live", "--help"])
    help_text = capsys.readouterr().out
    assert all(call[0] in help_text for call in smoke_calls("p"))


@pytest.mark.parametrize("call_index", range(12))
def test_every_live_command_prints_json(capsys, no_midi, pattern_path, call_index):
    call = smoke_calls(pattern_path)[call_index]
    assert run_live(fake_live_set(), *call, "--json") == 0
    json.loads(capsys.readouterr().out)


def test_live_connects_to_the_default_host_and_ports(capsys):
    live = fake_live_set()
    run_live(live, "status")
    assert live.opened_with == (LIVE_HOST, LIVE_PORT, REPLY_PORT)


def test_live_connects_to_the_given_host_and_ports(capsys):
    live = fake_live_set()
    run_live(live, "--host", "10.0.0.2", "--port", "12000", "--reply-port", "12001", "status")
    assert live.opened_with == ("10.0.0.2", 12000, 12001)


def test_live_closes_the_connection_after_the_command(capsys):
    live = fake_live_set()
    run_live(live, "start")
    assert live.closed


def test_live_closes_the_connection_when_the_command_fails(capsys):
    live = fake_live_set()
    with pytest.raises(ValueError):
        run_live(live, "fire", "-1", "0")
    assert live.closed


def test_live_command_without_an_answer_says_what_to_check(capsys):
    live = fake_live_set()
    live.replies["/live/song/get/tempo"] = never_answers
    with pytest.raises(LiveNotResponding, match="Control Surface"):
        run_live(live, "tempo", "120")


def test_live_status_without_an_answer_reports_unavailable(capsys):
    live = fake_live_set()
    live.replies["/live/song/get/tempo"] = never_answers
    run_live(live, "status", "--json")
    assert json.loads(capsys.readouterr().out)["available"] is False


def test_json_flag_before_live_gives_compact_output(capsys):
    cli.main(["--json", "live", "start"], live_osc_factory=factory_for(fake_live_set()))
    assert capsys.readouterr().out == '{"transport": "start"}\n'


def test_live_start_sends_start_playing(capsys):
    live = fake_live_set()
    run_live(live, "start")
    assert live.sent == [("/live/song/start_playing",)]


def test_live_stop_clip_sends_clip_stop(capsys):
    live = fake_live_set()
    run_live(live, "stop-clip", "2", "3")
    assert live.sent == [("/live/clip/stop", 2, 3)]


def test_live_push_uses_the_slot(capsys, pattern_path):
    live = fake_live_set()
    run_live(live, "push", str(pattern_path), "--slot", "4", "--no-routing")
    assert [message[2] for message in live.sent if message[0] == "/live/clip_slot/create_clip"] == [4]


def test_live_push_no_routing_sets_no_routing(capsys, pattern_path):
    live = fake_live_set()
    run_live(live, "push", str(pattern_path), "--no-routing")
    assert "/live/track/set/output_routing_type" not in live.addresses()


def test_live_push_routes_by_default(capsys, pattern_path):
    live = fake_live_set()
    run_live(live, "push", str(pattern_path))
    assert "/live/track/set/output_routing_type" in live.addresses()


def test_live_pull_output_writes_a_loadable_pattern(capsys, tmp_path):
    target = tmp_path / "pulled.json"
    run_live(fake_live_set(), "pull", "0", "0", "2", "--output", str(target))
    assert Pattern.from_json(target).hits[0].track == 2


def test_live_pull_output_reports_the_saved_path(capsys, tmp_path):
    target = tmp_path / "pulled.json"
    run_live(fake_live_set(), "pull", "0", "0", "2", "--output", str(target), "--json")
    assert json.loads(capsys.readouterr().out) == {"saved": str(target)}
