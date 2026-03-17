def calculate_latency(start, end):
    return end - start


def calculate_throughput(messages, total_time):
    return messages / total_time