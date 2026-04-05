# Manages connected clients
import threading
import time

clients = {}  # Changed to dict: {client_id: {'addr': address, 'priority_filter': None}}
client_counter = 0
client_counter_lock = threading.Lock()

def add_client(addr):
    global client_counter
    
    with client_counter_lock:
        if addr not in [c['addr'] for c in clients.values()]:
            client_counter += 1
            client_id = client_counter
            clients[client_id] = {
                'addr': addr,
                'priority_filter': None,  # None = receive all, or set to ["HIGH", "NORMAL", "LOW"]
                'connected_at': time.time()
            }
            print(f"[CLIENT ADDED] ID={client_id} | Address={addr}")
            return client_id
    return None

def remove_client(addr):
    to_remove = [cid for cid, c in clients.items() if c['addr'] == addr]
    for cid in to_remove:
        print(f"[CLIENT REMOVED] ID={cid} | Address={addr}")
        del clients[cid]

def get_clients():
    """Returns all clients as a dict"""
    return clients

def get_client_addresses():
    """Returns list of all client addresses"""
    return [c['addr'] for c in clients.values()]

def get_clients_list():
    """Returns formatted list of connected clients"""
    if not clients:
        return "No clients connected"
    
    client_list = []
    for cid, info in clients.items():
        client_list.append(f"  [{cid}] {info['addr']}")
    return "\n".join(client_list)

def set_client_priority_filter(client_id, priority_levels):
    """
    Set which priority levels a client should receive.
    
    Args:
        client_id (int): Client ID
        priority_levels (list): List of priorities to receive (e.g., ["HIGH", "NORMAL"])
                               None = receive all
    """
    if client_id in clients:
        clients[client_id]['priority_filter'] = priority_levels
        print(f"[PRIORITY FILTER] Client {client_id} set to receive: {priority_levels}")
        return True
    return False

def should_send_to_client(client_id, priority):
    """
    Check if a client should receive a message based on priority filter.
    
    Args:
        client_id (int): Client ID
        priority (str): Message priority (HIGH, NORMAL, LOW)
    
    Returns:
        bool: True if client should receive the message
    """
    if client_id not in clients:
        return False
    
    priority_filter = clients[client_id]['priority_filter']
    if priority_filter is None:
        # No filter - client receives all messages
        return True
    
    return priority in priority_filter