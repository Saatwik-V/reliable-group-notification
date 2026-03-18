import socket
import threading
import ssl

from protocol.packet_format import parse_packet
from client.client_utils import send_ack

# -----------------------------
# CONFIGURATION
# -----------------------------
SERVER_IP = "127.0.0.1"

UDP_PORT = 5000      # For alerts
TCP_PORT = 6000      # For secure JOIN

BUFFER_SIZE = 1024

# -----------------------------
# CREATE UDP SOCKET (for alerts)
# -----------------------------
client_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


# -----------------------------
# SECURE JOIN (TCP + SSL)
# -----------------------------
def secure_join():
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    secure_sock = context.wrap_socket(sock, server_hostname="localhost")

    secure_sock.connect((SERVER_IP, TCP_PORT))

    secure_sock.send("JOIN".encode())

    response = secure_sock.recv(1024).decode()
    print("[SECURE JOIN SUCCESS]", response)

    secure_sock.close()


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
                send_ack(client_socket, (SERVER_IP, UDP_PORT), seq)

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

    # Step 1: Secure JOIN using TCP + SSL
    secure_join()

    # Step 2: Start receiving alerts (UDP)
    threading.Thread(target=receive_messages, daemon=True).start()

    # Keep client alive
    while True:
        pass


if __name__ == "__main__":
    main()