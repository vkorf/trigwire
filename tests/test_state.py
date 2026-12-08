import mido
import pytest

from trigwire.params import ParameterTable
from trigwire.params import Parameter
from trigwire.state import SyntaktState


def test_state_decodes_machine_cc_and_nrpn():
    state = SyntaktState()
    table = ParameterTable.load()
    assert state.receive(mido.Message("control_change", channel=0, control=15, value=8), table, tuple(range(1, 13)), 13) == [(1, "Track: Machine Type", 8)]
    assert state.machines[1] == "BD Hard"
    result = []
    for control, value in ((99, 2), (98, 3), (6, 2), (38, 44)):
        result += state.receive(mido.Message("control_change", channel=12, control=control, value=value), table, tuple(range(1, 13)), 13)
    assert result == [(13, "Delay: Feedback", 300)]
    assert state.get(13)["Delay: Feedback"] == 300


def test_state_scopes_duplicate_parameter_names_by_section():
    state = SyntaktState()
    table = ParameterTable([
        Parameter("Filter", "Frequency", "", 1, None, None, 0, 127, 64, {}),
        Parameter("LFO", "Frequency", "", 2, None, None, 0, 127, 32, {}),
    ])
    state.remember(table.parameters[0], 90, 1, table)
    state.remember(table.parameters[1], 45, 1, table)
    assert state.values[1] == {"Filter: Frequency": 90, "LFO: Frequency": 45}


def test_nrpn_machine_update_and_buffer_restarts():
    state, table, channels = SyntaktState(), ParameterTable.load(), tuple(range(1, 13))
    state.machines[1] = "BD Modern"
    def seq(msb, lsb, val):
        result = []
        for c, v in ((99, msb), (98, lsb), (6, val >> 7), (38, val & 127)):
            result += state.receive(mido.Message("control_change", channel=0, control=c, value=v), table, channels, 13)
        return result
    assert seq(1, 103, 0) == [(1, "Track: Machine Type", 0)]
    assert state.machines[1] == "BD Modern"
    state.receive(mido.Message("control_change", channel=0, control=99, value=1), table, channels, 13)
    state.receive(mido.Message("control_change", channel=0, control=98, value=103), table, channels, 13)
    state.receive(mido.Message("control_change", channel=0, control=6, value=0), table, channels, 13)
    result = []
    for c, v in ((99, 2), (98, 3), (6, 2), (38, 44)):
        result += state.receive(mido.Message("control_change", channel=12, control=c, value=v), table, channels, 13)
    assert result == [(13, "Delay: Feedback", 300)]


def test_cc_uses_active_machine_and_fx_channel_mapping():
    state, table, channels = SyntaktState(), ParameterTable.load(), tuple(range(1, 13))
    state.machines[1] = "BD Modern"
    decoded = state.receive(mido.Message("control_change", channel=0, control=17, value=90), table, channels, 13)
    assert decoded == [(1, "BD Modern: Tune", 90)]
    fx = state.receive(mido.Message("control_change", channel=12, control=15, value=64), table, channels, 13)
    assert fx == [(13, "AFX Synth: Drive", 64)]
    assert 13 not in state.machines


def test_shared_cc_and_nrpn_addresses_are_scoped_to_track_fx_and_midi():
    state, table, channels = SyntaktState(), ParameterTable.load(), tuple(range(1, 13))
    state.machines[1] = "BD Modern"
    assert state.receive(mido.Message("control_change", channel=0, control=74, value=90), table, channels, 13) == [(1, "Filter: Frequency", 90)]
    # CC 74 is also MIDI: CC5 Value, which must not shadow the track filter.
    assert state.receive(mido.Message("control_change", channel=12, control=15, value=64), table, channels, 13) == [(13, "AFX Synth: Drive", 64)]
    result = []
    for control, value in ((99, 1), (98, 5), (6, 1), (38, 2)):
        result += state.receive(mido.Message("control_change", channel=0, control=control, value=value), table, channels, 13)
    assert result == [(1, "BD Modern: Square Modulation", 130)]
    result = []
    for control, value in ((99, 1), (98, 5), (6, 1), (38, 2)):
        result += state.receive(mido.Message("control_change", channel=12, control=control, value=value), table, channels, 13)
    assert result == []  # The address belongs to track synth parameters, not FX.


def test_incoming_fx_nrpn_is_stored_and_round_trips_in_fx_state():
    state, table, channels = SyntaktState(), ParameterTable.load(), tuple(range(1, 13))
    result = []
    for control, value in ((99, 1), (98, 29), (6, 0), (38, 90)):
        result += state.receive(mido.Message("control_change", channel=12, control=control, value=value), table, channels, 13)
    assert result == [(13, "AFX Synth: Drive", 90)]
    assert state.fx_values["AFX Synth: Drive"] == 90
    assert state.get(13) == {"AFX Synth: Drive": 90}


