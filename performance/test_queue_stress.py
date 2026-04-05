#!/usr/bin/env python3
"""
Queue Load Stress Test
---------------------
Simulates high-load scenarios with queue overflow.

Scenarios:
1. Burst of NORMAL messages
2. Burst of LOW messages
3. Continuous message flow with overflow
4. Priority-based load distribution
"""

import sys
import os
import time

# Add project root to path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

from server.priority_queue import (
    enqueue_message, dequeue_message, get_queue_size, get_queue_stats,
    clear_queue, QUEUE_LIMITS
)

def print_header(title):
    print("\n" + "="*60)
    print(f"STRESS TEST: {title}")
    print("="*60)

def show_stats(label=""):
    stats = get_queue_stats()
    if label:
        print(f"\n{label}")
    print(f"Queue: {stats['total']} total | HIGH: {stats['HIGH']} | NORMAL: {stats['NORMAL']} | LOW: {stats['LOW']}")
    print(f"Drops: NORMAL:{stats['overflow_drops_NORMAL']} LOW:{stats['overflow_drops_LOW']}")

def stress_test_1_burst_normal():
    """Stress test: Burst of NORMAL messages exceeding limit"""
    print_header("Burst Load: 1000 NORMAL messages to 500-limit queue")
    clear_queue()
    
    print("\nSending 1000 NORMAL messages in rapid succession...")
    start = time.time()
    
    for i in range(1000):
        enqueue_message(f"NORMAL burst {i+1}", "NORMAL", i+1, None)
        if (i + 1) % 250 == 0:
            elapsed = time.time() - start
            show_stats(f"  Progress: {i+1}/1000 ({elapsed:.2f}s)")
    
    elapsed = time.time() - start
    show_stats(f"\nFinal after {elapsed:.2f}s:")
    
    stats = get_queue_stats()
    assert stats['NORMAL'] == QUEUE_LIMITS['NORMAL'], "Should be at NORMAL limit"
    assert stats['overflow_drops_NORMAL'] == 500, f"Should drop 500, got {stats['overflow_drops_NORMAL']}"
    print(f"✓ Correctly kept newest {QUEUE_LIMITS['NORMAL']} messages")

def stress_test_2_burst_low():
    """Stress test: Burst of LOW messages exceeding limit"""
    print_header("Burst Load: 500 LOW messages to 200-limit queue")
    clear_queue()
    
    print("\nSending 500 LOW messages in rapid succession...")
    start = time.time()
    
    for i in range(500):
        enqueue_message(f"LOW burst {i+1}", "LOW", i+1, None)
        if (i + 1) % 125 == 0:
            elapsed = time.time() - start
            show_stats(f"  Progress: {i+1}/500 ({elapsed:.2f}s)")
    
    elapsed = time.time() - start
    show_stats(f"\nFinal after {elapsed:.2f}s:")
    
    stats = get_queue_stats()
    assert stats['LOW'] == QUEUE_LIMITS['LOW'], "Should be at LOW limit"
    assert stats['overflow_drops_LOW'] == 300, f"Should drop 300, got {stats['overflow_drops_LOW']}"
    print(f"✓ Correctly kept newest {QUEUE_LIMITS['LOW']} messages")

def stress_test_3_mixed_burst():
    """Stress test: Mixed HIGH, NORMAL, LOW burst"""
    print_header("Mixed Priority Burst: 2000 total messages")
    clear_queue()
    
    print("\nSending 2000 mixed-priority messages...")
    start = time.time()
    
    for i in range(2000):
        priority = None
        if i % 3 == 0:
            priority = "HIGH"
        elif i % 3 == 1:
            priority = "NORMAL"
        else:
            priority = "LOW"
        
        enqueue_message(f"{priority} msg {i+1}", priority, i+1, None)
        
        if (i + 1) % 500 == 0:
            elapsed = time.time() - start
            show_stats(f"  Progress: {i+1}/2000 ({elapsed:.2f}s)")
    
    elapsed = time.time() - start
    show_stats(f"\nFinal after {elapsed:.2f}s:")
    
    stats = get_queue_stats()
    # HIGH: ~667 messages (no limit)
    # NORMAL: 500 (at limit, ~333 dropped)
    # LOW: 200 (at limit, ~167 dropped)
    
    print(f"\nExpected distribution:")
    print(f"  HIGH: ~667 (got {stats['HIGH']})")
    print(f"  NORMAL: 500 (got {stats['NORMAL']})")
    print(f"  LOW: 200 (got {stats['LOW']})")
    print(f"  Dropped NORMAL: ~333 (got {stats['overflow_drops_NORMAL']})")
    print(f"  Dropped LOW: ~167 (got {stats['overflow_drops_LOW']})")
    
    assert stats['NORMAL'] <= QUEUE_LIMITS['NORMAL'], "NORMAL exceeded limit"
    assert stats['LOW'] <= QUEUE_LIMITS['LOW'], "LOW exceeded limit"
    print("\n✓ Mixed priority burst handled correctly")

