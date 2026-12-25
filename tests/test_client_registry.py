import threading

from protocol.packet_format import Priority
from server.client_manager import ClientRegistry


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def addr(n):
    return ("127.0.0.1", 9000 + n)


def test_add_assigns_incrementing_ids_and_is_idempotent():
    reg = ClientRegistry()
    a, created_a = reg.add(addr(1))
    b, created_b = reg.add(addr(2))
    again, created_again = reg.add(addr(1))
    assert (a.id, b.id) == (1, 2)
    assert created_a and created_b and not created_again
    assert again is a
    assert len(reg) == 2


def test_ids_are_never_reused():
    reg = ClientRegistry()
    first, _ = reg.add(addr(1))
    reg.remove(first.id)
    second, _ = reg.add(addr(1))
    assert second.id == 2


def test_remove_and_lookup():
    reg = ClientRegistry()
    c, _ = reg.add(addr(1))
    assert reg.get(c.id) is c and reg.by_addr(addr(1)) is c
    assert reg.remove(c.id) is c
    assert reg.get(c.id) is None and reg.by_addr(addr(1)) is None
    assert reg.remove(c.id) is None
    assert reg.remove_addr(addr(1)) is None
    c2, _ = reg.add(addr(2))
    assert reg.remove_addr(addr(2)) is c2


def test_touch_and_expiry():
    clock = FakeClock()
    reg = ClientRegistry(clock=clock)
    old, _ = reg.add(addr(1))
    fresh, _ = reg.add(addr(2))
    clock.t += 8
    assert reg.touch(addr(2)) is fresh
    assert reg.touch(addr(99)) is None
    clock.t += 5
    assert reg.expired(10) == [old]
    assert reg.expired(100) == []


def test_resolve_all_selected_unknown_and_filtered():
    reg = ClientRegistry()
    ids = [reg.add(addr(i))[0].id for i in range(1, 5)]
    reg.set_priority_filter(ids[1], ["HIGH"])  # client 2 accepts only HIGH
    everyone = reg.resolve(Priority.NORMAL)
    assert [c.id for c in everyone.clients] == [1, 3, 4]
    assert everyone.filtered_ids == [2]
    picked = reg.resolve(Priority.HIGH, [3, 2, 3, 42])
    assert [c.id for c in picked.clients] == [3, 2]  # order kept, duplicate removed
    assert picked.unknown_ids == [42]
    assert reg.resolve(Priority.LOW, []).clients  # empty list means everyone


def test_priority_filter_can_be_cleared_and_unknown_id_reported():
    reg = ClientRegistry()
    c, _ = reg.add(addr(1))
    assert reg.set_priority_filter(c.id, [Priority.LOW, "high"])
    assert c.accepts(Priority.LOW) and c.accepts(Priority.HIGH) and not c.accepts(Priority.NORMAL)
    assert reg.set_priority_filter(c.id, None)
    assert c.accepts(Priority.NORMAL)
    assert not reg.set_priority_filter(77, None)


def test_describe():
    reg = ClientRegistry()
    assert reg.describe() == "No clients connected"
    reg.add(addr(1))
    assert "[1] 127.0.0.1:9001" in reg.describe()


def test_concurrent_adds_get_unique_ids():
    reg = ClientRegistry()
    results = []

    def worker(base):
        for i in range(50):
            results.append(reg.add(("10.0.0.1", base * 1000 + i))[0].id)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 400 and len(set(results)) == 400
