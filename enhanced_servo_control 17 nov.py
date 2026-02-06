import sys
import ctypes
import time
import threading
import logging
from ctypes import c_uint32, c_int, c_double, c_uint16, c_ubyte, c_char, c_void_p, byref, create_string_buffer
from PyQt5.QtCore import QObject, pyqtSignal, QTimer,QThread
from PyQt5.QtWidgets import QMessageBox

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, 
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QGroupBox, QTabWidget,
    QMessageBox, QTextEdit, QCheckBox, QFrame, QSlider, QProgressBar,
    QTableWidget, QTableWidgetItem, QHeaderView, QSplitter
)

import globals

# Parameter definitions for absolute/relative position mode
PAR_AxVelLow = 401
PAR_AxVelHigh = 402
PAR_AxAcc = 403
PAR_AxDec = 404
PAR_AxJerk = 405

# Parameter definitions for homing mode
PAR_AxHomeVelLow = 415
PAR_AxHomeVelHigh = 416
PAR_AxHomeAcc = 417
PAR_AxHomeDec = 418
PAR_AxHomeJerk = 419
PAR_AxHomeCrossDistance = 408
PAR_AxHomeMode = 332

# Parameter definitions for jog mode
PAR_AxJogVelLow = 695
PAR_AxJogVelHigh = 696
PAR_AxJogAcc = 697
PAR_AxJogDec = 698
PAR_AxJogJerk = 699
PAR_AxJogVLTime = 700

# State definitions
STATE_NAMES = {
    0: "Disabled", 1: "Ready", 2: "Stopping", 3: "Error Stop",
    4: "Homing", 5: "PTP Motion", 6: "Continuous", 7: "Group",
    8: "Jog", 9: "MPG"
}
AUTHORITY_ERROR_CODES = {0x7FFFFF2D, 0x8000FFD3}  # Advantech "no authority"
# DLL path
DLL_PATH = r"C:\Program Files (x86)\Advantech\Common Motion\Public\ADVMOT.dll"
device_index1 = 0
axis_index1 = 0
class ServoError(Exception):
    """Custom exception for servo-related errors"""
    pass

