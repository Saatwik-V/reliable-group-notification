import socket
import threading
import time

from protocol.packet_format import parse_packet, create_packet
from server.client_manager import add_client, remove_client
from server.reliability import reliable_broadcast, handle_ack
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
    Send alerts with priority handling.
    HIGH priority → sent immediately
    NORMAL/LOW → queued and processed sequentially
    """
    while True:
        print("\n=== Alert Menu ===")
        print("1. Send single alert")
        print("2. Queue multiple messages (batch demo)")
        print("3. Process all queued messages")
        
        mode_choice = input("Select mode (1/2/3) [default=1]: ").strip()
        
        if mode_choice == "2":
            batch_queue_mode()
        elif mode_choice == "3":
            process_all_queued()
        else:
            # Mode 1: Send single alert
            print("\n--- Enter Alert ---")
            print("1. HIGH   (Emergency/Fire Alert)")
            print("2. NORMAL (Standard Message) [default]")
            print("3. LOW    (Low Urgency)")
            
            priority_choice = input("Select priority (1/2/3) [default=2]: ").strip()
            
            # Map choice to priority level
            priority_map = {"1": "HIGH", "2": "NORMAL", "3": "LOW", "": "NORMAL"}
            priority = priority_map.get(priority_choice, "NORMAL")
            
            msg = input("Enter ALERT: ").strip()
            
            if msg:
                # If HIGH priority, send immediately (bypasses queue)
                if should_send_immediately(priority):
                    print(f"[BYPASS QUEUE] HIGH priority - sending immediately, NOT queued!")
                    reliable_broadcast(server_socket, msg, priority)
                else:
                    # Otherwise, queue the message
                    print(f"[QUEUE] Adding {priority} priority message to queue")
                    enqueue_message(msg, priority, 0)


def batch_queue_mode():
    """
    Add multiple messages to queue to demonstrate priority bypassing.
    """
    print("\n=== Batch Queue Mode ===")
    print("Enter messages to queue (one per line, empty line to finish):")
    messages = []
    
    while True:
        msg = input("Enter message (or press Enter to finish): ").strip()
        if not msg:
            break
        
        priority_choice = input("  Priority (1=HIGH, 2=NORMAL, 3=LOW) [default=2]: ").strip()
        priority_map = {"1": "HIGH", "2": "NORMAL", "3": "LOW", "": "NORMAL"}
        priority = priority_map.get(priority_choice, "NORMAL")
        
        messages.append((msg, priority))
        print(f"  Added: {priority} message")
    
    # Add all messages to queue
    print(f"\n[BATCH] Adding {len(messages)} messages to queue...")
    for msg, priority in messages:
        if should_send_immediately(priority):
            print(f"[BATCH] HIGH priority msg sent immediately (NOT queued): {msg}")
            reliable_broadcast(server_socket, msg, priority)
        else:
            enqueue_message(msg, priority, 0)
    
    print(f"\n[BATCH] {get_queue_size()} messages now in queue")
    print("[TIP] Use 'Mode 3: Process all queued messages' to send them")


def process_all_queued():
    """
    Process and send all queued messages one by one.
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
            print(f"[SEND {count}/{queue_size}] Broadcasting {queued_msg['priority']} message: {queued_msg['message']}")
            reliable_broadcast(server_socket, queued_msg['message'], queued_msg['priority'])
            time.sleep(1)  # Small delay between sends
    
    print(f"[QUEUE] All {count} messages processed!")


# Run threads
threading.Thread(target=receive_messages, daemon=True).start()
threading.Thread(target=send_alerts, daemon=True).start()

while True:
    pass