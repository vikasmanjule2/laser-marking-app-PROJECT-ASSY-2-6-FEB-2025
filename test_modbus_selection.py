#!/usr/bin/env python3
"""
Test script for modbus implementation selection
"""

import sys
import time
from tags import TagManager
from unified_modbus_poller import UnifiedModbusPoller

def test_modbus_implementations():
    """Test different modbus implementations"""
    
    # Create a simple tag manager with test tags
    tag_manager = TagManager()
    tag_manager.add_tag("test_coil", "coil", 0)
    tag_manager.add_tag("test_register", "register", 100)
    
    print("Testing Modbus Implementation Selection")
    print("=" * 50)
    
    # Test configurations
    test_configs = [
        ("Python Only", "python"),
        ("C++ Only", "cpp"),
        ("Auto (C++ with Python fallback)", "auto")
    ]
    
    for name, impl in test_configs:
        print(f"\nTesting: {name}")
        print("-" * 30)
        
        try:
            # Create poller with test configuration
            poller = UnifiedModbusPoller(
                ip="127.0.0.1",  # Test IP
                port=502,        # Test port
                tag_manager=tag_manager,
                poll_interval=0.5,
                implementation=impl,
                service_host="127.0.0.1",
                service_port=15020
            )
            
            # Start polling
            poller.start()
            
            # Let it run for a few seconds
            for i in range(6):
                time.sleep(1)
                status = poller.get_status()
                print(f"  Status: {status}")
                
                # Show tag values
                for tag_name in tag_manager.tags:
                    value = tag_manager.get_value(tag_name)
                    print(f"  {tag_name}: {value}")
            
            # Stop polling
            poller.stop()
            print(f"  Test completed for {name}")
            
        except Exception as e:
            print(f"  Error testing {name}: {e}")
    
    print("\n" + "=" * 50)
    print("Test completed!")

if __name__ == "__main__":
    test_modbus_implementations() 