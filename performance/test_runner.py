import socket
import time

from performance.metrics import (
    calculate_latency,
    calculate_throughput,
    calculate_packet_loss,
    print_metrics
)

SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000
BUFFER_SIZE = 1024


def run_performance_test(num_messages=20):
    """
    Simulates sending messages to measure:
    - latency
    - throughput
    - packet loss
    """

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    sent = 0
    received = 0

    latencies = []

    print(f"\n[TEST STARTED] Sending {num_messages} messages...\n")

    start_total = time.time()

    for i in range(num_messages):
        message = f"TEST_MESSAGE_{i}".encode()

        start = time.time()

        sock.sendto(message, (SERVER_IP, SERVER_PORT))
        sent += 1

        # Try receiving response (optional, depends on server)
        sock.settimeout(1)

        try:
            data, _ = sock.recvfrom(BUFFER_SIZE)
            end = time.time()

            latency = calculate_latency(start, end)
            latencies.append(latency)

            received += 1

        except socket.timeout:
            print(f"[TIMEOUT] Message {i} lost")

    end_total = time.time()

    # -----------------------------
    # METRICS CALCULATION
    # -----------------------------
    total_time = end_total - start_total

    avg_latency = sum(latencies) / len(latencies) if latencies else 0
    throughput = calculate_throughput(sent, total_time)
    packet_loss = calculate_packet_loss(sent, received)

    # -----------------------------
    # OUTPUT
    # -----------------------------
    print_metrics(avg_latency, throughput, packet_loss)

    sock.close()


if __name__ == "__main__":
    run_performance_test(30)