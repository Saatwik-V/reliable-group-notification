"""
Packet Format Module
--------------------
Defines how messages are created and parsed in the system.

Format:
    TYPE|SEQ|DATA

Example:
    ALERT|1|Fire in Lab
    ACK|1|OK
"""

# -----------------------------
# CREATE PACKET
# -----------------------------
def create_packet(packet_type, seq, data):
    """
    Create a packet in the format: TYPE|SEQ|DATA

    Args:
        packet_type (str): Type of packet (JOIN, ALERT, ACK, etc.)
        seq (int): Sequence number
        data (str): Message content

    Returns:
        bytes: Encoded packet ready to send over socket
    """

    packet = f"{packet_type}|{seq}|{data}"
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
        tuple: (packet_type, seq, data)
    """

    try:
        message = packet_bytes.decode()
        parts = message.split("|", 2)  # split into max 3 parts

        if len(parts) != 3:
            raise ValueError("Invalid packet format")

        packet_type = parts[0]
        seq = int(parts[1])
        data = parts[2]

        return packet_type, seq, data

    except Exception as e:
        print(f"[ERROR] Failed to parse packet: {e}")
        return None, None, None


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
    ptype, seq, data = parse_packet(packet_bytes)
    print(f"[DEBUG] TYPE={ptype}, SEQ={seq}, DATA={data}")