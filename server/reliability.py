import time
from protocol.packet_format import create_packet
from server.client_manager import get_clients, remove_client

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
    max_retries = 3
    retry_count = 0

    while retry_count < max_retries:
        start = time.time()
        
        # Wait for ACKs with timeout
        while time.time() - start < timeout:
            if seq not in pending_acks or len(pending_acks[seq]) == 0:
                print(f"[ACK SUCCESS] SEQ={seq} - All clients acknowledged")
                return
            time.sleep(0.1)  # Check every 100ms instead of busy waiting
        
        # Timeout occurred - check if we need to retransmit
        if seq in pending_acks and len(pending_acks[seq]) > 0:
            retry_count += 1
            if retry_count < max_retries:
                print(f"[RETRANSMIT] SEQ={seq}, Retry {retry_count}/2 (Attempt {retry_count+1}/{max_retries})")
                # Only retransmit to clients who haven't ACK'd
                for client in list(pending_acks[seq]):
                    server_socket.sendto(packet, client)
        else:
            return
    
    print(f"[DELIVERY FAILED] SEQ={seq} - Max retries exceeded")
    
    # Remove clients that failed to acknowledge
    if seq in pending_acks:
        for failed_client in list(pending_acks[seq]):
            remove_client(failed_client)


def handle_ack(seq, client_address):
    if seq in pending_acks and client_address in pending_acks[seq]:
        pending_acks[seq].remove(client_address)
        print(f"[ACK RECEIVED] SEQ={seq} from {client_address}")