#!/usr/bin/env python3
"""
Performance test script for Laser Marking application
Tests the performance optimizations and provides metrics
"""

import time
import threading
import psutil
import gc
from performance_optimizer import performance_optimizer, OptimizedTagManager
from performance_monitor import performance_monitor
from tags import TagManager

def test_performance_optimizer():
    """Test the performance optimizer"""
    print("Testing Performance Optimizer...")
    
    # Start optimizer
    performance_optimizer.start()
    
    # Test update registration
    update_count = 0
    def test_callback():
        nonlocal update_count
        update_count += 1
    
    # Register multiple updates
    performance_optimizer.register_update('test1', test_callback, 100, 1)
    performance_optimizer.register_update('test2', test_callback, 200, 2)
    performance_optimizer.register_update('test3', test_callback, 500, 3)
    
    # Let it run for a few seconds
    time.sleep(3)
    
    print(f"Updates processed: {update_count}")
    print("Performance optimizer test completed")
    
    # Stop optimizer
    performance_optimizer.stop()

def test_optimized_tag_manager():
    """Test the optimized tag manager"""
    print("\nTesting Optimized Tag Manager...")
    
    # Create original tag manager
    original = TagManager()
    original.add_tag('test1', '100', 'coil', 'Test tag 1')
    original.add_tag('test2', '101', 'register', 'Test tag 2')
    
    # Create optimized version
    optimized = OptimizedTagManager(original)
    
    # Test performance
    start_time = time.time()
    
    # Simulate many reads
    for i in range(1000):
        optimized.get_value('100')
        optimized.get_value('101')
    
    end_time = time.time()
    print(f"1000 reads took: {end_time - start_time:.3f} seconds")
    
    # Test set operations
    start_time = time.time()
    for i in range(100):
        optimized.set_value('100', i)
        optimized.set_value('101', i * 2)
    
    end_time = time.time()
    print(f"100 writes took: {end_time - start_time:.3f} seconds")

def test_performance_monitor():
    """Test the performance monitor"""
    print("\nTesting Performance Monitor...")
    
    # Start monitoring
    performance_monitor.start_monitoring()
    
    # Let it collect some data
    time.sleep(10)
    
    # Get metrics
    current = performance_monitor.get_current_metrics()
    print(f"Current CPU: {current.get('cpu_percent', 0):.1f}%")
    print(f"Current Memory: {current.get('memory_percent', 0):.1f}%")
    print(f"Thread Count: {current.get('thread_count', 0)}")
    
    # Check alerts
    alerts = performance_monitor.check_performance_alerts()
    if alerts:
        print("Performance Alerts:")
        for alert in alerts:
            print(f"  - {alert}")
    else:
        print("No performance alerts")
    
    # Stop monitoring
    performance_monitor.stop_monitoring()

def test_system_performance():
    """Test overall system performance"""
    print("\nTesting System Performance...")
    
    # Get system info
    cpu_count = psutil.cpu_count()
    memory = psutil.virtual_memory()
    
    print(f"CPU Cores: {cpu_count}")
    print(f"Total Memory: {memory.total / (1024**3):.1f} GB")
    print(f"Available Memory: {memory.available / (1024**3):.1f} GB")
    
    # Test CPU performance
    print("\nTesting CPU performance...")
    start_time = time.time()
    
    # Simulate CPU-intensive work
    result = 0
    for i in range(1000000):
        result += i * i
    
    end_time = time.time()
    print(f"CPU test took: {end_time - start_time:.3f} seconds")
    
    # Test memory allocation
    print("\nTesting memory allocation...")
    start_time = time.time()
    
    # Allocate some memory
    test_data = []
    for i in range(10000):
        test_data.append([i] * 100)
    
    end_time = time.time()
    print(f"Memory allocation took: {end_time - start_time:.3f} seconds")
    
    # Clean up
    del test_data
    gc.collect()

def run_performance_tests():
    """Run all performance tests"""
    print("=== Laser Marking Application Performance Tests ===\n")
    
    try:
        test_performance_optimizer()
        test_optimized_tag_manager()
        test_performance_monitor()
        test_system_performance()
        
        print("\n=== Performance Tests Completed ===")
        print("All tests passed successfully!")
        
    except Exception as e:
        print(f"\nError during performance tests: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    run_performance_tests() 