class EnhancedServoControl(QObject):
    """
    Enhanced servo control class with robust error handling and production-ready features.
    Based on s11.py functionality but integrated for the laser marking application.
    """

    # Signals for UI updates
    status_changed = pyqtSignal(str)  # Status message
    position_changed = pyqtSignal(float)  # Current position
    velocity_changed = pyqtSignal(float)  # Current velocity
    state_changed = pyqtSignal(int, str)  # State code and name
    error_occurred = pyqtSignal(str)  # Error message
    connection_changed = pyqtSignal(bool)  # Connection status
    reconnection_required = pyqtSignal()  # Signal to trigger reconnection from main thread
    
    def __init__(self, device_index=0, axis_index=0):
        super().__init__()
        self.device_index = device_index
        self.axis_index = axis_index
        self.dev_handle = c_void_p()
        self.axis_handle = c_void_p()
        self.device_num = None
        self.is_connected = False
        self.is_servo_on = False
        self.current_position = 0.0
        self.current_velocity = 0.0
        self.current_state = 0
        self.new_state = 0
        self.last_error = None
        
        self.tag_manager = globals.tag_manager
        # self.mes_marking_store_recon =  globals.mes_marking
        # self.mes_marking_servo_recon_signal = globals.mes_marking_servo_recon_signal
        # self.mes_marking_servo_recon_var = globals.mes_marking_servo_recon_var
        
        # self.modbus_io = self.parent().modbus_io
        # self.io_manager  = self.parent().io_manager
        self.Ready_ON_addr = None
        self.Ready_ON_value =  False
        
        # Thread safety
        self._lock = threading.Lock()

        self.reconnect_dev = False
        self.wait_for_connect = True
        self.servo_reconnecting_occured = False
        
        # Status monitoring timer
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self._update_status)
        self.status_timer.start(100)  # Update every 100ms
        
        # Load DLL
        if not self._load_dll():
            logging.error("Failed to load Advantech DLL - servo control will be limited")
            self.status_changed.emit("DLL load failed - manual connection required")
            return
        
        # Default motion parameters
        self.default_params = {
            'vel_low': 400,
            'vel_high':600,
            'acc': 80,
            'dec': 80,
            'jerk': 0
        }
        self.default_params_for_reverse = {
            'vel_low': 300,
            'vel_high':400,
            'acc': 80,
            'dec': 80,
            'jerk': 0
        }        
        # Home parameters
        self.home_params = {
            'cross_distance': 100,
            'vel_low': 200,
            'vel_high': 800,
            'acc': 1000,
            'dec': 10000,
            'jerk': 0,
            'mode': 137,
            'direction': 0
        }
        
        # Jog parameters
        self.jog_params = {
            'vel_low': 200,
            'vel_high': 600,
            'acc': 1000,
            'dec': 10000,
            'jerk': 0,
            'time': 200
        }
        
                # Try to connect on initialization, but don't crash if it fails
        # try:
        #     self.connect()
        # except Exception as e:
        #     logging.warning(f"Auto-connection failed during initialization: {e}")
        #     self.status_changed.emit("Initialization complete - manual connection required")
            # Don't raise the exception - let the app continue
        
        # Connect reconnection signal to handler (must be in main thread)
        self.reconnection_required.connect(self._handle_reconnection)
        
        # Start event monitoring thread for automatic EtherCAT recovery
        self._event_thread = threading.Thread(target=self._event_monitor, daemon=True)
        self._event_thread.start()

        # self.sero_auto_on_timer = QTimer(self)
        # self.sero_auto_on_timer.timeout.connect(self._attempt_servo_on_after_connect)
        # self.sero_auto_on_timer.start(500) # Update every 500ms for smoother updates

        self.last_connected = False


    def _load_dll(self):
        """Load the Advantech Common Motion DLL"""
        try:
            self.advmot = ctypes.cdll.LoadLibrary(DLL_PATH)
            self.advmot.Acm_SetF64Property.argtypes = [c_void_p, c_uint32, c_double]
            self.advmot.Acm_SetF64Property.restype = c_uint32
            logging.info("Advantech Common Motion DLL loaded successfully")
            return True
        except Exception as e:
            error_msg = f"Cannot load ADVMOT.dll: {e}"
            logging.error(error_msg)
            self.error_occurred.emit(error_msg)
            return False
    
    def _get_error_message(self, code):
        """Get error message from error code"""
        try:
            buf = create_string_buffer(256)
            self.advmot.Acm_GetErrorMessage(c_uint32(code), buf, 256)
            return buf.value.decode()
        except:
            return f"Unknown error code: {code}"
    
    # def _safe_call(self, fn, *args):
    #     """Safely call DLL function with error handling"""
    #     try:
    #         ret = fn(*args)
    #         if ret != 0:
    #             error_msg = self._get_error_message(ret)
    #             raise ServoError(f"{fn.__name__} failed: {error_msg} (0x{ret:X})")
    #         return ret
    #     except Exception as e:
    #         if isinstance(e, ServoError):
    #             raise
    #         raise ServoError(f"Exception in {fn.__name__}: {str(e)}")

    def _safe_call(self, func, *args):
        try: 
            AUTHORITY_ERROR_CODES = {0x7FFFFF2D, 0x8000FFD3}  # Advantech "no authority"
            result = func(*args)
            if result != 0:
                if result in AUTHORITY_ERROR_CODES:
                    logging.error("Authority lost — attempting reconnect...")
                    print("Authority lost — attempting reconnect...")
                    self.disconnect()
                    time.sleep(2)
                    self.connect()
                    # retry once
                    result = func(*args)
                    if result == 0:
                        return result
                        print(f"Authority lost — attempting reconnect...{result}")
                msg = self._get_error_message(result)
                err_code = result & 0xFFFFFFFF
                raise ServoError(f"{func.__name__} failed: {msg} (0x{result:X})")
                # QMessageBox.information(self.parent(), "safe call error ", f"{func.__name__} failed: {msg} (0x{err_code:X})") 
                 
            return result    
        except Exception as e:
            raise ServoError(f"{func.__name__} failed: {msg} (0x{result:X})")
            # QMessageBox.information(self.parent(), "safe call error ", f"{func.__name__} failed: {msg} (0x{err_code:X})") 
                

    def discover_devices(self):
        """Discover available Advantech devices"""
        try:
            class DeviceInfo(ctypes.Structure):
                _fields_ = [
                    ("DeviceNum", c_uint32), 
                    ("DeviceName", c_char * 50), 
                    ("NumSubDevices", ctypes.c_short)
                ]

            dev_list = (DeviceInfo * 16)()
            count = c_uint32()
            self._safe_call(self.advmot.Acm_GetAvailableDevs, byref(dev_list), c_uint32(16), byref(count))

            if count.value == 0:
                logging.warning("No Advantech device found.")
                self.error_occurred.emit("No Advantech device found.")
                return []

            devices = []
            for i in range(count.value):
                dev_name = dev_list[i].DeviceName.decode('utf-8').strip('\x00')
                if "PCIE-1203-10AE" in dev_name and "M0" in dev_name:
                    devices.append({
                        'DeviceNum': dev_list[i].DeviceNum,
                        'DeviceName': dev_name,
                        'NumSubDevices': dev_list[i].NumSubDevices
                    })

            if not devices:
                logging.warning("No PCIE-1203-10AE (M0) device found.")
                self.error_occurred.emit("No PCIE-1203-10AE (M0) device found.")
                return []

            return devices
        except Exception as e:
            logging.error(f"Device discovery failed: {e}")
            # QMessageBox.information(self.parent(), "Device discovery failed", f"Device discovery failed: {e}") 
            self.error_occurred.emit(str(e))
            return []
    
    def connect(self, device_index=None, axis_index=None):
        """Connect to the servo device and axis"""
        with self._lock:
            try:
                if device_index is not None:
                    self.device_index = device_index
                if axis_index is not None:
                    self.axis_index = axis_index
                
                if self.is_connected:
                    self.disconnect()
                
                # Discover devices if needed
                devices = self.discover_devices()
                if not devices:
                    self.status_changed.emit("No compatible devices found - connection failed")
                    return False
                
                # Use first available device if device_index not specified
                if self.device_index >= len(devices):
                    self.device_index = 0
                
                device_info = devices[self.device_index]
                self.device_num = device_info['DeviceNum']
                
                # Open device
                self.dev_handle = c_void_p()
                self._safe_call(self.advmot.Acm_DevOpen, c_uint32(self.device_num), byref(self.dev_handle))
                
                # Open axis
                self.axis_handle = c_void_p()
                self._safe_call(self.advmot.Acm_AxOpen, self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle))
                
                self.is_connected = True
                # self.reconnect_dev = False
                # self.mes_marking_store_recon = False
                self.connection_changed.emit(True)
                self.status_changed.emit(f"Connected to {device_info['DeviceName']} Axis {self.axis_index}")
                logging.info(f"Connected to device {self.device_num} axis {self.axis_index}")
                # self.servo_on(True)
                QTimer.singleShot(10000, self._attempt_servo_on_after_connect)
                self.wait_for_connect = True
                return True
                
            except Exception as e:
                self.is_connected = False
                self.last_connected = False
                self.connection_changed.emit(False)
                self.error_occurred.emit(f"Connection failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Servo Connection failed:", f"Connection failed: {str(e)}") 
                logging.error(f"Connection failed: {e}")
                self.reconnect_dev = True
                self.wait_for_connect = False
                raise
    
    def disconnect(self):
        """Disconnect from the servo device"""
        with self._lock:
            try:
                if self.is_connected:
                    # Turn servo off first
                    if self.is_servo_on:
                        self.servo_off()
                    
                    # Close axis
                    if self.axis_handle:
                        try:
                            self.advmot.Acm_AxClose(byref(self.axis_handle))
                        except:
                            pass
                        self.axis_handle = None
                    
                    # Close device
                    if self.dev_handle:
                        try:
                            self.advmot.Acm_DevClose(byref(self.dev_handle))
                        except:
                            pass
                        self.dev_handle = None
                    
                    self.is_connected = False
                    self.last_connected = False
                    self.is_servo_on = False
                    self.connection_changed.emit(False)
                    self.status_changed.emit("Disconnected")
                    logging.info("Disconnected from servo device")
                    
            except Exception as e:
                logging.error(f"Disconnect error: {e}")
                self.error_occurred.emit(f"Disconnect error: {str(e)}")
                # QMessageBox.information(self.parent(), "Disconnect error", f"Disconnect error: {str(e)}") 
    
    def servo_on(self, enable=True):
        """Turn servo ON/OFF"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                self._safe_call(self.advmot.Acm_AxSetSvOn, self.axis_handle, c_int(1 if enable else 0))
                self.is_servo_on = enable
                self.wait_for_connect = False
                self.servo_reconnecting_occured = False
                self.reconnect_dev = False
                # self.mes_marking_store_recon = False
                status = "ON" if enable else "OFF"
                self.status_changed.emit(f"Servo {status}")
                logging.info(f"Servo turned {status}")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Servo ON/OFF failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Servo ON/OFF failed", f"Servo ON/OFF failed: {str(e)}")
                print(f"Servo ON/OFF failed check power on : {str(e)}") 
                logging.error(f"Servo ON/OFF failed: {e}")
                self.reconnect_dev = True
                raise
    
    def servo_off(self):
        """Turn servo OFF"""
        return self.servo_on(False)
    
    def reset_error(self):
        """Reset servo error"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                self._safe_call(self.advmot.Acm_AxResetError, self.axis_handle, c_int())
                self.status_changed.emit("Error reset")
                logging.info("Servo error reset")
                # QMessageBox.information(self.parent(), "Servo error reset", f"Servo error reset inside") 
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Error reset failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Servo error reset", f"Servo error reset exce") 
                logging.error(f"Error reset failed: {e}")
                raise
    
    def clear_error(self):
        """Clear servo error (alias for reset_error)"""
        return self.reset_error()
    
    def move_absolute(self, position):
        """Move to absolute position"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                if not self.is_servo_on:
                    raise ServoError("Servo is not ON")
                if position < 0:
                   self._set_motion_params_for_reverse()
                else:
                    # Set motion parameters
                   self._set_motion_params()
                
                # Execute move
                self._safe_call(self.advmot.Acm_AxMoveAbs, self.axis_handle, c_double(position))
                self.status_changed.emit(f"Moving to {position}")
                logging.info(f"Moving to absolute position {position}")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Absolute move failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Absolute move failed", f"Absolute move failed: {str(e)}") 
                logging.error(f"Absolute move failed: {e}")
                raise
    
    def move_relative(self, distance):
        """Move by relative distance"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                if not self.is_servo_on:
                    raise ServoError("Servo is not ON")
                
                # Set motion parameters
                self._set_motion_params()
                
                # Execute move
                self._safe_call(self.advmot.Acm_AxMoveRel, self.axis_handle, c_double(distance))
                self.status_changed.emit(f"Moving by {distance}")
                logging.info(f"Moving by relative distance {distance}")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Relative move failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Relative move failed", f"Relative move failed: {str(e)}") 
                logging.error(f"Relative move failed: {e}")
                raise
    
    def stop(self):
        """Stop motion"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                self._safe_call(self.advmot.Acm_AxStop, self.axis_handle)
                self.status_changed.emit("Motion stopped")
                logging.info("Motion stopped")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Stop failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Stop failed", f"Stop failed: {str(e)}") 
                logging.error(f"Stop failed: {e}")
                raise
    
    def emergency_stop(self):
        """Emergency stop"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                self._safe_call(self.advmot.Acm_AxStopEmg, self.axis_handle)
                self.status_changed.emit("Emergency stop activated")
                logging.warning("Emergency stop activated")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Emergency stop failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Emergency stop failed", f"Emergency stop failed: {str(e)}") 
                logging.error(f"Emergency stop failed: {e}")
                raise
    
    def home(self, mode=None, direction=None):
        """Home the servo"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                if not self.is_servo_on:
                    raise ServoError("Servo is not ON")
                
                # Use provided parameters or defaults
                home_mode = mode if mode is not None else self.home_params['mode']
                home_direction = direction if direction is not None else self.home_params['direction']
                
                # Set home parameters
                self._set_home_params()
                
                # Execute home
                self._safe_call(self.advmot.Acm_AxHome, self.axis_handle, c_int(home_mode), c_int(home_direction))
                self.status_changed.emit("Homing started")
                logging.info(f"Homing started with mode {home_mode}, direction {home_direction}")
                # QMessageBox.information(self.parent(), f"Home failed", f"Homing started with mode {home_mode}, direction {home_direction}")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Home failed: {str(e)}")
                # QMessageBox.information(self.parent(), f"Home failed", f"Home failed: {str(e)}") 
                logging.error(f"Home failed: {e}")
                raise
    
    def jog(self, direction):
        """Jog the servo (direction: 1 for positive, 0 for negative)"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                if not self.is_servo_on:
                    raise ServoError("Servo is not ON")
                
                # Set jog parameters
                self._set_jog_params()
                
                # Enable external drive
                self._safe_call(self.advmot.Acm_AxSetExtDrive, self.axis_handle, c_int(1))
                
                # Execute jog
                self._safe_call(self.advmot.Acm_AxJog, self.axis_handle, c_int(direction))
                direction_str = "positive" if direction else "negative"
                self.status_changed.emit(f"Jogging {direction_str}")
                logging.info(f"Jogging {direction_str}")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Jog failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Jog failed", f"Jog failed: {str(e)}") 
                logging.error(f"Jog failed: {e}")
                raise
    
    def stop_jog(self):
        """Stop jogging"""
        with self._lock:
            try:
                if not self.is_connected:
                    raise ServoError("Not connected to device")
                
                # Disable external drive
                self._safe_call(self.advmot.Acm_AxSetExtDrive, self.axis_handle, c_int(0))
                
                # Stop jog
                self._safe_call(self.advmot.Acm_AxJog, self.axis_handle, c_int(0))
                self.status_changed.emit("Jog stopped")
                logging.info("Jog stopped")
                return True
                
            except Exception as e:
                self.error_occurred.emit(f"Stop jog failed: {str(e)}")
                # QMessageBox.information(self.parent(), "Stop jog failed", f"Stop jog failed: {str(e)}") 
                logging.error(f"Stop jog failed: {e}")
                raise
    
    def get_position(self):
        """Get current position"""
        try:
            if not self.is_connected:
                return 0.0
            
            pos = c_double()
            self._safe_call(self.advmot.Acm_AxGetActualPosition, self.axis_handle, byref(pos))
            self.current_position = pos.value
            return self.current_position
            
        except Exception as e:
            logging.error(f"Get position failed: {e}")
            # QMessageBox.information(self.parent(), "Get position failed", f"Get position failed: {e}") 
            return self.current_position
    
    def get_command_position(self):
        """Get command position"""
        try:
            if not self.is_connected:
                return 0.0
            
            pos = c_double()
            self._safe_call(self.advmot.Acm_AxGetCmdPosition, self.axis_handle, byref(pos))
            return pos.value
            
        except Exception as e:
            logging.error(f"Get command position failed: {e}")
            return 0.0
    
    def get_velocity(self):
        """Get current velocity"""
        try:
            if not self.is_connected:
                return 0.0
            
            vel = c_double()
            self._safe_call(self.advmot.Acm_AxGetCmdVelocity, self.axis_handle, byref(vel))
            self.current_velocity = vel.value
            return self.current_velocity
            
        except Exception as e:
            logging.error(f"Get velocity failed: {e}")
            return self.current_velocity
    
    def get_state(self):
        """Get current state"""
        try:
            if not self.is_connected:
                # self.current_state = 0
                # print(f"current state in futnion get_state in if not self.is_connected===================/////======={self.current_state} ")
                return 0
            
            state = c_uint16()
            self._safe_call(self.advmot.Acm_AxGetState, self.axis_handle, byref(state))
            self.current_state = state.value
            # print(f"current state in futnion get_state===================/////======={self.current_state} ")
            return self.current_state
            
        except Exception as e:
            logging.error(f"Get state failed: {e}")
            print(f"current state in excpetion of funtion get_state ===================/////======={self.current_state} ")
            return self.current_state
    
    def get_state_name(self):
        """Get current state name"""
        state = self.get_state()
        return STATE_NAMES.get(state, "Unknown")
    
    def is_motion_complete(self):
        """Check if motion is complete"""
        state = self.get_state()
        # States 1 (Ready) and 0 (Disabled) indicate no motion
        return state in [0, 1]
    
    def wait_for_motion_complete(self, timeout=30.0):
        """Wait for motion to complete with timeout"""
        start_time = time.time()
        while time.time() - start_time < timeout:
            if self.is_motion_complete():
                return True
            time.sleep(0.1)
        
        raise ServoError(f"Motion timeout after {timeout} seconds")
    
    def _set_motion_params(self):
        """Set motion parameters for absolute/relative moves"""
        try:
            params = self.default_params
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxVelLow), c_double(params['vel_low']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxVelHigh), c_double(params['vel_high']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxAcc), c_double(params['acc']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxDec), c_double(params['dec']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJerk), c_double(params['jerk']))
        except Exception as e:
            logging.error(f"Set motion parameters failed: {e}")
            raise
    def _set_motion_params_for_reverse(self):
        """Set motion parameters for absolute/relative moves"""
        try:
            params = self.default_params_for_reverse
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxVelLow), c_double(params['vel_low']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxVelHigh), c_double(params['vel_high']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxAcc), c_double(params['acc']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxDec), c_double(params['dec']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJerk), c_double(params['jerk']))
        except Exception as e:
            logging.error(f"Set motion parameters failed: {e}")
            raise

    def _set_home_params(self):
        """Set home parameters"""
        try:
            params = self.home_params
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeCrossDistance), c_double(params['cross_distance']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeVelLow), c_double(params['vel_low']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeVelHigh), c_double(params['vel_high']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeAcc), c_double(params['acc']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeDec), c_double(params['dec']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeJerk), c_double(params['jerk']))
        except Exception as e:
            logging.error(f"Set home parameters failed: {e}")
            raise
    
    def _set_jog_params(self):
        """Set jog parameters"""
        try:
            params = self.jog_params
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogVLTime), c_double(params['time']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogVelLow), c_double(params['vel_low']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogVelHigh), c_double(params['vel_high']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogAcc), c_double(params['acc']))
            self._safe_call(self.advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogDec), c_double(params['dec']))
        except Exception as e:
            logging.error(f"Set jog parameters failed: {e}")
            raise
    
    def set_motion_params(self, vel_low=None, vel_high=None, acc=None, dec=None, jerk=None):
        """Set motion parameters"""
        if vel_low is not None:
            self.default_params['vel_low'] = vel_low
        if vel_high is not None:
            self.default_params['vel_high'] = vel_high
        if acc is not None:
            self.default_params['acc'] = acc
        if dec is not None:
            self.default_params['dec'] = dec
        if jerk is not None:
            self.default_params['jerk'] = jerk
    
    def set_home_params(self, cross_distance=None, vel_low=None, vel_high=None, acc=None, dec=None, jerk=None, mode=None, direction=None):
        """Set home parameters"""
        if cross_distance is not None:
            self.home_params['cross_distance'] = cross_distance
        if vel_low is not None:
            self.home_params['vel_low'] = vel_low
        if vel_high is not None:
            self.home_params['vel_high'] = vel_high
        if acc is not None:
            self.home_params['acc'] = acc
        if dec is not None:
            self.home_params['dec'] = dec
        if jerk is not None:
            self.home_params['jerk'] = jerk
        if mode is not None:
            self.home_params['mode'] = mode
        if direction is not None:
            self.home_params['direction'] = direction
    
    def set_jog_params(self, vel_low=None, vel_high=None, acc=None, dec=None, jerk=None, time=None):
        """Set jog parameters"""
        if vel_low is not None:
            self.jog_params['vel_low'] = vel_low
        if vel_high is not None:
            self.jog_params['vel_high'] = vel_high
        if acc is not None:
            self.jog_params['acc'] = acc
        if dec is not None:
            self.jog_params['dec'] = dec
        if jerk is not None:
            self.jog_params['jerk'] = jerk
        if time is not None:
            self.jog_params['time'] = time
    
    def _update_status(self):
        """Update status information (called by timer)"""
        try:
            if self.is_connected:
                # Update position
                old_pos = self.current_position
                new_pos = self.get_position()
                if abs(new_pos - old_pos) > 0.001:  # Only emit if significant change
                    self.position_changed.emit(new_pos)
                
                # Update velocity
                old_vel = self.current_velocity
                new_vel = self.get_velocity()
                if abs(new_vel - old_vel) > 0.001:  # Only emit if significant change
                    self.velocity_changed.emit(new_vel)
                
                # Update state
                old_state = self.current_state
                new_state = self.get_state()
                self.new_state = new_state
                print(f"new_state_new_state_new_state_new_state_=={new_state} and old { old_state } and c {self.is_connected} new{self.new_state}")
                if new_state != old_state:
                    state_name = STATE_NAMES.get(new_state, "Unknown")
                    self.state_changed.emit(new_state, state_name)
                    
        except Exception as e:
            # Don't emit error for status updates to avoid spam
            logging.debug(f"Status update error: {e}")
    
    def get_status_summary(self):
        """Get a summary of current status"""
        return {
            'connected': self.is_connected,
            'servo_on': self.is_servo_on,
            'position': self.current_position,
            'velocity': self.current_velocity,
            'state': self.current_state,
            'state_name': STATE_NAMES.get(self.current_state, "Unknown"),
            'last_error': self.last_error
        }
    
    def close(self):
        """Clean up resources"""
        if hasattr(self, 'status_timer') and self.status_timer:
            self.status_timer.stop()
        self.disconnect()
    
    def _handle_reconnection(self):
        """Handle reconnection in the main Qt thread (called via signal from background thread)
        This performs a full reinitialization to fix EtherCAT authority errors"""
        try:
            print("[EnhancedServoControl] Full reinitialization triggered from main thread")
            logging.info("Full reinitialization triggered from main thread")
            
            # Clean up existing connection
            if self.is_connected:
                try:
                    self.disconnect()
                except:
                    pass
            
            # Reset all state variables (like __init__ does, but without recreating QTimer)
            self.device_index = 0
            self.axis_index = 0
            self.dev_handle = c_void_p()
            self.axis_handle = c_void_p()
            self.device_num = None
            self.is_connected = False
            self.is_servo_on = False
            self.current_position = 0.0
            self.current_velocity = 0.0
            self.current_state = 0
            self.new_state = 0
            self.last_error = None
            self.reconnect_dev = False
            self.wait_for_connect = True
            self.servo_reconnecting_occured = False
            self.last_connected = False
            
            # Reload DLL (in case it was unloaded)
            if not hasattr(self, 'advmot') or self.advmot is None:
                self._load_dll()
            self._load_dll()
            # Attempt to reconnect
            self.connect()
            
            print("[EnhancedServoControl] Reinitialization complete")
            
        except Exception as e:
            print(f"[EnhancedServoControl] Reinitialization failed: {e}")
            logging.error(f"Reinitialization failed: {e}")
            self.error_occurred.emit(f"Reinitialization failed: {e}")
    
    # Compatibility methods for existing code
    def move_abs(self, position):
        """Alias for move_absolute"""
        return self.move_absolute(position)
    
    def move_rel(self, distance):
        """Alias for move_relative"""
        return self.move_relative(distance)
    
    def stop_motion(self):
        """Alias for stop"""
        return self.stop()
    
    def get_actual_pos(self):
        """Alias for get_position"""
        return self.get_position()
    
    def get_cmd_pos(self):
        """Alias for get_command_position"""
        return self.get_command_position()
    
    def is_initialized(self):
        """Check if servo control is properly initialized"""
        return hasattr(self, 'advmot') and self.advmot is not None
    
    def can_connect(self):
        """Check if servo control can attempt connection"""
        return self.is_initialized() and hasattr(self, 'advmot') 

    def ensure_servo_connected_and_on(self, max_retries=3, delay=2):
        """Ensure servo is connected and ON, retrying if authority is lost."""
        for attempt in range(max_retries):
            try:
                if not getattr(self, 'is_connected', False):
                    self.connect()
                if not getattr(self, 'is_servo_on', False):
                    self.servo_on(True)
                return True
            except Exception as e:
                logging.warning(f"Servo connect/ON failed (attempt {attempt+1}): {e}")
                time.sleep(delay)
        logging.error(f"Failed to connect/turn ON servo after {max_retries} attempts.")
        return False

    # def reinitialize(self):
    #     """Fully reload DLL and reinitialize device/axis handles and state."""
    #     self.__init__()
    #     # self.disconnect()
    #     # self._load_dll()
    #     # self.connect()
    #     self.is_servo_on = False
    #     self.current_position = 0.0
    #     self.current_velocity = 0.0
    #     self.current_state = 0
    #     self.last_error = None
    #     logging.info("Servo control fully reinitialized (DLL/device/axis/state)")
    #     return True
    def reinitialize(self):
        
        """Fully reload DLL and reinitialize device/axis handles and state, and reconnect signals."""
        self.__init__(self.device_index, self.axis_index)
        
        # Reconnect signals to slots (example, update as needed for your app)
        try:
            # self.status_changed.connect(self.on_status_changed)
            # self.position_changed.connect(self.on_position_changed)
            # self.velocity_changed.connect(self.on_velocity_changed)
            # self.state_changed.connect(self.on_state_changed)
            # self.error_occurred.connect(self.on_error_occurred)
            # self.connection_changed.connect(self.on_connection_changed)
            self.is_servo_on = False
            self.current_position = 0.0
            self.current_velocity = 0.0
            self.current_state = 0
            self.last_error = None
        except Exception as e:
            logging.warning(f"Signal reconnection failed: {e}")
            # QMessageBox.information(self.parent(), "Connection Status reinitialize", f"Signal reconnection failed: {e}")  
        logging.info("Servo control fully reinitialized (DLL/device/axis/state/signals)")
         
    def check_and_reinitialize(self):
        """Reinitialize only if axis state is 11 or authority error (0x7FFFFF2D/0x8000FFD3) detected."""
        try:
            # state = self.get_state()
            
            if self.current_state == 11 or self.is_connected == False or self.current_state == 3:
                logging.warning("Axis state is 11 (authority lost), reinitializing servo control.")
                print("Axis state is 11 (authority lost), reinitializing servo ")
                # QMessageBox.information(self.parent(), "Connection Status check_and_reinitialize", "Axis state is 11 (authority lost), reinitializing servo control.")  
                self.reinitialize()
                return True
            # Check last error for authority error
            # if self.last_error and any(hex(code) in str(self.last_error) for code in AUTHORITY_ERROR_CODES):
            #     logging.warning("Authority error detected, reinitializing servo control.")
            #     QMessageBox.information(self, "Connection Status check_and_reinitialize", "Authority error detected, reinitializing servo control.")  
            #     self.reinitialize()
            #     return True
        except Exception as e:
            logging.error(f"Error during check_and_reinitialize: {e}")
            print(f"Axis state is 11 (authority lost),==={self.current_state} reinitializing servo {e}")
            # QMessageBox.information(self.parent(), "Connection Status eception check_and_reinitialize ", f"Error during check_and_reinitialize: {e}")  
            return False        

    # def _event_monitor(self):
        # """Monitor device events and auto-recover if EtherCAT network is reconnected."""
        # event_enabled = False
        # print(f"event started ===================================================================")
        # while True:
        #     print(f"event in loop ================================================---------------------------===================")
        #     try:
        #         if self.is_connected and self.dev_handle:
        #             if not event_enabled:
        #                 try:
        #                     self.advmot.Acm_DevEnableEvent(self.dev_handle)
        #                     event_enabled = True
        #                 except Exception as e:
        #                     QMessageBox.information(self.parent(), "Connection Status eception event ", f"Error during event: {e}")  
           
        #                     # pass
        #             event_code = c_uint32()
        #             ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code))
        #             if ret == 0 and event_code.value != 0:
        #                 logging.info(f"Advantech event detected: {event_code.value}")
        #                 QMessageBox.information(self.parent(), "Connection Status eception event code ", f"Error during event: {f"Advantech event code: {event_code.value}"}") 
        #                 self.status_changed.emit(f"Device event: {event_code.value} - Checking EtherCAT network...")
        #                 try:
        #                     reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle, 0)
        #                     print(f"event reposne {reopen_ret}")
        #                     if reopen_ret == 0:
        #                         self.status_changed.emit("Device successfully reopened after event.")
        #                         logging.info("Device successfully reopened after event.")
        #                         event_enabled = False  # Re-enable event after reopen
        #                         # After device reopen, check axis state and re-open axis if needed
        #                         axis_state = self.get_state()
        #                         if axis_state not in [4]:  # 4 = SVON (Servo ON)
        #                             # Close and re-open axis handle
        #                             try:
        #                                 if self.axis_handle:
        #                                     self.advmot.Acm_AxClose(byref(self.axis_handle))
        #                                 self.axis_handle = c_void_p()
        #                                 self.advmot.Acm_AxOpen(self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle))
        #                                 self.status_changed.emit("Axis handle re-opened after device event.")
        #                                 logging.info("Axis handle re-opened after device event.")
        #                             except Exception as e:
        #                                 self.status_changed.emit(f"Axis re-open failed: {e}")
        #                                 logging.error(f"Axis re-open failed: {e}")
        #                             # Only turn servo ON if axis is not already SVON
        #                             axis_state = self.get_state()
        #                             if axis_state != 4:
        #                                 try:
        #                                     self.servo_on(True)
        #                                     self.status_changed.emit("Servo ON after device event recovery.")
        #                                     logging.info("Servo ON after device event recovery.")
        #                                 except Exception as e:
        #                                     self.status_changed.emit(f"Servo ON failed: {e}")
        #                                     logging.error(f"Servo ON failed: {e}")
        #                     else:
        #                         self.status_changed.emit(f"Device reopen failed: {reopen_ret}")
        #                         logging.error(f"Device reopen failed: {reopen_ret}")
        #                 except Exception as e:
        #                     self.status_changed.emit(f"Device reopen exception: {e}")
        #                     logging.error(f"Device reopen exception: {e}")
        #         else:
        #             event_enabled = False  # Reset if disconnected
        #         time.sleep(1)
        #     except Exception as e:
        #         logging.debug(f"Event monitor error: {e}")
        #         time.sleep(2)


    # def _event_monitor(self):
    #     """Monitor device events and auto-recover if EtherCAT network is reconnected."""
    #     try:
    #         print(">>> _event_monitor thread started")
    #         logging.info("_event_monitor thread started")
    
    #         event_enabled = False
    #         while True:
    #             try:
    #                 if self.is_connected and self.dev_handle:
    #                     if not event_enabled:
    #                         try:
    #                             self.advmot.Acm_DevEnableEvent(self.dev_handle)
    #                             event_enabled = True
    #                             print(">>> Device event enabled")
    #                         except Exception as e:
    #                             print(f"EnableEvent failed: {e}")
    #                             logging.debug(f"EnableEvent failed: {e}")
    #                             event_enabled = False
    
    #                     event_code = c_uint32()
    #                     ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code))
    #                     print(f">>> Event detected reposne before: {ret}")
    #                     if ret == 0 and event_code.value != 0:
    #                         print(f">>> Event detected: {event_code.value}")
    #                         logging.info(f"Advantech event detected: {event_code.value}")
    #                         self.status_changed.emit(f"Device event: {event_code.value} - Checking EtherCAT network...")
    
    #                         try:
    #                             reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle, 0)
    #                             if reopen_ret == 0:
    #                                 print(">>> Device successfully reopened")
    #                                 logging.info("Device successfully reopened after event.")
    #                                 self.status_changed.emit("Device successfully reopened after event.")
    #                                 event_enabled = False  # must re-enable
    
    #                                 # Axis re-open logic
    #                                 try:
    #                                     if self.axis_handle:
    #                                         self.advmot.Acm_AxClose(byref(self.axis_handle))
    #                                     self.axis_handle = c_void_p()
    #                                     self.advmot.Acm_AxOpen(self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle))
    #                                     print(">>> Axis handle reopened")
    #                                     logging.info("Axis handle re-opened after device event.")
    #                                     self.status_changed.emit("Axis handle re-opened after device event.")
    #                                     self.is_connected = True
    #                                 except Exception as e:
    #                                     print(f"Axis reopen failed: {e}")
    #                                     logging.error(f"Axis reopen failed: {e}")
    #                                     self.status_changed.emit(f"Axis re-open failed: {e}")
    
    #                                 # Ensure servo ON
    #                                 try:
    #                                     if self.get_state() != 4:
    #                                         self.servo_on(True)
    #                                         print(">>> Servo ON after recovery")
    #                                         logging.info("Servo ON after device event recovery.")
    #                                         self.status_changed.emit("Servo ON after device event recovery.")
    #                                 except Exception as e:
    #                                     print(f"Servo ON failed: {e}")
    #                                     logging.error(f"Servo ON failed: {e}")
    #                                     self.status_changed.emit(f"Servo ON failed: {e}")
    #                             else:
    #                                 print(f"Device reopen failed: {reopen_ret}")
    #                                 logging.error(f"Device reopen failed: {reopen_ret}")
    #                                 self.status_changed.emit(f"Device reopen failed: {reopen_ret}")
    
    #                         except Exception as e:
    #                             print(f"Device reopen exception: {e}")
    #                             logging.error(f"Device reopen exception: {e}")
    #                             self.status_changed.emit(f"Device reopen exception: {e}")
    
    #                 else:
    #                     event_enabled = False  # reset if disconnected
    
    #                 time.sleep(1)
    
    #             except Exception as loop_err:
    #                 print(f"Loop error in _event_monitor: {loop_err}")
    #                 logging.debug(f"Loop error in _event_monitor: {loop_err}")
    #                 time.sleep(2)
    
    #     except Exception as outer_err:
    #         print(f"Thread crashed at startup: {outer_err}")
    #         logging.exception("Thread crashed at startup in _event_monitor")



    # def _event_monitor(self, timeout_ms=10000):
    #  """Monitor device events and auto-recover if EtherCAT network is reconnected."""
    #  try:
    #      print(">>> _event_monitor thread started")
    #      logging.info("_event_monitor thread started")

    #      event_enabled = False
    #      while True:
    #          try:
    #              if self.is_connected and self.dev_handle:
    #                  # Enable events once after connection
    #                  if not event_enabled:
    #                      try:
    #                          ret = self.advmot.Acm_DevEnableEvent(self.dev_handle, 0xFFFFFFFF)
    #                          if ret == 0:
    #                              event_enabled = True
    #                              print(">>> Device events enabled")
    #                              logging.info("Device events enabled")
    #                          else:
    #                              print(f"Acm_DevEnableEvent failed: {hex(ret)}")
    #                              logging.debug(f"Acm_DevEnableEvent failed: {hex(ret)}")
    #                              event_enabled = False
    #                      except Exception as e:
    #                          print(f"EnableEvent exception: {e}")
    #                          logging.debug(f"EnableEvent exception: {e}")
    #                          event_enabled = False

    #                  if event_enabled:
    #                      event_code = c_uint32()
    #                      ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code), timeout_ms)
    #                      if ret == 0:
    #                          if event_code.value != 0:
    #                              print(f">>> Event detected: {event_code.value}")
    #                              logging.info(f"Advantech event detected: {event_code.value}")
    #                              self.status_changed.emit(f"Device event: {event_code.value} - Checking EtherCAT network...")

    #                              # Try to recover
    #                              try:
    #                                  reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle, 0)
    #                                  if reopen_ret == 0:
    #                                      print(">>> Device successfully reopened")
    #                                      logging.info("Device successfully reopened after event.")
    #                                      self.status_changed.emit("Device successfully reopened after event.")
    #                                      event_enabled = False  # must re-enable

    #                                      # Axis re-open logic
    #                                      try:
    #                                          if self.axis_handle:
    #                                              self.advmot.Acm_AxClose(byref(self.axis_handle))
    #                                          self.axis_handle = c_void_p()
    #                                          self.advmot.Acm_AxOpen(self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle))
    #                                          print(">>> Axis handle reopened")
    #                                          logging.info("Axis handle re-opened after device event.")
    #                                          self.status_changed.emit("Axis handle re-opened after device event.")
    #                                          self.is_connected = True
    #                                      except Exception as e:
    #                                          print(f"Axis reopen failed: {e}")
    #                                          logging.error(f"Axis reopen failed: {e}")
    #                                          self.status_changed.emit(f"Axis re-open failed: {e}")

    #                                      # Ensure servo ON
    #                                      try:
    #                                          if self.get_state() != 4:
    #                                              self.servo_on(True)
    #                                              print(">>> Servo ON after recovery")
    #                                              logging.info("Servo ON after device event recovery.")
    #                                              self.status_changed.emit("Servo ON after device event recovery.")
    #                                      except Exception as e:
    #                                          print(f"Servo ON failed: {e}")
    #                                          logging.error(f"Servo ON failed: {e}")
    #                                          self.status_changed.emit(f"Servo ON failed: {e}")
    #                                  else:
    #                                      print(f"Device reopen failed: {reopen_ret}")
    #                                      logging.error(f"Device reopen failed: {reopen_ret}")
    #                                      self.status_changed.emit(f"Device reopen failed: {reopen_ret}")

    #                              except Exception as e:
    #                                  print(f"Device reopen exception: {e}")
    #                                  logging.error(f"Device reopen exception: {e}")
    #                                  self.status_changed.emit(f"Device reopen exception: {e}")

    #                      else:
    #                          # Error in DevCheckEvent -> device gone
    #                          print(f">>> Acm_DevCheckEvent error: {hex(ret)}")
    #                          logging.error(f"Acm_DevCheckEvent error: {hex(ret)}")
    #                          try:
    #                              self.advmot.Acm_DevClose(self.dev_handle)
    #                          except Exception:
    #                              pass
    #                          self.dev_handle = None
    #                          self.is_connected = False
    #                          event_enabled = False

    #              else:
    #                  event_enabled = False  # reset if disconnected

    #              time.sleep(1)

    #          except Exception as loop_err:
    #              print(f"Loop error in _event_monitor: {loop_err}")
    #              logging.debug(f"Loop error in _event_monitor: {loop_err}")
    #              time.sleep(2)

    #  except Exception as outer_err:
    #      print(f"Thread crashed at startup: {outer_err}")
    #      logging.exception("Thread crashed at startup in _event_monitor")

