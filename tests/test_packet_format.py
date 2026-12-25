"""Packet format: round trips, strict validation, corruption detection and fuzzing."""

import random
import struct

import pytest

from protocol.packet_format import (
    CRC_SIZE,
    HEADER_SIZE,
    MAX_PAYLOAD,
    MAX_SEQ,
    Packet,
    PacketError,
    PacketType,
    Priority,
    decode,
    decode_sack,
    encode_sack,
    try_decode,
)


def make(**kw):
    defaults = dict(
        type=PacketType.ALERT, seq=7, priority=Priority.HIGH, session=99, payload=b"Fire"
    )
    defaults.update(kw)
    return Packet(**defaults)


@pytest.mark.parametrize("ptype", list(PacketType))
@pytest.mark.parametrize("prio", list(Priority))
def test_round_trip_every_type_and_priority(ptype, prio):
    p = make(type=ptype, priority=prio)
    assert decode(p.encode()) == p


@pytest.mark.parametrize("seq", [0, 1, 255, 65536, MAX_SEQ])
def test_round_trip_seq_boundaries(seq):
    assert decode(make(seq=seq).encode()).seq == seq


def test_unicode_and_pipe_characters_survive():
    text = "Fire | in lab ⚠️ 火事"
    p = make(payload=text.encode())
    assert decode(p.encode()).text == text  # the old text format could not carry '|' safely


def test_empty_and_max_payload():
    assert decode(make(payload=b"").encode()).payload == b""
    big = bytes(range(256)) * 4
    assert len(big) == MAX_PAYLOAD
    assert decode(make(payload=big).encode()).payload == big


def test_encode_rejects_oversize_payload_and_bad_numbers():
    with pytest.raises(PacketError):
        make(payload=b"x" * (MAX_PAYLOAD + 1)).encode()
    with pytest.raises(PacketError):
        make(seq=-1).encode()
    with pytest.raises(PacketError):
        make(seq=MAX_SEQ + 1).encode()
    with pytest.raises(PacketError):
        make(session=MAX_SEQ + 1).encode()


def test_size_is_header_payload_crc():
    assert len(make(payload=b"abc").encode()) == HEADER_SIZE + 3 + CRC_SIZE


def test_rejects_too_short_and_empty():
    for data in (b"", b"UA", b"x" * (HEADER_SIZE + CRC_SIZE - 1)):
        with pytest.raises(PacketError):
            decode(data)


def test_rejects_wrong_magic():
    data = bytearray(make().encode())
    data[0] = ord("X")
    with pytest.raises(PacketError, match="magic"):
        decode(bytes(data))


def test_rejects_old_text_format():
    with pytest.raises(PacketError):
        decode(b"ALERT|1|HIGH|Fire in Lab")


def _resign(raw: bytes) -> bytes:
    """Recompute the CRC so we can test the checks that come *after* the checksum."""
    import zlib

    body = raw[:-CRC_SIZE]
    return body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def test_rejects_unknown_version_even_with_valid_crc():
    data = bytearray(make().encode())
    data[2] = 2
    with pytest.raises(PacketError, match="version"):
        decode(_resign(bytes(data)))


def test_rejects_unknown_type_and_priority_even_with_valid_crc():
    data = bytearray(make().encode())
    data[3] = 200
    with pytest.raises(PacketError, match="unknown"):
        decode(_resign(bytes(data)))
    data = bytearray(make().encode())
    data[4] = 9
    with pytest.raises(PacketError, match="unknown"):
        decode(_resign(bytes(data)))


def test_rejects_length_mismatch_even_with_valid_crc():
    data = bytearray(make(payload=b"abcd").encode())
    data[13:15] = struct.pack(">H", 2)  # claims 2 bytes, 4 present
    with pytest.raises(PacketError, match="length"):
        decode(_resign(bytes(data)))


def test_every_single_bit_flip_is_detected():
    """CRC-32 detects all single-bit errors; prove it for every bit of a real packet."""
    raw = make(payload=b"Evacuate building A").encode()
    for bit in range(len(raw) * 8):
        corrupted = bytearray(raw)
        corrupted[bit // 8] ^= 1 << (bit % 8)
        assert try_decode(bytes(corrupted)) is None, f"bit {bit} flip was accepted"


def test_truncation_is_detected():
    raw = make(payload=b"Evacuate building A").encode()
    for n in range(len(raw)):
        assert try_decode(raw[:n]) is None


def test_trailing_garbage_is_detected():
    raw = make().encode()
    assert try_decode(raw + b"\x00") is None


def test_fuzz_random_bytes_never_crash_and_are_rejected():
    rng = random.Random(1234)
    accepted = 0
    for _ in range(20000):
        data = rng.randbytes(rng.randint(0, 80))
        packet = try_decode(data)  # must not raise
        accepted += packet is not None
        try:
            decode(data)
        except PacketError:
            pass  # the only allowed exception type
    assert accepted == 0  # 2^-32 chance per try; fixed seed makes this deterministic


def test_fuzz_mutated_valid_packets_never_crash():
    rng = random.Random(99)
    base = make(payload=b"hello world").encode()
    for _ in range(20000):
        data = bytearray(base)
        for _ in range(rng.randint(1, 4)):
            data[rng.randrange(len(data))] = rng.randrange(256)
        try_decode(bytes(data))  # no exception is the assertion


def test_fuzz_magic_prefixed_garbage():
    rng = random.Random(7)
    for _ in range(5000):
        try_decode(b"UA" + rng.randbytes(rng.randint(0, 60)))


def test_priority_parse():
    assert Priority.parse("high") is Priority.HIGH
    assert Priority.parse(" Normal ") is Priority.NORMAL
    assert Priority.parse(2) is Priority.LOW
    assert Priority.parse(Priority.LOW) is Priority.LOW
    for bad in ("URGENT", "", 3, -1):
        with pytest.raises(ValueError, match="unknown priority"):
            Priority.parse(bad)


def test_priority_order_puts_high_first():
    assert sorted([Priority.LOW, Priority.HIGH, Priority.NORMAL]) == [
        Priority.HIGH,
        Priority.NORMAL,
        Priority.LOW,
    ]


def test_text_replaces_invalid_utf8_instead_of_raising():
    assert "\ufffd" in make(payload=b"\xff\xfe").text


def test_sack_round_trip_and_limits():
    assert decode_sack(encode_sack([1, 2, 3])) == [1, 2, 3]
    assert decode_sack(encode_sack([])) == []
    many = list(range(1, 40))
    assert decode_sack(encode_sack(many)) == many[-16:]  # keeps the most recent 16
    assert decode_sack(b"abc") == []  # not a multiple of 4
    assert decode_sack(b"\x00" * 200) == []  # too many entries
