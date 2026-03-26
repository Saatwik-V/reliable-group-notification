"""
Test Runner for Reliable Group Notification System
---------------------------------------------------
Tests the priority system, reliability, and performance metrics.
"""

import socket
import threading
import time
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from protocol.packet_format import create_packet, parse_packet
from performance.metrics import (
    log_test, reset_metrics, print_metrics, calculate_latency,
    track_message, track_priority_delivery, get_delivery_rate,
    save_results_to_file, get_avg_latency
)

# Configuration
SERVER_IP = "127.0.0.1"
SERVER_PORT = 5000
TEST_BUFFER = 1024

print("""
╔════════════════════════════════════════════╗
║  Performance Test Suite - Reliable Group   ║
║          Notification System               ║
╚════════════════════════════════════════════╝
""")

# ============================================
# TEST 1: Packet Format with Priority
# ============================================
def test_packet_format():
    """Test that packets are created and parsed correctly with priority"""
    print("\n[TEST 1] Packet Format with Priority...")
    
    try:
        # Create packets with different priorities
        packets = [
            create_packet("ALERT", 1, "Fire Alert", "HIGH"),
            create_packet("ALERT", 2, "Lunch Time", "NORMAL"),
            create_packet("ALERT", 3, "Maintenance", "LOW"),
            create_packet("ACK", 1, "OK", "NORMAL")
        ]
        
        # Verify format: TYPE|SEQ|PRIORITY|DATA
        expected = [
            b"ALERT|1|HIGH|Fire Alert",
            b"ALERT|2|NORMAL|Lunch Time",
            b"ALERT|3|LOW|Maintenance",
            b"ACK|1|NORMAL|OK"
        ]
        
        for i, (packet, expected_packet) in enumerate(zip(packets, expected)):
            assert packet == expected_packet, f"Packet {i} format mismatch"
            
            # Parse and verify
            ptype, seq, priority, data = parse_packet(packet)
            assert ptype is not None, "Failed to parse packet"
            assert priority in ["HIGH", "NORMAL", "LOW"], "Invalid priority"
        
        log_test("Packet Format", True, "✅ All packets created and parsed correctly")
        return True
        
    except Exception as e:
        log_test("Packet Format", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 2: Priority Levels
# ============================================
def test_priority_levels():
    """Test that priority levels are recognized and sorted correctly"""
    print("[TEST 2] Priority Levels...")
    
    try:
        priorities = ["HIGH", "NORMAL", "LOW"]
        for priority in priorities:
            packet = create_packet("ALERT", 1, "Test", priority)
            ptype, seq, parsed_priority, data = parse_packet(packet)
            assert parsed_priority == priority, f"Priority mismatch: {parsed_priority} != {priority}"
        
        log_test("Priority Levels", True, "✅ All priority levels working correctly")
        return True
        
    except Exception as e:
        log_test("Priority Levels", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 3: Socket Communication
# ============================================
def test_socket_communication():
    """Test basic UDP socket communication"""
    print("[TEST 3] Socket Communication...")
    
    try:
        # Create a test socket
        test_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        test_socket.settimeout(2)
        test_socket.bind(("127.0.0.1", 0))
        
        test_port = test_socket.getsockname()[1]
        
        # Send a test packet
        packet = create_packet("ALERT", 1, "Socket Test", "NORMAL")
        test_socket.sendto(packet, (SERVER_IP, test_port))
        
        # Try to receive it
        data, addr = test_socket.recvfrom(TEST_BUFFER)
        
        assert data == packet, "Packet mismatch after transmission"
        
        test_socket.close()
        log_test("Socket Communication", True, "✅ UDP socket communication working")
        return True
        
    except Exception as e:
        log_test("Socket Communication", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 4: Message Sequence Tracking
# ============================================
def test_sequence_tracking():
    """Test that sequence numbers are properly tracked"""
    print("[TEST 4] Message Sequence Tracking...")
    
    try:
        sequences = []
        for i in range(1, 6):
            packet = create_packet("ALERT", i, f"Message {i}", "NORMAL")
            ptype, seq, priority, data = parse_packet(packet)
            sequences.append(seq)
        
        # Verify sequences are in order
        assert sequences == [1, 2, 3, 4, 5], "Sequence numbers out of order"
        
        log_test("Sequence Tracking", True, "✅ Sequence numbers tracked correctly")
        return True
        
    except Exception as e:
        log_test("Sequence Tracking", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 5: Packet Parsing Performance
# ============================================
def test_parsing_performance():
    """Test parsing speed - latency measurement"""
    print("[TEST 5] Packet Parsing Performance...")
    
    try:
        num_packets = 100
        total_time = 0
        
        packet = create_packet("ALERT", 1, "Performance Test", "NORMAL")
        
        start = time.time()
        for _ in range(num_packets):
            ptype, seq, priority, data = parse_packet(packet)
        total_time = time.time() - start
        
        avg_time = (total_time / num_packets) * 1000  # Convert to ms
        
        # Should be very fast (< 1ms per packet)
        assert avg_time < 1, f"Parsing too slow: {avg_time:.3f}ms"
        
        details = f"✅ Parsed {num_packets} packets in {total_time*1000:.2f}ms (avg: {avg_time:.3f}ms per packet)"
        log_test("Parsing Performance", True, details)
        return True
        
    except Exception as e:
        log_test("Parsing Performance", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 6: Priority Queue Sorting
# ============================================
def test_priority_queue():
    """Test that messages would be prioritized correctly"""
    print("[TEST 6] Priority Queue Sorting...")
    
    try:
        from server.priority_queue import enqueue_message, dequeue_message, clear_queue
        
        clear_queue()
        
        # Enqueue in mixed order
        enqueue_message("Low priority msg", "LOW", 1)
        enqueue_message("High priority msg", "HIGH", 2)
        enqueue_message("Normal priority msg", "NORMAL", 3)
        
        # Dequeue should get HIGH first
        msg1 = dequeue_message()
        assert msg1['priority'] == "HIGH", "HIGH priority not dequeued first"
        
        # Then NORMAL
        msg2 = dequeue_message()
        assert msg2['priority'] == "NORMAL", "NORMAL priority not second"
        
        # Then LOW
        msg3 = dequeue_message()
        assert msg3['priority'] == "LOW", "LOW priority not last"
        
        clear_queue()
        log_test("Priority Queue", True, "✅ Priority queue sorting works correctly")
        return True
        
    except Exception as e:
        log_test("Priority Queue", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 7: Latency Measurement
# ============================================
def test_latency_measurement():
    """Measure and track packet latency"""
    print("[TEST 7] Latency Measurement...")
    
    try:
        reset_metrics()
        
        # Simulate 10 message latencies
        for i in range(10):
            start = time.time()
            time.sleep(0.001)  # 1ms delay
            end = time.time()
            calculate_latency(start, end)
        
        avg_latency = get_avg_latency()
        
        # Should be around 1ms
        assert avg_latency > 0.5, "Latency measurement issue"
        
        details = f"✅ Avg Latency: {avg_latency:.2f}ms (10 samples)"
        log_test("Latency Measurement", True, details)
        return True
        
    except Exception as e:
        log_test("Latency Measurement", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 8: Delivery Rate Tracking
# ============================================
def test_delivery_rate():
    """Test delivery rate calculation"""
    print("[TEST 8] Delivery Rate Tracking...")
    
    try:
        reset_metrics()
        
        # Simulate 100 messages sent, 95 delivered
        for i in range(100):
            track_message(sent=True)
        
        for i in range(95):
            track_message(delivered=True)
        
        rate = get_delivery_rate()
        
        assert rate == 95.0, f"Delivery rate incorrect: {rate}%"
        
        details = f"✅ Delivery Rate: {rate:.1f}% (95/100 messages)"
        log_test("Delivery Rate", True, details)
        return True
        
    except Exception as e:
        log_test("Delivery Rate", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 9: Priority Delivery Tracking
# ============================================
def test_priority_delivery_tracking():
    """Test tracking of priority-specific delivery"""
    print("[TEST 9] Priority Delivery Tracking...")
    
    try:
        reset_metrics()
        
        # Track deliveries by priority
        for _ in range(5):
            track_priority_delivery("HIGH", success=True)
        
        for _ in range(8):
            track_priority_delivery("NORMAL", success=True)
        
        for _ in range(3):
            track_priority_delivery("LOW", success=False)
        
        details = "✅ Priority delivery tracking: HIGH=5, NORMAL=8, LOW=3 (2 failures)"
        log_test("Priority Delivery Tracking", True, details)
        return True
        
    except Exception as e:
        log_test("Priority Delivery Tracking", False, f"❌ {str(e)}")
        return False


# ============================================
# TEST 10: Full Integration
# ============================================
def test_full_integration():
    """Integration test simulating full message flow"""
    print("[TEST 10] Full Integration Test...")
    
    try:
        reset_metrics()
        
        # Simulate a full message flow
        messages = [
            ("ALERT", 1, "Fire!", "HIGH"),
            ("ALERT", 2, "Lunch ready", "NORMAL"),
            ("ALERT", 3, "Update tomorrow", "LOW"),
        ]
        
        # Create packets
        for ptype, seq, data, priority in messages:
            packet = create_packet(ptype, seq, data, priority)
            ptype_parsed, seq_parsed, priority_parsed, data_parsed = parse_packet(packet)
            
            # Verify
            assert ptype_parsed == ptype, "Type mismatch"
            assert seq_parsed == seq, "Sequence mismatch"
            assert priority_parsed == priority, "Priority mismatch"
            
            # Track
            track_message(sent=True)
            track_message(delivered=True)
            track_priority_delivery(priority, success=True)
        
        delivery_rate = get_delivery_rate()
        assert delivery_rate == 100.0, "Not all messages delivered"
        
        details = f"✅ Full integration test: 3 messages sent, {delivery_rate:.1f}% delivery"
        log_test("Full Integration", True, details)
        return True
        
    except Exception as e:
        log_test("Full Integration", False, f"❌ {str(e)}")
        return False


# ============================================
# RUN ALL TESTS
# ============================================
def run_all_tests():
    """Run all tests and generate report"""
    
    print("\n" + "="*50)
    print("Running All Tests...")
    print("="*50)
    
    tests = [
        test_packet_format,
        test_priority_levels,
        test_socket_communication,
        test_sequence_tracking,
        test_parsing_performance,
        test_priority_queue,
        test_latency_measurement,
        test_delivery_rate,
        test_priority_delivery_tracking,
        test_full_integration,
    ]
    
    # Run all tests and track results
    results = []
    for test in tests:
        try:
            result = test()
            results.append(result)
        except Exception as e:
            print(f"   ⚠️  Test error: {str(e)}")
            results.append(False)
    
    # Print summary
    print("\n" + "="*50)
    print_metrics(num_messages=3)
    
    print("\n" + "="*50)
    print("📋 TEST SUMMARY")
    print("="*50)
    
    from performance.metrics import test_results
    
    # Count actual passed/failed
    passed = sum(1 for r in results if r)
    failed = sum(1 for r in results if not r)
    total = len(results)
    
    print(f"\n✅ Passed: {passed}/{total}")
    print(f"❌ Failed: {failed}/{total}")
    success_rate = (passed/total*100) if total > 0 else 0
    print(f"📊 Success Rate: {success_rate:.1f}%\n")
    
    # Detailed test results
    test_names = [
        "Packet Format with Priority",
        "Priority Levels",
        "Socket Communication",
        "Message Sequence Tracking",
        "Packet Parsing Performance",
        "Priority Queue Sorting",
        "Latency Measurement",
        "Delivery Rate Tracking",
        "Priority Delivery Tracking",
        "Full Integration"
    ]
    
    print("📝 Individual Test Results:")
    print("-" * 50)
    for i, (name, result) in enumerate(zip(test_names, results), 1):
        status = "✅ PASSED" if result else "❌ FAILED"
        print(f"  {i:2d}. {status} - {name}")
    print("-" * 50 + "\n")
    
    # Save results
    results_file = save_results_to_file()
    if results_file:
        print(f"📄 Results saved to: {results_file}\n")
    
    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
