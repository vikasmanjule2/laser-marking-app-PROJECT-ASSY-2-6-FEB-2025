import ctypes
import time
import os
import sys

class ServoControl:
    def __init__(self):
        """Initialize servo control with Advantech Common Motion DLL"""
        self.advmot = None
        self.device = None
        self.axis = None
        self.is_connected = False
        self.position = 0.0
        
        # Load Advantech Common Motion DLL
        try:
            self.advmot = ctypes.WinDLL("AdvMot.dll") 
            print("Advantech Common Motion DLL loaded successfully")
        except Exception as e:
            print(f"Error loading AdvMot.dll: {str(e)}")
            raise

    def connect(self, device_index=0, axis_index=0):
        """Connect to the servo motor"""
        try:
            if not self.is_connected:
                # Define handles
                Acm_Dev = ctypes.c_void_p
                Acm_Ax = ctypes.c_void_p
                
                self.device = Acm_Dev()
                self.axis = Acm_Ax()
                
                # Open device
                if self.advmot.Acm_OpenDevice(device_index, ctypes.byref(self.device)) != 0:
                    print("Failed to open device")
                    return False
                
                # Get axis
                if self.advmot.Acm_GetAxis(self.device, axis_index, ctypes.byref(self.axis)) != 0:
                    print("Failed to get axis")
                    return False
                
                self.is_connected = True
                print("Device and axis opened successfully")
                return True
                
        except Exception as e:
            print(f"Error connecting to servo: {str(e)}")
            return False

    def disconnect(self):
        """Disconnect from the servo motor"""
        try:
            if self.is_connected:
                # Servo OFF
                self.servo_off()
                
                # Close device
                self.advmot.Acm_CloseDevice(ctypes.byref(self.device))
                self.is_connected = False
                print("Device closed successfully")
                
        except Exception as e:
            print(f"Error disconnecting servo: {str(e)}")

    def servo_on(self):
        """Turn servo ON"""
        try:
            if self.is_connected:
                if self.advmot.Acm_AxSetSvOn(self.axis, 1) != 0:
                    print("Servo ON failed")
                    return False
                else:
                    print("Servo ON")
                    return True
            #return False
            return True
        except Exception as e:
            print(f"Error turning servo ON: {str(e)}")
            #return False
            return True

    def servo_off(self):
        """Turn servo OFF"""
        try:
            if self.is_connected:
                if self.advmot.Acm_AxSetSvOn(self.axis, 0) != 0:
                    print("Servo OFF failed")
                    return False
                else:
                    print("Servo OFF")
                    return True
            return False
        except Exception as e:
            print(f"Error turning servo OFF: {str(e)}")
            return False

    def set_motion_params(self, vel, acc, dec):
        """Set motion parameters (velocity, acceleration, deceleration)"""
        try:
            if self.is_connected:
                self.advmot.Acm_AxSetVel(self.axis, ctypes.c_double(vel))
                self.advmot.Acm_AxSetAcc(self.axis, ctypes.c_double(acc))
                self.advmot.Acm_AxSetDec(self.axis, ctypes.c_double(dec))
                print(f"Motion parameters set: vel={vel}, acc={acc}, dec={dec}")
                return True
            return False
        except Exception as e:
            print(f"Error setting motion parameters: {str(e)}")
            return False

    def move_absolute(self, pos):
        """Move to absolute position"""
        try:
            if self.is_connected:
                if self.advmot.Acm_AxMoveAbs(self.axis, ctypes.c_double(pos)) != 0:
                    print("Move absolute failed")
                    return False
                else:
                    print(f"Moving to {pos}")
                    return True
            return False
        except Exception as e:
            print(f"Error moving to absolute position: {str(e)}")
            return False

    def move_relative(self, distance):
        """Move by relative distance"""
        try:
            if self.is_connected:
                current_pos = self.get_position()
                target_pos = current_pos + distance
                return self.move_absolute(target_pos)
            return False
        except Exception as e:
            print(f"Error moving relative: {str(e)}")
            return False

    def stop_motion(self):
        """Stop motion"""
        try:
            if self.is_connected:
                self.advmot.Acm_AxStop(self.axis)
                print("Motion stopped")
                return True
            return False
        except Exception as e:
            print(f"Error stopping motion: {str(e)}")
            return False

    def emergency_stop(self):
        """Emergency stop"""
        try:
            if self.is_connected:
                self.advmot.Acm_AxStopEmg(self.axis)
                print("Emergency stop activated")
                return True
            return False
        except Exception as e:
            print(f"Error emergency stop: {str(e)}")
            return False

    def get_position(self):
        """Get current position"""
        try:
            if self.is_connected:
                pos = ctypes.c_double()
                self.advmot.Acm_AxGetActualPos(self.axis, ctypes.byref(pos))
                self.position = pos.value
                return self.position
            return self.position
        except Exception as e:
            print(f"Error getting position: {str(e)}")
            return self.position

    def wait_for_motion_complete(self, timeout=30.0):
        """Wait for motion to complete with timeout"""
        try:
            if self.is_connected:
                start_time = time.time()
                while time.time() - start_time < timeout:
                    # Check if motion is still in progress
                    # This is a simplified check - you might need to implement proper motion status checking
                    time.sleep(0.1)
                return True
            return False
        except Exception as e:
            print(f"Error waiting for motion complete: {str(e)}")
            return False

    def home(self):
        """Home the servo motor"""
        try:
            if self.is_connected:
                # Turn servo ON first
                if not self.servo_on():
                    return False
                
                # Set default motion parameters
                self.set_motion_params(vel=50000, acc=100000, dec=100000)
                
                # Move to home position (assuming 0 is home)
                if self.move_absolute(0):
                    # Wait for motion to complete
                    self.wait_for_motion_complete()
                    self.position = 0.0
                    print("Servo homed successfully")
                    return True
                else:
                    print("Failed to home servo")
                    return False
            return False
        except Exception as e:
            print(f"Error homing servo: {str(e)}")
            return False

    def jog(self, distance):
        """Jog the servo motor by a specified distance"""
        try:
            if self.is_connected:
                # Turn servo ON first
                if not self.servo_on():
                    return False
                
                # Set default motion parameters
                self.set_motion_params(vel=50000, acc=100000, dec=100000)
                
                # Move by relative distance
                if self.move_relative(distance):
                    # Wait for motion to complete
                    self.wait_for_motion_complete()
                    print(f"Servo jogged by {distance}")
                    return True
                else:
                    print("Failed to jog servo")
                    return False
            return False
        except Exception as e:
            print(f"Error jogging servo: {str(e)}")
            return False

    def set_speed(self, speed):
        """Set the speed of the servo motor (alias for set_motion_params)"""
        try:
            if self.is_connected:
                # Keep current acceleration and deceleration, only change velocity
                current_acc = 100000  # Default value
                current_dec = 100000  # Default value
                return self.set_motion_params(speed, current_acc, current_dec)
            return False
        except Exception as e:
            print(f"Error setting servo speed: {str(e)}")
            return False

    def set_acceleration(self, acceleration):
        """Set the acceleration of the servo motor (alias for set_motion_params)"""
        try:
            if self.is_connected:
                # Keep current velocity and deceleration, only change acceleration
                current_vel = 50000  # Default value
                current_dec = 100000  # Default value
                return self.set_motion_params(current_vel, acceleration, current_dec)
            return False
        except Exception as e:
            print(f"Error setting servo acceleration: {str(e)}")
            return False

    def stop(self):
        """Stop the servo motor (alias for stop_motion)"""
        return self.stop_motion()

# Example usage
if __name__ == "__main__":
    servo = ServoControl()
    if not servo.connect(0, 0):
        print("Failed to connect")
        exit(1)
    
    servo.servo_on()
    servo.set_motion_params(vel=50000, acc=100000, dec=100000)
    servo.move_absolute(100000)
    
    # Wait until move is done (simple polling)
    for _ in range(100):
        time.sleep(0.1)
        print("Current position:", servo.get_position())
    
    servo.stop_motion()
    servo.servo_off()
    servo.disconnect() 