import socket
import threading

from protocol.packet_format import parse_packet, create_packet
from server.client_manager import add_client
from server.reliability import reliable_broadcast, handle_ack

SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000
BUFFER_SIZE = 1024

server_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
server_socket.bind((SERVER_IP, SERVER_PORT))

print(f"[SERVER STARTED] {SERVER_IP}:{SERVER_PORT}")


def receive_messages():
    while True:
        data, addr = server_socket.recvfrom(BUFFER_SIZE)
        packet_type, seq, message = parse_packet(data)

        if packet_type == "JOIN":
            add_client(addr)

            ack = create_packet("JOIN_ACK", 0, "OK")
            server_socket.sendto(ack, addr)

        elif packet_type == "ACK":
            handle_ack(seq, addr)


def send_alerts():
    while True:
        msg = input("Enter ALERT: ")
        reliable_broadcast(server_socket, msg)


# Run threads
threading.Thread(target=receive_messages, daemon=True).start()
threading.Thread(target=send_alerts, daemon=True).start()

while True:
    pass