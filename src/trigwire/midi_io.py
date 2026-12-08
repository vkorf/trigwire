"""MIDI port access boundary. This is the only module that opens MIDI ports."""
from typing import Any, Protocol

import mido


class MidiBackend(Protocol):
    def input_names(self) -> list[str]: ...

    def output_names(self) -> list[str]: ...

    def open_input(self, name: str) -> Any: ...

    def open_output(self, name: str) -> Any: ...


class MidoBackend:
    """Real ports through mido and python-rtmidi."""

    def input_names(self) -> list[str]:
        return mido.get_input_names()

    def output_names(self) -> list[str]:
        return mido.get_output_names()

    def open_input(self, name: str) -> Any:
        return mido.open_input(name)

    def open_output(self, name: str) -> Any:
        return mido.open_output(name)


def find_port(names: list[str], match: str) -> str:
    """The one port name containing match, ignoring case; LookupError for none or several."""
    found = [name for name in names if match.casefold() in name.casefold()]
    if not found:
        raise LookupError(f"no MIDI port matching {match!r}; available: {names}")
    if len(found) > 1:
        raise LookupError(f"multiple MIDI ports match {match!r}: {found}")
    return found[0]
