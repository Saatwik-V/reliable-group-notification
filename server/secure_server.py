import socket
import ssl
from protocol.packet_format import create_packet
from server.client_manager import add_client

SERVER_IP = "127.0.0.1"
TCP_PORT = 6000

def start_secure_server():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("security/server.crt", "security/server.key")

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((SERVER_IP, TCP_PORT))
    sock.listen(5)

    print(f"[SECURE SERVER] Running on port {TCP_PORT}")

    with context.wrap_socket(sock, server_side=True) as secure_sock:
        while True:
            conn, addr = secure_sock.accept()
            print(f"[SECURE CONNECT] {addr}")

            data = conn.recv(1024).decode()

            if data == "JOIN":
                add_client((addr[0], addr[1]))  # store client IP + port

                conn.send("JOIN_ACK".encode())

            conn.close()


if __name__ == "__main__":
    start_secure_server()