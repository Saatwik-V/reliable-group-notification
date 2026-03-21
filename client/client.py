import socket
import threading

from protocol.packet_format import parse_packet, create_packet
from client.client_utils import send_ack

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
    join_packet = create_packet("JOIN", 0, "")
    client_socket.sendto(join_packet, (SERVER_IP, SERVER_PORT))
    print("[JOIN REQUEST SENT]")
    
    # Wait for JOIN_ACK from server
    try:
        data, _ = client_socket.recvfrom(BUFFER_SIZE)
        packet_type, seq, message = parse_packet(data)
        
        if packet_type == "JOIN_ACK":
            print("[JOIN ACK RECEIVED] Connected to server")
    except Exception as e:
        print(f"[ERROR] Failed to join server: {e}")


# -----------------------------
# RECEIVE ALERTS (UDP)
# -----------------------------
def receive_messages():
    while True:
        try:
            data, _ = client_socket.recvfrom(BUFFER_SIZE)

            packet_type, seq, message = parse_packet(data)

            if packet_type == "ALERT":
                print(f"\n[ALERT RECEIVED] {message} (SEQ={seq})")

                # Send ACK back to server
                send_ack(client_socket, (SERVER_IP, SERVER_PORT), seq)

            elif packet_type == "JOIN_ACK":
                print("[JOIN ACK RECEIVED]")

        except Exception as e:
            print(f"[ERROR] {e}")
            break


# -----------------------------
# MAIN FUNCTION
# -----------------------------
def main():
    print("[CLIENT STARTED]")

    # Step 1: JOIN server using UDP
    join_server()

    # Step 2: Start receiving alerts (UDP)
    threading.Thread(target=receive_messages, daemon=True).start()

    # Keep client alive
    while True:
        pass


if __name__ == "__main__":
    main()