"""
Packet format
-------------
Wire format (version 1), all integers big-endian ("network byte order")::

     0       2     3     4        5          9         13       15
     +-------+-----+-----+--------+----------+---------+--------+------------+---------+
     | magic | ver | typ | prio   | session  | seq     | length | payload    | crc32   |
     | "UA"  | u8  | u8  | u8     | u32      | u32     | u16    | length B   | u32     |
     +-------+-----+-----+--------+----------+---------+--------+------------+---------+
     |<------------- 15-byte header ------------>|                            4 bytes

* ``ver``      protocol version, currently 1. Unknown versions are rejected.
* ``typ``      :class:`PacketType` (JOIN, ALERT, ACK, ...).
* ``prio``     :class:`Priority` (0 = HIGH, 1 = NORMAL, 2 = LOW).
* ``session``  random id chosen by the server at start-up. A client that sees it change knows the
               server restarted and must forget its duplicate-suppression memory.
* ``seq``      alert sequence number (ALERT / ACK) or a counter (HEARTBEAT); 0 for JOIN.
* ``length``   payload size in bytes (at most :data:`MAX_PAYLOAD`).
* ``crc32``    CRC-32 over header + payload. It detects accidental corruption (bit flips,
               truncation). It is NOT a defence against an attacker: there is no key.

Decoding is strict and never raises anything except :class:`PacketError`, so a receive loop can
safely do ``packet = try_decode(data)`` and ignore ``None``.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from enum import IntEnum

MAGIC = b"UA"
VERSION = 1
_HEADER = struct.Struct(">2sBBBIIH")
_CRC = struct.Struct(">I")
HEADER_SIZE = _HEADER.size  # 15
CRC_SIZE = _CRC.size  # 4
MAX_PAYLOAD = 1024
MAX_DATAGRAM = HEADER_SIZE + MAX_PAYLOAD + CRC_SIZE
RECV_BUFFER = 2048  # comfortably larger than MAX_DATAGRAM so we never silently truncate
MAX_SEQ = 0xFFFFFFFF
MAX_SACK_ENTRIES = 16


class PacketError(ValueError):
    """Raised by :func:`decode` for anything that is not a well-formed v1 packet."""


class PacketType(IntEnum):
    JOIN = 1  # client -> server: please register me
    JOIN_ACK = 2  # server -> client: registered; payload = "id=<n>"
    ALERT = 3  # server -> client: payload = UTF-8 message
    ACK = 4  # client -> server: seq = alert seq; payload = extra recently received seqs (SACK)
    HEARTBEAT = 5  # client -> server: "I am alive"
    HEARTBEAT_ACK = 6  # server -> client: payload b"\x01" known client, b"\x00" unknown (re-JOIN)
    LEAVE = 7  # client -> server: graceful goodbye


class Priority(IntEnum):
    """Lower number = more urgent (so sorting ascending puts HIGH first)."""

    HIGH = 0
    NORMAL = 1
    LOW = 2

    @classmethod
    def parse(cls, value: str | int | Priority) -> Priority:
        """Accept 'high', 'HIGH', 1, or a Priority. Raises ValueError for anything else."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            try:
                return cls[value.strip().upper()]
            except KeyError:
                raise ValueError(f"unknown priority {value!r}; use HIGH, NORMAL or LOW") from None
        try:
            return cls(value)
        except ValueError:
            raise ValueError(f"unknown priority {value!r}; use HIGH, NORMAL or LOW") from None


@dataclass(frozen=True)
class Packet:
    type: PacketType
    seq: int = 0
    priority: Priority = Priority.NORMAL
    session: int = 0
    payload: bytes = b""

    def encode(self) -> bytes:
        """Serialise to bytes (header + payload + CRC32). Raises PacketError on invalid fields."""
        if not 0 <= self.seq <= MAX_SEQ:
            raise PacketError(f"seq {self.seq} out of range 0..{MAX_SEQ}")
        if not 0 <= self.session <= MAX_SEQ:
            raise PacketError(f"session {self.session} out of range")
        if len(self.payload) > MAX_PAYLOAD:
            raise PacketError(f"payload is {len(self.payload)} bytes, limit is {MAX_PAYLOAD}")
        header = _HEADER.pack(
            MAGIC,
            VERSION,
            int(self.type),
            int(self.priority),
            self.session,
            self.seq,
            len(self.payload),
        )
        body = header + self.payload
        return body + _CRC.pack(zlib.crc32(body) & 0xFFFFFFFF)

    @property
    def text(self) -> str:
        """Payload as text (invalid UTF-8 is replaced, never raises)."""
        return self.payload.decode("utf-8", errors="replace")


