import AcmP
import time
import sys

def initialize_device():
    """Initialize the PCIE-1203M device"""
    try:
        # Initialize the device
        device_handle = AcmP.Acm2_DevInitialize()
        if device_handle == 0:
            print("Failed to initialize device")
            return None
        
        # Get available devices
        dev_list = AcmP.Acm2_GetAvailableDevs()
        if not dev_list:
            print("No devices found")
            return None
        
        print(f"Found device: {dev_list}")
        return device_handle
    except Exception as e:
        print(f"Error during initialization: {e}")
        return None

def setup_axis(device_handle, axis_id):
    """Setup and configure the axis"""
    try:
        # Set servo on
        AcmP.Acm2_AxSetSvOn(axis_id)
        
        # Reset any errors
        AcmP.Acm2_AxResetError(axis_id)
        
        # Set speed profile (example values)
        speed_profile = {
            'MaxVel': 1000,  # Maximum velocity
            'MaxAcc': 1000,  # Maximum acceleration
            'MaxDec': 1000   # Maximum deceleration
        }
        AcmP.Acm2_AxSetSpeedProfile(axis_id, speed_profile)
        
        return True
    except Exception as e:
        print(f"Error during axis setup: {e}")
        return False

def move_axis(axis_id, position, velocity):
    """Move axis to specified position"""
    try:
        # Perform point-to-point movement
        AcmP.Acm2_AxPTP(axis_id, position, velocity)
        
        # Wait for motion to complete
        while True:
            state = AcmP.Acm2_AxGetState(axis_id)
            if state == 0:  # Motion completed
                break
            time.sleep(0.1)
        
        return True
    except Exception as e:
        print(f"Error during movement: {e}")
        return False

def main():
    # Initialize device
    device_handle = initialize_device()
    if not device_handle:
        sys.exit(1)
    
    try:
        # Setup axis (assuming axis 0)
        axis_id = 0
        if not setup_axis(device_handle, axis_id):
            sys.exit(1)
        
        # Example movement sequence
        print("Moving to position 1000")
        move_axis(axis_id, 1000, 500)
        time.sleep(1)
        
        print("Moving to position -1000")
        move_axis(axis_id, -1000, 500)
        time.sleep(1)
        
        print("Moving back to home position")
        move_axis(axis_id, 0, 500)
        
    except Exception as e:
        print(f"Error in main program: {e}")
    finally:
        # Cleanup
        if device_handle:
            AcmP.Acm2_DevAllClose()

if __name__ == "__main__":
    main() 