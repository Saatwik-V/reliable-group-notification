"""
Priority Queue Module
---------------------
Manages message prioritization and queuing with size limits.

HIGH priority messages are sent immediately (no queue limit).
NORMAL priority messages queued (max 500).
LOW priority messages queued (max 200).

When queue limit reached for NORMAL/LOW:
  → Drop oldest message of same priority
  → Queue new message
  → Log overflow event
"""

from protocol.packet_format import PRIORITY_LEVELS
import time

# Message queue stores (priority, timestamp, message, sequence)
message_queue = []

# Queue size limits per priority
QUEUE_LIMITS = {
    'HIGH': float('inf'),      # No limit - emergencies
    'NORMAL': 500,             # Standard notifications
    'LOW': 200                 # Low urgency messages
}

OVERFLOW_STATS = {
    'NORMAL': 0,               # Count of dropped NORMAL messages
    'LOW': 0                   # Count of dropped LOW messages
}


def count_messages_by_priority(priority):
    """Count messages with specific priority in queue"""
    return sum(1 for msg in message_queue if msg['priority'] == priority)


def find_oldest_message_by_priority(priority):
    """Find oldest (by timestamp) message with specific priority"""
    matching = [msg for msg in message_queue if msg['priority'] == priority]
    if matching:
        return min(matching, key=lambda x: x['timestamp'])
    return None


def enqueue_message(message, priority, seq, client_ids=None):
    """
    Add a message to the priority queue with overflow handling.
    
    Args:
        message (str): The message content
        priority (str): Priority level (HIGH, NORMAL, LOW)
        seq (int): Sequence number
        client_ids (list): Optional list of client IDs to receive this message
    
    Returns:
        bool: True if message enqueued, False if dropped due to overflow
    """
    timestamp = time.time()
    new_msg = {
        'priority': priority,
        'seq': seq,
        'message': message,
        'timestamp': timestamp,
        'client_ids': client_ids
    }
    
    # Check queue limit for this priority
    priority_count = count_messages_by_priority(priority)
    limit = QUEUE_LIMITS.get(priority, float('inf'))
    
    if priority_count >= limit and limit != float('inf'):
        # Queue full - drop oldest message of same priority
        oldest = find_oldest_message_by_priority(priority)
        if oldest:
            message_queue.remove(oldest)
            OVERFLOW_STATS[priority] += 1
            dropped_seq = oldest.get('seq', '?')
            print(f"[QUEUE OVERFLOW] {priority} queue full (limit={limit}) - dropped oldest msg SEQ={dropped_seq}")
    
    # Add new message
    message_queue.append(new_msg)
    
    # Sort by priority (lower number = higher priority)
    message_queue.sort(key=lambda x: PRIORITY_LEVELS.get(x['priority'], 1))
    
    if client_ids:
        clients_str = f"Client IDs: {client_ids}"
    else:
        clients_str = "All clients"
    
    current_priority_count = count_messages_by_priority(priority)
    print(f"[QUEUE ENQUEUE] {priority} msg SEQ={seq} | {clients_str} | Queue: {len(message_queue)} total, {current_priority_count} {priority}")
    
    return True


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


def get_queue_stats():
    """Get detailed queue statistics"""
    return {
        'total': len(message_queue),
        'HIGH': count_messages_by_priority('HIGH'),
        'NORMAL': count_messages_by_priority('NORMAL'),
        'LOW': count_messages_by_priority('LOW'),
        'overflow_drops_NORMAL': OVERFLOW_STATS['NORMAL'],
        'overflow_drops_LOW': OVERFLOW_STATS['LOW']
    }


def clear_queue():
    """Clear all queued messages and reset overflow statistics"""
    message_queue.clear()
    OVERFLOW_STATS['NORMAL'] = 0
    OVERFLOW_STATS['LOW'] = 0
    print("[QUEUE] Cleared all messages and reset statistics")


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
