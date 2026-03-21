import time
from protocol.packet_format import create_packet
from server.client_manager import get_clients

pending_acks = {}
seq_number = 0


def reliable_broadcast(server_socket, message, priority="NORMAL"):
    global seq_number

    seq_number += 1
    packet = create_packet("ALERT", seq_number, message, priority)

    clients = get_clients()
    pending_acks[seq_number] = set(clients)

    print(f"[SEND ALERT] SEQ={seq_number} | PRIORITY={priority} | MSG={message}")

    for client in clients:
        server_socket.sendto(packet, client)

    wait_for_acks(server_socket, seq_number, packet)


def wait_for_acks(server_socket, seq, packet):
    timeout = 2
    retries = 3

    for attempt in range(retries):
        start = time.time()

        while time.time() - start < timeout:
            if seq not in pending_acks or len(pending_acks[seq]) == 0:
                print(f"[ALL ACKS RECEIVED] SEQ={seq}")
                return

        print(f"[RETRANSMIT] SEQ={seq}, Attempt={attempt+1}")

        for client in pending_acks[seq]:
            server_socket.sendto(packet, client)

    print(f"[FAILED DELIVERY] SEQ={seq}")


def handle_ack(seq, client_address):
    if seq in pending_acks and client_address in pending_acks[seq]:
        pending_acks[seq].remove(client_address)
        print(f"[ACK RECEIVED] SEQ={seq} from {client_address}")