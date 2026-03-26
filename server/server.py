import socket
import threading

from protocol.packet_format import parse_packet, create_packet
from server.client_manager import add_client, remove_client
from server.reliability import reliable_broadcast, handle_ack
from server.priority_queue import enqueue_message, dequeue_message, should_send_immediately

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
            print(f"[JOIN] Received JOIN request from {addr}")
            add_client(addr)

            ack = create_packet("JOIN_ACK", 0, "OK", "NORMAL")
            server_socket.sendto(ack, addr)
            print(f"[JOIN_ACK_SENT] Sent JOIN_ACK to {addr}")

        elif packet_type == "ACK":
            print(f"[ACK_HANDLER] Processing ACK for SEQ={seq}")
            handle_ack(seq, addr)


def send_alerts():
    """
    Send alerts with priority handling.
    HIGH priority → sent immediately
    NORMAL/LOW → queued and processed sequentially
    """
    while True:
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
            # If HIGH priority, send immediately
            if should_send_immediately(priority):
                print(f"[URGENT] HIGH priority message - sending immediately!")
                print(f"[BROADCAST] Starting reliable delivery with timeout=2s, max_retries=3")
                reliable_broadcast(server_socket, msg, priority)
            else:
                # Otherwise, queue the message
                print(f"[QUEUE_OPERATION] Adding {priority} priority message to queue")
                enqueue_message(msg, priority, 0)  # seq will be set during broadcast
                
                # Process queue (broadcast queued messages)
                print(f"[QUEUE_OPERATION] Processing next message from queue")
                queued_msg = dequeue_message()
                if queued_msg:
                    print(f"[BROADCAST] Starting reliable delivery for queued message")
                    reliable_broadcast(server_socket, queued_msg['message'], queued_msg['priority'])


# Run threads
threading.Thread(target=receive_messages, daemon=True).start()
threading.Thread(target=send_alerts, daemon=True).start()

while True:
    pass