#!/usr/bin/env python3
"""
Modbus Diagnostic Tool for PyQt5 SCADA Application
This script helps diagnose and fix Modbus connectivity issues
"""

import socket
import time
import json
import sys
from tags import TagManager
from pymodbus.client import ModbusTcpClient

def test_modbus_connection(ip, port):
    """Test basic Modbus TCP connection"""
    print(f"Testing Modbus connection to {ip}:{port}")
    
    try:
        client = ModbusTcpClient(ip, port=port, timeout=2)
        connected = client.connect()
        
        if connected:
            print("✅ Modbus connection successful")
            client.close()
            return True
        else:
            print("❌ Modbus connection failed")
            return False
            
    except Exception as e:
        print(f"❌ Modbus connection error: {e}")
        return False

def test_tag_loading():
    """Test if tags are loading correctly"""
    print("\nTesting tag loading...")
    
    try:
        tag_manager = TagManager()
        tag_count = len(tag_manager.tags)
        
        if tag_count > 0:
            print(f"✅ Loaded {tag_count} tags successfully")
            
            # Show sample tags
            print("\nSample tags:")
            for i, tag in enumerate(tag_manager.tags[:5]):
                print(f"  {tag['address']}: {tag['description']} ({tag['type']})")
            return True
        else:
            print("❌ No tags loaded")
            return False
            
    except Exception as e:
        print(f"❌ Tag loading error: {e}")
        return False

def test_pymodbus_installation():
    """Test if pymodbus is properly installed"""
    print("\nTesting pymodbus installation...")
    
    try:
        from pymodbus.client import ModbusTcpClient
        from pymodbus.exceptions import ModbusException
        print("✅ pymodbus is properly installed")
        return True
    except ImportError as e:
        print(f"❌ pymodbus not installed: {e}")
        print("Install with: pip install pymodbus")
        return False

def check_settings():
    """Check Modbus settings configuration"""
    print("\nChecking Modbus settings...")
    
    try:
        with open('settings.json', 'r') as f:
            settings = json.load(f)
        
        modbus_settings = settings.get('modbus', {})
        io_settings = settings.get('io', {})
        
        ip = modbus_settings.get('ip') or io_settings.get('ip')
        port = modbus_settings.get('port') or io_settings.get('port', 502)
        implementation = modbus_settings.get('implementation', 'auto')
        
        print(f"  IP: {ip}")
        print(f"  Port: {port}")
        print(f"  Implementation: {implementation}")
        
        if ip and port:
            print("✅ Modbus settings look good")
            return True
        else:
            print("❌ Modbus IP or port not configured")
            return False
            
    except Exception as e:
        print(f"❌ Settings error: {e}")
        return False

def test_specific_tags():
    """Test reading specific tags that should be available"""
    print("\nTesting specific tag reading...")
    
    try:
        client = ModbusTcpClient('127.0.0.1', port=502, timeout=2)
        if not client.connect():
            print("❌ Cannot connect to Modbus device")
            return False
        
        # Test reading discrete inputs (addresses 0-19)
        test_addresses = [0, 1, 2, 16, 17, 18]  # Common addresses from your tags.json
        
        for addr in test_addresses:
            try:
                result = client.read_discrete_inputs(address=addr, count=1, slave=1)
                if result.isError():
                    print(f"  ❌ Address {addr}: Error reading")
                else:
                    value = result.bits[0] if result.bits else None
                    print(f"  ✅ Address {addr}: {value}")
            except Exception as e:
                print(f"  ❌ Address {addr}: {e}")
        
        client.close()
        return True
        
    except Exception as e:
        print(f"❌ Tag reading error: {e}")
        return False

def main():
    """Main diagnostic function"""
    print("Modbus Diagnostic Tool")
    print("=" * 50)
    
    # Run all tests
    tests = [
        ("pymodbus installation", test_pymodbus_installation),
        ("settings configuration", check_settings),
        ("tag loading", test_tag_loading),
        ("modbus connection", lambda: test_modbus_connection('127.0.0.1', 502)),
        ("specific tag reading", test_specific_tags)
    ]
    
    results = []
    for test_name, test_func in tests:
        print(f"\n--- {test_name.upper()} ---")
        result = test_func()
        results.append((test_name, result))
    
    # Summary
    print("\n" + "=" * 50)
    print("DIAGNOSTIC SUMMARY")
    print("=" * 50)
    
    passed = 0
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{test_name}: {status}")
        if result:
            passed += 1
    
    print(f"\nOverall: {passed}/{len(results)} tests passed")
    
    if passed == len(results):
        print("\n🎉 All tests passed! Your Modbus setup should work with PyQt5.")
        print("\nNext steps:")
        print("1. Start your PyQt5 application")
        print("2. Check the Plant Layout tab for Modbus status")
        print("3. Monitor tag values in the Tag Monitor tab")
    else:
        print("\n⚠️  Some tests failed. Please fix the issues above before running PyQt5.")
        print("\nCommon solutions:")
        print("1. Make sure your Modbus simulator is running")
        print("2. Check that it's listening on 127.0.0.1:502")
        print("3. Install pymodbus: pip install pymodbus")
        print("4. Verify your tags.json file exists and is valid")

if __name__ == "__main__":
    main() 