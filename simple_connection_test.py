#!/usr/bin/env python3
"""
Simple Modbus Connection Test
"""

import socket
import time

def test_socket_connection():
    """Test basic socket connection"""
    print("Testing socket connection to 127.0.0.1:502...")
    
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(5)
        result = sock.connect_ex(('127.0.0.1', 502))
        sock.close()
        
        if result == 0:
            print("✅ Socket connection successful")
            return True
        else:
            print(f"❌ Socket connection failed (error code: {result})")
            return False
    except Exception as e:
        print(f"❌ Socket connection error: {e}")
        return False

def test_modbus_connection():
    """Test Modbus connection"""
    print("\nTesting Modbus connection...")
    
    try:
        from pymodbus.client import ModbusTcpClient
        
        client = ModbusTcpClient('127.0.0.1', port=502, timeout=5)
        print("Created Modbus client")
        
        connected = client.connect()
        print(f"Connect result: {connected}")
        
        if connected:
            print("✅ Modbus connection successful")
            client.close()
            return True
        else:
            print("❌ Modbus connection failed")
            return False
            
    except ImportError:
        print("❌ pymodbus not installed")
        return False
    except Exception as e:
        print(f"❌ Modbus connection error: {e}")
        return False

def main():
    print("Simple Modbus Connection Test")
    print("=" * 40)
    
    # Test 1: Socket connection
    socket_ok = test_socket_connection()
    
    # Test 2: Modbus connection
    modbus_ok = test_modbus_connection()
    
    print("\n" + "=" * 40)
    print("RESULTS")
    print("=" * 40)
    print(f"Socket connection: {'✅ OK' if socket_ok else '❌ FAILED'}")
    print(f"Modbus connection: {'✅ OK' if modbus_ok else '❌ FAILED'}")
    
    if socket_ok and modbus_ok:
        print("\n🎉 Both tests passed! Your Modbus simulator is accessible.")
    elif socket_ok and not modbus_ok:
        print("\n⚠️  Socket works but Modbus connection fails.")
        print("This might be a pymodbus issue or simulator configuration.")
    else:
        print("\n❌ Connection tests failed.")
        print("Please check if your Modbus simulator is running on 127.0.0.1:502")

if __name__ == "__main__":
    main() 