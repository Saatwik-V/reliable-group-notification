import socket
import threading
import time

from protocol.packet_format import parse_packet, create_packet
from server.client_manager import add_client, remove_client, get_clients_list, get_clients
from server.reliability import reliable_broadcast, selective_broadcast, handle_ack
from server.priority_queue import enqueue_message, dequeue_message, should_send_immediately, get_queue_size

SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000
BUFFER_SIZE = 1024

server_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
server_socket.bind((SERVER_IP, SERVER_PORT))

print(f"[SERVER STARTED] {SERVER_IP}:{SERVER_PORT}")


def receive_messages():
    while True:
        data, addr = server_socket.recvfrom(BUFFER_SIZE)
        packet_type, seq, priority, message = parse_packet(data)

        if packet_type == "JOIN":
            print(f"[RECV] JOIN from {addr}")
            add_client(addr)

            ack = create_packet("JOIN_ACK", 0, "OK", "NORMAL")
            server_socket.sendto(ack, addr)

        elif packet_type == "ACK":
            handle_ack(seq, addr)


def send_alerts():
    """
    Send alerts with priority handling and selective client targeting.
    Supports both immediate and queued delivery to all or specific clients.
    HIGH priority → sent immediately
    NORMAL/LOW → queued and processed sequentially
    """
    while True:
        print("\n" + "="*50)
        print("=== ALERT MENU ===")
        print("="*50)
        print("1. Send single alert (all clients)")
        print("2. Send single alert (selective clients)")
        print("3. Queue messages (batch mode - with selective option)")
        print("4. Process all queued messages")
        print("5. View connected clients")
        
        mode_choice = input("\nSelect mode (1-5) [default=1]: ").strip()
        
        if mode_choice == "5":
            view_clients()
        elif mode_choice == "2":
            send_selective_alert()
        elif mode_choice == "3":
            batch_queue_mode()
        elif mode_choice == "4":
            process_all_queued()
        else:
            # Mode 1: Send single alert to all clients
            send_single_alert(selective=False)


def view_clients():
    """Display all connected clients"""
    print("\n" + "-"*50)
    print("CONNECTED CLIENTS:")
    print("-"*50)
    clients_list = get_clients_list()
    print(clients_list)
    print("-"*50)


def select_clients():
    """
    Prompt user to select which clients should receive the message.
    
    Returns:
        list: List of selected client IDs, or None for all clients
    """
    clients = get_clients()
    if not clients:
        print("[ERROR] No clients connected!")
        return None
    
    print("\n--- SELECT CLIENTS ---")
    print(get_clients_list())
    
    client_ids = sorted(clients.keys())
    while True:
        selection = input("\nEnter client IDs to receive message (comma-separated, or 'all'): ").strip().lower()
        
        if selection == "all":
            return None  # None means all clients
        
        try:
            selected = [int(x.strip()) for x in selection.split(",")]
            # Validate all IDs exist
            if all(cid in client_ids for cid in selected):
                return selected
            else:
                invalid = [cid for cid in selected if cid not in client_ids]
                print(f"[ERROR] Invalid client IDs: {invalid}")
        except ValueError:
            print("[ERROR] Please enter valid integer IDs or 'all'")


def send_single_alert(selective=False):
    """Send a single alert message with optional client selection"""
    print("\n--- ENTER ALERT ---")
    print("1. HIGH   (Emergency/Fire Alert)")
    print("2. NORMAL (Standard Message) [default]")
    print("3. LOW    (Low Urgency)")
    
    priority_choice = input("Select priority (1/2/3) [default=2]: ").strip()
    
    # Map choice to priority level
    priority_map = {"1": "HIGH", "2": "NORMAL", "3": "LOW", "": "NORMAL"}
    priority = priority_map.get(priority_choice, "NORMAL")
    
    msg = input("Enter ALERT: ").strip()
    
    if not msg:
        print("[SKIP] No message entered")
        return
    
    # Get client selection if selective mode
    selected_client_ids = None
    if selective:
        selected_client_ids = select_clients()
        if selected_client_ids is None and len(get_clients()) == 0:
            return
    
    # Send immediately - all priorities (no queueing in this mode)
    print(f"[SEND ALERT] Sending {priority} priority alert...")
    if selective and selected_client_ids is not None:
        selective_broadcast(server_socket, msg, priority, selected_client_ids)
    else:
        reliable_broadcast(server_socket, msg, priority)


