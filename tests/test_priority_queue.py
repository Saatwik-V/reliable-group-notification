import threading

import pytest

from protocol.packet_format import Priority
from server.priority_queue import AlertQueue


def drain(q):
    out = []
    while (item := q.get()) is not None:
        out.append(item)
    return out


def test_empty_queue_returns_none():
    q = AlertQueue()
    assert q.get() is None and len(q) == 0


def test_high_first_then_normal_then_low_fifo_within_priority():
    q = AlertQueue()
    for text, prio in [("l1", "LOW"), ("n1", "NORMAL"), ("h1", "HIGH"), ("n2", "NORMAL"),
                       ("l2", "LOW"), ("h2", "HIGH")]:
        q.put(text, prio)
    assert [a.text for a in drain(q)] == ["h1", "h2", "n1", "n2", "l1", "l2"]


def test_default_limits_match_original_design():
    q = AlertQueue()
    assert q.limits == {Priority.HIGH: None, Priority.NORMAL: 500, Priority.LOW: 200}


def test_normal_overflow_drops_oldest_same_priority_only():
    q = AlertQueue()
    q.put("low-keep", "LOW")
    for i in range(500):
        assert q.put(f"n{i}", "NORMAL").dropped is None
    result = q.put("n500", "NORMAL")
    assert result.dropped is not None and result.dropped.text == "n0"
    assert q.depth(Priority.NORMAL) == 500
    assert q.depth(Priority.LOW) == 1  # other priorities untouched
    texts = [a.text for a in drain(q)]
    assert texts[0] == "n1" and texts[499] == "n500" and texts[-1] == "low-keep"
    assert q.stats().overflow_drops[Priority.NORMAL] == 1


def test_low_overflow_at_200():
    q = AlertQueue()
    for i in range(250):
        q.put(f"l{i}", "LOW")
    s = q.stats()
    assert s.depth[Priority.LOW] == 200
    assert s.overflow_drops[Priority.LOW] == 50
    assert q.get().text == "l50"


def test_high_is_unbounded():
    q = AlertQueue()
    for i in range(2000):
        assert q.put(f"h{i}", "HIGH").dropped is None
    assert q.depth(Priority.HIGH) == 2000
    assert q.stats().overflow_drops[Priority.HIGH] == 0


def test_custom_limits_and_validation():
    q = AlertQueue(limits={Priority.NORMAL: 2})
    for t in "abc":
        q.put(t, "NORMAL")
    assert [a.text for a in drain(q)] == ["b", "c"]
    with pytest.raises(ValueError):
        AlertQueue(limits={Priority.LOW: 0})


def test_client_ids_are_preserved_and_ids_unique():
    q = AlertQueue()
    a = q.put("x", "NORMAL", [3, 1]).item
    b = q.put("y", "NORMAL").item
    assert a.client_ids == (3, 1) and b.client_ids is None
    assert a.id != b.id


def test_invalid_priority_is_rejected_not_coerced():
    with pytest.raises(ValueError):
        AlertQueue().put("x", "URGENT")


def test_stats_and_clear():
    q = AlertQueue()
    q.put("a", "HIGH")
    q.put("b", "LOW")
    q.get()
    s = q.stats()
    assert (s.total, s.enqueued, s.dequeued) == (1, 2, 1)
    assert q.clear() == 1 and len(q) == 0
    assert q.stats().enqueued == 2  # statistics survive clear()


def test_thread_safety_no_lost_or_duplicated_items():
    q = AlertQueue(limits={Priority.NORMAL: 10_000})
    seen = []

    def producer(n):
        for i in range(500):
            q.put(f"{n}-{i}", "NORMAL")

    threads = [threading.Thread(target=producer, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    seen = [a.text for a in drain(q)]
    assert len(seen) == 4000 and len(set(seen)) == 4000
    for n in range(8):  # per-producer FIFO order preserved
        mine = [int(t.split("-")[1]) for t in seen if t.startswith(f"{n}-")]
        assert mine == sorted(mine)
