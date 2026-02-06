"""
Modbus-based Servo Control Wrapper
This class provides the same interface as EnhancedServoControl but uses PLC Modbus registers
instead of direct Advantech servo control.
"""

import time
import logging
from PyQt5.QtCore import QObject, pyqtSignal, QTimer

# Servo command codes (adjust these based on your PLC ladder logic)
SERVO_CMD_IDLE = 0
SERVO_CMD_HOME = 2
SERVO_CMD_MOVE_ABSOLUTE = 1
SERVO_CMD_MOVE_RELATIVE = 3
SERVO_CMD_STOP = 4
SERVO_CMD_SERVO_ON = 5
SERVO_CMD_SERVO_OFF = 6
SERVO_CMD_RESET_ERROR = 7

# Servo status codes (adjust these based on your PLC ladder logic)
SERVO_STATUS_IDLE = 0
SERVO_STATUS_READY = 1
SERVO_STATUS_MOVING = 2
SERVO_STATUS_HOMING = 3
SERVO_STATUS_ERROR = 4
SERVO_STATUS_DISABLED = 5

# State mapping to match EnhancedServoControl states
STATE_NAMES = {
    0: "Ready",
    1: "Disabled", 
    2: "Stopping",
    3: "Error Stop",
    4: "Homing",
    5: "PTP Motion",
    6: "Continuous",
    7: "Group",
    8: "Jog",
    9: "MPG",
    11: "Connection Lost"  # Custom state for Modbus connection issues
}


class ServoError(Exception):
    """Custom exception for servo-related errors"""
    pass


