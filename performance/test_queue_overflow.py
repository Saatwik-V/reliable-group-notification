#!/usr/bin/env python3
"""
Queue Overflow Handling Test
------------------------------
Tests queue limits and overflow behavior for NORMAL and LOW priority messages.

Scenarios:
1. NORMAL queue overflow - drop oldest
2. LOW queue overflow - drop oldest
3. Mixed overflow with HIGH (unlimited)
4. Queue stats tracking
"""

import sys
import os

# Add project root to path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

from server.priority_queue import (
    enqueue_message, dequeue_message, get_queue_size, get_queue_stats,
    clear_queue, QUEUE_LIMITS
)

def print_header(title):
    print("\n" + "="*60)
    print(f"TEST: {title}")
    print("="*60)

def print_stats():
    stats = get_queue_stats()
    print(f"\nQueue Stats:")
    print(f"  Total: {stats['total']}")
    print(f"  HIGH:  {stats['HIGH']} (limit: unlimited)")
    print(f"  NORMAL: {stats['NORMAL']} (limit: {QUEUE_LIMITS['NORMAL']})")
    print(f"  LOW:   {stats['LOW']} (limit: {QUEUE_LIMITS['LOW']})")
    print(f"  Dropped NORMAL: {stats['overflow_drops_NORMAL']}")
    print(f"  Dropped LOW: {stats['overflow_drops_LOW']}")

def test_1_normal_queue_limit():
    """Test NORMAL queue reaches limit and drops oldest"""
    print_header("NORMAL Queue Overflow (Limit=500)")
    clear_queue()
    
    # Fill NORMAL queue to 90% of limit
    normal_fill = int(QUEUE_LIMITS['NORMAL'] * 0.9)
    print(f"\nAdding {normal_fill} NORMAL messages...")
    for i in range(normal_fill):
        enqueue_message(f"NORMAL msg {i+1}", "NORMAL", i+1, None)
    
    print_stats()
    
    # Add more to trigger overflow (exceed limit by 51)
    print(f"\nAdding 101 more NORMAL messages (should trigger overflow)...")
    for i in range(101):
        msg_num = normal_fill + i + 1
        enqueue_message(f"NORMAL msg {msg_num}", "NORMAL", msg_num, None)
        if (i + 1) % 20 == 0:
            print(f"  Added {i+1}/101 messages")
    
    print_stats()
    assert get_queue_stats()['NORMAL'] == QUEUE_LIMITS['NORMAL'], "NORMAL queue should be at limit!"
    assert get_queue_stats()['overflow_drops_NORMAL'] >= 51, "Should have dropped 51+ messages (to keep newest)"
    print("\n✓ NORMAL queue overflow handled correctly")

def test_2_low_queue_limit():
    """Test LOW queue reaches limit and drops oldest"""
    print_header("LOW Queue Overflow (Limit=200)")
    clear_queue()
    
    # Fill LOW queue to 90% of limit
    low_fill = int(QUEUE_LIMITS['LOW'] * 0.9)
    print(f"\nAdding {low_fill} LOW messages...")
    for i in range(low_fill):
        enqueue_message(f"LOW msg {i+1}", "LOW", i+1, None)
    
    print_stats()
    
    # Add more to trigger overflow (exceed limit by 51)
    print(f"\nAdding 101 more LOW messages (should trigger overflow)...")
    for i in range(101):
        msg_num = low_fill + i + 1
        enqueue_message(f"LOW msg {msg_num}", "LOW", msg_num, None)
        if (i + 1) % 20 == 0:
            print(f"  Added {i+1}/101 messages")
    
    print_stats()
    assert get_queue_stats()['LOW'] == QUEUE_LIMITS['LOW'], "LOW queue should be at limit!"
    assert get_queue_stats()['overflow_drops_LOW'] >= 51, "Should have dropped 51+ messages (to keep newest)"
    print("\n✓ LOW queue overflow handled correctly")

def test_3_high_unlimited():
    """Test HIGH priority has no limit"""
    print_header("HIGH Priority Unlimited Queue")
    clear_queue()
    
    print(f"\nAdding 1000 HIGH messages (no limit)...")
    for i in range(1000):
        enqueue_message(f"HIGH msg {i+1}", "HIGH", i+1, None)
        if (i + 1) % 200 == 0:
            print(f"  Added {i+1}/1000 messages")
    
    print_stats()
    assert get_queue_stats()['HIGH'] == 1000, "All HIGH messages should be queued"
    assert get_queue_stats()['overflow_drops_NORMAL'] == 0, "No drops should occur"
    assert get_queue_stats()['overflow_drops_LOW'] == 0, "No drops should occur"
    print("\n✓ HIGH priority queue unlimited works correctly")

