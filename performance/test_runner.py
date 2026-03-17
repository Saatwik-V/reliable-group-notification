import time
import socket

SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000

def run_test(num_messages=10):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    start = time.time()

    for i in range(num_messages):
        msg = f"Test Message {i}"
        sock.sendto(msg.encode(), (SERVER_IP, SERVER_PORT))

    end = time.time()

    print(f"Sent {num_messages} messages in {end - start:.4f} seconds")


if __name__ == "__main__":
    run_test(50)