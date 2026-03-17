import socket
import threading

# -----------------------------
# CONFIGURATION
# -----------------------------
SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000
BUFFER_SIZE = 1024

# -----------------------------
# CREATE UDP SOCKET
# -----------------------------
client_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

# -----------------------------
# FUNCTION: RECEIVE MESSAGES
# -----------------------------
def receive_messages():
    while True:
        try:
            data, _ = client_socket.recvfrom(BUFFER_SIZE)
            message = data.decode()

            if message.startswith("ALERT"):
                print(f"\n[ALERT RECEIVED] {message}")

            elif message == "JOIN_ACK":
                print("[CONNECTED TO SERVER]")

            else:
                print(f"[SERVER MESSAGE] {message}")

        except:
            break


# -----------------------------
# SEND JOIN REQUEST
# -----------------------------
def join_server():
    client_socket.sendto("JOIN".encode(), (SERVER_IP, SERVER_PORT))


# -----------------------------
# OPTIONAL: SEND MESSAGE TO SERVER
# -----------------------------
def send_messages():
    while True:
        msg = input()
        client_socket.sendto(msg.encode(), (SERVER_IP, SERVER_PORT))


# -----------------------------
# MAIN
# -----------------------------
print("[CLIENT STARTED] Connecting to server...")

# Send JOIN request
join_server()

# Start receiving thread
threading.Thread(target=receive_messages, daemon=True).start()

# Start sending thread (optional)
threading.Thread(target=send_messages, daemon=True).start()

# Keep program running
while True:
    pass