def decode(data: bytes) -> Packet:
    """Parse and validate one datagram. Raises :class:`PacketError` if anything is wrong."""
    if len(data) < HEADER_SIZE + CRC_SIZE:
        raise PacketError(f"too short ({len(data)} bytes)")
    if data[:2] != MAGIC:
        raise PacketError("bad magic (not a UDP Alerts packet)")
    body, (crc,) = data[:-CRC_SIZE], _CRC.unpack(data[-CRC_SIZE:])
    if zlib.crc32(body) & 0xFFFFFFFF != crc:
        raise PacketError("checksum mismatch (corrupt packet)")
    _, version, ptype, prio, session, seq, length = _HEADER.unpack(body[:HEADER_SIZE])
    if version != VERSION:
        raise PacketError(f"unsupported protocol version {version}")
    if length > MAX_PAYLOAD or length != len(body) - HEADER_SIZE:
        raise PacketError("length field does not match datagram size")
    try:
        packet_type = PacketType(ptype)
        priority = Priority(prio)
    except ValueError:
        raise PacketError(f"unknown packet type {ptype} or priority {prio}") from None
    return Packet(packet_type, seq, priority, session, body[HEADER_SIZE:])


def try_decode(data: bytes) -> Packet | None:
    """Like :func:`decode` but returns None for anything invalid. Never raises."""
    try:
        return decode(data)
    except PacketError:
        return None


def encode_sack(seqs: list[int]) -> bytes:
    """Pack up to MAX_SACK_ENTRIES extra sequence numbers into an ACK payload."""
    seqs = seqs[-MAX_SACK_ENTRIES:]
    return struct.pack(f">{len(seqs)}I", *seqs)


def decode_sack(payload: bytes) -> list[int]:
    """Inverse of :func:`encode_sack`. Malformed payloads give an empty list (never raises)."""
    if len(payload) % 4 or len(payload) > 4 * MAX_SACK_ENTRIES:
        return []
    return list(struct.unpack(f">{len(payload) // 4}I", payload))


# ---------------------------------------------------------------------------------------------
# LEGACY text format (TYPE|SEQ|PRIORITY|DATA) - kept until the server/client are switched over.
# ---------------------------------------------------------------------------------------------

# Priority levels
PRIORITY_LEVELS = {"HIGH": 0, "NORMAL": 1, "LOW": 2}

# -----------------------------
# CREATE PACKET
# -----------------------------
def create_packet(packet_type, seq, data, priority="NORMAL"):
    """
    Create a packet in the format: TYPE|SEQ|PRIORITY|DATA

    Args:
        packet_type (str): Type of packet (JOIN, ALERT, ACK, etc.)
        seq (int): Sequence number
        data (str): Message content
        priority (str): Priority level (HIGH, NORMAL, LOW) - default is NORMAL

    Returns:
        bytes: Encoded packet ready to send over socket
    """
    # Ensure priority is valid
    if priority not in PRIORITY_LEVELS:
        priority = "NORMAL"
    
    packet = f"{packet_type}|{seq}|{priority}|{data}"
    return packet.encode()


# -----------------------------
# PARSE PACKET
# -----------------------------
def parse_packet(packet_bytes):
    """
    Parse received packet into components.

    Args:
        packet_bytes (bytes): Raw data from socket

    Returns:
        tuple: (packet_type, seq, priority, data)
    """

    try:
        message = packet_bytes.decode()
        parts = message.split("|", 3)  # split into max 4 parts

        if len(parts) < 3:
            raise ValueError("Invalid packet format")

        packet_type = parts[0]
        seq = int(parts[1])
        priority = parts[2] if len(parts) >= 3 else "NORMAL"
        data = parts[3] if len(parts) >= 4 else ""

        return packet_type, seq, priority, data

    except Exception as e:
        print(f"[ERROR] Failed to parse packet: {e}")
        return None, None, None, None


# -----------------------------
# OPTIONAL: VALIDATE PACKET TYPE
# -----------------------------
VALID_TYPES = {"JOIN", "JOIN_ACK", "ALERT", "ACK"}

def is_valid_type(packet_type):
    return packet_type in VALID_TYPES


# -----------------------------
# OPTIONAL: DEBUG HELPER
# -----------------------------
def debug_packet(packet_bytes):
    """
    Print packet details (useful for debugging)
    """
    ptype, seq, priority, data = parse_packet(packet_bytes)
    print(f"[DEBUG] TYPE={ptype}, SEQ={seq}, PRIORITY={priority}, DATA={data}")