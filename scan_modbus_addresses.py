#!/usr/bin/env python3
"""
Scan Modbus addresses to find available data
"""

import sys
from pymodbus.client import ModbusTcpClient

def scan_modbus_addresses():
    print("Scanning Modbus addresses...")
    print("=" * 50)
    
    ip = "127.0.0.1"
    port = 502
    
    client = ModbusTcpClient(ip, port=port, timeout=1)
    
    if not client.connect():
        print("❌ Failed to connect to Modbus device")
        return
    
    print("✅ Connected to Modbus device")
    
    # Test different function codes and addresses
    function_tests = [
        ("Read Coils", client.read_coils, 0, 10),
        ("Read Discrete Inputs", client.read_discrete_inputs, 0, 10),
        ("Read Input Registers", client.read_input_registers, 0, 10),
        ("Read Holding Registers", client.read_holding_registers, 0, 10),
    ]
    
    for test_name, test_func, start_addr, count in function_tests:
        print(f"\n--- Testing {test_name} (addresses {start_addr}-{start_addr+count-1}) ---")
        
        try:
            if test_name == "Read Coils":
                result = test_func(address=start_addr, count=count, slave=1)
            elif test_name == "Read Discrete Inputs":
                result = test_func(address=start_addr, count=count, slave=1)
            elif test_name == "Read Input Registers":
                result = test_func(address=start_addr, count=count, slave=1)
            elif test_name == "Read Holding Registers":
                result = test_func(address=start_addr, count=count, slave=1)
            
            if result.isError():
                print(f"❌ {test_name} error: {result}")
            else:
                print(f"✅ {test_name} successful!")
                if hasattr(result, 'bits'):
                    print(f"   Values: {result.bits}")
                elif hasattr(result, 'registers'):
                    print(f"   Values: {result.registers}")
                    
        except Exception as e:
            print(f"❌ {test_name} exception: {e}")
    
    # Test different address ranges
    print(f"\n--- Testing different address ranges ---")
    address_ranges = [
        (0, 10),
        (1000, 1010),
        (3000, 3010),
        (4000, 4010),
    ]
    
    for start_addr, end_addr in address_ranges:
        print(f"\nTesting addresses {start_addr}-{end_addr}:")
        
        # Test coils
        try:
            result = client.read_coils(address=start_addr, count=1, slave=1)
            if not result.isError():
                print(f"  ✅ Coils available at {start_addr}: {result.bits[0]}")
            else:
                print(f"  ❌ Coils not available at {start_addr}")
        except:
            print(f"  ❌ Coils error at {start_addr}")
        
        # Test discrete inputs
        try:
            result = client.read_discrete_inputs(address=start_addr, count=1, slave=1)
            if not result.isError():
                print(f"  ✅ Discrete inputs available at {start_addr}: {result.bits[0]}")
            else:
                print(f"  ❌ Discrete inputs not available at {start_addr}")
        except:
            print(f"  ❌ Discrete inputs error at {start_addr}")
    
    client.close()
    print("\n✅ Scan completed")

if __name__ == "__main__":
    scan_modbus_addresses() 