def test_incoming_fx_only_nrpn_on_track_channel_is_ignored():
    state, table, channels = SyntaktState(), ParameterTable.load(), tuple(range(1, 13))
    result = []
    for control, value in ((99, 2), (98, 3), (6, 2), (38, 44)):
        result += state.receive(mido.Message("control_change", channel=0, control=control, value=value), table, channels, 13)
    assert result == []
    assert state.fx_values == {}
    assert state.values == {}


def test_shared_nrpn_address_is_strictly_scoped_to_arriving_channel():
    state, table, channels = SyntaktState(), ParameterTable.load(), tuple(range(1, 13))
    def send(channel):
        result = []
        for control, value in ((99, 1), (98, 20), (6, 64), (38, 0)):
            result += state.receive(mido.Message("control_change", channel=channel, control=control, value=value), table, channels, 13)
        return result

    assert send(0) == [(1, "Filter: Frequency", 8192)]
    assert state.values[1]["Filter: Frequency"] == 8192
    assert state.fx_values == {}
    assert send(12) == [(13, "AFX Filter: Frequency", 8192)]
    assert state.fx_values["AFX Filter: Frequency"] == 8192
    assert state.values == {1: {"Filter: Frequency": 8192}}


def test_incoming_track_nrpn_uses_configured_channel_and_fx_nrpn_uses_fx_channel():
    state, table = SyntaktState(), ParameterTable.load()
    state.machines[2] = "BD Modern"
    channels = (4, 7, *range(1, 11))

    def send_sequence(channel, address, value):
        result = []
        for control, byte in ((99, address[0]), (98, address[1]), (6, value >> 7), (38, value & 127)):
            result += state.receive(mido.Message("control_change", channel=channel - 1, control=control, value=byte), table, channels, 14)
        return result

    assert send_sequence(7, (1, 5), 130) == [(2, "BD Modern: Square Modulation", 130)]
    assert state.values[2]["BD Modern: Square Modulation"] == 130
    assert send_sequence(14, (1, 29), 91) == [(13, "AFX Synth: Drive", 91)]
    assert state.fx_values["AFX Synth: Drive"] == 91


def test_track_and_fx_nrpn_buffers_are_independent():
    state, table, channels = SyntaktState(), ParameterTable.load(), tuple(range(1, 13))
    state.machines[1] = "BD Modern"
    track_result, fx_result = [], []
    # Begin one NRPN on each channel, then interleave their data bytes.
    for channel, address in ((0, (1, 5)), (12, (1, 29))):
        track = fx = None
        for control, value in ((99, address[0]), (98, address[1])):
            track = state.receive(mido.Message("control_change", channel=channel, control=control, value=value), table, channels, 13)
        if channel == 0:
            track_result += track
        else:
            fx_result += track
    for channel, value in ((0, 300), (12, 91)):
        destination = track_result if channel == 0 else fx_result
        for control, byte in ((6, value >> 7), (38, value & 127)):
            destination += state.receive(mido.Message("control_change", channel=channel, control=control, value=byte), table, channels, 13)
    assert track_result == [(1, "BD Modern: Square Modulation", 300)]
    assert fx_result == [(13, "AFX Synth: Drive", 91)]
    assert state.values[1]["BD Modern: Square Modulation"] == 300
    assert state.fx_values["AFX Synth: Drive"] == 91


TRACK_CHANNELS = tuple(range(1, 13))
FX_CHANNEL = 13


def cc_message(channel, control, value):
    return mido.Message("control_change", channel=channel - 1, control=control, value=value)


def receive_all(state, table, channel, pairs, channels=TRACK_CHANNELS, fx_channel=FX_CHANNEL):
    result = []
    for control, value in pairs:
        result += state.receive(cc_message(channel, control, value), table, channels, fx_channel)
    return result


def machine_type_only_table():
    machine_type = ParameterTable.load().find("Track: Machine Type")
    return ParameterTable([machine_type])


# FX channel scoping


def test_fx_channel_ignores_cc_without_fx_parameter():
    state, table = SyntaktState(), ParameterTable.load()
    assert receive_all(state, table, FX_CHANNEL, [(95, 64)]) == []


def test_fx_channel_cc_without_fx_parameter_leaves_state_empty():
    state, table = SyntaktState(), ParameterTable.load()
    receive_all(state, table, FX_CHANNEL, [(95, 64)])
    assert state.get() == {"tracks": {}, "fx": {}, "machines": {}}


def test_fx_channel_machine_type_cc_never_records_track_13_machine():
    state, table = SyntaktState(), machine_type_only_table()
    receive_all(state, table, FX_CHANNEL, [(15, 8)])
    assert state.machines == {}


def test_fx_channel_machine_type_nrpn_never_records_track_13_machine():
    state, table = SyntaktState(), machine_type_only_table()
    receive_all(state, table, FX_CHANNEL, [(99, 1), (98, 103), (6, 0), (38, 8)])
    assert state.machines == {}


# Message filtering