#   working ----------------------------------------

# --------------------------------------------------------------------------------------------
    # def _event_monitor(self, timeout_ms=1000):
    #     """Monitor device events and auto-recover if EtherCAT network is reconnected."""
    #     try:
    #         print(">>> _event_monitor thread started")
    #         logging.info("_event_monitor thread started")
    
    #         event_enabled = False
    #         first_time_connected = False

    #         while True:
    #             try:
    #                 if self.is_connected and self.dev_handle or  not self.is_connected :
    #                     # Enable device events once after connection
    #                     if not event_enabled:
    #                         try:
    #                             ret = self.advmot.Acm_DevEnableEvent(self.dev_handle, 0xFFFFFFFF)
    #                             if ret == 0:
    #                                 event_enabled = True
    #                                 print(">>> Device events enabled")
    #                                 logging.info("Device events enabled")
    #                             else:
    #                                 err_code = ret & 0xFFFFFFFF
    #                                 print(f"Acm_DevEnableEvent failed: 0x{err_code:X}")
    #                                 logging.debug(f"Acm_DevEnableEvent failed: 0x{err_code:X}")
    #                                 event_enabled = False
    #                         except Exception as e:
    #                             print(f"EnableEvent exception: {e}")
    #                             logging.debug(f"EnableEvent exception: {e}")
    #                             event_enabled = False
    
    #                     if event_enabled:
    #                         event_code = c_uint32()
    #                         ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code), timeout_ms)
    #                         if ret == 0:
    #                             if event_code.value != 0:
    #                                 print(f">>> Event detected: {event_code.value}")
    #                                 logging.info(f"Advantech event detected: {event_code.value}")
    #                                 self.status_changed.emit(f"Device event: {event_code.value} - Checking EtherCAT network...")
    
    #                                 # Try to recover
    #                                 try:
    #                                     reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle, 0)
    #                                     print(f">>>> Device successfully reopened issue {reopen_ret}")
    #                                     if reopen_ret == 0:
    #                                         print(">>>> Device successfully reopened")
    #                                         logging.info("Device successfully reopened after event.")
    #                                         self.status_changed.emit("Device successfully reopened after event.")
    #                                         event_enabled = False  # must re-enable
    
    #                                         # Axis re-open logic
    #                                         try:
    #                                             if self.axis_handle:
    #                                                 self.advmot.Acm_AxClose(byref(self.axis_handle))
    #                                             self.axis_handle = c_void_p()
    #                                             self.advmot.Acm_AxOpen(self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle))
    #                                             print(">>>> Axis handle reopened")
    #                                             logging.info("Axis handle re-opened after device event.")
    #                                             self.status_changed.emit("Axis handle re-opened after device event.")
    #                                             self.is_connected = True
    #                                         except Exception as e:
    #                                             print(f"Axis reopen failed: {e}")
    #                                             logging.error(f"Axis reopen failed: {e}")
    #                                             self.status_changed.emit(f"Axis re-open failed: {e}")
    
    #                                         # Ensure servo ON
    #                                         try:
    #                                             if self.get_state() != 4:
    #                                                 self.servo_on(True)
    #                                                 print(">>> Servo ON after recovery")
    #                                                 logging.info("Servo ON after device event recovery.")
    #                                                 self.status_changed.emit("Servo ON after device event recovery.")
    #                                         except Exception as e:
    #                                             print(f"Servo ON failed: {e}")
    #                                             logging.error(f"Servo ON failed: {e}")
    #                                             self.status_changed.emit(f"Servo ON failed: {e}")
    #                                     else:
    #                                         err_code = reopen_ret & 0xFFFFFFFF
    #                                         print(f"Device reopen failed: 0x{err_code:X}")
    #                                         logging.error(f"Device reopen failed: 0x{err_code:X}")
    #                                         self.status_changed.emit(f"Device reopen failed: 0x{err_code:X}")
    
    #                                 except Exception as e:
    #                                     print(f"Device reopen exception: {e}")
    #                                     logging.error(f"Device reopen exception: {e}")
    #                                     self.status_changed.emit(f"Device reopen exception: {e}")
    
    #                         else:
    #                             # Error in DevCheckEvent -> device gone
    #                             err_code = ret & 0xFFFFFFFF
    #                             print(f">>> Acm_DevCheckEvent error: 0x{err_code:X}")
    #                             logging.error(f"Acm_DevCheckEvent error: 0x{err_code:X}")
    #                             try:
    #                                 self.advmot.Acm_DevClose(self.dev_handle)
    #                             except Exception:
    #                                 pass
    #                             self.dev_handle = None
    #                             self.is_connected = False
    #                             event_enabled = False
    
    #                 else:
    #                     event_enabled = False  # reset if disconnected
    
    #                 time.sleep(1)
    
    #             except Exception as loop_err:
    #                 print(f"Loop error in _event_monitor: {loop_err}")
    #                 logging.debug(f"Loop error in _event_monitor: {loop_err}")
    #                 time.sleep(2)
    
    #     except Exception as outer_err:
    #         print(f"Thread crashed at startup: {outer_err}")
    #         logging.exception("Thread crashed at startup in _event_monitor")



    # not working =============================
    # def _event_monitor(self):
    #     """Monitor device events and auto-recover if EtherCAT network is reconnected."""
    #     try:
    #         print(">>> _event_monitor thread started")
    #         logging.info("_event_monitor thread started")
    
    #         event_enabled = False
    #         timeout_ms = 1000  # 1 second timeout for event wait
    
    #         while True:
    #             try:
    #                 if self.dev_handle:  
    #                     # ==================================
    #                     # Case 1: Connected → wait for events
    #                     # ==================================
    #                     if self.is_connected:
    #                         if not event_enabled:
    #                             try:
    #                                 ret = self.advmot.Acm_DevEnableEvent(self.dev_handle)
    #                                 if ret == 0:
    #                                     event_enabled = True
    #                                     print(">>> Device event enabled")
    #                                     logging.info(">>> Device event enabled")
    #                                 else:
    #                                     print(f">>> Acm_DevEnableEvent failed: {hex(ret)}")
    #                                     logging.warning(f"Acm_DevEnableEvent failed: {hex(ret)}")
    #                                     event_enabled = False
    #                             except Exception as e:
    #                                 print(f"EnableEvent exception: {e}")
    #                                 logging.debug(f"EnableEvent exception: {e}")
    #                                 event_enabled = False
    
    #                         # Check events (with timeout)
    #                         event_code = c_uint32()
    #                         ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code), timeout_ms)
    #                         if ret == 0 and event_code.value != 0:
    #                             print(f">>> Event detected: {event_code.value}")
    #                             logging.info(f"Advantech event detected: {event_code.value}")
    #                             self.status_changed.emit(f"Device event: {event_code.value} - Checking EtherCAT network...")
    
    #                             # Mark disconnected → go to recovery branch
    #                             self.is_connected = False
    #                             event_enabled = False
    
    #                         elif ret != 0 and ret != -7:  # -7 usually = timeout, ignore
    #                             print(f">>> Acm_DevCheckEvent error: {hex(ret)}")
    #                             logging.error(f">>> Acm_DevCheckEvent error: {hex(ret)}")
    #                             self.is_connected = False
    #                             event_enabled = False
    
    #                     # ==================================
    #                     # Case 2: Disconnected → try reopen
    #                     # ==================================
    #                     else:
    #                         try:
    #                             print(">>> Trying to recover device...")
    #                             reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle, 0)
    #                             if reopen_ret == 0:
    #                                 print(">>> Device successfully reopened")
    #                                 logging.info("Device successfully reopened after disconnection.")
    #                                 self.status_changed.emit("Device successfully reopened after disconnection.")
    
    #                                 # Axis reopen
    #                                 try:
    #                                     if self.axis_handle:
    #                                         self.advmot.Acm_AxClose(byref(self.axis_handle))
    #                                     self.axis_handle = c_void_p()
    #                                     ax_ret = self.advmot.Acm_AxOpen(
    #                                         self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle)
    #                                     )
    #                                     if ax_ret == 0:
    #                                         print(">>> Axis handle reopened")
    #                                         logging.info("Axis handle re-opened after recovery.")
    #                                         self.status_changed.emit("Axis handle re-opened after recovery.")
    #                                         self.is_connected = True
    #                                     else:
    #                                         print(f"Axis reopen failed: {hex(ax_ret)}")
    #                                         logging.error(f"Axis reopen failed: {hex(ax_ret)}")
    #                                 except Exception as e:
    #                                     print(f"Axis reopen exception: {e}")
    #                                     logging.error(f"Axis reopen exception: {e}")
    
    #                                 # Servo ON recovery
    #                                 try:
    #                                     if self.get_state() != 4:
    #                                         self.servo_on(True)
    #                                         print(">>> Servo ON after recovery")
    #                                         logging.info("Servo ON after device recovery.")
    #                                         self.status_changed.emit("Servo ON after device recovery.")
    #                                 except Exception as e:
    #                                     print(f"Servo ON recovery failed: {e}")
    #                                     logging.error(f"Servo ON recovery failed: {e}")
    #                             else:
    #                                 # Still offline
    #                                 print(f">>> Device reopen attempt failed: {hex(reopen_ret)}")
    #                                 logging.debug(f"Device reopen attempt failed: {hex(reopen_ret)}")
    
    #                         except Exception as e:
    #                             print(f"Reopen exception: {e}")
    #                             logging.error(f"Reopen exception: {e}")
    
    #                 else:
    #                     print(">>> No device handle available, waiting...")
    #                     logging.debug("No device handle available in _event_monitor")
    
    #                 time.sleep(1)
    
    #             except Exception as loop_err:
    #                 print(f"Loop error in _event_monitor: {loop_err}")
    #                 logging.debug(f"Loop error in _event_monitor: {loop_err}")
    #                 time.sleep(2)
    
    #     except Exception as outer_err:
    #         print(f"Thread crashed at startup: {outer_err}")
    #         logging.exception("Thread crashed at startup in _event_monitor")








    # def _event_monitor(self):
    #     """Monitor device events and auto-recover if EtherCAT network is reconnected."""
    #     try:
    #         print(">>> _event_monitor thread started")
    #         logging.info("_event_monitor thread started")
    
    #         event_enabled = False
    #         timeout_ms = 1000  # 1 second timeout for event wait
    
    #         while True:
    #             try:
    #                 if self.dev_handle:  
    #                     # ==================================
    #                     # Case 1: Connected → wait for events
    #                     # ==================================
    #                     if self.is_connected:
    #                         if not event_enabled:
    #                             try:
    #                                 ret = self.advmot.Acm_DevEnableEvent(self.dev_handle)
    #                                 if ret == 0:
    #                                     event_enabled = True
    #                                     print(">>> Device event enabled")
    #                                     logging.info(">>> Device event enabled")
    #                                 else:
    #                                     err_code = ctypes.c_uint32(ret).value
    #                                     print(f">>> Acm_DevEnableEvent failed: 0x{err_code:08X}")
    #                                     logging.warning(f"Acm_DevEnableEvent failed: 0x{err_code:08X}")
    #                                     event_enabled = False
    #                             except Exception as e:
    #                                 print(f"EnableEvent exception: {e}")
    #                                 logging.debug(f"EnableEvent exception: {e}")
    #                                 event_enabled = False
    
    #                         # Check events (with timeout)
    #                         event_code = c_uint32()
    #                         ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code), timeout_ms)
    
    #                         if ret == 0 and event_code.value != 0:
    #                             print(f">>> Event detected: {event_code.value}")
    #                             logging.info(f"Advantech event detected: {event_code.value}")
    #                             self.status_changed.emit(f"Device event: {event_code.value} - Checking EtherCAT network...")
    
    #                             # Mark disconnected → go to recovery branch
    #                             self.is_connected = False
    #                             event_enabled = False
    
    #                         elif ret != 0:
    #                             err_code = ctypes.c_uint32(ret).value
    #                             if err_code == 0x80000005:  # Timeout (normal)
    #                                 pass  # Ignore
    #                             else:
    #                                 print(f">>> Acm_DevCheckEvent error: 0x{err_code:08X}")
    #                                 logging.error(f">>> Acm_DevCheckEvent error: 0x{err_code:08X}")
    #                                 self.is_connected = False
    #                                 event_enabled = False
    
    #                     # ==================================
    #                     # Case 2: Disconnected → try reopen
    #                     # ==================================
    #                     else:
    #                         try:
    #                             print(">>> Trying to recover device...")
    #                             reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle, 0)
    #                             if reopen_ret == 0:
    #                                 print(">>> Device successfully reopened")
    #                                 logging.info("Device successfully reopened after disconnection.")
    #                                 self.status_changed.emit("Device successfully reopened after disconnection.")
    
    #                                 # Axis reopen
    #                                 try:
    #                                     if self.axis_handle:
    #                                         self.advmot.Acm_AxClose(byref(self.axis_handle))
    #                                     self.axis_handle = c_void_p()
    #                                     ax_ret = self.advmot.Acm_AxOpen(
    #                                         self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle)
    #                                     )
    #                                     if ax_ret == 0:
    #                                         print(">>> Axis handle reopened")
    #                                         logging.info("Axis handle re-opened after recovery.")
    #                                         self.status_changed.emit("Axis handle re-opened after recovery.")
    #                                         self.is_connected = True
    #                                     else:
    #                                         ax_err = ctypes.c_uint32(ax_ret).value
    #                                         print(f"Axis reopen failed: 0x{ax_err:08X}")
    #                                         logging.error(f"Axis reopen failed: 0x{ax_err:08X}")
    #                                 except Exception as e:
    #                                     print(f"Axis reopen exception: {e}")
    #                                     logging.error(f"Axis reopen exception: {e}")
    
    #                                 # Servo ON recovery
    #                                 try:
    #                                     if self.get_state() != 4:
    #                                         self.servo_on(True)
    #                                         print(">>> Servo ON after recovery")
    #                                         logging.info("Servo ON after device recovery.")
    #                                         self.status_changed.emit("Servo ON after device recovery.")
    #                                 except Exception as e:
    #                                     print(f"Servo ON recovery failed: {e}")
    #                                     logging.error(f"Servo ON recovery failed: {e}")
    #                             else:
    #                                 reopen_err = ctypes.c_uint32(reopen_ret).value
    #                                 print(f">>> Device reopen attempt failed: 0x{reopen_err:08X}")
    #                                 logging.debug(f"Device reopen attempt failed: 0x{reopen_err:08X}")
    
    #                         except Exception as e:
    #                             print(f"Reopen exception: {e}")
    #                             logging.error(f"Reopen exception: {e}")
    
    #                 else:
    #                     print(">>> No device handle available, waiting...")
    #                     logging.debug("No device handle available in _event_monitor")
    
    #                 time.sleep(1)
    
    #             except Exception as loop_err:
    #                 print(f"Loop error in _event_monitor: {loop_err}")
    #                 logging.debug(f"Loop error in _event_monitor: {loop_err}")
    #                 time.sleep(2)
    
    #     except Exception as outer_err:
    #         print(f"Thread crashed at startup: {outer_err}")
    #         logging.exception("Thread crashed at startup in _event_monitor")

    # ----------==================================================================== event mon 5 file below ==========


    # def _event_monitor(self, timeout_ms=1000):
    #      """Monitor device events and auto-recover if EtherCAT network is reconnected."""
    #      try:
    #          print(">>> _event_monitor thread started")
    #          logging.info("_event_monitor thread started")
     
    #          event_enabled = False
     
    #          while True:
    #              try:
    #                  # ==================================
    #                  # Case 1: Device handle available
    #                  # ==================================
    #                  if self.dev_handle:
     
    #                      # ==================================
    #                      # Connected: check events
    #                      # ==================================
    #                      if self.is_connected:
    #                          if not event_enabled:
    #                              try:
    #                                  ret = self.advmot.Acm_DevEnableEvent(self.dev_handle, 0xFFFFFFFF)
    #                                  if ret == 0:
    #                                      event_enabled = True
    #                                      print(">>> Device events enabled")
    #                                      logging.info("Device events enabled")
    #                                  else:
    #                                      err_code = ret & 0xFFFFFFFF
    #                                      print(f"Acm_DevEnableEvent failed: 0x{err_code:X}")
    #                                      logging.warning(f"Acm_DevEnableEvent failed: 0x{err_code:X}")
    #                                      event_enabled = False
    #                              except Exception as e:
    #                                  print(f"EnableEvent exception: {e}")
    #                                  logging.debug(f"EnableEvent exception: {e}")
    #                                  event_enabled = False
     
    #                          if event_enabled:
    #                              event_code = c_uint32()
    #                              ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code), timeout_ms)
    #                              if ret == 0:
    #                                  if event_code.value != 0:
    #                                      print(f">>> Event detected: {event_code.value}")
    #                                      logging.info(f"Advantech event detected: {event_code.value}")
    #                                      self.status_changed.emit(f"Device event: {event_code.value} - Checking EtherCAT network...")
     
    #                                      # Mark disconnected → go to recovery
    #                                      self.is_connected = False
    #                                      event_enabled = False
     
    #                              else:
    #                                  # DevCheckEvent error -> mark disconnected
    #                                  err_code = ret & 0xFFFFFFFF
    #                                  print(f">>> Acm_DevCheckEvent error: 0x{err_code:X}")
    #                                  logging.error(f"Acm_DevCheckEvent error: 0x{err_code:X}")
    #                                  self.is_connected = False
    #                                  event_enabled = False
     
    #                      # ==================================
    #                      # Disconnected: try reopen
    #                      # ==================================
    #                      if not self.is_connected:
    #                          retry_count = 0
    #                          while not self.is_connected:
    #                              try:
    #                                  print(">>> Attempting device recovery...")
    #                                  reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle, 0)
    #                                  if reopen_ret == 0:
    #                                      print(">>> Device successfully reopened")
    #                                      logging.info("Device successfully reopened after disconnection.")
    #                                      self.status_changed.emit("Device successfully reopened after disconnection.")
    #                                      event_enabled = False  # re-enable events
     
    #                                      # Axis reopen
    #                                      try:
    #                                          if self.axis_handle:
    #                                              self.advmot.Acm_AxClose(byref(self.axis_handle))
    #                                          self.axis_handle = c_void_p()
    #                                          ax_ret = self.advmot.Acm_AxOpen(
    #                                              self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle)
    #                                          )
    #                                          if ax_ret == 0:
    #                                              print(">>> Axis handle reopened")
    #                                              logging.info("Axis handle reopened after recovery.")
    #                                              self.status_changed.emit("Axis handle reopened after recovery.")
    #                                              self.is_connected = True
    #                                          else:
    #                                              print(f"Axis reopen failed: 0x{ax_ret:X}")
    #                                              logging.error(f"Axis reopen failed: 0x{ax_ret:X}")
    #                                      except Exception as e:
    #                                          print(f"Axis reopen exception: {e}")
    #                                          logging.error(f"Axis reopen exception: {e}")
     
    #                                      # Servo ON recovery
    #                                      try:
    #                                          if self.get_state() != 4:
    #                                              self.servo_on(True)
    #                                              print(">>> Servo ON after recovery")
    #                                              logging.info("Servo ON after device recovery.")
    #                                              self.status_changed.emit("Servo ON after device recovery.")
    #                                      except Exception as e:
    #                                          print(f"Servo ON recovery failed: {e}")
    #                                          logging.error(f"Servo ON recovery failed: {e}")
     
    #                                      break  # successful recovery, exit retry loop
     
    #                                  else:
    #                                      err_code = reopen_ret & 0xFFFFFFFF
    #                                      print(f"Device reopen attempt failed: 0x{err_code:X}")
    #                                      logging.debug(f"Device reopen attempt failed: 0x{err_code:X}")
    #                                      retry_count += 1
     
    #                              except Exception as e:
    #                                  print(f"Device reopen exception: {e}")
    #                                  logging.error(f"Device reopen exception: {e}")
    #                                  retry_count += 1
     
    #                              time.sleep(2)  # wait before retry
     
    #                  # ==================================
    #                  # No device handle: try DevOpen retry
    #                  # ==================================
    #                  else:
    #                      event_enabled = False
    #                      retry_count = 0
    #                      while self.dev_handle :
    #                          try:
    #                              new_handle = c_void_p()
    #                              # Replace 0 with your device ID
    #                              ret = self.advmot.Acm_DevOpen(0, byref(self.dev_handle))
    #                              if ret == 0:
    #                                 #  self.dev_handle = new_handle
    #                                  self.is_connected = True
    #                                  print(">>> Device opened successfully")
    #                                  logging.info("Device opened successfully")
    #                                  break
    #                              else:
    #                                  err_code = ret & 0xFFFFFFFF
    #                                  print(f"DevOpen retry failed: 0x{err_code:X}")
    #                                  logging.debug(f"DevOpen retry failed: 0x{err_code:X}")
    #                                  retry_count += 1
    #                          except Exception as e:
    #                              print(f"DevOpen retry exception: {e}")
    #                              logging.error(f"DevOpen retry exception: {e}")
    #                              retry_count += 1
     
    #                          time.sleep(2)
     
    #                  time.sleep(1)
     
    #              except Exception as loop_err:
    #                  print(f"Loop error in _event_monitor: {loop_err}")
    #                  logging.debug(f"Loop error in _event_monitor: {loop_err}")
    #                  time.sleep(2)
     
    #      except Exception as outer_err:
    #          print(f"Thread crashed at startup: {outer_err}")
    #          logging.exception("Thread crashed at startup in _event_monitor")