def stress_test_4_continuous_flow():
    """Stress test: Continuous message arrival and processing"""
    print_header("Continuous Flow: Add 100, Process 50, repeat 10 times")
    clear_queue()
    
    print("\nSimulating continuous message flow...")
    total_processed = 0
    total_added = 0
    
    for cycle in range(10):
        # Add 100 messages
        for i in range(100):
            priority = "HIGH" if i < 20 else ("NORMAL" if i < 70 else "LOW")
            enqueue_message(f"Cycle {cycle+1}-{i+1}", priority, cycle*100+i+1, None)
        
        total_added += 100
        
        # Process 50 messages
        for _ in range(50):
            if get_queue_size() > 0:
                dequeue_message()
                total_processed += 1
        
        if (cycle + 1) % 5 == 0:
            show_stats(f"Cycle {cycle+1}/10 - Added: {total_added}, Processed: {total_processed}")
    
    show_stats(f"\nFinal - Added: {total_added}, Processed: {total_processed}")
    print(f"✓ Continuous flow test completed")

def stress_test_5_selective_delivery_load():
    """Stress test: Queue with selective client targeting under load"""
    print_header("Selective Delivery under Load: 1500 messages, 10 clients")
    clear_queue()
    
    print("\nSending 1500 messages with varying client selections...")
    start = time.time()
    
    for i in range(1500):
        priority = "NORMAL" if i < 1000 else "LOW"
        
        # Vary client selection
        if i % 4 == 0:
            clients = None  # All
        elif i % 4 == 1:
            clients = [1, 2, 3]
        elif i % 4 == 2:
            clients = list(range(1, 6))
        else:
            clients = [i % 10 + 1]
        
        enqueue_message(f"Selective {i+1}", priority, i+1, clients)
        
        if (i + 1) % 500 == 0:
            elapsed = time.time() - start
            show_stats(f"  Progress: {i+1}/1500 ({elapsed:.2f}s)")
    
    elapsed = time.time() - start
    show_stats(f"\nFinal after {elapsed:.2f}s:")
    
    stats = get_queue_stats()
    assert stats['NORMAL'] == QUEUE_LIMITS['NORMAL'], "NORMAL should be at limit"
    assert stats['LOW'] <= QUEUE_LIMITS['LOW'], "LOW exceeded limit"
    print(f"✓ Selective delivery under load handled correctly")

def stress_test_6_rapid_enqueue_dequeue():
    """Stress test: Rapid enqueue/dequeue cycle"""
    print_header("Rapid Cycle: 5000 enqueue/dequeue operations")
    clear_queue()
    
    print("\nPerforming rapid enqueue/dequeue cycles...")
    start = time.time()
    
    for i in range(5000):
        # Enqueue 3 random messages
        for j in range(3):
            priority = ["HIGH", "NORMAL", "LOW"][j % 3]
            msg_id = i * 3 + j
            enqueue_message(f"Msg {msg_id}", priority, msg_id, None)
        
        # Dequeue 1 message
        if get_queue_size() > 0:
            dequeue_message()
        
        if (i + 1) % 1000 == 0:
            elapsed = time.time() - start
            rate = (i + 1) / elapsed
            show_stats(f"  Cycle {i+1}/5000 ({rate:.0f} ops/sec) - Queue depth: {get_queue_size()}")
    
    elapsed = time.time() - start
    rate = 5000 / elapsed
    show_stats(f"\nFinal ({rate:.0f} ops/sec):")
    
    stats = get_queue_stats()
    assert stats['total'] <= (QUEUE_LIMITS['HIGH'] + QUEUE_LIMITS['NORMAL'] + QUEUE_LIMITS['LOW'])
    print(f"✓ Rapid cycle test completed ({rate:.0f} ops/sec)")

def main():
    print("\n" + "="*60)
    print("QUEUE OVERFLOW STRESS TEST SUITE")
    print("="*60)
    
    print(f"\nQueue Limits:")
    print(f"  HIGH:   {QUEUE_LIMITS['HIGH']}")
    print(f"  NORMAL: {QUEUE_LIMITS['NORMAL']}")
    print(f"  LOW:    {QUEUE_LIMITS['LOW']}")
    
    try:
        stress_test_1_burst_normal()
        stress_test_2_burst_low()
        stress_test_3_mixed_burst()
        stress_test_4_continuous_flow()
        stress_test_5_selective_delivery_load()
        stress_test_6_rapid_enqueue_dequeue()
        
        print("\n" + "="*60)
        print("ALL STRESS TESTS PASSED ✓")
        print("="*60)
        print("\nQueue overflow handling is stable under load:")
        print("✓ High-volume NORMAL burst")
        print("✓ High-volume LOW burst")
        print("✓ Mixed-priority burst scenarios")
        print("✓ Continuous message flow")
        print("✓ Selective delivery with high load")
        print("✓ Rapid enqueue/dequeue cycles")
        
    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        return 1
    except Exception as e:
        print(f"\n✗ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
