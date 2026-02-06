#!/usr/bin/env python3
"""
Quick Modbus Test - Check if your simulator is accessible
"""

import socket
import time
from pymodbus.client import ModbusTcpClient

def test_modbus_connection():
    """Quick test to see if Modbus simulator is accessible"""
    print("Quick Modbus Connection Test")
    print("=" * 40)
    
    # Test 1: Basic socket connection
    print("1. Testing basic socket connection to 127.0.0.1:502...")
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        result = sock.connect_ex(('127.0.0.1', 502))
        sock.close()
        
        if result == 0:
            print("   ✅ Socket connection successful")
        else:
            print(f"   ❌ Socket connection failed (error code: {result})")
            return False
    except Exception as e:
        print(f"   ❌ Socket connection error: {e}")
        return False
    
    # Test 2: Modbus client connection
    print("2. Testing Modbus client connection...")
    try:
        client = ModbusTcpClient('127.0.0.1', port=502, timeout=2)
        connected = client.connect()
        
        if connected:
            print("   ✅ Modbus client connected successfully")
            
            # Test 3: Try to read a discrete input
            print("3. Testing discrete input read...")
            try:
                result = client.read_discrete_inputs(address=0, count=1, slave=1)
                if result.isError():
                    print(f"   ❌ Read error: {result}")
                else:
                    value = result.bits[0] if result.bits else None
                    print(f"   ✅ Read successful: address 0 = {value}")
            except Exception as e:
                print(f"   ❌ Read error: {e}")
            
            client.close()
            return True
        else:
            print("   ❌ Modbus client connection failed")
            return False
            
    except Exception as e:
        print(f"   ❌ Modbus client error: {e}")
        return False

def main():
    success = test_modbus_connection()
    
    print("\n" + "=" * 40)
    if success:
        print("🎉 Modbus simulator is accessible!")
        print("\nYour PyQt5 application should work with Modbus.")
        print("If you're still having issues, check:")
        print("1. Tag configuration in tags.json")
        print("2. Settings in settings.json")
        print("3. Application logs for specific errors")
    else:
        print("❌ Modbus simulator is not accessible")
        print("\nPlease check:")
        print("1. Is your Modbus simulator running?")
        print("2. Is it listening on 127.0.0.1:502?")
        print("3. Are there any firewall issues?")
        print("4. Try restarting your simulator")

if __name__ == "__main__":
    main() 