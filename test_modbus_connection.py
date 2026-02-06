#!/usr/bin/env python3
"""
Test script to verify Modbus connection with the same setup as main app
"""

import sys
import time
from pymodbus.client import ModbusTcpClient

def test_modbus_connection():
    print("Testing Modbus connection with main app setup...")
    print("=" * 50)
    
    # Same settings as main app
    ip = "127.0.0.1"
    port = 502
    
    print(f"Connecting to {ip}:{port}...")
    
    # Create client with same parameters as main app
    client = ModbusTcpClient(ip, port=port, timeout=2)
    
    print(f"Client created: {client}")
    print(f"Client type: {type(client)}")
    
    # Test connection
    print("Attempting to connect...")
    connected = client.connect()
    print(f"Connect result: {connected}")
    
    if connected:
        print("✅ Connection successful!")
        print(f"Socket open: {client.is_socket_open()}")
        
        # Test reading a coil
        print("\nTesting coil read at address 0...")
        try:
            rr = client.read_coils(address=0, count=1, slave=1)
            if rr.isError():
                print(f"❌ Coil read error: {rr}")
            else:
                print(f"✅ Coil read successful: {rr.bits[0]}")
        except Exception as e:
            print(f"❌ Exception reading coil: {e}")
        
        # Test reading discrete input
        print("\nTesting discrete input read at address 0...")
        try:
            rr = client.read_discrete_inputs(address=0, count=1, slave=1)
            if rr.isError():
                print(f"❌ Discrete input read error: {rr}")
            else:
                print(f"✅ Discrete input read successful: {rr.bits[0]}")
        except Exception as e:
            print(f"❌ Exception reading discrete input: {e}")
        
        # Close connection
        client.close()
        print("\n✅ Connection test completed successfully")
    else:
        print("❌ Connection failed!")
        print("This explains why the main app shows 'No Modbus client available'")

if __name__ == "__main__":
    test_modbus_connection() 