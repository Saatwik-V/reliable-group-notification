import time
import json

# Metrics storage
metrics_data = {
    "tests": [],
    "total_messages": 0,
    "delivered_messages": 0,
    "total_latency": 0,
    "total_time": 0
}

# Test results
test_results = {
    "passed": 0,
    "failed": 0,
    "tests": []
}

# Performance tracking
latency_samples = []
priority_delivery = {"HIGH": 0, "NORMAL": 0, "LOW": 0}
priority_success = {"HIGH": 0, "NORMAL": 0, "LOW": 0}


# -------- LATENCY --------
def calculate_latency(start_time, end_time):
    """
    Calculate latency for a single message
    Returns: time in milliseconds
    """
    latency_ms = (end_time - start_time) * 1000
    latency_samples.append(latency_ms)
    return latency_ms


def get_avg_latency():
    """Get average latency across all samples"""
    if not latency_samples:
        return 0
    return sum(latency_samples) / len(latency_samples)


def get_max_latency():
    """Get maximum latency"""
    return max(latency_samples) if latency_samples else 0


def get_min_latency():
    """Get minimum latency"""
    return min(latency_samples) if latency_samples else 0


# -------- THROUGHPUT --------
def calculate_throughput(total_messages, total_time):
    """
    Throughput = messages per second
    """
    if total_time == 0:
        return 0
    return total_messages / total_time


# -------- PACKET LOSS RATE --------
def calculate_packet_loss(sent, received):
    """
    Packet loss percentage
    """
    if sent == 0:
        return 0
    loss = sent - received
    return (loss / sent) * 100


# -------- PRIORITY METRICS --------
def track_priority_delivery(priority, success=True):
    """Track priority message delivery"""
    if priority in priority_delivery:
        priority_delivery[priority] += 1
        if success:
            priority_success[priority] += 1


def get_priority_success_rate(priority):
    """Get success rate for specific priority"""
    if priority_delivery.get(priority, 0) == 0:
        return 0
    return (priority_success.get(priority, 0) / priority_delivery.get(priority, 1)) * 100


# -------- RELIABILITY METRICS --------
def track_message(sent=False, delivered=False):
    """Track message delivery"""
    global metrics_data
    if sent:
        metrics_data["total_messages"] += 1
    if delivered:
        metrics_data["delivered_messages"] += 1


def get_delivery_rate():
    """Get overall message delivery rate"""
    if metrics_data["total_messages"] == 0:
        return 0
    return (metrics_data["delivered_messages"] / metrics_data["total_messages"]) * 100


# -------- TEST TRACKING --------
def log_test(test_name, passed, details=""):
    """Log test result"""
    global test_results
    test_results["tests"].append({
        "name": test_name,
        "passed": passed,
        "details": details,
        "timestamp": time.time()
    })
    if passed:
        test_results["passed"] += 1
    else:
        test_results["failed"] += 1


# -------- PRINT METRICS --------
def print_metrics(num_messages=10, total_time=None):
    """Print comprehensive performance metrics"""
    print("\n" + "="*50)
    print("📊 PERFORMANCE METRICS REPORT")
    print("="*50)
    
    # Latency
    print("\n⏱️  LATENCY METRICS:")
    print(f"   Average Latency: {get_avg_latency():.2f} ms")
    print(f"   Min Latency    : {get_min_latency():.2f} ms")
    print(f"   Max Latency    : {get_max_latency():.2f} ms")
    
    # Delivery
    delivery_rate = get_delivery_rate()
    print(f"\n📦 DELIVERY METRICS:")
    print(f"   Messages Sent     : {metrics_data['total_messages']}")
    print(f"   Messages Delivered: {metrics_data['delivered_messages']}")
    print(f"   Delivery Rate     : {delivery_rate:.1f}%")
    
    # Throughput
    if total_time:
        throughput = calculate_throughput(num_messages, total_time)
        print(f"\n⚡ THROUGHPUT:")
        print(f"   Messages/Second: {throughput:.2f}")
    
    # Priority
    print(f"\n🎯 PRIORITY METRICS:")
    for priority in ["HIGH", "NORMAL", "LOW"]:
        if priority_delivery[priority] > 0:
            success_rate = get_priority_success_rate(priority)
            print(f"   {priority:6s}: {priority_delivery[priority]:3d} msgs, {success_rate:5.1f}% success")
    
    print("\n" + "="*50)


