import time

# -----------------------------
# LATENCY
# -----------------------------
def calculate_latency(start_time, end_time):
    """
    Latency = time taken for one message
    """
    return end_time - start_time


# -----------------------------
# THROUGHPUT
# -----------------------------
def calculate_throughput(total_messages, total_time):
    """
    Throughput = messages per second
    """
    if total_time == 0:
        return 0
    return total_messages / total_time


# -----------------------------
# PACKET LOSS RATE
# -----------------------------
def calculate_packet_loss(sent, received):
    """
    Packet loss percentage
    """
    if sent == 0:
        return 0
    loss = sent - received
    return (loss / sent) * 100


# -----------------------------
# PRINT METRICS
# -----------------------------
def print_metrics(latency, throughput, loss):
    print("\n📊 PERFORMANCE METRICS")
    print("----------------------------")
    print(f"Latency       : {latency:.4f} seconds")
    print(f"Throughput    : {throughput:.2f} msg/sec")
    print(f"Packet Loss   : {loss:.2f}%")