def send_selective_alert():
    """Send alert to specific selected clients - sends immediately"""
    print("\n--- SELECTIVE ALERT MODE ---")
    selected_client_ids = select_clients()
    
    if selected_client_ids is None:
        if len(get_clients()) > 0:
            print("[INFO] Selected: All clients")
        else:
            return
    else:
        print(f"[INFO] Selected Client IDs: {selected_client_ids}")
    
    # Get priority
    print("\n1. HIGH   (Emergency/Fire Alert)")
    print("2. NORMAL (Standard Message) [default]")
    print("3. LOW    (Low Urgency)")
    
    priority_choice = input("Select priority (1/2/3) [default=2]: ").strip()
    priority_map = {"1": "HIGH", "2": "NORMAL", "3": "LOW", "": "NORMAL"}
    priority = priority_map.get(priority_choice, "NORMAL")
    
    msg = input("Enter ALERT: ").strip()
    
    if not msg:
        print("[SKIP] No message entered")
        return
    
    # Send immediately - all priorities sent directly (no queueing)
    print(f"[SEND ALERT] Sending {priority} priority alert to selected clients...")
    selective_broadcast(server_socket, msg, priority, selected_client_ids)


def batch_queue_mode():
    """
    Add multiple messages to queue with selective client targeting.
    """
    print("\n=== Batch Queue Mode ===")
    print("Enter messages to queue (one per line, empty line to finish):")
    messages = []
    
    # Get default client selection for all messages (or per-message)
    use_defaults = input("\nUse same clients for all messages? (y/n) [default=y]: ").strip().lower()
    
    default_client_ids = None
    if use_defaults != "n":
        print("\n--- SELECT CLIENTS FOR ALL MESSAGES ---")
        print(get_clients_list())
        selection = input("\nEnter client IDs (comma-separated, or 'all') [default=all]: ").strip().lower()
        
        if selection and selection != "all":
            try:
                default_client_ids = [int(x.strip()) for x in selection.split(",")]
            except ValueError:
                print("[ERROR] Invalid format, using all clients")
                default_client_ids = None
        # else: None means all clients
    
    # Get messages
    while True:
        msg = input("\nEnter message (or press Enter to finish): ").strip()
        if not msg:
            break
        
        priority_choice = input("  Priority (1=HIGH, 2=NORMAL, 3=LOW) [default=2]: ").strip()
        priority_map = {"1": "HIGH", "2": "NORMAL", "3": "LOW", "": "NORMAL"}
        priority = priority_map.get(priority_choice, "NORMAL")
        
        # Get clients for this message (if not using defaults)
        client_ids = default_client_ids
        if use_defaults == "n":
            print(f"  --- SELECT CLIENTS FOR THIS MESSAGE ---")
            print(f"  {get_clients_list()}")
            selection = input("  Enter client IDs (comma-separated, or 'all'): ").strip().lower()
            
            if selection == "all":
                client_ids = None
            else:
                try:
                    client_ids = [int(x.strip()) for x in selection.split(",")]
                except ValueError:
                    print("  [ERROR] Invalid format, using all clients")
                    client_ids = None
        
        # Format for display
        clients_str = f"Clients: {client_ids}" if client_ids else "Clients: all"
        messages.append((msg, priority, client_ids))
        print(f"  Added: {priority} message → {clients_str}")
    
    # Add all messages to queue
    if messages:
        print(f"\n[BATCH] Adding {len(messages)} messages to queue...")
        for msg, priority, client_ids in messages:
            if should_send_immediately(priority):
                # HIGH priority - send immediately
                clients_str = f"Clients: {client_ids}" if client_ids else "Clients: all"
                print(f"[BATCH] HIGH priority msg sent immediately (NOT queued): {msg} [{clients_str}]")
                if client_ids:
                    selective_broadcast(server_socket, msg, priority, client_ids)
                else:
                    reliable_broadcast(server_socket, msg, priority)
            else:
                # Queue for later
                enqueue_message(msg, priority, 0, client_ids)
        
        print(f"\n[BATCH] {get_queue_size()} messages now in queue")
        print("[TIP] Use 'Mode 4: Process all queued messages' to send them")
    else:
        print("[BATCH] No messages added")


def process_all_queued():
    """
    Process and send all queued messages one by one.
    Respects selective client targeting for each message.
    """
    queue_size = get_queue_size()
    if queue_size == 0:
        print("[QUEUE] Queue is empty!")
        return
    
    print(f"\n[QUEUE] Processing {queue_size} messages...")
    count = 0
    while get_queue_size() > 0:
        count += 1
        queued_msg = dequeue_message()
        if queued_msg:
            client_ids = queued_msg.get('client_ids')
            clients_str = f"Clients: {client_ids}" if client_ids else "Clients: all"
            print(f"[SEND {count}/{queue_size}] {queued_msg['priority']} message: {queued_msg['message']} [{clients_str}]")
            
            # Send selectively if clients specified, otherwise broadcast
            if client_ids:
                selective_broadcast(server_socket, queued_msg['message'], queued_msg['priority'], client_ids)
            else:
                reliable_broadcast(server_socket, queued_msg['message'], queued_msg['priority'])
            
            time.sleep(1)  # Small delay between sends
    
    print(f"[QUEUE] All {count} messages processed!")


# Run threads
threading.Thread(target=receive_messages, daemon=True).start()
threading.Thread(target=send_alerts, daemon=True).start()

while True:
    pass