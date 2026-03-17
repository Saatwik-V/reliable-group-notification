# Manages connected clients

clients = set()

def add_client(addr):
    if addr not in clients:
        clients.add(addr)
        print(f"[CLIENT ADDED] {addr}")

def remove_client(addr):
    if addr in clients:
        clients.remove(addr)
        print(f"[CLIENT REMOVED] {addr}")

def get_clients():
    return clients