def test_non_control_change_message_is_ignored():
    state, table = SyntaktState(), ParameterTable.load()
    note = mido.Message("note_on", channel=0, note=60, velocity=100)
    assert state.receive(note, table, TRACK_CHANNELS, FX_CHANNEL) == []


def test_unmapped_channel_is_ignored():
    state, table = SyntaktState(), ParameterTable.load()
    assert receive_all(state, table, 16, [(95, 64)]) == []


def test_unknown_cc_is_ignored():
    state, table = SyntaktState(), ParameterTable.load()
    assert receive_all(state, table, 1, [(127, 64)]) == []


# NRPN edge cases


def test_incomplete_nrpn_is_not_recorded():
    state, table = SyntaktState(), ParameterTable.load()
    receive_all(state, table, FX_CHANNEL, [(99, 2), (98, 3), (6, 2)])
    assert state.fx_values == {}


def test_nrpn_data_lsb_before_msb_still_completes():
    state, table = SyntaktState(), ParameterTable.load()
    result = receive_all(state, table, FX_CHANNEL, [(99, 2), (98, 3), (38, 44), (6, 2)])
    assert result == [(13, "Delay: Feedback", 300)]


def test_nrpn_new_lsb_restarts_data_but_keeps_msb():
    state, table = SyntaktState(), ParameterTable.load()
    result = receive_all(state, table, FX_CHANNEL, [(99, 1), (98, 5), (6, 1), (98, 29), (6, 0), (38, 90)])
    assert result == [(13, "AFX Synth: Drive", 90)]


def test_nrpn_new_msb_discards_pending_address():
    state, table = SyntaktState(), ParameterTable.load()
    result = receive_all(state, table, FX_CHANNEL, [(99, 1), (98, 29), (99, 2), (6, 0), (38, 90)])
    assert result == []


def test_nrpn_data_without_new_address_after_completion_is_ignored():
    state, table = SyntaktState(), ParameterTable.load()
    receive_all(state, table, FX_CHANNEL, [(99, 2), (98, 3), (6, 2), (38, 44)])
    assert receive_all(state, table, FX_CHANNEL, [(6, 1), (38, 1)]) == []


def test_unknown_nrpn_address_is_ignored():
    state, table = SyntaktState(), ParameterTable.load()
    assert receive_all(state, table, 1, [(99, 127), (98, 127), (6, 0), (38, 1)]) == []


def test_nrpn_value_combines_data_bytes():
    state, table = SyntaktState(), ParameterTable.load()
    result = receive_all(state, table, FX_CHANNEL, [(99, 2), (98, 3), (6, 127), (38, 127)])
    assert result == [(13, "Delay: Feedback", 16383)]


# Machine tracking


def test_machine_type_cc_with_unknown_label_keeps_machine_unset():
    state, table = SyntaktState(), ParameterTable.load()
    receive_all(state, table, 1, [(15, 127)])
    assert state.machines == {}


def test_shared_synth_cc_without_known_machine_uses_general_parameter():
    state, table = SyntaktState(), ParameterTable.load()
    assert receive_all(state, table, 1, [(17, 90)]) == [(1, "General: Data entry knob A", 90)]


def test_shared_cc_on_fx_channel_uses_fx_parameter():
    state, table = SyntaktState(), ParameterTable.load()
    assert receive_all(state, table, FX_CHANNEL, [(17, 90)]) == [(13, "Input: Balance", 90)]


def test_remember_machine_type_updates_track_machine():
    state, table = SyntaktState(), ParameterTable.load()
    state.remember(table.find("Track: Machine Type"), 8, 2)
    assert state.machines == {2: "BD Hard"}


def test_remember_on_fx_track_never_records_machine():
    state, table = SyntaktState(), ParameterTable.load()
    state.remember(table.find("Track: Machine Type"), 8, 13)
    assert state.machines == {}


# set and get


def test_set_without_track_is_ignored():
    state = SyntaktState()
    state.set("Track: Level", 90)
    assert state.get() == {"tracks": {}, "fx": {}, "machines": {}}


def test_get_track_returns_machine_and_parameters():
    state = SyntaktState()
    state.machines[2] = "BD Hard"
    state.set("Track: Level", 90, 2)
    assert state.get(2) == {"track": 2, "machine": "BD Hard", "parameters": {"Track: Level": 90}}


def test_get_unknown_track_returns_empty_parameters():
    assert SyntaktState().get(5) == {"track": 5, "machine": None, "parameters": {}}


def test_get_fx_returns_a_copy():
    state = SyntaktState()
    state.set("AFX Synth: Drive", 70, 13)
    state.get(13)["AFX Synth: Drive"] = 1
    assert state.fx_values == {"AFX Synth: Drive": 70}


@pytest.mark.parametrize("track", [0, 14, -1, True, False, 1.0, "1"])
def test_get_rejects_invalid_track(track):
    with pytest.raises(ValueError):
        SyntaktState().get(track)
