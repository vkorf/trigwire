import pytest

from trigwire.rpc import PREFIX, decode_frame, encode_frame, pack7, unpack7

ALL_BYTE_VALUES = bytes(range(256))


@pytest.mark.parametrize(("raw_length", "packed_length"), [(0, 0), (1, 2), (6, 7), (7, 8), (8, 10), (14, 16), (15, 18)])
def test_pack7_adds_one_mask_byte_per_group_of_seven(raw_length, packed_length):
    assert len(pack7(bytes(raw_length))) == packed_length


def test_pack7_output_is_seven_bit():
    assert max(pack7(ALL_BYTE_VALUES)) <= 0x7F


def test_pack7_mask_marks_high_bits_first_byte_most_significant():
    assert pack7(bytes([0x80, 0, 0, 0, 0, 0, 0x81]))[0] == 0b1000001


def test_pack7_strips_high_bits_from_data_bytes():
    assert pack7(bytes([0x80, 0xFF]))[1:] == bytes([0x00, 0x7F])


def test_pack7_mask_is_zero_for_seven_bit_data():
    assert pack7(b"Syntakt")[0] == 0


def test_pack7_starts_a_new_mask_for_the_eighth_byte():
    assert pack7(bytes(7) + b"\x80")[8] == 0b1000000


@pytest.mark.parametrize("raw", [b"", b"\x00", bytes([0, 127, 128, 255, 42, 129, 1, 255]), ALL_BYTE_VALUES])
def test_unpack7_reverses_pack7(raw):
    assert unpack7(pack7(raw)) == raw


def test_unpack7_restores_high_bits_from_the_mask():
    assert unpack7(bytes([0b1000001, 0, 0, 0, 0, 0, 0, 1])) == bytes([0x80, 0, 0, 0, 0, 0, 0x81])


def test_unpack7_accepts_a_partial_last_group():
    assert unpack7(bytes([0b1000000, 0x05])) == b"\x85"


@pytest.mark.parametrize("packed", [b"\x80\x00", b"\x00\xff", bytes(7) + b"\x80"])
def test_unpack7_rejects_bytes_above_0x7f(packed):
    with pytest.raises(ValueError):
        unpack7(packed)


@pytest.mark.parametrize("packed", [b"\x00", bytes(8) + b"\x00"])
def test_unpack7_rejects_a_lone_trailing_mask_byte(packed):
    with pytest.raises(ValueError):
        unpack7(packed)


def test_encode_frame_wraps_packed_payload_in_elektron_header():
    assert encode_frame(b"\x81") == b"\xf0" + PREFIX + bytes([0b1000000, 0x01]) + b"\xf7"


def test_decode_frame_reverses_encode_frame():
    payload = bytes([0, 1, 0, 0, 0x81]) + b"data"
    assert decode_frame(encode_frame(payload)) == payload


def test_decode_frame_accepts_an_empty_payload():
    assert decode_frame(b"\xf0" + PREFIX + b"\xf7") == b""


@pytest.mark.parametrize("frame", [
    b"",
    bytes.fromhex("f0 7e 00 7c 00 f7"),
    b"\xf0" + PREFIX,
    PREFIX + b"\xf7",
    b"\xf0" + PREFIX + b"\x00\xff\xf7",
    b"\xf0" + PREFIX + b"\x00\xf7",
])
def test_decode_frame_rejects_malformed_frame(frame):
    with pytest.raises(ValueError):
        decode_frame(frame)
