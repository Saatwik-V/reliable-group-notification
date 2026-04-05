import socket
import threading
import sys
import os
import time

from protocol.packet_format import parse_packet, create_packet
from client.client_utils import send_ack

# Track received message sequences to prevent duplicates
# Uses tuple (seq, timestamp) to expire old entries after 10s
received_sequences = {}  # {seq: timestamp}
received_sequences_lock = threading.Lock()
DUPLICATE_TIMEOUT = 10  # Seconds to remember sequence numbers

# ANSI Color codes for terminal output
class Colors:
    RED = '\033[91m'      # HIGH priority - red
    YELLOW = '\033[93m'   # NORMAL priority - yellow
    CYAN = '\033[96m'     # LOW priority - cyan
    GREEN = '\033[92m'    # Success messages - green
    RESET = '\033[0m'     # Reset to default
    BOLD = '\033[1m'      # Bold text

# Priority display settings
PRIORITY_DISPLAY = {
    "HIGH": (Colors.RED + "🔴 [HIGH PRIORITY]" + Colors.RESET, "HIGH", 5),      # (display, name, beep_count)
    "NORMAL": (Colors.YELLOW + "🟡 [NORMAL]" + Colors.RESET, "NORMAL", 1),
    "LOW": (Colors.CYAN + "🔵 [LOW]" + Colors.RESET, "LOW", 0)
}

# -----------------------------
# CONFIGURATION
# -----------------------------
SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000   # For all communication (alerts, ACKs, JOIN)

BUFFER_SIZE = 1024

# -----------------------------
# CREATE UDP SOCKET (for alerts)
# -----------------------------
client_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
# Bind to receive alerts on a specific port
client_socket.bind(("127.0.0.1", 0))  # Auto-assign available port
client_udp_port = client_socket.getsockname()[1]


# -----------------------------
# JOIN SERVER (UDP)
# -----------------------------
def join_server():
    """Send JOIN request to server via UDP"""
    print(f"[JOIN_CLIENT] Starting connection to {SERVER_IP}:{SERVER_PORT}")
    join_packet = create_packet("JOIN", 0, "", "NORMAL")
    print(f"[PACKET_CREATED] Created JOIN packet")
    client_socket.sendto(join_packet, (SERVER_IP, SERVER_PORT))
    print("[JOIN REQUEST SENT] Waiting for JOIN_ACK...")
    
    # Wait for JOIN_ACK from server
    try:
        data, _ = client_socket.recvfrom(BUFFER_SIZE)
        packet_type, seq, priority, message = parse_packet(data)
        print(f"[PACKET_RECEIVED] Received packet type: {packet_type}")
        
        if packet_type == "JOIN_ACK":
            print(Colors.GREEN + "[JOIN ACK RECEIVED] Connected to server" + Colors.RESET)
            print(f"[CLIENT_PORT] Listening on port {client_udp_port}")
    except Exception as e:
        print(f"[ERROR] Failed to join server: {e}")


def play_alert_sound(priority):
    """
    Play alert sound for HIGH priority messages.
    Uses system sound for macOS/Linux/Windows compatibility.
    
    Args:
        priority (str): Priority level
    """
    if priority == "HIGH":
        # Play 5 beeps for HIGH priority emergency alert
        import os
        import platform
        
        system = platform.system()
        
        if system == "Darwin":  # macOS
            # Use osascript beep (most reliable on macOS)
            for _ in range(5):
                os.system('osascript -e "beep" 2>/dev/null')
                time.sleep(0.15)  # Delay between beeps
        elif system == "Windows":
            # Windows: use winsound module (built-in)
            try:
                import winsound
                for _ in range(5):
                    winsound.Beep(1000, 100)  # Frequency 1000Hz, Duration 100ms
                    time.sleep(0.15)
            except ImportError:
                # Fallback if winsound not available
                for _ in range(5):
                    sys.stdout.write('\a')
                    sys.stdout.flush()
                    time.sleep(0.15)
        else:  # Linux and others
            # Linux: use speaker-test or fallback to bell
            for _ in range(5):
                os.system('echo -e "\\a" 2>/dev/null || printf "\\a"')
                time.sleep(0.15)


# -----------------------------
# RECEIVE ALERTS (UDP)
# -----------------------------
def receive_messages():
    print("[LISTEN] Client waiting for alerts...")
    while True:
        try:
            data, _ = client_socket.recvfrom(BUFFER_SIZE)
            print(f"[ALERT_RECEIVED] Got {len(data)} bytes")

            packet_type, seq, priority, message = parse_packet(data)
            print(f"[PACKET_PARSED] Type={packet_type}, SEQ={seq}, Priority={priority}")

            if packet_type == "ALERT":
                # Check if we've already received this sequence number (duplicate prevention with timeout)
                with received_sequences_lock:
                    current_time = time.time()
                    
                    # Clean up old entries older than DUPLICATE_TIMEOUT
                    expired_seqs = [s for s, t in received_sequences.items() if current_time - t > DUPLICATE_TIMEOUT]
                    for s in expired_seqs:
                        del received_sequences[s]
                    
                    # Check if this is a duplicate within the timeout window
                    if seq in received_sequences:
                        print(f"[DUPLICATE_IGNORED] SEQ={seq} (already received {current_time - received_sequences[seq]:.1f}s ago)")
                        continue
                    
                    # Mark this sequence as received
                    received_sequences[seq] = current_time
                    print(f"[SEQUENCE_TRACKED] Added SEQ={seq} to received list")
                
                # Get display format for this priority
                display_label, priority_name, beep_count = PRIORITY_DISPLAY.get(
                    priority, PRIORITY_DISPLAY["NORMAL"]
                )
                
                # Display message with priority color
                print(f"\n{display_label} {message} (SEQ={seq})")
                
                # OPTIMIZED: Send ACK immediately first (before sound) to minimize RTT
                print(f"[ACK_SENDING] Sending ACK for SEQ={seq} to server")
                send_ack(client_socket, (SERVER_IP, SERVER_PORT), seq)
                
                # Play alert sound for HIGH priority (non-blocking UI feedback)
                if priority == "HIGH":
                    print(f"[ALERT_SOUND] Playing 5 emergency beeps...")
                    play_alert_sound(priority)
                    print(f"[ALERT_SOUND] Beeps completed")

            elif packet_type == "JOIN_ACK":
                print(Colors.GREEN + "[JOIN ACK RECEIVED]" + Colors.RESET)

        except Exception as e:
            print(f"[ERROR] {e}")
            break


# -----------------------------
# MAIN FUNCTION
# -----------------------------
def main():
    print("\n" + "="*50)
    print("[CLIENT STARTED]")
    print(f"[CONFIG] Server: {SERVER_IP}:{SERVER_PORT}")
    print(f"[CONFIG] Buffer size: {BUFFER_SIZE} bytes")
    print("="*50)

    # Step 1: JOIN server using UDP
    print("\n[STEP 1] Joining server...")
    join_server()

    # Step 2: Start receiving alerts (UDP)
    print("\n[STEP 2] Starting message listener thread...")
    threading.Thread(target=receive_messages, daemon=True).start()

    # Keep client alive
    print("[STATUS] Client is running. Waiting for alerts...\n")
    while True:
        pass


if __name__ == "__main__":
    main()