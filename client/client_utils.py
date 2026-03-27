from protocol.packet_format import create_packet

def send_join(client_socket, server_addr):
    packet = create_packet("JOIN", 0, "client")
    client_socket.sendto(packet, server_addr)


def send_ack(client_socket, server_addr, seq):
    # Send ACK with NORMAL priority
    print(f"[ACK_CREATE] Creating ACK packet for SEQ={seq}")
    ack_packet = create_packet("ACK", seq, "OK", "NORMAL")
    print(f"[ACK_PACKET] Created ACK packet ({len(ack_packet)} bytes)")
    client_socket.sendto(ack_packet, server_addr)
    print(f"[ACK_SENT] ✓ ACK for SEQ={seq} sent to server")