class ModbusServoControl(QObject):
    """
    Modbus-based servo control that mimics EnhancedServoControl interface.
    Uses PLC holding registers for servo position and command control.
    """
    
    # Signals for UI updates (same as EnhancedServoControl)
    status_changed = pyqtSignal(str)
    position_changed = pyqtSignal(float)
    velocity_changed = pyqtSignal(float)
    state_changed = pyqtSignal(int, str)
    error_occurred = pyqtSignal(str)
    connection_changed = pyqtSignal(bool)
    reconnection_required = pyqtSignal()
    
    def __init__(self, tag_manager, modbus_io, device_index=0, axis_index=0):
        super().__init__()
        self.tag_manager = tag_manager
        self.modbus_io = modbus_io
        self.device_index = device_index
        self.axis_index = axis_index
        
        # State tracking
        self.is_connected = True  # Always connected via Modbus
        self.is_servo_on = False
        self.current_position = 0.0
        self.current_velocity = 0.0
        self.current_state = 0
        self.new_state = 0
        self.last_error = None
        
        # Compatibility flags for existing code
        self.reconnect_dev = False
        self.wait_for_connect = False
        self.servo_reconnecting_occured = False
        self.last_connected = True
        
        # Status monitoring timer
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self._update_status)
        self.status_timer.start(100)  # Update every 100ms
        
        # Get register addresses from tags
        self._init_register_addresses()
        
        logging.info("ModbusServoControl initialized - using PLC ladder logic control")
        self.status_changed.emit("Modbus Servo Control Ready")
    
    def _init_register_addresses(self):
        """Initialize register addresses from tag manager"""
        try:
            # self.reg_target_pos = self.tag_manager.get_address_by_description('Servo Target Position', 1)
            # self.reg_current_pos = self.tag_manager.get_address_by_description('Servo Current Position', 2)
            # self.reg_command = self.tag_manager.get_address_by_description('Servo Command', 3)
            # self.reg_status = self.tag_manager.get_address_by_description('Servo Status', 4)
            # self.reg_velocity = self.tag_manager.get_address_by_description('Servo Velocity', 5)
            # self.reg_error = self.tag_manager.get_address_by_description('Servo Error Code', 6)

            self.reg_target_pos = 302
            self.reg_current_pos = 310
            self.reg_command = 305
            self.reg_status = 313
            self.reg_velocity = 312
            self.reg_error = 306
                        
            if any(x is None for x in [self.reg_target_pos, self.reg_current_pos, self.reg_command, 
                                        self.reg_status, self.reg_velocity, self.reg_error]):
                logging.warning("Some servo register addresses not found in tags.json")
        except Exception as e:
            logging.error(f"Failed to initialize servo register addresses: {e}")
            self.reg_target_pos = 302
            self.reg_current_pos = 310
            self.reg_command = 305
            self.reg_status = 304
            self.reg_velocity = 312
            self.reg_error = 306
    
    def connect(self, device_index=None, axis_index=None):
        """Connect to servo (compatibility method - always returns True for Modbus)"""
        if device_index is not None:
            self.device_index = device_index
        if axis_index is not None:
            self.axis_index = axis_index
        
        self.is_connected = True
        self.last_connected = True
        self.reconnect_dev = False
        self.connection_changed.emit(True)
        self.status_changed.emit("Modbus Servo Connected")
        logging.info("Modbus servo control connected")
        return True
    
    def disconnect(self):
        """Disconnect from servo (compatibility method)"""
        self.is_connected = True  # Keep as True since Modbus is always connected
        self.status_changed.emit("Modbus Servo Active")
        logging.info("Modbus servo control active")
    
    def servo_on(self, enable=True):
        self.is_servo_on = enable
        return True
        pass
        # """Turn servo ON/OFF via Modbus command"""
        # try:
        #     cmd = SERVO_CMD_SERVO_ON if enable else SERVO_CMD_SERVO_OFF
        #     success = self.modbus_io.write_holding_register(self.reg_command, cmd)
            
        #     if success:
        #         self.is_servo_on = enable
        #         self.wait_for_connect = False
        #         self.servo_reconnecting_occured = False
        #         self.reconnect_dev = False
        #         status = "ON" if enable else "OFF"
        #         self.status_changed.emit(f"Servo {status}")
        #         logging.info(f"Servo turned {status} via Modbus")
        #         return True
        #     else:
        #         raise ServoError("Failed to write servo command to PLC")
                
        # except Exception as e:
        #     self.error_occurred.emit(f"Servo ON/OFF failed: {str(e)}")
        #     logging.error(f"Servo ON/OFF failed: {e}")
        #     raise
    
    def servo_off(self):
        """Turn servo OFF"""
        return self.servo_on(False)
    
    def reset_error(self):
        pass
        # """Reset servo error via Modbus command"""
        # try:
        #     success = self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_RESET_ERROR)
            
        #     if success:
        #         self.status_changed.emit("Error reset command sent")
        #         logging.info("Servo error reset via Modbus")
        #         time.sleep(0.1)  # Brief delay for PLC to process
        #         # Clear command
        #         self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_IDLE)
        #         return True
        #     else:
        #         raise ServoError("Failed to write error reset command to PLC")
                
        # except Exception as e:
        #     self.error_occurred.emit(f"Error reset failed: {str(e)}")
        #     logging.error(f"Error reset failed: {e}")
        #     raise
    
    def clear_error(self):
        """Clear servo error (alias for reset_error)"""
        return self.reset_error()
    
    # def move_absolute(self, position):
    #     """Move to absolute position via Modbus"""
    #     try:
    #         if not self.is_servo_on:
    #             raise ServoError("Servo is not ON")
            
    #         # Write target position
    #         success1 = self.modbus_io.write_holding_register(self.reg_target_pos, int(position))
    #         # Write move command
    #         success2 = self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_MOVE_ABSOLUTE)
            
    #         if success1 and success2:
    #             self.status_changed.emit(f"Moving to {position}")
    #             logging.info(f"Moving to absolute position {position} via Modbus")
    #             return True
    #         else:
    #             raise ServoError("Failed to write move command to PLC")
                
    #     except Exception as e:
    #         self.error_occurred.emit(f"Absolute move failed: {str(e)}")
    #         logging.error(f"Absolute move failed: {e}")
    #         raise

    def move_absolute(self, position):
        """Move to absolute position via Modbus"""
        try:
            # if not self.is_servo_on:
            #     raise ServoError("Servo is not ON")
            
            # Convert signed integer to two's complement unsigned
            if position < 0:
                modbus_value = 65536 + position  # Two's complement conversion
            else:
                modbus_value = position
            
            # Write target position
            success1 = self.modbus_io.write_holding_register(self.reg_target_pos, int(modbus_value))
            self.modbus_io.write_holding_register(self.reg_command, int(SERVO_CMD_MOVE_ABSOLUTE))
            # Write move command
            # success2 = self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_MOVE_ABSOLUTE)
            
            # if success1 and success2:
            #     self.status_changed.emit(f"Moving to {position}")
            #     logging.info(f"Moving to absolute position {position} via Modbus (sent as {modbus_value})")
            #     return True
            if success1:
                self.status_changed.emit(f"Moving to {position}")
                logging.info(f"Moving to absolute position {position} via Modbus (sent as {modbus_value})")
                return True
            else:
                raise ServoError("Failed to write move command to PLC Servo Error")
                
        except Exception as e:
            self.error_occurred.emit(f"Absolute move failed: {str(e)}")
            logging.error(f"Absolute move failed: {e}")
            raise


    def move_relative(self, distance):
        """Move by relative distance via Modbus"""
        # try:
        modbus_value  = 0
        
        self.modbus_io.write_holding_register(1, int(modbus_value))
        self.modbus_io.write_holding_register(2, int(modbus_value))
        self.modbus_io.write_holding_register(3, int(modbus_value))
        #     if not self.is_servo_on:
        #         raise ServoError("Servo is not ON")
            
        #     # Write relative distance
        #     success1 = self.modbus_io.write_holding_register(self.reg_target_pos, int(distance))
        #     # Write move command
        #     success2 = self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_MOVE_RELATIVE)
            
        #     if success1 and success2:
        #         self.status_changed.emit(f"Moving by {distance}")
        #         logging.info(f"Moving by relative distance {distance} via Modbus")
        #         return True
        #     else:
        #         raise ServoError("Failed to write move command to PLC")
                
        # except Exception as e:
        #     self.error_occurred.emit(f"Relative move failed: {str(e)}")
        #     logging.error(f"Relative move failed: {e}")
        #     raise
    
    def stop(self):
        pass
        """Stop motion via Modbus"""
        # try:
        #     success = self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_STOP)
            
        #     if success:
        #         self.status_changed.emit("Motion stopped")
        #         logging.info("Motion stopped via Modbus")
        #         return True
        #     else:
        #         raise ServoError("Failed to write stop command to PLC")
                
        # except Exception as e:
        #     self.error_occurred.emit(f"Stop failed: {str(e)}")
        #     logging.error(f"Stop failed: {e}")
        #     raise
    
    def emergency_stop(self):
        """Emergency stop (same as regular stop for Modbus)"""
        return self.stop()
    
    def home(self, mode=None, direction=None):
        """Home the servo via Modbus"""
        try:
            if not self.is_servo_on:
                raise ServoError("Servo is not ON")
            
            modbus_value = 0 # Two's complement conversion
            
                
            
            # Write target position
            success1 = self.modbus_io.write_holding_register(self.reg_target_pos, int(modbus_value))
            self.modbus_io.write_holding_register(self.reg_command, int(SERVO_CMD_MOVE_ABSOLUTE))
            
            
            if success1:
                self.status_changed.emit("Homing started")
                logging.info("Homing started via Modbus")
                return True
            else:
                raise ServoError("Failed to write home command to PLC")
                
        except Exception as e:
            self.error_occurred.emit(f"Home failed: {str(e)}")
            logging.error(f"Home failed: {e}")
            raise
    
    def get_position(self):
        """Get current position from Modbus"""
        try:
            pos = self.modbus_io.read_holding_register(self.reg_current_pos)
            if pos is not None:
                # Convert to signed if needed (16-bit signed range)
                if pos > 32767:
                    pos = pos - 65536
                self.current_position = float(pos)
                return self.current_position
            else:
                return self.current_position
        except Exception as e:
            logging.error(f"Get position failed: {e}")
            return self.current_position
    
    def get_command_position(self):
        """Get command position (same as current for Modbus)"""
        return self.get_position()
    
    def get_velocity(self):
        """Get current velocity from Modbus"""
        try:
            vel = self.modbus_io.read_holding_register(self.reg_velocity)
            if vel is not None:
                self.current_velocity = float(vel)
                return self.current_velocity
            else:
                return self.current_velocity
        except Exception as e:
            logging.error(f"Get velocity failed: {e}")
            return self.current_velocity
    
    def get_state(self):
        """Get current state from Modbus"""
        try:
            status = self.modbus_io.read_holding_register(self.reg_status)
            if status is not None:
                # Map PLC status to servo state
                if status == SERVO_STATUS_DISABLED:
                    self.current_state = 0
                elif status == SERVO_STATUS_READY:
                    self.current_state = 1
                elif status == SERVO_STATUS_MOVING:
                    self.current_state = 5  # PTP Motion
                elif status == SERVO_STATUS_HOMING:
                    self.current_state = 4
                elif status == SERVO_STATUS_ERROR:
                    self.current_state = 3
                else:
                    self.current_state = 0
                
                self.new_state = self.current_state
                return self.current_state
            else:
                return self.current_state
        except Exception as e:
            logging.error(f"Get state failed: {e}")
            return self.current_state
    
    def get_state_name(self):
        """Get current state name"""
        state = self.get_state()
        return STATE_NAMES.get(state, "Unknown")
    
    def is_motion_complete(self):
        """Check if motion is complete"""
        state = self.get_state()
        return state in [0, 1]  # Disabled or Ready
    
    def wait_for_motion_complete(self, timeout=30.0):
        """Wait for motion to complete with timeout"""
        start_time = time.time()
        while time.time() - start_time < timeout:
            if self.is_motion_complete():
                return True
            time.sleep(0.1)
        
        raise ServoError(f"Motion timeout after {timeout} seconds")
    
    def _update_status(self):
        """Update status information (called by timer)"""
        try:
            # Update position
            old_pos = self.current_position
            new_pos = self.get_position()
            if abs(new_pos - old_pos) > 0.001:
                self.position_changed.emit(new_pos)
            
            # Update velocity
            old_vel = self.current_velocity
            new_vel = self.get_velocity()
            if abs(new_vel - old_vel) > 0.001:
                self.velocity_changed.emit(new_vel)
            
            # Update state
            old_state = self.current_state
            new_state = self.get_state()
            if new_state != old_state:
                self.state_changed.emit(new_state, self.get_state_name())
            
            # Check for errors
            error_code = self.modbus_io.read_holding_register(self.reg_error)
            if error_code and error_code != 0:
                self.last_error = f"Servo Error Code: {error_code}"
                self.error_occurred.emit(self.last_error)
                
        except Exception as e:
            logging.error(f"Status update failed: {e}")
    
    # Compatibility methods for existing code
    def discover_devices(self):
        """Compatibility method - returns dummy device info"""
        return [{'DeviceNum': 0, 'DeviceName': 'PLC Modbus Servo', 'NumSubDevices': 1}]
    
    def jog(self, direction):
        pass
            #         # Write target position
            # modbus_value = 0      
            # if direction == 1:
            #     modbus_value = 8
            # elif  direction == 0:
            #     modbus_value = 9    
            # self.modbus_io.write_holding_register(self.reg_command, int(modbus_value))
            # Write move command
            # success2 = self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_MOVE_ABSOLUTE)
            
            # if success1 and success2:
            #     self.status_changed.emit(f"Moving to {position}")
            #     logging.info(f"Moving to absolute position {position} via Modbus (sent as {modbus_value})")
            #     return True
            # if success1:
            #     self.status_changed.emit(f"Moving to {position}")
            #     logging.info(f"Moving to absolute position {position} via Modbus (sent as {modbus_value})")
            #     return True
            # else:
            #     raise ServoError("Failed to write move command to PLC Servo Error")
                
        # """Jog not implemented for Modbus servo"""
        # logging.warning("Jog not implemented for Modbus servo control")
        # return False
    
    def stop_jog(self):
        pass

            # modbus_value = 4
            # success1 = self.modbus_io.write_holding_register(self.reg_command, int(modbus_value))
            # Write move command
            # success2 = self.modbus_io.write_holding_register(self.reg_command, SERVO_CMD_MOVE_ABSOLUTE)
            
            # if success1 and success2:
            #     self.status_changed.emit(f"Moving to {position}")
            #     logging.info(f"Moving to absolute position {position} via Modbus (sent as {modbus_value})")
            #     return True
            # if success1:
            #     self.status_changed.emit(f"Moving to {position}")
            #     logging.info(f"Moving to absolute position {position} via Modbus (sent as {modbus_value})")
            #     return True
            # else:
            #     raise ServoError("Failed to write move command to PLC Servo Error")
                
    
    def set_motion_params(self, vel_low=None, vel_high=None, acc=None, dec=None, jerk=None):
        """Motion parameters handled by PLC ladder logic"""
        logging.info("Motion parameters are controlled by PLC ladder logic")
    
    def set_home_params(self, cross_distance=None, vel_low=None, vel_high=None, 
                       acc=None, dec=None, jerk=None, mode=None, direction=None):
        """Home parameters handled by PLC ladder logic"""
        logging.info("Home parameters are controlled by PLC ladder logic")
    
    def set_jog_params(self, vel_low=None, vel_high=None, acc=None, dec=None, jerk=None, time=None):
        """Jog parameters handled by PLC ladder logic"""
        logging.info("Jog parameters are controlled by PLC ladder logic")
