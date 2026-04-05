"""
Priority Queue Module
---------------------
Manages message prioritization and queuing.

HIGH priority messages are sent immediately.
NORMAL and LOW priority messages are queued.
"""

from protocol.packet_format import PRIORITY_LEVELS
import time

# Message queue stores (priority, timestamp, message, sequence)
message_queue = []


def enqueue_message(message, priority, seq, client_ids=None):
    """
    Add a message to the priority queue.
    
    Args:
        message (str): The message content
        priority (str): Priority level (HIGH, NORMAL, LOW)
        seq (int): Sequence number
        client_ids (list): Optional list of client IDs to receive this message
                          If None, message goes to all clients
    """
    timestamp = time.time()
    message_queue.append({
        'priority': priority,
        'seq': seq,
        'message': message,
        'timestamp': timestamp,
        'client_ids': client_ids  # None = all clients, list = specific clients
    })
    
    # Sort by priority (lower number = higher priority)
    message_queue.sort(key=lambda x: PRIORITY_LEVELS.get(x['priority'], 1))
    
    if client_ids:
        clients_str = f"Client IDs: {client_ids}"
    else:
        clients_str = "All clients"
    
    print(f"[QUEUE ENQUEUE] {priority} msg SEQ={seq} | {clients_str} | Queue size: {len(message_queue)}")


def dequeue_message():
    """
    Get the next highest priority message from queue.
    
    Returns:
        dict: Message data or None if queue is empty
    """
    if message_queue:
        msg = message_queue.pop(0)
        print(f"[QUEUE DEQUEUE] {msg['priority']} msg SEQ={msg['seq']} removed | Queue size: {len(message_queue)}")
        return msg
    return None


def get_queue_size():
    """Get current queue size"""
    return len(message_queue)


def clear_queue():
    """Clear all queued messages"""
    message_queue.clear()
    print("[QUEUE] Cleared all messages")


def should_send_immediately(priority):
    """
    Determine if message should be sent immediately.
    HIGH priority messages bypass the queue.
    
    Args:
        priority (str): Priority level
        
    Returns:
        bool: True if should send immediately
    """
    return priority == "HIGH"
