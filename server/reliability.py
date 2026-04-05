import time
from protocol.packet_format import create_packet
from server.client_manager import get_clients, get_client_addresses, remove_client, should_send_to_client

pending_acks = {}
seq_number = 0


def reliable_broadcast(server_socket, message, priority="NORMAL"):
    """
    Send alert to all connected clients (legacy function - backwards compatible).
    
    Args:
        server_socket: UDP socket
        message (str): Message content
        priority (str): Message priority
    """
    global seq_number

    seq_number += 1
    packet = create_packet("ALERT", seq_number, message, priority)

    clients_list = get_client_addresses()
    pending_acks[seq_number] = set(clients_list)

    print(f"[SEND ALERT - ALL CLIENTS] SEQ={seq_number} | PRIORITY={priority} | MSG={message}")

    for client_addr in clients_list:
        server_socket.sendto(packet, client_addr)

    wait_for_acks(server_socket, seq_number, packet)


def selective_broadcast(server_socket, message, priority="NORMAL", selected_client_ids=None):
    """
    Send alert to selected clients only.
    
    Args:
        server_socket: UDP socket
        message (str): Message content
        priority (str): Message priority
        selected_client_ids (list): List of client IDs to send to
                                    If None or empty, sends to all clients that accept this priority
    """
    global seq_number

    seq_number += 1
    packet = create_packet("ALERT", seq_number, message, priority)

    clients_dict = get_clients()
    
    # Determine which clients to send to
    recipients = {}
    
    if selected_client_ids and len(selected_client_ids) > 0:
        # Send to specific selected clients
        for cid in selected_client_ids:
            if cid in clients_dict:
                if should_send_to_client(cid, priority):
                    recipients[cid] = clients_dict[cid]['addr']
    else:
        # Send to all clients that accept this priority
        for cid, info in clients_dict.items():
            if should_send_to_client(cid, priority):
                recipients[cid] = info['addr']
    
    if not recipients:
        print(f"[NO RECIPIENTS] No clients to send SEQ={seq_number}")
        return
    
    recipient_ids = list(recipients.keys())
    recipient_addrs = [recipients[cid] for cid in recipient_ids]
    pending_acks[seq_number] = set(recipient_addrs)

    print(f"[SEND ALERT - SELECTIVE] SEQ={seq_number} | PRIORITY={priority} | Clients={recipient_ids} | MSG={message}")

    for client_addr in recipient_addrs:
        server_socket.sendto(packet, client_addr)

    wait_for_acks(server_socket, seq_number, packet)


def wait_for_acks(server_socket, seq, packet):
    timeout = 0.5  # OPTIMIZED: Reduced from 2s for faster recovery on localhost
    max_retries = 2  # OPTIMIZED: Reduced from 3 - localhost is highly reliable
    retry_count = 0

    while retry_count < max_retries:
        start = time.time()
        
        # Wait for ACKs with timeout
        while time.time() - start < timeout:
            if seq not in pending_acks or len(pending_acks[seq]) == 0:
                print(f"[SEND SUCCESS] SEQ={seq} - All recipients received")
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