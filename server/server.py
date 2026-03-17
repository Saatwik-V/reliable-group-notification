import socket

# -----------------------------
# CONFIGURATION
# -----------------------------
SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000
BUFFER_SIZE = 1024

# -----------------------------
# CREATE UDP SOCKET
# -----------------------------
server_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

# Bind socket to IP and port
server_socket.bind((SERVER_IP, SERVER_PORT))

print(f"[SERVER STARTED] Listening on {SERVER_IP}:{SERVER_PORT}")

# -----------------------------
# STORE CONNECTED CLIENTS
# -----------------------------
clients = set()   # using set to avoid duplicates

# -----------------------------
# FUNCTION: HANDLE CLIENT MESSAGE
# -----------------------------
def handle_message(message, client_address):
    message = message.decode()

    # ---- JOIN REQUEST ----
    if message == "JOIN":
        if client_address not in clients:
            clients.add(client_address)
            print(f"[NEW CLIENT JOINED] {client_address}")

        # Send acknowledgement
        server_socket.sendto("JOIN_ACK".encode(), client_address)

    # ---- MESSAGE FROM CLIENT ----
    else:
        print(f"[MESSAGE RECEIVED] From {client_address}: {message}")


# -----------------------------
# FUNCTION: BROADCAST MESSAGE
# -----------------------------
def broadcast(message):
    for client in clients:
        server_socket.sendto(message.encode(), client)


# -----------------------------
# MAIN LOOP
# -----------------------------
while True:
    try:
        # Receive message from any client
        data, addr = server_socket.recvfrom(BUFFER_SIZE)

        # Handle the message
        handle_message(data, addr)

    except KeyboardInterrupt:
        print("\n[SERVER STOPPED]")
        break