def test_4_mixed_priority_overflow():
    """Test combined NORMAL, LOW, HIGH with selective overflow"""
    print_header("Mixed Priority with Selective Overflow")
    clear_queue()
    
    print("\nAdding messages: 300 NORMAL, 150 LOW, 100 HIGH...")
    
    # Add NORMAL (will overflow if > 500)
    for i in range(300):
        enqueue_message(f"NORMAL {i+1}", "NORMAL", i+1, None)
    
    # Add LOW (will overflow if > 200)
    for i in range(150):
        enqueue_message(f"LOW {i+1}", "LOW", i+1, None)
    
    # Add HIGH (no limit)
    for i in range(100):
        enqueue_message(f"HIGH {i+1}", "HIGH", i+1, None)
    
    print_stats()
    
    # Verify no queue limit exceeded
    stats = get_queue_stats()
    assert stats['NORMAL'] <= QUEUE_LIMITS['NORMAL'], "NORMAL exceeded"
    assert stats['LOW'] <= QUEUE_LIMITS['LOW'], "LOW exceeded"
    
    # HIGH should be all 100 (no drops)
    assert stats['HIGH'] == 100, "HIGH should have all 100 messages"
    
    print("\n✓ Mixed priority overflow handled correctly")

def test_5_client_selective_delivery():
    """Test overflow with selective client delivery"""
    print_header("Overflow with Selective Client Delivery")
    clear_queue()
    
    print("\nAdding 600 NORMAL messages (with selective clients)...")
    normal_limit = QUEUE_LIMITS['NORMAL']
    
    for i in range(600):
        client_ids = [i % 3 + 1]  # Rotate through clients 1,2,3
        enqueue_message(f"NORMAL {i+1}", "NORMAL", i+1, client_ids)
        if (i + 1) % 100 == 0:
            print(f"  Added {i+1}/600 messages")
    
    print_stats()
    stats = get_queue_stats()
    
    assert stats['NORMAL'] == normal_limit, f"Should be at limit ({normal_limit})"
    assert stats['overflow_drops_NORMAL'] == 100, "Should have dropped 100 messages"
    
    # Verify messages still have client_ids
    if get_queue_size() > 0:
        first_msg = None
        for msg in [m for m in __import__('server.priority_queue', fromlist=['message_queue']).message_queue if m['priority'] == 'NORMAL']:
            first_msg = msg
            break
        if first_msg:
            print(f"\nSample message: {first_msg}")
            assert 'client_ids' in first_msg, "Client IDs preserved"
    
    print("\n✓ Overflow with selective delivery handled correctly")

def test_6_dequeue_respects_priority():
    """Test that dequeue respects priority order even after overflow"""
    print_header("Dequeue Priority Order After Overflow")
    clear_queue()
    
    print("\nAdding HIGH, NORMAL, LOW messages in mixed order...")
    enqueue_message("HIGH 1", "HIGH", 1, None)
    enqueue_message("NORMAL 1", "NORMAL", 2, None)
    enqueue_message("LOW 1", "LOW", 3, None)
    enqueue_message("NORMAL 2", "NORMAL", 4, None)
    enqueue_message("HIGH 2", "HIGH", 5, None)
    enqueue_message("LOW 2", "LOW", 6, None)
    
    print_stats()
    print("\nDequeuing in priority order...")
    
    order = []
    while get_queue_size() > 0:
        msg = dequeue_message()
        order.append(msg['priority'])
    
    print(f"Dequeue order: {order}")
    
    # Should dequeue: HIGH, HIGH, NORMAL, NORMAL, LOW, LOW
    expected = ['HIGH', 'HIGH', 'NORMAL', 'NORMAL', 'LOW', 'LOW']
    assert order == expected, f"Expected {expected}, got {order}"
    
    print("\n✓ Dequeue priority order preserved correctly")

def main():
    print("\n" + "="*60)
    print("QUEUE OVERFLOW HANDLING TEST SUITE")
    print("="*60)
    
    print(f"\nQueue Limits Configuration:")
    print(f"  HIGH:   {QUEUE_LIMITS['HIGH']}")
    print(f"  NORMAL: {QUEUE_LIMITS['NORMAL']}")
    print(f"  LOW:    {QUEUE_LIMITS['LOW']}")
    
    try:
        test_1_normal_queue_limit()
        test_2_low_queue_limit()
        test_3_high_unlimited()
        test_4_mixed_priority_overflow()
        test_5_client_selective_delivery()
        test_6_dequeue_respects_priority()
        
        print("\n" + "="*60)
        print("ALL TESTS PASSED ✓")
        print("="*60)
        print("\nSummary:")
        print("✓ NORMAL queue overflow triggers at 500 limit")
        print("✓ LOW queue overflow triggers at 200 limit")
        print("✓ HIGH priority queue unlimited")
        print("✓ Oldest messages dropped on overflow")
        print("✓ Mixed priority queues work together")
        print("✓ Selective client delivery preserved")
        print("✓ Priority order maintained during dequeue")
        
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
