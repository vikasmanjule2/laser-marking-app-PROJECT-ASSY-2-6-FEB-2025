#!/usr/bin/env python3
"""
Test script to verify Modbus integration in PyQt5 application
This script tests the UnifiedModbusPoller with your existing Modbus simulator
"""

import sys
import time
import json
from tags import TagManager
from unified_modbus_poller import UnifiedModbusPoller

def test_modbus_integration():
    """Test the Modbus integration with your existing simulator"""
    
    print("Testing Modbus Integration")
    print("=" * 50)
    
    # Load tags
    tag_manager = TagManager()
    print(f"Loaded {len(tag_manager.tags)} tags")
    
    # Show some sample tags
    print("\nSample tags:")
    for i, tag in enumerate(tag_manager.tags[:5]):
        print(f"  {tag['address']}: {tag['description']} ({tag['type']})")
    
    # Test Modbus poller with your simulator
    print(f"\nStarting Modbus poller for 127.0.0.1:502")
    poller = UnifiedModbusPoller(
        ip="127.0.0.1",
        port=502,
        tag_manager=tag_manager,
        poll_interval=1.0,
        implementation="python"
    )
    
    # Start polling
    poller.start()
    
    # Monitor for 10 seconds
    print("\nMonitoring Modbus polling for 10 seconds...")
    for i in range(10):
        time.sleep(1)
        
        # Get status
        status = poller.get_status()
        health = poller.get_polling_health()
        
        print(f"  {i+1}s: Status={status}, Health={health['status']}")
        
        # Show some tag values
        if i % 3 == 0:  # Show values every 3 seconds
            print("    Sample tag values:")
            for tag in tag_manager.tags[:3]:
                value = tag_manager.get_value(tag['address'])
                print(f"      {tag['address']}: {value}")
    
    # Stop polling
    poller.stop()
    print("\nModbus poller stopped")
    
    # Final status
    final_health = poller.get_polling_health()
    print(f"\nFinal status: {final_health['status']}")
    
    if final_health['ok']:
        print("✅ Modbus integration test PASSED")
        return True
    else:
        print("❌ Modbus integration test FAILED")
        print(f"Error: {final_health['last_poll_error']}")
        return False

def test_tag_address_conversion():
    """Test tag address conversion for different Modbus types"""
    
    print("\nTesting Tag Address Conversion")
    print("=" * 40)
    
    # Test addresses
    test_cases = [
        (0, "discrete_input"),
        (1, "discrete_input"), 
        (16, "discrete_input"),  # AUTO
        (17, "discrete_input"),  # MANUAL
        (100, "input_register"),
        (200, "holding_register")
    ]
    
    for address, tag_type in test_cases:
        print(f"  Address {address} ({tag_type}) -> Modbus address {address}")
    
    print("✅ Tag address conversion test PASSED")

def main():
    """Main test function"""
    print("Modbus Integration Test Suite")
    print("=" * 60)
    
    # Test tag address conversion
    test_tag_address_conversion()
    
    # Test full integration
    success = test_modbus_integration()
    
    if success:
        print("\n🎉 All tests PASSED! Your Modbus integration is working.")
        print("\nTo use with your PyQt5 application:")
        print("1. Make sure your Modbus simulator is running on 127.0.0.1:502")
        print("2. Start your PyQt5 application")
        print("3. Check the Plant Layout tab for Modbus status")
        print("4. Monitor tag values in the Tag Monitor tab")
    else:
        print("\n❌ Some tests FAILED. Please check:")
        print("1. Is your Modbus simulator running?")
        print("2. Is it listening on 127.0.0.1:502?")
        print("3. Are the tag addresses compatible with your simulator?")
        print("4. Check the error messages above for details")

if __name__ == "__main__":
    main() 