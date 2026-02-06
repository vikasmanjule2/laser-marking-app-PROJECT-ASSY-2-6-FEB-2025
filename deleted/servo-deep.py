import AcmP
import time
import sys
from ctypes import *

# Constants for MR-JET-40N1 (may need adjustment based on actual object dictionary)
CONTROL_WORD = 0x6040
STATUS_WORD = 0x6041
MODES_OF_OPERATION = 0x6060
TARGET_POSITION = 0x607A
ACTUAL_POSITION = 0x6064

class MRJetController:
    def __init__(self):
        self.device_handle = None
        self.axis_id = 0  # Default axis ID
    
    def initialize_device(self):
        """Initialize the EtherCAT master and MR-JET-40N1 drive"""
        try:
            # Initialize the device
            self.device_handle = AcmP.Acm2_DevInitialize()
            if self.device_handle == 0:
                print("Failed to initialize device")
                return False
            
            # Get available devices
            dev_list = AcmP.Acm2_GetAvailableDevs()
            if not dev_list:
                print("No EtherCAT devices found")
                return False
            
            print(f"Found devices: {dev_list}")
            
            # Initialize EtherCAT master
            ret = AcmP.Acm2_EcInitMaster(0)  # Master index 0
            if ret != 0:
                print(f"Failed to initialize EtherCAT master. Error: {ret}")
                return False
            
            # Configure MR-JET-40N1 specific settings
            self._configure_drive()
            return True
            
        except Exception as e:
            print(f"Error during initialization: {e}")
            return False
    
    def _configure_drive(self):
        """Configure MR-JET-40N1 specific parameters"""
        try:
            # Set operation mode to Profile Position Mode (1)
            self.write_parameter(MODES_OF_OPERATION, 0x00, 1)
            
            # Set motion profile parameters (example values)
            self.write_parameter(0x6081, 0x00, 1000)  # Profile velocity
            self.write_parameter(0x6083, 0x00, 500)   # Profile acceleration
            self.write_parameter(0x6084, 0x00, 500)   # Profile deceleration
            
            # Enable drive (send control sequence)
            self._servo_on()
            
        except Exception as e:
            print(f"Error configuring drive: {e}")
            raise
    
    def _servo_on(self):
        """Send servo ON sequence to MR-JET-40N1"""
        # Control word sequence for servo ON
        self.write_parameter(CONTROL_WORD, 0x00, 0x06)  # Ready to switch on
        time.sleep(0.1)
        self.write_parameter(CONTROL_WORD, 0x00, 0x07)  # Switch on
        time.sleep(0.1)
        self.write_parameter(CONTROL_WORD, 0x00, 0x0F)  # Enable operation
        time.sleep(0.5)
    
    def write_parameter(self, index, subindex, value):
        """Write parameter to drive's object dictionary"""
        ret = AcmP.Acm2_EcWriteSlaveValue(0, self.axis_id, index, subindex, value)
        if ret != 0:
            raise Exception(f"Failed to write parameter {hex(index)}. Error: {ret}")
    
    def read_parameter(self, index, subindex):
        """Read parameter from drive's object dictionary"""
        value = c_int32()
        ret = AcmP.Acm2_EcReadSlaveValue(0, self.axis_id, index, subindex, byref(value))
        if ret != 0:
            raise Exception(f"Failed to read parameter {hex(index)}. Error: {ret}")
        return value.value
    
    def move_to_position(self, position, velocity=None):
        """Move to absolute position"""
        try:
            # Set target position
            self.write_parameter(TARGET_POSITION, 0x00, position)
            
            # Update velocity if specified
            if velocity is not None:
                self.write_parameter(0x6081, 0x00, velocity)
            
            # Trigger movement (bit4 of control word)
            control_word = self.read_parameter(CONTROL_WORD, 0x00)
            self.write_parameter(CONTROL_WORD, 0x00, control_word | 0x10)
            
            # Wait for motion complete
            while True:
                status = self.read_parameter(STATUS_WORD, 0x00)
                actual_pos = self.read_parameter(ACTUAL_POSITION, 0x00)
                
                print(f"Position: {actual_pos}, Status: {bin(status)}")
                
                # Check if target reached (bit10 of status word)
                if status & (1 << 10):
                    break
                
                time.sleep(0.1)
            
            return True
            
        except Exception as e:
            print(f"Movement error: {e}")
            return False
    
    def shutdown(self):
        """Properly shutdown the system"""
        try:
            # Servo off
            self.write_parameter(CONTROL_WORD, 0x00, 0x00)
            
            # Close device
            if self.device_handle:
                AcmP.Acm2_DevAllClose()
            
        except Exception as e:
            print(f"Shutdown error: {e}")

def main():
    controller = MRJetController()
    
    try:
        if not controller.initialize_device():
            sys.exit(1)
        
        # Example movement sequence
        print("Moving to position 100000")
        controller.move_to_position(100000, 2000)
        
        time.sleep(1)
        
        print("Moving to position -50000")
        controller.move_to_position(-50000)
        
        time.sleep(1)
        
        print("Returning to home position")
        controller.move_to_position(0)
        
    except Exception as e:
        print(f"Main program error: {e}")
    finally:
        controller.shutdown()

if __name__ == "__main__":
    main()