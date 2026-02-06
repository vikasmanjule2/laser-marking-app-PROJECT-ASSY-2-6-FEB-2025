#!/usr/bin/env python3
"""
Find Available Modbus Addresses
This script scans your Modbus simulator to find which addresses are available
"""

import time
from pymodbus.client import ModbusTcpClient

def scan_modbus_addresses():
    """Scan for available Modbus addresses"""
    print("Scanning Modbus Simulator for Available Addresses")
    print("=" * 60)
    
    try:
        client = ModbusTcpClient('127.0.0.1', port=502, timeout=1)
        if not client.connect():
            print("❌ Cannot connect to Modbus simulator")
            return
        
        print("✅ Connected to Modbus simulator")
        print("\nScanning discrete inputs (addresses 0-99)...")
        
        available_discrete_inputs = []
        for addr in range(100):
            try:
                result = client.read_discrete_inputs(address=addr, count=1, slave=1)
                if not result.isError():
                    value = result.bits[0] if result.bits else None
                    available_discrete_inputs.append((addr, value))
                    print(f"  ✅ Address {addr}: {value}")
                else:
                    print(f"  ❌ Address {addr}: Not available")
            except Exception as e:
                print(f"  ❌ Address {addr}: Error - {e}")
            time.sleep(0.1)  # Small delay to avoid overwhelming the simulator
        
        print(f"\nFound {len(available_discrete_inputs)} available discrete inputs")
        
        print("\nScanning coils (addresses 0-99)...")
        available_coils = []
        for addr in range(100):
            try:
                result = client.read_coils(address=addr, count=1, slave=1)
                if not result.isError():
                    value = result.bits[0] if result.bits else None
                    available_coils.append((addr, value))
                    print(f"  ✅ Address {addr}: {value}")
                else:
                    print(f"  ❌ Address {addr}: Not available")
            except Exception as e:
                print(f"  ❌ Address {addr}: Error - {e}")
            time.sleep(0.1)
        
        print(f"\nFound {len(available_coils)} available coils")
        
        print("\nScanning input registers (addresses 0-99)...")
        available_input_registers = []
        for addr in range(100):
            try:
                result = client.read_input_registers(address=addr, count=1, slave=1)
                if not result.isError():
                    value = result.registers[0] if result.registers else None
                    available_input_registers.append((addr, value))
                    print(f"  ✅ Address {addr}: {value}")
                else:
                    print(f"  ❌ Address {addr}: Not available")
            except Exception as e:
                print(f"  ❌ Address {addr}: Error - {e}")
            time.sleep(0.1)
        
        print(f"\nFound {len(available_input_registers)} available input registers")
        
        print("\nScanning holding registers (addresses 0-99)...")
        available_holding_registers = []
        for addr in range(100):
            try:
                result = client.read_holding_registers(address=addr, count=1, slave=1)
                if not result.isError():
                    value = result.registers[0] if result.registers else None
                    available_holding_registers.append((addr, value))
                    print(f"  ✅ Address {addr}: {value}")
                else:
                    print(f"  ❌ Address {addr}: Not available")
            except Exception as e:
                print(f"  ❌ Address {addr}: Error - {e}")
            time.sleep(0.1)
        
        print(f"\nFound {len(available_holding_registers)} available holding registers")
        
        client.close()
        
        # Summary
        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)
        print(f"Discrete Inputs: {len(available_discrete_inputs)} available")
        print(f"Coils: {len(available_coils)} available")
        print(f"Input Registers: {len(available_input_registers)} available")
        print(f"Holding Registers: {len(available_holding_registers)} available")
        
        if available_discrete_inputs:
            print(f"\nAvailable discrete inputs: {[addr for addr, _ in available_discrete_inputs[:10]]}")
        if available_coils:
            print(f"Available coils: {[addr for addr, _ in available_coils[:10]]}")
        if available_input_registers:
            print(f"Available input registers: {[addr for addr, _ in available_input_registers[:10]]}")
        if available_holding_registers:
            print(f"Available holding registers: {[addr for addr, _ in available_holding_registers[:10]]}")
        
        return {
            'discrete_inputs': available_discrete_inputs,
            'coils': available_coils,
            'input_registers': available_input_registers,
            'holding_registers': available_holding_registers
        }
        
    except Exception as e:
        print(f"❌ Error scanning Modbus addresses: {e}")
        return None

def main():
    results = scan_modbus_addresses()
    
    if results:
        print("\n🎉 Scan completed successfully!")
        print("\nYour PyQt5 application should work with these available addresses.")
        print("If your tags.json uses addresses that are not available,")
        print("you may need to update the tag addresses to match your simulator.")
    else:
        print("\n❌ Scan failed. Please check your Modbus simulator.")

if __name__ == "__main__":
    main() 