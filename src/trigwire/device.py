"""Syntakt connection and validated parameter transmission."""
from . import messages
from .config import DeviceConfig
from .midi_io import MidiBackend, find_port
from .params import Parameter, ParameterTable

FX_TRACK = 13


class SyntaktConnection:
    def __init__(self, backend: MidiBackend, config: DeviceConfig | None = None, table: ParameterTable | None = None, *,
                 open_ports: bool = True, open_input: bool = True):
        """open_ports=False opens nothing (send then raises RuntimeError).

        open_input=False skips the input port: closing a busy CoreMIDI input can hang (python-rtmidi 1.5.8, macOS).
        """
        self.backend = backend
        self.config = config or DeviceConfig()
        self.table = table or ParameterTable.load()
        self.input = None
        self.output = None
        if open_ports:
            self._open_ports_or_close(open_input)

    def __enter__(self) -> "SyntaktConnection":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def _open_ports_or_close(self, open_input: bool) -> None:
        try:
            self._open_ports(open_input)
        except Exception:
            self.close()
            raise

    def _open_ports(self, open_input: bool) -> None:
        match = self.config.port_match
        self.output = self.backend.open_output(find_port(self.backend.output_names(), match))
        inputs = self.backend.input_names()
        if inputs and open_input:
            self.input = self.backend.open_input(find_port(inputs, match))

    def send(self, message) -> None:
        if self.output is None:
            raise RuntimeError("MIDI output is not open")
        self.output.send(message)

    def close(self) -> None:
        """Close any MIDI ports opened by this connection; raise the first close error after trying both."""
        ports = (self.input, self.output)
        self.input = None
        self.output = None
        first_error = None
        for port in ports:
            try:
                _close(port)
            except Exception as error:
                first_error = first_error or error
        if first_error is not None:
            raise first_error

    def send_parameter(self, param: Parameter | str | int | tuple[int, int], value: int, track: int = 1, *,
                       machine: str | None = None) -> None:
        """Send a raw value to a parameter on track 1-12, or 13 for the FX track."""
        parameter = param if isinstance(param, Parameter) else self.table.resolve(param, machine=machine)
        _check_raw_value(parameter, value)
        channel = self._channel_for(track)
        for message in _parameter_messages(parameter, channel, value):
            self.send(message)

    def _channel_for(self, track: int) -> int:
        if type(track) is not int or not 1 <= track <= FX_TRACK:
            raise ValueError("track must be 1-12 or 13 for FX")
        if track == FX_TRACK:
            return self.config.fx_channel
        return self.config.track_channels[track - 1]


def _close(port) -> None:
    if port is not None:
        port.close()


def _check_raw_value(parameter: Parameter, value: int) -> None:
    if type(value) is not int or not parameter.accepts_raw(value):
        raise ValueError(f"{parameter.name} value must be between {parameter.min} and {parameter.max}")


def _parameter_messages(parameter: Parameter, channel: int, value: int) -> list:
    """CC for 7-bit parameters that have one; NRPN otherwise.

    Some FX parameters expose a CC address too, but their full range is 14-bit and must go as NRPN.
    """
    if parameter.nrpn is not None and (parameter.cc is None or parameter.is_fine):
        return messages.nrpn(channel, *parameter.nrpn, value)
    if parameter.cc is not None:
        return [messages.cc(channel, parameter.cc, value)]
    raise ValueError(f"{parameter.name} has no MIDI address")
