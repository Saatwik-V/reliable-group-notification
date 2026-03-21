from protocol.packet_format import create_packet

def send_join(client_socket, server_addr):
    packet = create_packet("JOIN", 0, "client")
    client_socket.sendto(packet, server_addr)


def send_ack(client_socket, server_addr, seq):
    # Send ACK with NORMAL priority
    ack_packet = create_packet("ACK", seq, "OK", "NORMAL")
    client_socket.sendto(ack_packet, server_addr)