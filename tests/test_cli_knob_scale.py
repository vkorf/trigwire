"""set_param on the CLI: 0-127 knob scale by default, raw CC/NRPN value with --raw."""
import pytest

from trigwire.cli import main
from tests.fakes import FakeBackend

DATA_ENTRY_MSB = 6


def _data_entry_values(backend: FakeBackend) -> list[int]:
    return [
        message.value
        for message in backend.opened_output_port.messages
        if message.type == "control_change" and message.control == DATA_ENTRY_MSB
    ]


def test_knob_top_sends_the_highest_fine_value(capsys):
    backend = FakeBackend()
    main(["set_param", "Filter: Frequency", "127"], backend=backend)
    assert _data_entry_values(backend) == [127]


def test_raw_value_is_sent_unscaled(capsys):
    backend = FakeBackend()
    main(["set_param", "Filter: Frequency", "127", "--raw"], backend=backend)
    assert _data_entry_values(backend) == [0]


def test_knob_fraction_is_accepted_for_a_fine_parameter(capsys):
    backend = FakeBackend()
    main(["set_param", "Filter: Frequency", "64.5"], backend=backend)
    assert _data_entry_values(backend) == [64]


@pytest.mark.parametrize("text", ["nan", "inf"])
def test_non_finite_value_is_rejected_as_an_unknown_label(capsys, text):
    with pytest.raises(ValueError, match="unknown value label"):
        main(["set_param", "Filter: Frequency", text], backend=FakeBackend())
