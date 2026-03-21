"""
Packet Format Module
--------------------
Defines how messages are created and parsed in the system.

Format:
    TYPE|SEQ|PRIORITY|DATA
    
Priority Levels:
    HIGH   - Sent immediately (fire alert, emergency)
    NORMAL - Standard messages (default)
    LOW    - Low urgency messages

Example:
    ALERT|1|HIGH|Fire in Lab
    ALERT|2|NORMAL|Cafeteria open
    ACK|1|NORMAL|OK
"""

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