# eevnt mo n 6 file //////////////////////////////////////////////////////


    def _event_monitor(self, timeout_ms=1000):
        # if  self.is_connected and self.is_servo_on and (self.current_state == 0 or self.current_state == 3):
        #   print(f"current state in event monitor===================/////======={self.current_state} ")
        # return
        
        """Monitor device events and auto-recover if EtherCAT network is reconnected."""
        try:
            print(">>> _event_monitor thread started")
            logging.info("_event_monitor thread started")
    
            event_enabled = False

            
    
            while True:
                try:
                    self.Ready_ON_addr = self.tag_manager.get_address_by_description('Ready ON', 30)
            
                    self.Ready_ON_value = self.tag_manager.get_value(self.Ready_ON_addr)
                    print(f"Ready on value =====================address {self.current_state}  /////////////// {self.Ready_ON_addr}===========[[    {self.Ready_ON_value}     ]]")
                    # ============================
                    # Device handle exists
                    # ============================


                    #    self.servo_on(True)

                    if self.dev_handle or self.current_state == 11:

                        # ============================
                        # Case 1: Connected -> monitor events
                        # ============================
                        if self.is_connected:
                            if not event_enabled:
                                try:
                                    ret = self.advmot.Acm_DevEnableEvent(self.dev_handle, 0xFFFFFFFF)
                                    if ret == 0:
                                        event_enabled = True
                                        print(">>> Device events enabled")
                                        logging.info("Device events enabled")
                                    else:
                                        err_code = ret & 0xFFFFFFFF
                                        print(f"Acm_DevEnableEvent failed: 0x{err_code:X}")
                                        logging.warning(f"Acm_DevEnableEvent failed: 0x{err_code:X}")
                                        event_enabled = False
                                except Exception as e:
                                    print(f"EnableEvent exception: {e}")
                                    logging.debug(f"EnableEvent exception: {e}")
                                    event_enabled = False
    
                            if event_enabled:
                                # pass
                                event_code = c_uint32()
                                ret = self.advmot.Acm_DevCheckEvent(self.dev_handle, byref(event_code), timeout_ms)
                                if ret == 0:
                                    if event_code.value != 0:
                                        print(f">>> Event detected: {event_code.value}")
                                        logging.info(f"Advantech event detected: {event_code.value}")
                                        self.status_changed.emit(
                                            f"Device event: {event_code.value} - Checking EtherCAT network..."
                                        )
                                        # Device is considered disconnected after event
                                        self.is_connected = False
                                        self.last_connected = False
                                        event_enabled = False
                                        self.reconnect_dev = True
                                        self.wait_for_connect = False
                                #         self.mes_marking_servo_recon_signal.emit(True)
                                #         self.mes_marking_servo_recon_var = True
                                else:
                                    err_code = ret & 0xFFFFFFFF
                                    print(f">>> Acm_DevCheckEvent error: 0x{err_code:X}")
                                    logging.error(f"Acm_DevCheckEvent error: 0x{err_code:X}")
                                    self.is_connected = False
                                    self.last_connected = False
                                    event_enabled = False
    
                        # ============================
                        # Case 2: Disconnected -> try reopen
                        # ============================
                        print(f"all values of servvo =====enable_event== {event_enabled} =wait_for_connect = {self.wait_for_connect} self.reconnect_dev ={self.reconnect_dev } = self.is_connected ={self.is_connected} self.Servo_reconnecting_occured={self.servo_reconnecting_occured}== servo on== {self.is_servo_on}")
                        # if ( self.reconnect_dev or not self.is_connected  or (self.is_connected and self. is_servo_on and (self.current_state == 0 or self.current_state == 11))) and self.Ready_ON_value and ( not self.is_connected and not self. is_servo_on and (self.current_state == 3 or self.current_state == 11)) :
                        #   if self.wait_for_connect == False: # while ( not self.is_connected and  self.dev_handle) or  (self.is_connected and not self.is_servo_on and self.current_state == 3)  :
                            # while  self.dev_handle or not self. is_servo_on or  not self.is_connected  or self.reconnect_dev:
                        # if  self.Ready_ON_value and self.reconnect_dev and not self.is_connected and not is_servo_on:
                        while self.Ready_ON_value  and ( self.reconnect_dev or self.current_state == 11 or ((self.current_state == 0 or self.current_state == 3 )and self.is_servo_on and self.is_connected ) ):
                        # while self.current_state == 11:
                              try:
                                 if self.wait_for_connect == False:
                                    self.wait_for_connect = True
                                    # self.reconnect_dev = False
                                    self.servo_reconnecting_occured = True
                                    # self.mes_marking_servo_recon_var = True
                                    # self.mes_marking_servo_recon_signal.emit(True)
                                    print(">>> Attempting device recovery...")
                                    reopen_ret = self.advmot.Acm_DevReOpen(self.dev_handle)
                                    if reopen_ret == 0:
                                        print(">>> Device successfully reopened")
                                        logging.info("Device successfully reopened after disconnection.")
                                        self.status_changed.emit("Device successfully reopened after disconnection.")
                                        event_enabled = False  # must re-enable
                                        # Emit signal to trigger reconnection from main thread (not background thread)
                                        self.reconnection_required.emit()
                                        # QTimer.singleShot(3000, self._attempt_device_con_after_connect)
                                        # QTimer.singleShot(15000, self._attempt_servo_on_after_connect)
                                        # QTimer.singleShot(3000, self._attempt_device_con_after_connect_when_reopen)
                                        # QTimer.singleShot(7000, self._attempt_servo_on_after_connect)
                                        self.reconnect_dev = False
                                        # # Axis reopen
                                        # try:
                                        #     if self.axis_handle:
                                        #         self.advmot.Acm_AxClose(byref(self.axis_handle))
                                        #     self.axis_handle = c_void_p()
                                        #     ax_ret = self.advmot.Acm_AxOpen(
                                        #         self.dev_handle, c_uint16(self.axis_index), byref(self.axis_handle)
                                        #     )
                                        #     if ax_ret == 0:
                                        #         print(">>> Axis handle reopened")
                                        #         logging.info("Axis handle reopened after recovery.")
                                        #         self.status_changed.emit("Axis handle reopened after recovery.")
                                        #         self.is_connected = True
                                        #     else:
                                        #         print(f"Axis reopen failed: 0x{ax_ret:X}")
                                        #         logging.error(f"Axis reopen failed: 0x{ax_ret:X}")
                                        # except Exception as e:
                                        #     print(f"Axis reopen exception: {e}")
                                        #     logging.error(f"Axis reopen exception: {e}")
    
                                        # # Servo ON recovery
                                        # try:
                                        #     if self.get_state() != 4:
                                        #         self.servo_on(True)
                                        #         print(">>> Servo ON after recovery")
                                        #         logging.info("Servo ON after device recovery.")
                                        #         self.status_changed.emit("Servo ON after device recovery.")
                                        # except Exception as e:
                                        #     print(f"Servo ON recovery failed: {e}")
                                        #     logging.error(f"Servo ON recovery failed: {e}")
    
                                    else:
                                        err_code = reopen_ret & 0xFFFFFFFF
                                        # if err_code == 2147483653:
                                        # Emit signal to trigger reconnection from main thread (not background thread)
                                        self.reconnection_required.emit()
                                        self.reconnect_dev = False
                                        # QTimer.singleShot(3000, self._attempt_device_con_after_connect)
                                        # QTimer.singleShot(7000, self._attempt_servo_on_after_connect)
                                            
                                        print(f"Device reopen attempt failed: {err_code} and handle ={self.dev_handle}")
                                        logging.debug(f"Device reopen attempt failed: 0x{err_code:X}")
                                        time.sleep(2)
    
                              except Exception as e:
                                    print(f"Device reopen exception: {e}")
                                    logging.error(f"Device reopen exception: {e}")
                                    time.sleep(2)
    
                    # ============================
                    # No device handle -> try DevOpen
                    # ============================
                    elif self.Ready_ON_value and self.reconnect_dev:
                    #   if self.wait_for_connect == False: 
                        event_enabled = False
                        self.wait_for_connect == True
                        while self.dev_handle is None and self.reconnect_dev and  self.Ready_ON_value :
                            try:
                                # self.reconnect_dev = False
                            #     self.__init__(0,0)
                            #     QTimer.singleShot(3000, self._attempt_device_con_after_connect)
                            #     QTimer.singleShot(15000, self._attempt_servo_on_after_connect)
                                new_handle = c_void_p()
                                # Replace 0 with your device ID if needed
                                ret = self.advmot.Acm_DevOpen(0, byref(new_handle))
                                self.connect()
                                # self._safe_call(self.advmot.Acm_DevOpen, c_uint32(self.device_num), byref(self.dev_handle))
                                if ret == 0:
                                    self.dev_handle = new_handle
                                    self.is_connected = True
                                    print(">>> Device opened successfully")
                                    logging.info("Device opened successfully")
                                    break
                                else:
                                    err_code = ret & 0xFFFFFFFF
                                    print(f"DevOpen retry failed: 0x{err_code:X}")
                                    logging.debug(f"DevOpen retry failed: 0x{err_code:X}")
                                    time.sleep(2)
                            except Exception as e:
                                print(f"DevOpen retry exception: {e}")
                                logging.error(f"DevOpen retry exception: {e}")
                                time.sleep(2)
    
                    time.sleep(1)
    
                except Exception as loop_err:
                    print(f"Loop error in _event_monitor//////////////////////////////////////////////: {loop_err}")
                    logging.debug(f"Loop error in _event_monitor: {loop_err}")
                    time.sleep(2)
    
        except Exception as outer_err:
            print(f"Thread crashed at startup: {outer_err}")
            logging.exception("Thread crashed at startup in _event_monitor")

    def _attempt_servo_on_after_connect(self):
        """Best-effort servo ON after connection; show message if already ON."""
        try:

            # QMessageBox.information(self.parent(), "Servo on ", "Auto-servo on ") 
            if self.is_connected != self.last_connected :
                self.last_connected = True
                if not self.is_servo_on:
                   if self.is_connected : 
                     self.servo_on(True)
                    #  self.reconnect_dev = False
            # self._reset_error_auto()
            # if self.get_state() == 3:
            #     self.reset_error()
            if self.is_connected and self.current_state == 3 and self.is_servo_on:
                    self.reset_error()

                #  QTimer.singleShot(1000, self._reset_error_auto) 
            # self.log_message("Auto servo ON executed")
            # QMessageBox.information(self, "Connection Status", "Auto servo ON executed") 
        except Exception as e:
            logging.debug(f"Auto servo ON failed: {e}")

    def _reset_error_auto(self):
         self.reset_error()

    def _attempt_device_con_after_connect(self):

            success = self.connect() 
            # self.reconnect_dev = False
          
            # if success:
                 # self.log_message("Auto-connected to servo device")
                 # QMessageBox.information(self.parent(), "Connection Status", "Auto-connected to servo device")  
            # QTimer.singleShot(5000, self._attempt_servo_on_after_connect)


    def _attempt_device_con_after_connect_when_reopen(self):

            success = self.connect()   
            # reconnect_dev = False  

            # if success:
                 # self.log_message("Auto-connected to servo device")
                 # QMessageBox.information(self.parent(), "Connection Status", "Auto-connected to servo device")  
            # QTimer.singleShot(5000, self._attempt_servo_on_after_connect)                