def save_results_to_file(filename=None):
    """Save comprehensive test results to markdown file"""
    import os
    from datetime import datetime
    
    # If no filename provided, save to performance/test_results.md
    if filename is None:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        filename = os.path.join(current_dir, "test_results.md")
    
    try:
        with open(filename, 'w') as f:
            # Header
            f.write("# 📊 Comprehensive Test Results Report\n\n")
            f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            
            # Summary
            total_tests = test_results['passed'] + test_results['failed']
            success_rate = (test_results['passed'] / total_tests * 100) if total_tests > 0 else 0
            
            f.write("## 📋 Executive Summary\n\n")
            f.write(f"| Metric | Value |\n")
            f.write(f"|--------|-------|\n")
            f.write(f"| **Total Tests** | {total_tests} |\n")
            f.write(f"| **Passed** ✅ | {test_results['passed']} |\n")
            f.write(f"| **Failed** ❌ | {test_results['failed']} |\n")
            f.write(f"| **Success Rate** | {success_rate:.1f}% |\n")
            f.write(f"| **Status** | {'🎉 ALL TESTS PASSED' if test_results['failed'] == 0 else '⚠️ SOME TESTS FAILED'} |\n\n")
            
            # Performance Metrics
            f.write("## ⏱️ Performance Metrics\n\n")
            f.write(f"### Latency\n")
            f.write(f"| Metric | Value |\n")
            f.write(f"|--------|-------|\n")
            f.write(f"| **Average** | {get_avg_latency():.3f} ms |\n")
            f.write(f"| **Minimum** | {get_min_latency():.3f} ms |\n")
            f.write(f"| **Maximum** | {get_max_latency():.3f} ms |\n")
            f.write(f"| **Samples** | {len(latency_samples)} |\n\n")
            
            # Delivery Metrics
            f.write(f"### Message Delivery\n")
            f.write(f"| Metric | Value |\n")
            f.write(f"|--------|-------|\n")
            f.write(f"| **Messages Sent** | {metrics_data['total_messages']} |\n")
            f.write(f"| **Messages Delivered** | {metrics_data['delivered_messages']} |\n")
            f.write(f"| **Delivery Rate** | {get_delivery_rate():.1f}% |\n\n")
            
            # Priority Metrics
            f.write(f"### Priority System Performance\n")
            f.write(f"| Priority | Count | Success Rate |\n")
            f.write(f"|----------|-------|---------------|\n")
            for priority in ["HIGH", "NORMAL", "LOW"]:
                count = priority_delivery[priority]
                if count > 0:
                    success = get_priority_success_rate(priority)
                    f.write(f"| **{priority}** | {count} | {success:.1f}% ✅ |\n")
                else:
                    f.write(f"| **{priority}** | 0 | N/A |\n")
            f.write("\n")
            
            # Detailed Test Results
            f.write("## 🧪 Detailed Test Results\n\n")
            
            passed_tests = []
            failed_tests = []
            
            for i, test in enumerate(test_results['tests'], 1):
                status = "✅ PASSED" if test['passed'] else "❌ FAILED"
                category = test['name']
                details = test['details']
                
                f.write(f"### {i}. {status} - {category}\n")
                f.write(f"**Details:** {details}\n\n")
                
                if test['passed']:
                    passed_tests.append(test['name'])
                else:
                    failed_tests.append(test['name'])
            
            # Summary by Category
            f.write("## 📊 Test Categories\n\n")
            
            categories = {
                "Packet Format Tests": ["Packet Format", "Priority Levels"],
                "Network Tests": ["Socket Communication"],
                "Tracking Tests": ["Sequence Tracking", "Latency Measurement", "Delivery Rate", "Priority Delivery Tracking"],
                "Performance Tests": ["Parsing Performance"],
                "System Tests": ["Priority Queue", "Full Integration"]
            }
            
            for category, tests in categories.items():
                passed = sum(1 for t in passed_tests if any(x in t for x in tests))
                total = sum(1 for t in test_results['tests'] if any(x in t['name'] for x in tests))
                if total > 0:
                    rate = (passed / total * 100) if total > 0 else 0
                    f.write(f"### {category}\n")
                    f.write(f"- **Passed:** {passed}/{total} ({rate:.0f}%) {'✅' if rate == 100 else '⚠️'}\n\n")
            
            # System Information
            f.write("## ℹ️ System Information\n\n")
            f.write(f"- **UDP Port Used:** 5000\n")
            f.write(f"- **Test Protocol:** UDP Socket Communication\n")
            f.write(f"- **Priority Levels Tested:** 3 (HIGH, NORMAL, LOW)\n")
            f.write(f"- **Total Latency Samples:** {len(latency_samples)}\n\n")
            
            # Recommendations
            f.write("## 💡 Recommendations\n\n")
            if success_rate == 100:
                f.write("✅ **All tests passed!** System is production-ready.\n\n")
            else:
                f.write("⚠️ **Some tests failed.** Please review failed tests above.\n\n")
            
            # Footer
            f.write("---\n")
            f.write("*This report was auto-generated by the performance test suite.*\n")
        
        return filename
    except Exception as e:
        print(f"❌ Failed to save results: {e}")
        return None


def reset_metrics():
    """Reset all metrics for fresh test run"""
    global metrics_data, test_results, latency_samples, priority_delivery, priority_success
    metrics_data = {
        "tests": [],
        "total_messages": 0,
        "delivered_messages": 0,
        "total_latency": 0,
        "total_time": 0
    }
    latency_samples = []
    priority_delivery = {"HIGH": 0, "NORMAL": 0, "LOW": 0}
    priority_success = {"HIGH": 0, "NORMAL": 0, "LOW": 0}
    test_results = {"passed": 0, "failed": 0, "tests": []}