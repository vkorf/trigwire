"""SyntaktConnection port handling and parameter transmission, on fake ports only."""
import mido
import pytest

from trigwire.config import DeviceConfig
from trigwire.device import SyntaktConnection
from tests.fakes import FakeBackend


def _sent(connection):
    return [(m.channel, m.control, m.value) for m in connection.output.messages]


def test_open_ports_false_opens_no_output():
    backend = FakeBackend()
    SyntaktConnection(backend, open_ports=False)
    assert backend.output_ports == []


def test_open_ports_false_opens_no_input():
    backend = FakeBackend()
    SyntaktConnection(backend, open_ports=False)
    assert backend.input_ports == []


def test_send_without_output_raises_runtime_error():
    connection = SyntaktConnection(FakeBackend(), open_ports=False)
    with pytest.raises(RuntimeError):
        connection.send(mido.Message("clock"))


def test_open_input_false_skips_input_port():
    backend = FakeBackend()
    connection = SyntaktConnection(backend, open_input=False)
    assert connection.input is None and backend.input_ports == []


def test_open_input_false_still_opens_output():
    backend = FakeBackend()
    connection = SyntaktConnection(backend, open_input=False)
    assert connection.output is backend.opened_output_port


def test_no_input_ports_leaves_input_closed():
    connection = SyntaktConnection(FakeBackend(inputs=()))
    assert connection.input is None


def test_missing_output_port_raises_lookup_error():
    with pytest.raises(LookupError):
        SyntaktConnection(FakeBackend(outputs=("Other",)))


def test_port_match_from_config_selects_port():
    backend = FakeBackend(inputs=(), outputs=("Elektron Syntakt", "Interface Port 2"))
    SyntaktConnection(backend, DeviceConfig(port_match="port 2"))
    assert backend.opened_output == "Interface Port 2"


def test_context_manager_returns_the_connection():
    connection = SyntaktConnection(FakeBackend())
    with connection as entered:
        assert entered is connection


def test_context_manager_closes_ports_on_exit():
    backend = FakeBackend()
    with SyntaktConnection(backend):
        pass
    assert backend.opened_output_port.closed and backend.opened_input_port.closed


def test_context_manager_closes_ports_when_body_raises():
    backend = FakeBackend()
    with pytest.raises(KeyError):
        with SyntaktConnection(backend):
            raise KeyError("boom")
    assert backend.opened_output_port.closed


def test_context_manager_does_not_swallow_errors():
    with pytest.raises(ValueError, match="kept"):
        with SyntaktConnection(FakeBackend()):
            raise ValueError("kept")


def test_close_twice_is_harmless():
    connection = SyntaktConnection(FakeBackend())
    connection.close()
    connection.close()
    assert connection.output is None


def test_close_without_ports_is_harmless():
    connection = SyntaktConnection(FakeBackend(), open_ports=False)
    connection.close()
    assert connection.input is None


def test_send_parameter_uses_configured_track_channel():
    connection = SyntaktConnection(FakeBackend(), DeviceConfig(track_channels=tuple(range(5, 17))))
    connection.send_parameter("Track: Level", 90, track=12)
    assert _sent(connection) == [(15, 95, 90)]


def test_send_parameter_uses_configured_fx_channel():
    connection = SyntaktConnection(FakeBackend(), DeviceConfig(fx_channel=16))
    connection.send_parameter("FX: Delay: Time", 50, track=13)
    assert _sent(connection)[0][0] == 15


def test_send_parameter_by_cc_number():
    connection = SyntaktConnection(FakeBackend())
    connection.send_parameter(95, 90)
    assert _sent(connection) == [(0, 95, 90)]


def test_send_parameter_by_nrpn_pair():
    connection = SyntaktConnection(FakeBackend())
    connection.send_parameter((1, 100), 90)
    assert _sent(connection) == [(0, 95, 90)]


def test_send_parameter_fine_value_goes_as_nrpn():
    connection = SyntaktConnection(FakeBackend())
    connection.send_parameter("Filter: Frequency", 16256)
    assert [control for _, control, _ in _sent(connection)] == [99, 98, 6, 38]


@pytest.mark.parametrize("track", [0, 14, 1.0, True, "1"])
def test_send_parameter_rejects_invalid_track(track):
    connection = SyntaktConnection(FakeBackend())
    with pytest.raises(ValueError):
        connection.send_parameter("Track: Level", 90, track=track)


@pytest.mark.parametrize("value", [-1, 90.0, True, "90", None])
def test_send_parameter_rejects_invalid_value(value):
    connection = SyntaktConnection(FakeBackend())
    with pytest.raises(ValueError):
        connection.send_parameter("Track: Level", value)


def test_rejected_value_sends_nothing():
    connection = SyntaktConnection(FakeBackend())
    with pytest.raises(ValueError):
        connection.send_parameter("Track: Level", 128)
    assert connection.output.messages == []


def test_fine_parameter_below_min_is_rejected():
    connection = SyntaktConnection(FakeBackend())
    with pytest.raises(ValueError):
        connection.send_parameter("BD Hard: Tune", 0)


def test_unknown_parameter_raises_key_error():
    connection = SyntaktConnection(FakeBackend())
    with pytest.raises(KeyError):
        connection.send_parameter("No Such Knob", 1)
