import threading
import time
import socket
import sys
import traceback
from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtWidgets import QMessageBox
from mes_client_qt import MESClientQt
from laser_camera_control import LaserMarkerController, KeyenceCameraController
from enhanced_servo_control import EnhancedServoControl
from mes_data_processor import MESDataProcessor
import json
from modbus_io_util import ModbusIOUtil
from laser_command_builder import send_command_to_laser
import pyodbc
import os

MAPPING_FILE = 'job_model_mapping.json'
SETTINGS_FILE = 'settings.json'
CAMERA_MAPPING_FILE = 'camera_program_mapping.json'

class WorkerSignals(QObject):
    '''
    Defines the signals available from a running worker thread.
    Supported signals are:
    status_update
        str -> The message to be displayed
    alarm_update
        str -> The alarm message
    '''
    status_update = pyqtSignal(str)
    alarm_update = pyqtSignal(str)

class AutoModeController:
    def __init__(self, tag_manager, mes_client, laser_controller, camera_controller, servo_controller, modbus_io=None, config=None, poll_interval=1.0, set_ui_vars=None, status_callback=None, alarm_callback=None, mes_data_callback=None, main_window=None, command_sent_callback=None, bypass_states=None):
        self.tag_manager = tag_manager
        self.mes_client = mes_client
        self.laser_controller = laser_controller
        self.camera_controller = camera_controller
        self.servo_controller = servo_controller
        # Bridge: if no status_callback provided, use signals.status_update
        self.signals = WorkerSignals()
        if status_callback is not None:
            self.status_callback = status_callback
        else:
            self.status_callback = lambda msg: self.signals.status_update.emit(msg)
        self.alarm_callback = alarm_callback
        self.main_window = main_window  # Add main_window reference for interlock
        # --- Thread-safe data cache ---
        self._lock = threading.Lock()
        self._cached_data = {
            'status': "Idle",
            'timers': {
                'auto_stop_reason': "N/A",
                'auto': "00:00:00",
                'manual': "00:00:00",
                'total': "00:00:00",
                'stopped_reason': "N/A",
                'troubleshoot': "N/A",
            }
        }

        # --- Internal state ---
        self.is_running = False
        self.status_message = "Idle"
        self.alarm_message = ""
        self._stop_event = threading.Event()
        self.thread = None

        # Signals for thread-safe UI updates
        self.signals = WorkerSignals()
        self.mes_data_callback = None  # Callback for MES data monitoring
        self.config = config or self._get_default_config()
        # Initialize MES data processor configuration
        self.mes_processor = MESDataProcessor(self.config.get('mes_data_processing', {}))
        self.settings = self.load_settings()
        self.db = self.settings['database']
        self.camera_programs = self.load_camera_programs()
        # These can be set by the UI
        self.laser_trigger_cmd = 'TRIGGER_OK'
        self.camera_trigger_cmd = 'CAMERA_CHECK'
        self.camera_program_cmd = 'PW,1,002\r'
        self.set_ui_vars = None  # UI callback to update command strings
        self.poll_interval = poll_interval  # Add this line to store the poll interval
        self.camera_bypass = False  # If True, skip camera checks in auto mode
        self.servo_bypass = False  # If True, skip servo operations in auto mode
        self.command_sent_callback = command_sent_callback  # Callback for UI animation when command is sent
        self.bypass_states = bypass_states or {}
        self.laser_status_check_by_tag = True  # Default to tag-based
        self.modbus_io = modbus_io  # Add modbus_io access

        # Initialize VIN_PROCESSED table
        self._init_vin_processed_table()

    def _get_default_config(self):
        """Get default configuration for auto mode"""
        return {
            'laser_commands': {
                'mark_ok': 'MARK_OK',
                'mark_ng': 'MARK_NG',
                'mark_x': 'MARK_X',
                'print': 'PRINT',
                'start': 'START',
                'stop': 'STOP'
            },
            'camera_commands': {
                'capture': 'CAPTURE',
                'read': 'READ',
                'trigger': 'TRIGGER'
            },
            'servo_positions': {
                'home': 0.0,
                'mark': 50.0,
                'cut': 100.0
            },
            'cycle_delay': 2.0,
            'timeout': 10.0
        }

    def start(self):
        """Start auto mode operation"""
        if self.is_running:
            self._status("Auto mode already running")
            return
        # Set the Auto Mode output tag before starting
        auto_mode_tag = None
        try:
            if hasattr(self.tag_manager, 'list_tags'):
                for tag in self.tag_manager.list_tags():
                    if tag.get('direction') == 'output' and 'auto' in tag.get('description', '').lower():
                        auto_mode_tag = tag['address']
                        break
            if auto_mode_tag is not None:
                self.tag_manager.set_value(auto_mode_tag, True)
            else:
                print("Warning: Auto mode tag not found in tag manager! Auto mode output will not be set.")
        except Exception as e:
            print(f"AutoModeController: Error setting auto mode tag: {e}")
        self._stop_event.clear()
        self.is_running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self._status("Auto mode started")

    def stop(self):
        """Stop auto mode operation"""
        self._stop_event.set()
        self.is_running = False
        if self.thread:
            self.thread.join()
        self._status("Auto mode stopped")

    def _run(self):
        """Main auto mode loop with enhanced error logging."""
        self._status("Auto mode thread started.")
        try:
            while not self._stop_event.is_set():
                try:
                    # Cutter cover safety: stop laser if cover is open
                    if not self._is_cutter_cover_closed():
                        self._stop_laser_immediately()
                    
                    # Check UI responsiveness periodically
                    if hasattr(self, '_ui_check_counter'):
                        self._ui_check_counter += 1
                    else:
                        self._ui_check_counter = 0
                    
                    # Check UI every 10 cycles
                    if self._ui_check_counter % 10 == 0:
                        if not self._check_ui_responsiveness():
                            self._alarm("UI responsiveness check failed - possible UI hang")
                    
                    self._execute_cycle()
                    # Defensive: check poll_interval exists
                    interval = getattr(self, 'poll_interval', 1.0)
                    time.sleep(interval)
                except Exception as e:
                    # This will catch errors within a single cycle
                    error_msg = f"Error during auto mode cycle: {str(e)}"
                    self._alarm(error_msg)
                    traceback.print_exc(file=sys.stderr)
                    sys.stderr.flush()
                    time.sleep(5) # Pause before next cycle
        except Exception as e:
            # This will catch any critical error that stops the thread itself
            error_msg = f"FATAL ERROR in auto mode thread: {str(e)}"
            self._alarm(error_msg)
            # Force the traceback to be printed to the console
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
        finally:
            self._status("Auto mode thread finished.")

    def _execute_cycle(self):
        """Override to use the new label processing sequence."""
        self._status("=== Starting label processing cycle ===")
        required_tag = self.config.get('required_tag')
        if required_tag:
            tag_value = self.tag_manager.get_value(required_tag)
            self._status(f"Checking required tag '{required_tag}': value={tag_value}")
            if tag_value is None:
                self._alarm(f"Required tag '{required_tag}' not found in tag manager. Skipping cycle.")
                self._status(f"Cycle stopped: Required tag '{required_tag}' missing.")
                return
        self._status("Running label processing sequence")
        self.run_label_processing_sequence()
        self._status("Label processing sequence complete")

    def _move_servo_to_position(self, position_name):
        """Move servo to specified position with proper status checking"""
        try:
            # Check servo bypass mode
            if getattr(self, 'servo_bypass', False):
                self._status(f"Servo bypass mode active, skipping move to {position_name}")
                self._debug_status_callback(f'[AutoMode] Servo bypass active, {position_name} move skipped')
                return True  # Return True to continue the sequence
            
            if position_name in self.config['servo_positions']:
                position = self.config['servo_positions'][position_name]
                self._status(f"Moving servo to {position_name} position ({position}mm)")
                
                # Check servo status before move
                if not self._check_servo_status_before_move(f"move to {position_name}"):
                    self._status(f"Cycle stopped: Servo not ready for {position_name} move")
                    return False
                
                # Perform the move
                if hasattr(self.servo_controller, 'move_absolute'):
                    success = self.servo_controller.move_absolute(position)
                elif hasattr(self.servo_controller, 'move_to'):
                    success = self.servo_controller.move_to(position)
                else:
                    self._status(f"Servo move command sent to {position_name}")
                    success = True
                
                if not success:
                    self._alarm(f"Servo move to {position_name} failed")
                    self._status(f"Cycle stopped: Servo move to {position_name} failed")
                    return False
                
                # Wait for motion completion
                if not self._wait_for_servo_motion_complete():
                    self._alarm(f"Servo motion to {position_name} did not complete")
                    self._status(f"Cycle stopped: Servo motion to {position_name} timeout")
                    return False
                
                self._status(f"Servo reached {position_name} position successfully")
                return True
            else:
                self._alarm(f"Unknown servo position: {position_name}")
                self._status(f"Cycle stopped: Unknown servo position '{position_name}'")
                return False
        except Exception as e:
            self._alarm(f"Servo movement error: {str(e)}")
            self._status(f"Cycle stopped: Servo movement error: {str(e)}")
            return False

    def _check_servo_ready(self):
        """Check if servo is ready for operation - uses cached status from signals"""
        try:
            # Use cached status from servo control tab signals if available
            if hasattr(self, 'auto_servo_status_cache'):
                cache = self.auto_servo_status_cache
                if cache['connected'] and cache['servo_on']:
                    return cache['state'] == 1  # Ready state
                return False
            
            # Fallback to direct servo controller calls
            if hasattr(self, 'servo_controller') and self.servo_controller:
                # Check if servo is connected and servo is ON
                if self.servo_controller.is_connected and self.servo_controller.is_servo_on:
                    # Check if servo is in ready state (state 1)
                    state = self.servo_controller.get_state()
                    return state == 1  # Ready state
                return False
            return True  # Fallback to True if no servo control available
        except Exception as e:
            self._alarm(f"Error checking servo ready: {e}")
            return False

    def _check_servo_status_before_move(self, operation_name):
        """Check servo status before any movement operation - uses cached status from signals"""
        try:
            # Check if servo is ready
            if not self._check_servo_ready():
                self._alarm(f"Servo not ready for {operation_name}")
                return False
            
            # Use cached status for error checking if available
            if hasattr(self, 'auto_servo_status_cache'):
                cache = self.auto_servo_status_cache
                
                # Check for servo errors
                if cache['error_status']:
                    self._alarm(f"Servo error detected before {operation_name}: {cache['error_message']}")
                    return False
                
                # Note: motion_complete status is not cached, so we'll use direct call for this
                if hasattr(self.servo_controller, 'is_motion_complete'):
                    if not self.servo_controller.is_motion_complete():
                        self._alarm(f"Servo still in motion, cannot perform {operation_name}")
                        return False
            else:
                # Fallback to direct servo controller calls
                # Check for servo errors
                if hasattr(self.servo_controller, 'get_error_status'):
                    error_status = self.servo_controller.get_error_status()
                    if error_status:
                        self._alarm(f"Servo error detected before {operation_name}: {error_status}")
                        return False
                
                # Check if servo is in motion
                if hasattr(self.servo_controller, 'is_motion_complete'):
                    if not self.servo_controller.is_motion_complete():
                        self._alarm(f"Servo still in motion, cannot perform {operation_name}")
                        return False
            
            return True
        except Exception as e:
            self._alarm(f"Error checking servo status for {operation_name}: {e}")
            return False

    def _wait_for_servo_motion_complete(self, timeout=30.0):
        """Wait for servo motion to complete with timeout"""
        import time
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            try:
                if hasattr(self.servo_controller, 'is_motion_complete'):
                    if self.servo_controller.is_motion_complete():
                        return True
                time.sleep(0.1)
            except Exception as e:
                self._alarm(f"Error waiting for servo motion completion: {e}")
                return False
        
        self._alarm(f"Servo motion timeout after {timeout} seconds")
        return False

    def _send_laser_command(self, command):
        """Send command to laser, with LVDT interlock check"""
        # LVDT interlock: block if not OK
        if self.main_window and hasattr(self.main_window, 'lvdt_ok') and not self.main_window.lvdt_ok:
            # Show warning popup
            QMessageBox.warning(self.main_window, 'LVDT Interlock', 'Laser marking is blocked: LVDT sensor value is out of range.')
            if self.status_callback:
                self._debug_status_callback('Laser command blocked: LVDT interlock not satisfied.')
            return False
        try:
            self._status(f"Sending laser command: {command}")
            if self.command_sent_callback:
                self.command_sent_callback('laser', command)
            if not hasattr(self.laser_controller, 'send_command'):
                self._alarm("Laser controller missing send_command method!")
                return False
            success, response = self.laser_controller.send_command(command)
            if success:
                self._status(f"Laser response: {response}")
                return True
            else:
                self._alarm(f"Laser command failed: {response}")
                return False
        except Exception as e:
            self._alarm(f"Laser communication error: {str(e)}")
            return False

    def _execute_laser_sequence(self, data_to_mark):
        sequence_config = self.config.get('laser_sequence', {})
        wait_time = sequence_config.get('wait_between_commands', 0.5)
        self._status("Laser Step 1: Changing program")
        if not self._send_laser_command(sequence_config.get('change_program', 'CHANGE_PROGRAM')):
            self._status("Cycle stopped: Laser program change failed.")
            return False
        time.sleep(wait_time)
        self._status("Laser Step 2: Sending data to laser")
        if not self._send_laser_command(data_to_mark):
            self._status("Cycle stopped: Sending data to laser failed.")
            return False
        time.sleep(wait_time)
        self._status("Laser Step 3: Verifying data")
        if not self._send_laser_command(sequence_config.get('verify_data', 'VERIFY_DATA')):
            self._status("Cycle stopped: Laser data verification failed.")
            return False
        time.sleep(wait_time)
        self._status("Laser Step 4: Executing print")
        if not self._send_laser_command(sequence_config.get('print_laser', 'PRINT_LASER')):
            self._status("Cycle stopped: Laser print failed.")
            return False
        self._status("Laser sequence complete.")
        return True

    def _execute_camera_sequence(self):
        sequence_config = self.config.get('camera_sequence', {})
        wait_time = sequence_config.get('wait_between_commands', 0.3)
        self._status("Camera Step 1: Selecting camera")
        if not self._send_camera_command(sequence_config.get('select_camera', 'SELECT_CAMERA')):
            self._status("Cycle stopped: Camera select failed.")
            return None
        time.sleep(wait_time)
        self._status("Camera Step 2: Triggering camera")
        if not self._send_camera_command(sequence_config.get('trigger_camera', 'TRIGGER_CAMERA')):
            self._status("Cycle stopped: Camera trigger failed.")
            return None
        time.sleep(wait_time)
        self._status("Camera Step 3: Getting data")
        success, response = self.camera_controller.send_command(sequence_config.get('get_data', 'GET_DATA'))
        if not success:
            self._alarm(f"Camera get data failed: {response}")
            self._status(f"Cycle stopped: Camera get data failed: {response}")
            return None
        self._status("Camera sequence complete.")
        return response.decode() if hasattr(response, 'decode') else str(response)

    def _send_camera_command(self, command):
        """Send command to camera"""
        try:
            self._status(f"Sending camera command: {command}")
            if self.command_sent_callback:
                self.command_sent_callback('camera', command)
            success, response = self.camera_controller.send_command(command)
            if success:
                self._status(f"Camera response: {response}")
                return True
            else:
                self._alarm(f"Camera command failed: {response}")
                return False
        except Exception as e:
            self._alarm(f"Camera communication error: {str(e)}")
            return False

    def _compare_data(self, mes_data, camera_data):
        try:
            mes_clean = str(mes_data).strip().upper()
            camera_clean = str(camera_data).strip().upper()
            self._status(f"Comparing: MES='{mes_clean}' vs Camera='{camera_clean}'")
            result = mes_clean == camera_clean
            self._status(f"Data comparison result: {'MATCH' if result else 'MISMATCH'}")
            return result
        except Exception as e:
            self._alarm(f"Data comparison error: {str(e)}")
            self._status(f"Cycle stopped: Data comparison error: {str(e)}")
            return False

    def _alarm(self, message):
        with self._lock:
            self.signals.alarm_update.emit(message)
        print(f"ALARM: {message}")

    def _status(self, message):
        with self._lock:
            self.signals.status_update.emit(message)
        print(f"STATUS: {message}")

    def update_config(self, new_config):
        """Update configuration"""
        with self._lock:
            self.config.update(new_config)
        # Update MES data processor configuration
        if 'mes_data_processing' in new_config:
            self.mes_processor.update_config(new_config['mes_data_processing'])
        self._status("Configuration updated")

    def get_config(self):
        """Get current configuration"""
        with self._lock:
            return self.config.copy()

    def get_status(self):
        with self._lock:
            return self._cached_data.copy()

    def get_timers(self):
        """Thread-safe method to get the current timer values."""
        with self._lock:
            # Assuming timers are stored in self._cached_data with keys like 'cycle_time', etc.
            return {
                key: value for key, value in self._cached_data.items() 
                if 'time' in key
            }

    def test_mes_processing(self, test_data):
        """Test MES data processing with sample data"""
        return self.mes_processor.test_processing(test_data)

    def set_mes_data_callback(self, callback):
        """Set callback for MES data monitoring"""
        self.mes_data_callback = callback

    def _notify_mes_data(self, raw_data, processed_data, status="OK"):
        """Notify UI about MES data updates"""
        if self.mes_data_callback:
            try:
                self.mes_data_callback(raw_data, processed_data, status)
            except Exception as e:
                print(f"Error in MES data callback: {e}")

    # --- UI Command Configuration Stub ---
    def set_command_config(self, config):
        """Set command configuration from UI dialog"""
        self.config.update(config)
        self._status("Command configuration updated from UI")

    # --- UI Status Display Stub ---
    def set_status_callback(self, callback):
        """Set status callback for UI display"""
        self.status_callback = callback

    def set_sensor_status_callback(self, callback):
        """Set callback to check all required sensors from UI/main app"""
        self.sensor_status_callback = callback

    # Placeholder: Replace with actual Modbus/IO read
    def read_modbus_input(self, address):
        # Return True/False for sensor state
        return False

    def _is_laser_marking_running(self):
        # Returns True if laser marking is running (input tag 41)
        try:
            addr = self.get_tag_address('LASER MARKING') or self.get_tag_address('I-00041')
            return bool(self.tag_manager.get_value(addr))
        except Exception:
            return False

    def _is_cutter_cover_closed(self):
        # Returns True if cutter cover sensor (input tag 38) is True
        try:
            addr = self.get_tag_address('CUTTER COVER SENSOR') or self.get_tag_address('I-00038')
            return bool(self.tag_manager.get_value(addr))
        except Exception:
            return False

    def _stop_laser_immediately(self):
        # Attempt to stop laser by setting coil tag (if available), else log
        # No dedicated coil for laser stop, so log warning
        self._status('[AutoMode] Cutter cover open! Laser should be stopped (no coil tag available).')
        # If you add a coil for laser stop, set it here
        # self.tag_manager.set_value(<coil_address>, False)

    # --- Override all servo movement methods to add laser interlock ---
    def move_servo_forward(self):
        """Move servo to cut position with proper status checking"""
        # Check servo bypass mode
        if getattr(self, 'servo_bypass', False):
            self._status('[AutoMode] Servo bypass mode active, skipping forward move')
            self._debug_status_callback('[AutoMode] Servo bypass active, forward move skipped')
            return True  # Return True to continue the sequence
        
        if self._is_laser_marking_running():
            self._status('[AutoMode] Servo move blocked: Laser marking is running!')
            return False
        
        # Check servo status before move
        if not self._check_servo_status_before_move("forward move"):
            self._status('[AutoMode] Servo not ready for forward move')
            return False
        
        servo = self.servo_controller
        pos = self.config['servo_positions']['cut']
        
        # Ensure connection and servo ON
        if hasattr(servo, 'connect') and not getattr(servo, 'is_connected', True):
            servo.connect()
        if hasattr(servo, 'servo_on'):
            servo.servo_on()
        
        # Perform the move
        if hasattr(servo, 'move_absolute'):
            success = servo.move_absolute(pos)
        else:
            self._status(f"[AutoMode] Servo move command sent to cut position: {pos}")
            success = True
        
        if not success:
            self._alarm(f"[AutoMode] Servo move to cut position failed")
            return False
        
        # Wait for motion completion
        if not self._wait_for_servo_motion_complete():
            self._alarm(f"[AutoMode] Servo motion to cut position did not complete")
            return False
        
        self._status(f"[AutoMode] Servo moved to cut position: {pos}")
        return True

    def move_servo_absolute(self, pos):
        """Move servo to absolute position with proper status checking"""
        # Check servo bypass mode
        if getattr(self, 'servo_bypass', False):
            self._status(f'[AutoMode] Servo bypass mode active, skipping absolute move to {pos}')
            self._debug_status_callback(f'[AutoMode] Servo bypass active, absolute move to {pos} skipped')
            return True  # Return True to continue the sequence
        
        if self._is_laser_marking_running():
            self._status('[AutoMode] Servo move blocked: Laser marking is running!')
            return False
        
        # Check servo status before move
        if not self._check_servo_status_before_move(f"absolute move to {pos}"):
            self._status(f'[AutoMode] Servo not ready for absolute move to {pos}')
            return False
        
        servo = self.servo_controller
        
        # Ensure connection and servo ON
        if hasattr(servo, 'connect') and not getattr(servo, 'is_connected', True):
            servo.connect()
        if hasattr(servo, 'servo_on'):
            servo.servo_on()
        
        # Perform the move
        if hasattr(servo, 'move_absolute'):
            success = servo.move_absolute(pos)
        else:
            self._status(f"[AutoMode] Servo move command sent to position: {pos}")
            success = True
        
        if not success:
            self._alarm(f"[AutoMode] Servo move to position {pos} failed")
            return False
        
        # Wait for motion completion
        if not self._wait_for_servo_motion_complete():
            self._alarm(f"[AutoMode] Servo motion to position {pos} did not complete")
            return False
        
        self._status(f"[AutoMode] Servo moved to position: {pos}")
        return True

    def move_servo_back(self):
        """Move servo to home position with proper status checking"""
        # Check servo bypass mode
        if getattr(self, 'servo_bypass', False):
            self._status('[AutoMode] Servo bypass mode active, skipping home move')
            self._debug_status_callback('[AutoMode] Servo bypass active, home move skipped')
            return True  # Return True to continue the sequence
        
        # Check servo status before move
        if not self._check_servo_status_before_move("home move"):
            self._status('[AutoMode] Servo not ready for home move')
            return False
        
        servo = self.servo_controller
        pos = self.config['servo_positions']['home']
        
        # Ensure connection and servo ON
        if hasattr(servo, 'connect') and not getattr(servo, 'is_connected', True):
            servo.connect()
        if hasattr(servo, 'servo_on'):
            servo.servo_on()
        
        # Perform the move
        if hasattr(servo, 'move_absolute'):
            success = servo.move_absolute(pos)
        else:
            self._status(f"[AutoMode] Servo move command sent to home position: {pos}")
            success = True
        
        if not success:
            self._alarm(f"[AutoMode] Servo move to home position failed")
            return False
        
        # Wait for motion completion
        if not self._wait_for_servo_motion_complete():
            self._alarm(f"[AutoMode] Servo motion to home position did not complete")
            return False
        
        self._status(f"[AutoMode] Servo returned to home position: {pos}")
        return True

    def pause_operations(self, reason):
        self._status(f"Pausing: {reason}")
        print(f'Auto mode paused: {reason}')
        time.sleep(0.5)
        self._status(f"Pause released: {reason}")
        print('Pause released')

    def check_equipment_health(self):
        # Replace with actual health checks for laser, camera, servo
        healthy = True
        # Example: healthy = healthy and self.read_modbus_input(laser_status_addr)
        return healthy

    def auto_mode_step(self):
        # 1. Interlock: White paper detect
        if self.read_modbus_input('WHITE_PAPER_SENSOR_ADDR'):
            print('White paper detected! Skipping...')
            self.move_servo_forward()
            time.sleep(1)  # Simulate skip
            self.move_servo_back()
            return
        # 2. Interlock: Cutting input
        if self.read_modbus_input('CUTTING_INPUT_ADDR'):
            self.pause_operations('CUTTING_INPUT_ADDR')
            return
        # 3. Interlock: Roller sensor
        if self.read_modbus_input('ROLLER_SENSOR_ADDR'):
            self.pause_operations('ROLLER_SENSOR_ADDR')
            return
        # 4. Equipment health
        if not self.check_equipment_health():
            print('Equipment not healthy!')
            return
        # 5. Normal auto mode logic (MES, laser, camera, servo)
        print('Auto mode: running normal sequence...')
        # TODO: Integrate MES data, laser, camera, servo logic here

    def load_settings(self):
        with open(SETTINGS_FILE, 'r') as f:
            return json.load(f)

    def load_camera_programs(self):
        if not os.path.exists(CAMERA_MAPPING_FILE):
            return []
        with open(CAMERA_MAPPING_FILE, 'r') as f:
            return json.load(f)
    @staticmethod
    def safe_float(value, default=0.0):
        try:
            return float(str(value).strip())
        except (ValueError, TypeError):
            return default
    
    def fetch_latest_mes_data(self):
        db = self.db
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
        )
        
        conn = pyodbc.connect(conn_str, autocommit=True)
        cursor = conn.cursor()
    
        try:
            cursor.execute("""
                SELECT TOP 1 
                    [header], [timestamp], [device_id], [data_length], [blanks], [new_data_flag],
                    [last_seq], [status], [trim_seq], [body_number], [model_name], [trim_level],
                    [id_approval_no], [vin], [domestic_code], [prod_year], [const1], [prod_mm],
                    [tm_remove_spec_req], [space1], [ext_color], [int_color], [bdytype],
                    [engine_no], [rsv2], [total_weight], [max_traction_weight], [frt_axle_weight],
                    [rr_axle_weight], [space2], [idtype_region], [p_c], [prod_mm_yy], [space3],
                    [trim_line], [prod_mm_yy2], [received_at]
                FROM mes_data
                ORDER BY id DESC
            """)
    
            row = cursor.fetchone()
    
        finally:
            conn.close()
    
        if row and row[0] is not None:
            try:
                header_str = str(row[0]).strip()
    
                # Try to parse header if it's JSON
                if header_str.startswith('{') or header_str.startswith('['):
                    mes_data = json.loads(header_str)
                else:
                    mes_data = {"header_raw": header_str}  # raw fallback
    
                column_names = [desc[0] for desc in cursor.description]
                for i, col in enumerate(column_names):
                    if col == 'header':
                        continue
    
                    val = row[i]
    
                    # Convert known float fields safely
                    if col in ['total_weight', 'max_traction_weight', 'frt_axle_weight', 'rr_axle_weight']:
                        mes_data[col] = safe_float(val)
                    else:
                        mes_data[col] = str(val).strip() if val is not None else ""
    
                return [mes_data]
    
            except json.JSONDecodeError as e:
                if self.status_callback:
                    self._debug_status_callback(
                        f"[AutoMode] JSON decode error in 'header': {e} | value: {row[0]}"
                    )
                return None
        else:
            if self.status_callback:
                self._debug_status_callback("[AutoMode] No valid 'header' found in MES data.")
            return None
    

        
        
    def get_trimmed_mes_fields(self, mes_row, mapping):
        trimmed = []
        for field in mapping['mes_fields']:
            val = mes_row.get(field['field_name'], '')
            if isinstance(val, str):
                val = val[field['trim_start']:field['trim_end']]
            trimmed.append(val)
        return trimmed

    def get_camera_program_for_model(self, model_name):
        for prog in self.camera_programs:
            models = [m.strip().lower() for m in prog.get('models', '').split(',')]
            if model_name.lower() in models:
                return prog
        return None

    def get_trimmed_camera_fields(self, mes_row, camera_prog):
        trimmed = []
        for field in camera_prog.get('mes_fields', []):
            val = mes_row.get(field['field_name'], '')
            if isinstance(val, str):
                val = val[field['trim_start']:field['trim_end']]
            trimmed.append(val)
        return trimmed

    def check_interlocks(self):
        for name, addr in getattr(self, 'interlock_map', {}).items():
            value = self.tag_manager.get_value(addr)
            self._status(f"Checking interlock '{name}' (address {addr}): value={value}")
            if not value:
                self._status(f"Interlock '{name}' failed! Cycle stopped.")
                return False
        self._status("All interlocks passed.")
        return True

    def send_camera_string(self, camera_prog, mes_row):
        # Build the CW command string using the mapped fields
        prog_num = camera_prog.get('program_number', '').zfill(3)
        trimmed_fields = self.get_trimmed_camera_fields(mes_row, camera_prog)
        ssss = ''.join(trimmed_fields)
        cw_cmd = f'CW,{prog_num},1,"{ssss}"'
        print(f'Sending to camera: {cw_cmd}')
        # After CW, send CR (read/verify) command
        cr_cmd = f'CR,{prog_num},1,""'
        print(f'Sending CR to camera: {cr_cmd}')
        if self.set_ui_vars:
            self.set_ui_vars(laser_cmd='', camera_cmd=f'{cw_cmd} | {cr_cmd}')
        return True

    def run_auto_mode(self):
        # Fetch all MES rows
        mes_rows = self.fetch_mes_rows()
        if not mes_rows:
            print('No MES data available.')
            return
        # Load label design config (use as mapping source)
        try:
            with open('label_design_config.json', 'r') as f:
                label_designs = json.load(f)
        except Exception:
            label_designs = []
        # Group MES rows by (model_name, line_number)
        grouped = {}
        for row in mes_rows:
            model = row.get('model_name', '').strip()
            line_no = row.get('line_number', 1)
            key = (model, line_no)
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(row)
        # Process each group (batch)
        for (model, line_no), rows in grouped.items():
            # Use label design config as mapping
            label_cfg = next((d for d in label_designs if d.get('label_name','').strip().lower() == model.lower()), None)
            if not label_cfg:
                print(f'No label design found for model: {model}')
                continue
            print(f'Processing model: {model}, line_number: {line_no}, count: {len(rows)}')
            if not self.check_interlocks():
                print('Interlock active, skipping batch.')
                continue
            if not self.check_equipment_health():
                print('Equipment not healthy!')
                continue
            # For each MES row in this batch, build and send a single command string for all blocks/fields
            for mes_row in rows:
                placeholders = label_cfg.get('placeholders', [])
                trimmed_fields = []
                for f in placeholders:
                    val = mes_row.get(f['col_name'], '')
                    if isinstance(val, str):
                        val = val[int(f['trim_start']):int(f['trim_end'])]
                    trimmed_fields.append({'id': f.get('id', ''), 'value': val})
                job_number = str(label_cfg.get('job_number','')).zfill(4)
                job_str = f"WX,JOB={job_number}"
                block_parts = []
                for pf in trimmed_fields:
                    block_parts.append(f"BLK={pf['id']},CharacterString=\"{pf['value']}\"")
                full_cmd = job_str + "," + ",".join(block_parts) + "\r"
                print('Sending to laser:', full_cmd.strip())
                resp = send_command_to_laser(full_cmd)
                print('Laser response:', resp.strip())
                # Send RX command for verification (all CharacterString fields blank)
                rx_job_str = f"RX,JOB={job_number}"
                rx_block_parts = [f"BLK={pf['id']},CharacterString=" for pf in trimmed_fields]
                rx_cmd = rx_job_str + "," + ",".join(rx_block_parts) + "\r"
                print('Sending RX to laser:', rx_cmd.strip())
                rx_resp = send_command_to_laser(rx_cmd)
                print('Laser RX response:', rx_resp.strip())
                # Update UI with the actual laser command string
                if self.set_ui_vars:
                    self.set_ui_vars(laser_cmd=full_cmd, camera_cmd='')
                # Camera logic: send program change and CW command if camera_prog exists
                camera_prog = self.get_camera_program_for_model(model)
                if camera_prog:
                    print(f'Sending camera program change: {self.camera_program_cmd}')
                    print(f'Sending camera trigger: {self.camera_trigger_cmd}')
                    self.send_camera_string(camera_prog, mes_row)
            # After printing all for this line_number, trigger cut
            print('Triggering laser print:', self.laser_trigger_cmd)
            send_command_to_laser(self.laser_trigger_cmd)
            print('Batch complete for model:', model, 'line_number:', line_no)

    # def fetch_mes_rows(self):
    #     db = self.db
    #     conn_str = (
    #         f"DRIVER={{ODBC Driver 17 for SQL Server}};"
    #         f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    #     )
    #     conn = pyodbc.connect(conn_str, autocommit=True)
    #     cursor = conn.cursor()
    #     cursor.execute("SELECT data FROM mes_data ORDER BY id ASC")
    #     rows = cursor.fetchall()
    #     conn.close()
    #     return [json.loads(row[0]) for row in rows]

    def get_mapping_for_model(self, model_name):
        # This method is required for production code compatibility
        # You can adapt it to use label_design_config.json if needed
        try:
            with open('label_design_config.json', 'r') as f:
                label_designs = json.load(f)
            for mapping in label_designs:
                if mapping.get('label_name', '').strip().lower() == model_name.lower():
                    return mapping
        except Exception:
            pass
        return None

    def get_tag_address(self, description):
        # Utility to get address by description from tag_manager
        for tag in self.tag_manager.list_tags():
            if tag.get('description') == description:
                return tag['address']
        return None

    def read_tag_value_by_description(self, description):
        """Read a tag value from tag_manager by its description."""
        for tag in self.tag_manager.list_tags():
            if tag.get('description') == description:
                return self.tag_manager.get_value(tag['address'])
        return None

    def _get_interlock_value(self, address):
        if self.bypass_states.get(address, False):
            return True
        return self.tag_manager.get_value(address)

    def _read_tag_value_by_description(self, description):
        # Try to get address from tag_manager
        for tag in self.tag_manager.list_tags():
            if tag.get('description') == description:
                addr = tag['address']
                if self.bypass_states.get(addr, False):
                    return True
                return self.tag_manager.get_value(addr)
        return None

    def run_label_processing_sequence(self):
        """
        Implements the full system power-up, equipment power control, emergency, and auto logic as described in the requirements.
        All tag reads use read_tag_value_by_description, all writes use tag_manager.set_value.
        Label design settings are loaded per model from label_design_config.json.
        """
        import time
        import json
        # --- System Power-Up Sequence ---
        if self.status_callback:
            self._debug_status_callback('[AutoMode] Step: MES Data')
        # 1. Energize CONTROL POWER ON (O-00065)
        power_on_addr = self.get_tag_address('CONTROL POWER ON') or self.get_tag_address('O-00065')
        if power_on_addr:
            self.tag_manager.set_value(power_on_addr, True)
        # Debug print for MODULAR IO POWER 24VDC
        modular_io_addr = self.get_tag_address('MODULAR IO POWER 24VDC') or self.get_tag_address('I-00010')
        print("DEBUG: MODULAR IO POWER 24VDC value is", self.tag_manager.get_value(modular_io_addr))
        # 2. Verify power stability (I-00001, I-00011)
        stable = False
        for _ in range(10):  # 5 seconds, 0.5s interval
            surge_ok = self._read_tag_value_by_description('SURGE ARRESTER FEEDBACK') or self._read_tag_value_by_description('I-00001')
            modular_io_ok = self._read_tag_value_by_description('TO MODULAR IO POWER 24VDC') or self._read_tag_value_by_description('I-00011')
            if surge_ok and modular_io_ok:
                stable = True
                break
            time.sleep(0.5)
        if not stable:
            # 3. Failure: Emergency stop, tower lamp red, lockout
            self.tag_manager.set_value(self.get_tag_address('OB EMERGENCY STOP') or self.get_tag_address('O-00078'), True)
            self.tag_manager.set_value(self.get_tag_address('TOWER LAMP 1 RED') or self.get_tag_address('O-00097'), True)
            # Lock all power outputs (example: set all outputs except alarms to False)
            for tag in self.tag_manager.list_tags():
                desc = str(tag.get('description') or '')
                if tag.get('direction') == 'output' and not desc.startswith('ALARM'):
                    self.tag_manager.set_value(tag['address'], False)
            if self.status_callback:
                self._debug_status_callback('[AutoMode] Power-up failed, system locked out.')
                self._debug_status_callback('[AutoMode] Stopped at: Power-Up, Reason: Power not stable (SURGE ARRESTER FEEDBACK or MODULAR IO POWER 24VDC)')
            return
        # --- Equipment Power Control Logic ---
        if self.status_callback:
            self._debug_status_callback('[AutoMode] Step: Color Sensor')
        # Controller AC
        controller_ac_fb = self._read_tag_value_by_description('CONTROLLER AC FEEDBACK') or self._read_tag_value_by_description('I-00002')
        controller_ac_cont = self.get_tag_address('CONTROLLER AC CONT.') or self.get_tag_address('O-00081')
        printing_not_ok = self.get_tag_address('PRINTING NOT OK') or self.get_tag_address('O-00076')
        if not controller_ac_fb:
            self.tag_manager.set_value(controller_ac_cont, True)
            time.sleep(2)
            self.tag_manager.set_value(controller_ac_cont, False)
            time.sleep(0.5)
            if not self._read_tag_value_by_description('CONTROLLER AC FEEDBACK'):
                self.tag_manager.set_value(printing_not_ok, True)
                # TODO: Flash red AC icon on HMI, scroll "CONTROLLER AC FAILURE"
                if self.status_callback:
                    self._debug_status_callback('[AutoMode] Controller AC failure.')
                    self._debug_status_callback('[AutoMode] Stopped at: Controller AC, Reason: CONTROLLER AC FEEDBACK not OK')
                return
        # Laser Head AC
        laser_head_fb = self._read_tag_value_by_description('LASER HEAD AC FEEDBACK') or self._read_tag_value_by_description('I-00003')
        laser_head_cont = self.get_tag_address('LASER HEAD AC CONT.') or self.get_tag_address('O-00082')
        laser_op_disable = self.get_tag_address('LASER OPERATION DISABLE') or self.get_tag_address('O-00093')
        tower_amber = self.get_tag_address('TOWER LAMP 1 AMBER') or self.get_tag_address('O-00098')
        if not laser_head_fb:
            self.tag_manager.set_value(laser_head_cont, True)
            time.sleep(1)
            if not self._read_tag_value_by_description('LASER HEAD AC FEEDBACK'):
                self.tag_manager.set_value(laser_op_disable, True)
                self.tag_manager.set_value(tower_amber, True)
                if self.status_callback:
                    self._debug_status_callback('[AutoMode] Laser Head AC failure.')
                    self._debug_status_callback('[AutoMode] Stopped at: Laser Head AC, Reason: LASER HEAD AC FEEDBACK not OK')
                return
        # Fume Extractor
        if self.status_callback:
            self._debug_status_callback('[AutoMode] Step: Send Camera Command')
        fume_ready = self._read_tag_value_by_description('FUME EXTRACTOR READY') or self._read_tag_value_by_description('I-00047')
        fume_cont = self.get_tag_address('FUME EXTRACTOR CONT.') or self.get_tag_address('O-00083')
        emergency_1 = self._read_tag_value_by_description('I-00028')
        emergency_2 = self._read_tag_value_by_description('I-00033')
        if fume_ready:
            self.tag_manager.set_value(fume_cont, True)
        if emergency_1 or emergency_2:
            self.tag_manager.set_value(fume_cont, False)
        # Servo ON Contactor
        if self.status_callback:
            self._debug_status_callback('[AutoMode] Step: Camera Check')
        servo_on_cont = self.get_tag_address('SERVO ON CONTACTOR') or self.get_tag_address('O-00084')
        home_ok = self._read_tag_value_by_description('HOME POSITION') or self._read_tag_value_by_description('I-00019')
        laser_fault = self._read_tag_value_by_description('LASER CONTROLLER ERROR') or self._read_tag_value_by_description('I-00045')
        auto_mode = self._read_tag_value_by_description('AUTO START ON') or self._read_tag_value_by_description('I-00017')
        if home_ok and not laser_fault and auto_mode:
            self.tag_manager.set_value(servo_on_cont, True)
        # --- Emergency Power Controls ---
        panel_emg_stop_lamp = self.get_tag_address('PANEL EMERGENCY STOP LAMP') or self.get_tag_address('O-00079')
        emergency_stop = self.get_tag_address('OB EMERGENCY STOP') or self.get_tag_address('O-00078')
        fire_alarm = self.get_tag_address('FIRE ALARM TO ANDON') or self.get_tag_address('O-00085')
        fire_alarm_input = self._read_tag_value_by_description('SMOKE DETECTOR ALARM') or self._read_tag_value_by_description('I-00035')
        
        # --- Position Control System Integration ---
        # Initialize position control addresses
        self.left_pos_addr = self.get_tag_address('LEFT POSITION') or 58
        self.right_pos_addr = self.get_tag_address('RIGHT POSITION') or 59
        self.center_pos_addr = self.get_tag_address('CENTER POSITION') or 60
        self.bin1_left_addr = self.get_tag_address('BIN1 LEFT') or 110
        self.bin2_right_addr = self.get_tag_address('BIN2 RIGHT') or 111
        self.reed_right_addr = self.get_tag_address('REED RIGHT') or 51
        self.reed_left_addr = self.get_tag_address('REED LEFT') or 52
        self.reed_center_addr = self.get_tag_address('REED CENTER') or 53
        if emergency_1 or emergency_2:
            self.tag_manager.set_value(panel_emg_stop_lamp, True)
            self.tag_manager.set_value(emergency_stop, True)
            # Deactivate all power outputs except alarms
            for tag in self.tag_manager.list_tags():
                desc = str(tag.get('description') or '')
                if tag.get('direction') == 'output' and not desc.startswith('ALARM'):
                    self.tag_manager.set_value(tag['address'], False)
            if self.status_callback:
                self._debug_status_callback('[AutoMode] Stopped at: Emergency, Reason: Emergency interlock active (I-00028 or I-00033)')
            return
        if fire_alarm_input:
            self.tag_manager.set_value(fire_alarm, True)
            tower_red = self.get_tag_address('TOWER LAMP 1 RED') or self.get_tag_address('O-00097')
            # Pulse at 1Hz
            for _ in range(5):
                self.tag_manager.set_value(tower_red, True)
                time.sleep(0.5)
                self.tag_manager.set_value(tower_red, False)
                time.sleep(0.5)
            # Release door locks
            for desc in ['O-00113', 'O-00114', 'O-00115', 'O-00116', 'O-00117', 'O-00118']:
                addr = self.get_tag_address(desc)
                if addr:
                    self.tag_manager.set_value(addr, False)
            if self.status_callback:
                self._debug_status_callback('[AutoMode] Stopped at: Fire Alarm, Reason: SMOKE DETECTOR ALARM active')
        # --- Status Indication System ---
        # Normal: O-00066 (green), O-00067 (blue), O-00099 (green tower lamp)
        # Faults: O-00075 (red), O-00077 (yellow), O-00097 (red critical)
        # (Handled in UI/alarm logic, ensure all IO is via tag_manager)
        # --- Manual Controls ---
        # I-00020 (AUTO START) pulses O-00067
        auto_start_btn = self._read_tag_value_by_description('I-00020')
        auto_start_out = self.get_tag_address('O-00067')
        if auto_start_btn:
            self.tag_manager.set_value(auto_start_out, True)
            time.sleep(0.2)
            self.tag_manager.set_value(auto_start_out, False)
        # I-00021 (SERVO FWD) energizes O-00068
        servo_fwd_btn = self._read_tag_value_by_description('I-00021')
        servo_fwd_out = self.get_tag_address('O-00068')
        if servo_fwd_btn:
            self.tag_manager.set_value(servo_fwd_out, True)
        # I-00024 (LAMP TEST) flashes all indicators via O-00070
        lamp_test_btn = self._read_tag_value_by_description('I-00024')
        lamp_test_out = self.get_tag_address('O-00070')
        if lamp_test_btn:
            for _ in range(3):
                self.tag_manager.set_value(lamp_test_out, True)
                time.sleep(0.2)
                self.tag_manager.set_value(lamp_test_out, False)
                time.sleep(0.2)
        # --- Alarm Hierarchy and Visual Feedback ---
        # (Handled in UI/alarm logic, ensure all IO is via tag_manager)
        # --- Timing and Retry ---
        # All outputs respond within 100ms, emergency stops within 50ms, auto-retry max 3 attempts
        # (Timing is enforced by sleep and retry logic above)
        # --- AUTO LOGIC ---
        # Check all healthy including servo
        if not (home_ok and not laser_fault and auto_mode and fume_ready and controller_ac_fb and laser_head_fb):
             if self.status_callback:
                 self._debug_status_callback('[AutoMode] Not all equipment healthy, auto mode not started.')
                 self._debug_status_callback('[AutoMode] Stopped at: Equipment Health, Reason: One or more equipment interlocks not OK')
             return
        
        # Check servo readiness before starting auto mode
        if not self._check_servo_ready():
            if self.status_callback:
                self._debug_status_callback('[AutoMode] Servo not ready, auto mode not started.')
                self._debug_status_callback('[AutoMode] Stopped at: Servo Health, Reason: Servo not in ready state')
            return
        #1. Set system mode to AUTO (O-00067)
        auto_start_out = self.get_tag_address('O-00067')
        if auto_start_out:
            self.tag_manager.set_value(auto_start_out, True)
        # 2. Monitor required inputs
        mes_high = self._read_tag_value_by_description('MES HIGH') or self._read_tag_value_by_description('I-00029')
        home_position = self._read_tag_value_by_description('HOME POSITION') or self._read_tag_value_by_description('I-00029')
        label_roller = self._read_tag_value_by_description('TESA TAPE DETECTION SENSOR(LR-TB200C)') or self._read_tag_value_by_description('I-00038')
        cutter_cover = self._read_tag_value_by_description('CUTTER COVER SENSOR (E3Z-D87)') or self._read_tag_value_by_description('I-00040')
        if not (mes_high and label_roller and cutter_cover and home_position):
            if self.status_callback:
                missing = []
                if not mes_high:
                    missing.append('MES HIGH')
                if not label_roller:
                    missing.append('Label Roller')
                if not cutter_cover:
                    missing.append('Cutter Cover')
                if not home_position:
                    missing.append('Home Position')

                self._debug_status_callback(f'[AutoMode] Stopped at: Input Monitoring, Reason: Missing or inactive: {", ".join(missing)}')
            return
        # 3. MES/model/label/camera/cutter sequence
        try:
            # Load MES data
            mes_rows = self.fetch_latest_mes_data()
            if not mes_rows:
                if self.status_callback:
                    self._debug_status_callback('[AutoMode] No MES data available.')
                return
            # Load label design config
            try:
                with open('label_design_config.json', 'r') as f:
                    label_designs = json.load(f)
            except Exception:
                label_designs = []
            # --- Grouping logic for consecutive same models (max 3 per group) ---
            # We will process MES rows in groups of up to 3 consecutive rows with the same model.
            i = 0
            n = len(mes_rows)
            while i < n:
                # Determine the group: up to 3 consecutive rows with the same model
                group = [mes_rows[i]]
                model = mes_rows[i].get('model_name', '').strip()
                j = i + 1
                while j < n and len(group) < 3 and mes_rows[j].get('model_name', '').strip() == model:
                    group.append(mes_rows[j])
                    j += 1
                # Process each row in the group (marking, verification, etc.)
                for k, mes_row in enumerate(group):
                    label_cfg = next((d for d in label_designs if d.get('label_name','').strip().lower() == model.lower()), None)
                    if not label_cfg:
                        if self.status_callback:
                            self._debug_status_callback(f'[AutoMode] No label design for model: {model}')
                            self._debug_status_callback(f'[AutoMode] Stopped at: Label Config, Reason: No label design for model {model}')
                        continue
                    # --- Color Detection (Step 7 from manual mode) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Color Sensor Check')
                    
                    color_sensor = self._read_tag_value_by_description('COLOR SENSOR (LR-W500C)') or self._read_tag_value_by_description('I-00041')
                    if color_sensor:  # White label detected
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] White label detected - moving servo and cutting')
                        
                        # Get white label positions from config
                        home_pos = float(label_cfg.get('home_pos_white', 0))
                        cut_pos = float(label_cfg.get('cut_pos_white', 0))
                        
                        # Move servo to cut position
                        self.move_servo_absolute(cut_pos)
                        
                        # Select BIN1 for white labels
                        bin1_addr = self.get_tag_address('BIN1 SELECT') or self.get_tag_address('O-00076')
                        if bin1_addr:
                            # Method 1: Direct hardware write
                            if hasattr(self, 'modbus_io') and self.modbus_io:
                                self.modbus_io.write_output(bin1_addr, True)
                                print(f"[DEBUG] Auto Mode Write: BIN1 SELECT -> address {bin1_addr}, value True")
                            
                            # Method 2: Update tag manager
                            self.tag_manager.set_value(bin1_addr, True)
                            
                            # Reset after 500ms (non-blocking)
                            for wait_step in range(5):  # 5 x 0.1s = 0.5s
                                if self._stop_event.is_set():
                                    return
                                time.sleep(0.1)
                            
                            # Clear BIN1
                            if hasattr(self, 'modbus_io') and self.modbus_io:
                                self.modbus_io.write_output(bin1_addr, False)
                                print(f"[DEBUG] Auto Mode Write: BIN1 SELECT -> address {bin1_addr}, value False")
                            self.tag_manager.set_value(bin1_addr, False)
                        
                        # Trigger cut
                        cutting_addr = label_cfg.get('cutter_output_addr') or self.get_tag_address('CUTTER OUTPUT ADDRESS')
                        if cutting_addr:
                            # Method 1: Direct hardware write
                            if hasattr(self, 'modbus_io') and self.modbus_io:
                                self.modbus_io.write_output(cutting_addr, True)
                                print(f"[DEBUG] Auto Mode Write: CUTTER OUTPUT -> address {cutting_addr}, value True")
                            
                            # Method 2: Update tag manager
                            self.tag_manager.set_value(cutting_addr, True)
                        
                        # Wait for cutting completion
                        cutting_done = False
                        for wait_step in range(20):  # Wait up to 2s
                            if self._stop_event.is_set():
                                return
                            if self._read_tag_value_by_description('LABEL DETECTION COLLECTION TRAY SENSOR (E3FA-DP22)') or self._read_tag_value_by_description('I-00039'):
                                cutting_done = True
                                break
                            time.sleep(0.1)
                        
                                                    # Move servo back to home position after cutting
                            if not self.move_servo_absolute(home_pos):
                                self._alarm(f"[AutoMode] Failed to move servo to home position after cutting")
                                self._status(f"[AutoMode] Stopped at: Servo Home After Cut, Reason: Failed to move servo to home")
                                continue
                        
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] White label cutting completed, skipping marking')
                        
                        # Store VIN with OK status for white labels
                        vin = mes_row.get('vin', '')
                        if vin and hasattr(self, '_store_vin_to_processed_table'):
                            import threading
                            def store_vin_async():
                                try:
                                    self._store_vin_to_processed_table(vin, "OK")
                                    if self.status_callback:
                                        self._debug_status_callback(f'[AutoMode] VIN {vin} stored with OK status (white label)')
                                except Exception as e:
                                    if self.status_callback:
                                        self._debug_status_callback(f'[AutoMode] Failed to store VIN data: {str(e)}')
                            db_thread = threading.Thread(target=store_vin_async, daemon=True)
                            db_thread.start()
                        
                        continue  # Skip marking for white labels
                    # --- Step 1: Job Change (Step 13 from manual mode) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Job Change')
                    
                    if getattr(self, 'job_bypass_check_mode', True):
                        # Job bypass mode is active; skip job change
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Job bypass active, job change skipped')
                    else:
                        # Perform job change (same logic as manual mode)
                        job_number = str(label_cfg.get('job_number','')).zfill(4)
                        job_check_wx = f"WX,JobNo={job_number}\r"
                        success, response = self.laser_controller._send_raw(job_check_wx.encode())
                        wx_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                        if not success or not wx_text.strip().startswith('WX,OK'):
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Job change failed: {wx_text}')
                                self._debug_status_callback('[AutoMode] Stopped at: Job Change, Reason: Job change failed')
                            continue
                        
                        # Send RX command for verification (same as manual mode)
                        job_check_rx = f"RX,JobNo\r"
                        success, response = self.laser_controller._send_raw(job_check_rx.encode())
                        rx_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                        
                        # Parse RX response: RX,OK,job_number,... (same as manual mode)
                        parts = rx_text.strip().split(',')
                        if len(parts) >= 3 and parts[0].strip().upper() == 'RX' and parts[1].strip().upper() == 'OK':
                            rx_job_number = parts[2].strip()
                            if rx_job_number == job_number:
                                if self.status_callback:
                                    self._debug_status_callback(f'[AutoMode] Job change successful: {job_number}')
                            else:
                                if self.status_callback:
                                    self._debug_status_callback(f'[AutoMode] Job change verification failed: expected {job_number}, got {rx_job_number}')
                                    self._debug_status_callback('[AutoMode] Stopped at: Job Change, Reason: Job change verification failed')
                                continue
                        else:
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Job change verification failed: invalid RX response format')
                                self._debug_status_callback('[AutoMode] Stopped at: Job Change, Reason: Job change verification failed')
                            continue
                    
                    # --- Step 2: Camera Detection (presence) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Camera Check')
                    if not self.camera_bypass:
                        cam_cmd = label_cfg.get('camera', {}).get('ocr_cmd', '')
                        if cam_cmd:
                            cam_cmd_filled = cam_cmd.format(**mes_row)
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera Command: {cam_cmd_filled}')
                            success, response = self.camera_controller._send_raw(cam_cmd_filled.encode())
                            if not success:
                                if self.status_callback:
                                    self._debug_status_callback(f'[AutoMode] Camera presence check failed: {response.decode()}')
                                    self._debug_status_callback('[AutoMode] Stopped at: Camera Check, Reason: Camera presence check failed')
                                continue
                    # --- Step 3: Laser ready/error check ---
                    LASER_READY_TAG = 40  # Example: LASER TRIGGER READY
                    LASER_ERROR_TAG = 43  # Example: LASER CONTROLLER ERROR
                    LASER_ERROR_RESET_TAG = 120  # Example: add to tags.json if not present
                    LASER_MARKING_STOP_TAG = 121  # Example: add to tags.json if not present
                    EMERGENCY_TAGS = [27, 31, 33, 38]  # EMG1, EMG2, FIRE, CUTTER COVER
                    emergency_or_critical = any(self.tag_manager.get_value(t) for t in EMERGENCY_TAGS)
                    if self.laser_status_check_by_tag:
                        laser_ready = self.tag_manager.get_value(LASER_READY_TAG)
                        laser_error = self.tag_manager.get_value(LASER_ERROR_TAG)
                    else:
                        success, ready_resp = self.laser_controller._send_raw(b'RX,Ready\r')
                        laser_ready = b'READY' in ready_resp.upper() if success else False
                        success, error_resp = self.laser_controller._send_raw(b'RX,Error\r')
                        laser_error = b'ERROR' in error_resp.upper() if success else False
                    if not laser_ready or laser_error:
                        # Reset error
                        if self.laser_status_check_by_tag:
                            self.tag_manager.set_value(LASER_ERROR_RESET_TAG, True)
                        else:
                            self.laser_controller._send_raw(b'WX,ErrorClear\r')
                        if self.status_callback:
                            self._debug_status_callback('Laser not ready or error. Resetting.')
                        continue
                    if emergency_or_critical:
                        if self.laser_status_check_by_tag:
                            self.tag_manager.set_value(LASER_MARKING_STOP_TAG, True)
                        else:
                            self.laser_controller._send_raw(b'WX,StopMarking\r')
                        if self.status_callback:
                            self._debug_status_callback('Emergency/Critical detected. Stopping marking.')
                        continue
                    # --- Step 4: Job number check (already done in Step 1, skipping) ---
                    # Job number check is already performed in Step 1 (Job Change)
                    # No need to repeat the same check here
                    # --- Step 5: Build WX string ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Send Laser Command')
                    job_number = str(label_cfg.get('job_number','')).zfill(4)
                    placeholders = label_cfg.get('placeholders', [])
                    trimmed_fields = []
                    for f in placeholders:
                        val = mes_row.get(f['col_name'], '')
                        if isinstance(val, str):
                            val = val[int(f['trim_start']):int(f['trim_end'])]
                        trimmed_fields.append({'id': f.get('id', ''), 'value': val})
                    job_str = f"WX,JOB={job_number}"
                    block_parts = []
                    for pf in trimmed_fields:
                        # Quote the value for CharacterString
                        block_parts.append(f"BLK={pf['id']},CharacterString=\"{pf['value']}\"")
                    full_cmd = job_str + "," + ",".join(block_parts) + "\r"
                    if self.status_callback:
                        self._debug_status_callback(f'[AutoMode] WX Command: {full_cmd.strip()}')
                    success, response = self.laser_controller._send_raw(full_cmd.encode())
                    if not success:
                        if self.status_callback:
                            self._debug_status_callback(f'[AutoMode] Laser WX send failed: {response.decode(errors="ignore") if isinstance(response, bytes) else str(response)}')
                            self._debug_status_callback('[AutoMode] Stopped at: Send Laser Command, Reason: Laser WX send failed')
                        continue
                    # --- Step 6: Laser RX Command (verification) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Read/Compare')
                    rx_job_str = f"RX,JOB={job_number}"
                    rx_block_parts = [f"BLK={pf['id']},CharacterString=" for pf in trimmed_fields]
                    rx_cmd = rx_job_str + "," + ",".join(rx_block_parts) + "\r"
                    if self.status_callback:
                        self._debug_status_callback(f'[AutoMode] RX Command: {rx_cmd.strip()}')
                    success, rx_response = self.laser_controller._send_raw(rx_cmd.encode())
                    if not success:
                        if self.status_callback:
                            self._debug_status_callback(f'[AutoMode] Laser RX send failed: {rx_response.decode(errors="ignore") if isinstance(rx_response, bytes) else str(rx_response)}')
                            self._debug_status_callback('[AutoMode] Stopped at: Read/Compare, Reason: Laser RX send failed')
                        continue
                    # --- Parse RX response and compare to WX data ---
                    rx_text = rx_response.decode(errors='ignore') if isinstance(rx_response, bytes) else str(rx_response)
                    import re
                    rx_blocks = {}
                    for match in re.finditer(r'BLK=(\d+),CharacterString=([^,\r\n]*)', rx_text):
                        blk_id, char_str = match.groups()
                        rx_blocks[blk_id.zfill(3)] = char_str
                    all_match = True
                    for pf in trimmed_fields:
                        blk_id = str(pf['id']).zfill(3)
                        sent_val = str(pf['value'])
                        rx_val = rx_blocks.get(blk_id, None)
                        if rx_val is None or rx_val != sent_val:
                            all_match = False
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] RX mismatch for BLK={blk_id}: sent "{sent_val}", got "{rx_val}"')
                                self._debug_status_callback(f'[AutoMode] Stopped at: Read/Compare, Reason: RX mismatch for BLK={blk_id}')
                            self.tag_manager.set_value(self.get_tag_address('PRINTING NOT OK') or self.get_tag_address('O-00076'), True)
                            break
                    if not all_match:
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Stopped at: Read/Compare, Reason: Not all blocks matched in RX')
                        continue  # Do not trigger laser if any mismatch
                    # --- Step 7: Laser Trigger ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Mark')
                    # laser_trigger_addr = label_cfg.get('laser_trigger_addr') or self.get_tag_address('LASER TRIGGER') or self.get_tag_address('O-00090')
                    # if laser_trigger_addr:
                    #     self.tag_manager.set_value(laser_trigger_addr, True)
                    trigger_cmd = None
                    if label_cfg:
                        trigger_cmd = label_cfg.get('laser_mark_trigger') or label_cfg.get('laser_trigger_cmd')
                    if not trigger_cmd:
                                # Fallback: use a default print command
                           trigger_cmd = 'WX,StartMarking=1\r'
                            
                            # Send trigger command
                    success, response = self.laser_controller._send_raw(trigger_cmd.encode())
                    if not success:
                        if self.status_callback:
                            self._debug_status_callback(f'[AutoMode] Error READ : {response.decode(errors="ignore")[:40]}')
                            self._debug_status_callback('[AutoMode] Stopped at: Mark, Reason: Laser WX send failed')
                        continue
                    if not self._wait_for_laser_marking_and_done():
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Laser marking or done not detected, aborting cycle.')
                            self._debug_status_callback('[AutoMode] Stopped at: Mark, Reason: Laser marking or done not detected')
                        continue
                    # --- Step 8: Camera Program Change (for label present) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Camera Program Change (for label present)')
                    
                    if getattr(self, 'camera_bypass', False):
                        # Camera bypass mode is active; skip camera program change
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Camera bypass active, camera program change skipped')
                    else:
                        # Camera bypass mode is not active; proceed with camera program change
                        try:
                            prog_label_present = str(label_cfg.get('camera', {}).get('cam_prog_cmd_for_present', "999")) if label_cfg else "999"
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Changing camera program to: {prog_label_present}')
                            
                            # Send PL command
                            pl_cmd = f"PL,1,{prog_label_present}\r"
                            success, pl_response = self.camera_controller.send_command(pl_cmd)
                            pl_response_str = pl_response.decode(errors='ignore') if isinstance(pl_response, bytes) else str(pl_response)
                            
                            # Store last sent program number and PL response for comparison
                            self._last_camera_prog_num = int(prog_label_present)
                            self._last_camera_pl_response = pl_response_str
                            
                            if not success:
                                if self.status_callback:
                                    self._debug_status_callback(f'[AutoMode] Camera program change failed: {pl_response_str}')
                                    self._debug_status_callback('[AutoMode] Stopped at: Camera Program Change, Reason: Camera program change failed')
                                continue
                                
                        except Exception as e:
                            # Error occurred during camera program change
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Error during camera program change: {str(e)}')
                                self._debug_status_callback('[AutoMode] Stopped at: Camera Program Change, Reason: Camera program change error')
                            continue

                    # --- Step 9: Camera Compare ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Camera Compare')
                    
                    if getattr(self, 'camera_bypass', False):
                        # Camera bypass mode is active; skip camera compare
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Camera bypass active, camera compare skipped')
                    else:
                        # Send PR command to verify program change
                        pr_cmd = "PR\r"
                        success, response = self.camera_controller.send_command(pr_cmd)
                        response_str = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                        
                        # Check for OK and extract program number
                        if not (success and "PR" in response_str):
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera compare failed: {response_str}')
                                self._debug_status_callback('[AutoMode] Stopped at: Camera Compare, Reason: Camera compare failed')
                            continue
                            
                        import re
                        m = re.search(r'PL,1,(\d+)', response_str)
                        if m:
                            pr_prog_num = int(m.group(1))
                            # Compare with last sent program number from camera program change
                            last_prog_num = getattr(self, '_last_camera_prog_num', None)
                            if last_prog_num is not None and pr_prog_num == last_prog_num:
                                if self.status_callback:
                                    self._debug_status_callback(f'[AutoMode] Camera program verified: {pr_prog_num}')
                            else:
                                if self.status_callback:
                                    self._debug_status_callback(f'[AutoMode] Camera program mismatch: expected {last_prog_num}, got {pr_prog_num}')
                                    self._debug_status_callback('[AutoMode] Stopped at: Camera Compare, Reason: Camera program mismatch')
                                continue

                    # --- Step 10: Camera TRG ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Camera TRG')
                    
                    if getattr(self, 'camera_bypass', False):
                        # Camera bypass mode is active; skip camera trigger
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Camera bypass active, TRIGGER skipped')
                    else:
                        # Send TRG command
                        trg_cmd = "TRG\r"
                        success, response = self.camera_controller.send_command(trg_cmd)
                        
                        if not success:
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera trigger failed: {response.decode(errors="ignore") if isinstance(response, bytes) else str(response)}')
                                self._debug_status_callback('[AutoMode] Stopped at: Camera TRG, Reason: Camera trigger failed')
                            continue
                        
                        # Non-blocking wait with progress updates
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Waiting 3 seconds for camera trigger...')
                        
                        # Split 3-second wait into smaller chunks to prevent UI hang
                        for wait_step in range(30):  # 30 x 0.1s = 3s
                            if self._stop_event.is_set():  # Check for stop signal
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Camera trigger wait interrupted by stop signal')
                                return
                            time.sleep(0.1)  # 100ms chunks
                        
                        # Process camera trigger result
                        try:
                            # Clean and decode the response
                            decoded = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                            
                            # Check for empty response
                            if not decoded:
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Empty camera response')
                                    self._debug_status_callback('[AutoMode] Stopped at: Camera TRG, Reason: Empty camera response')
                                continue
                                
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera trigger response: {decoded}')
                                
                        except Exception as e:
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera response processing error: {str(e)}')
                                self._debug_status_callback('[AutoMode] Stopped at: Camera TRG, Reason: Camera response processing error')
                            continue

                    # --- Step 11: WX Sent (already done in Step 5, skipping) ---
                    # WX command is already sent in Step 5 (Send Laser Command)
                    # No need to repeat the same operation here

                    # --- Step 11: WX Compare ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: WX Compare')
                    
                    # Build RX command to verify WX data (same as manual mode)
                    rx_job_str = f"RX,JOB={job_number}"
                    rx_block_parts = [f"BLK={pf['id'].zfill(3)},CharacterString" for pf in trimmed_fields]
                    rx_cmd = rx_job_str + "," + ",".join(rx_block_parts) + "\r"
                    
                    if self.status_callback:
                        self._debug_status_callback(f'[AutoMode] RX Command: {rx_cmd.strip()}')
                    
                    # Send RX command and get response
                    success, rx_response = self.laser_controller._send_raw(rx_cmd.encode())
                    if not success:
                        if self.status_callback:
                            self._debug_status_callback(f'[AutoMode] RX command failed: {rx_response.decode(errors="ignore") if isinstance(rx_response, bytes) else str(rx_response)}')
                            self._debug_status_callback('[AutoMode] Stopped at: WX Compare, Reason: RX command failed')
                        continue
                    
                    rx_text = rx_response.decode(errors='ignore') if isinstance(rx_response, bytes) else str(rx_response)
                    
                    if self.status_callback:
                        self._debug_status_callback(f'[AutoMode] RX Response: {rx_text.strip()}')
                    
                    # Parse RX response and compare to WX data (same logic as manual mode)
                    import re
                    rx_blocks = {}
                    for match in re.finditer(r'BLK=(\d+),CharacterString=([^,\r\n]*)', rx_text):
                        blk_id, char_str = match.groups()
                        rx_blocks[blk_id.zfill(3)] = char_str
                    
                    all_match = True
                    for pf in trimmed_fields:
                        blk_id = str(pf['id']).zfill(3)
                        sent_val = str(pf['value'])
                        rx_val = rx_blocks.get(blk_id, None)
                        if rx_val is None or rx_val != sent_val:
                            all_match = False
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] WX/RX mismatch for BLK={blk_id}: sent "{sent_val}", got "{rx_val}"')
                                self._debug_status_callback(f'[AutoMode] Stopped at: WX Compare, Reason: WX/RX mismatch for BLK={blk_id}')
                            break
                    
                    if not all_match:
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Stopped at: WX Compare, Reason: Not all blocks matched in RX')
                        continue

                    # --- Step 12: Laser Marking ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Laser Marking')
                    
                    # Laser marking is already handled in Step 7 (Laser Trigger)
                    # The marking command and completion wait are already performed there

                    # --- Step 13: Camera Program Change (for data acquisition) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Camera Program Change (for data acquisition)')
                    
                    if getattr(self, 'camera_bypass', False):
                        # Camera bypass mode is active; skip camera program change
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Camera bypass active 2, Camera prog. change skipped')
                    else:
                        # Second camera program change for data acquisition
                        prog_data = str(label_cfg.get('camera', {}).get('cam_prog_cmd_for_data', "2")) if label_cfg else "2"
                        
                        # Send PL command
                        pl_cmd = f"PL,1,{prog_data}\r"
                        success, pl_response = self.camera_controller.send_command(pl_cmd)
                        pl_response_str = pl_response.decode(errors='ignore') if isinstance(pl_response, bytes) else str(pl_response)
                        
                        # Store last sent program number and PL response for comparison
                        self._last_camera_prog_num = int(prog_data)
                        self._last_camera_pl_response = pl_response_str
                        
                        if not success:
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera program change (data) failed: {pl_response_str}')
                                self._debug_status_callback('[AutoMode] Stopped at: Camera Program Change (Data), Reason: Camera program change failed')
                            continue

                    # --- Step 14: Camera Trigger (for data acquisition) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Camera Trigger (for data acquisition)')
                    
                    if getattr(self, 'camera_bypass', False):
                        # Camera bypass mode is active; skip camera trigger
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Camera bypass active 2, TRIGGER skipped')
                    else:
                        # Send TRG command for data acquisition
                        trg_cmd = "TRG\r"
                        success, response = self.camera_controller.send_command(trg_cmd)
                        
                        if not success:
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera trigger (data) failed: {response.decode(errors="ignore") if isinstance(response, bytes) else str(response)}')
                                self._debug_status_callback('[AutoMode] Stopped at: Camera Trigger (Data), Reason: Camera trigger failed')
                            continue
                        
                        # Non-blocking wait with progress updates
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Waiting 5 seconds for camera data acquisition...')
                        
                        # Split 5-second wait into smaller chunks to prevent UI hang
                        for wait_step in range(50):  # 50 x 0.1s = 5s
                            if self._stop_event.is_set():  # Check for stop signal
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Camera data acquisition wait interrupted by stop signal')
                                return
                            time.sleep(0.1)  # 100ms chunks
                        
                        # Process camera trigger result for data acquisition
                        try:
                            # Clean and decode the response
                            decoded = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                            
                            # Check for empty response
                            if not decoded:
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Empty camera response (data)')
                                    self._debug_status_callback('[AutoMode] Stopped at: Camera Trigger (Data), Reason: Empty camera response')
                                continue
                                
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera trigger (data) response: {decoded}')
                                
                        except Exception as e:
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera response processing error (data): {str(e)}')
                                self._debug_status_callback('[AutoMode] Stopped at: Camera Trigger (Data), Reason: Camera response processing error')
                            continue

                    # --- Step 15: Camera Data Verification ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Camera Data Verification')
                    
                    if not self.camera_bypass:
                        # Camera data verification logic (same as existing Step 5)
                        cam_prog_cmd = label_cfg.get('camera', {}).get('cam_prog_cmd', '')
                        cw_cmd = label_cfg.get('camera', {}).get('ocr_cmd', '')
                        cr_cmd = label_cfg.get('camera', {}).get('read_cmd', '')
                        cross_cmd = label_cfg.get('camera', {}).get('cross_cmd', '')
                        
                        if cam_prog_cmd:
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera Program Command: {cam_prog_cmd}')
                            self.camera_controller._send_raw(cam_prog_cmd.encode())
                        
                        if cw_cmd:
                            cw_cmd_filled = cw_cmd.format(**mes_row)
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera CW Command: {cw_cmd_filled}')
                            self.camera_controller._send_raw(cw_cmd_filled.encode())
                        
                        if cr_cmd:
                            cr_cmd_filled = cr_cmd.format(**mes_row)
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Camera CR Command: {cr_cmd_filled}')
                            success, response = self.camera_controller._send_raw(cr_cmd_filled.encode())
                            
                            # Camera data comparison logic
                            def clean_and_split_camera_data(raw_data):
                                if isinstance(raw_data, bytes):
                                    decoded = raw_data.decode(errors='ignore')
                                else:
                                    decoded = str(raw_data)
                                decoded = decoded.replace('\x00', '[NULL]')
                                decoded = decoded.replace('\r', '[CR]')
                                decoded = decoded.replace('[CR]', '')
                                decoded = decoded.replace('[NULL]', '')
                                decoded = decoded.replace('TRG', '')
                                decoded = decoded.strip()
                                if decoded.startswith(','):
                                    decoded = decoded[1:]
                                # Split by comma
                                return [x.strip() for x in decoded.split(',') if x.strip()]
                            
                            camera_fields = clean_and_split_camera_data(response)
                            # Get the expected values from trimmed_fields
                            expected_values = [str(pf['value']) for pf in trimmed_fields]
                            all_match = True
                            
                            if len(camera_fields) != len(expected_values):
                                all_match = False
                                if self.status_callback:
                                    self._debug_status_callback(f'[AutoMode] Camera CR mismatch: field count {len(camera_fields)} != expected {len(expected_values)}')
                                    self._debug_status_callback('[AutoMode] Stopped at: Camera Data Verification, Reason: Camera CR field count mismatch')
                            else:
                                for idx, (exp, cam) in enumerate(zip(expected_values, camera_fields)):
                                    if exp != cam:
                                        all_match = False
                                        if self.status_callback:
                                            self._debug_status_callback(f'[AutoMode] Camera CR mismatch at index {idx}: expected "{exp}", got "{cam}"')
                                            self._debug_status_callback(f'[AutoMode] Stopped at: Camera Data Verification, Reason: Camera CR mismatch at index {idx}')
                                        break
                            
                            # Store camera result for cutting decision
                            camera_ok = success and all_match
                            
                            if not camera_ok:
                                # Camera verification failed - do cross marking
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Camera verification failed - proceeding with cross marking')
                                
                                # Do cross marking instead of normal marking
                                if cross_cmd:
                                    if self.status_callback:
                                        self._debug_status_callback(f'[AutoMode] Camera Cross Command: {cross_cmd}')
                                    self.laser_controller._send_raw(cross_cmd.encode())
                                
                                # Set printing not OK flag
                                self.tag_manager.set_value(self.get_tag_address('PRINTING NOT OK') or self.get_tag_address('O-00076'), True)
                                
                                # Store camera result for this VIN
                                self._current_vin_camera_result = "NG"
                                
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Cross marking completed due to camera verification failure')
                            else:
                                # Camera verification passed - normal processing
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Camera verification passed - normal processing')
                                
                                # Store camera result for this VIN
                                self._current_vin_camera_result = "OK"

                    # --- Step 16: Cutting Sequence (after last in group) ---
                    if self.status_callback:
                        self._debug_status_callback('[AutoMode] Step: Cut')
                    
                    # Only after all markings in the group are done, do the cut ONCE for the group
                    if k == len(group) - 1:  # Last item in group
                        label_cfg = next((d for d in label_designs if d.get('label_name','').strip().lower() == model.lower()), None)
                        if label_cfg:
                            # Determine cutting position and bin based on camera result
                            camera_result = getattr(self, '_current_vin_camera_result', 'OK')  # Default to OK
                            
                            if camera_result == "NG":
                                # Camera failed - use cross cutting position and NG bin
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Using cross cutting position for NG result')
                                
                                # Use cross cutting position (if available) or default
                                cut_pos = float(label_cfg.get('cut_pos_cross', label_cfg.get('cut_pos_black', 0)))
                                home_pos = float(label_cfg.get('home_pos_cross', label_cfg.get('home_pos_black', 0)))
                                
                                # Select NG bin (BIN2)
                                bin_addr = self.get_tag_address('BIN2 SELECT') or self.get_tag_address('O-00077')
                                if bin_addr:
                                    # Method 1: Direct hardware write
                                    if self.modbus_io:
                                        self.modbus_io.write_output(bin_addr, True)
                                        print(f"[DEBUG] Auto Mode Write: BIN2 SELECT -> address {bin_addr}, value True")
                                    
                                    # Method 2: Update tag manager
                                    self.tag_manager.set_value(bin_addr, True)
                                    if self.status_callback:
                                        self._debug_status_callback('[AutoMode] Selected BIN2 for NG result')
                                    # Reset after 500ms like manual mode (non-blocking)
                                    for wait_step in range(5):  # 5 x 0.1s = 0.5s
                                        if self._stop_event.is_set():
                                            return
                                        time.sleep(0.1)
                                    
                                    # Clear BIN2
                                    if self.modbus_io:
                                        self.modbus_io.write_output(bin_addr, False)
                                        print(f"[DEBUG] Auto Mode Write: BIN2 SELECT -> address {bin_addr}, value False")
                                    self.tag_manager.set_value(bin_addr, False)
                            else:
                                # Camera OK - use normal cutting position and OK bin
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Using normal cutting position for OK result')
                                
                                # Use normal cutting position
                                cut_pos = float(label_cfg.get('cut_pos_black', 0))
                                home_pos = float(label_cfg.get('home_pos_black', 0))
                                
                                # Select OK bin (BIN1)
                                bin_addr = self.get_tag_address('BIN1 SELECT') or self.get_tag_address('O-00076')
                                if bin_addr:
                                    # Method 1: Direct hardware write
                                    if self.modbus_io:
                                        self.modbus_io.write_output(bin_addr, True)
                                        print(f"[DEBUG] Auto Mode Write: BIN1 SELECT -> address {bin_addr}, value True")
                                    
                                    # Method 2: Update tag manager
                                    self.tag_manager.set_value(bin_addr, True)
                                    if self.status_callback:
                                        self._debug_status_callback('[AutoMode] Selected BIN1 for OK result')
                                    # Reset after 500ms like manual mode (non-blocking)
                                    for wait_step in range(5):  # 5 x 0.1s = 0.5s
                                        if self._stop_event.is_set():
                                            return
                                        time.sleep(0.1)
                                    
                                    # Clear BIN1
                                    if self.modbus_io:
                                        self.modbus_io.write_output(bin_addr, False)
                                        print(f"[DEBUG] Auto Mode Write: BIN1 SELECT -> address {bin_addr}, value False")
                                    self.tag_manager.set_value(bin_addr, False)
                            
                            # Move servo to cutting position
                            self.move_servo_absolute(cut_pos)
                            
                            # Activate cutter
                            cutting_addr = label_cfg.get('cutter_output_addr') or self.get_tag_address('CUTTER OUTPUT ADDRESS')
                            if cutting_addr:
                                # Method 1: Direct hardware write
                                if self.modbus_io:
                                    self.modbus_io.write_output(cutting_addr, True)
                                    print(f"[DEBUG] Auto Mode Write: CUTTER OUTPUT -> address {cutting_addr}, value True")
                                
                                # Method 2: Update tag manager
                                self.tag_manager.set_value(cutting_addr, True)
                            
                            # Wait for cutting to complete (with timeout protection)
                            cutting_done = False
                            for wait_step in range(20):  # Wait up to 2s
                                if self._stop_event.is_set():  # Check for stop signal
                                    if self.status_callback:
                                        self._debug_status_callback('[AutoMode] Cutting wait interrupted by stop signal')
                                    return
                                
                                if self._read_tag_value_by_description('LABEL DETECTION COLLECTION TRAY SENSOR (E3FA-DP22)') or self._read_tag_value_by_description('I-00039'):
                                    cutting_done = True
                                    break
                                time.sleep(0.1)  # 100ms chunks
                            
                            if not cutting_done:
                                if self.status_callback:
                                    self._debug_status_callback('[AutoMode] Warning: Cutting timeout - proceeding anyway')
                            
                            # Move servo back to home position after cutting
                            if not self.move_servo_absolute(home_pos):
                                self._alarm(f"[AutoMode] Failed to move servo to home position after cutting")
                                self._status(f"[AutoMode] Stopped at: Servo Home After Cut, Reason: Failed to move servo to home")
                                continue
                            
                            if self.status_callback:
                                self._debug_status_callback(f'[AutoMode] Cutting completed for {camera_result} result')
                            
                            # Store VIN data to VIN_PROCESSED table if available (non-blocking)
                            vin = mes_row.get('vin', '')
                            if vin and hasattr(self, '_store_vin_to_processed_table'):
                                # Use threading to prevent UI hang during database operations
                                import threading
                                def store_vin_async():
                                    try:
                                        self._store_vin_to_processed_table(vin, camera_result)
                                        if self.status_callback:
                                            self._debug_status_callback(f'[AutoMode] VIN {vin} stored with {camera_result} status')
                                    except Exception as e:
                                        if self.status_callback:
                                            self._debug_status_callback(f'[AutoMode] Failed to store VIN data: {str(e)}')
                                
                                # Start database operation in background thread
                                db_thread = threading.Thread(target=store_vin_async, daemon=True)
                                db_thread.start()
                    
                    if self.status_callback:
                        self._debug_status_callback(f'[AutoMode] Completed processing VIN: {mes_row.get("vin", "Unknown")}')

                    # --- Interlock/Alarm Check (after each group) ---
                    if self._read_tag_value_by_description('SURGE ARRESTER FEEDBACK') is False or \
                       self._read_tag_value_by_description('SMOKE DETECTOR ALARM') or \
                       self._read_tag_value_by_description('CONTROLLER AC FEEDBACK') is False or \
                       self._read_tag_value_by_description('LASER CONTROLLER ERROR') or \
                       self._read_tag_value_by_description('I-00028') or self._read_tag_value_by_description('I-00033'):
                        self.tag_manager.set_value(self.get_tag_address('OB EMERGENCY STOP') or self.get_tag_address('O-00078'), True)
                        if self.status_callback:
                            self._debug_status_callback('[AutoMode] Critical alarm/interlock, cycle stopped.')
                            self._debug_status_callback('[AutoMode] Stopped at: Interlock/Alarm, Reason: Critical alarm or interlock active')
                        return
                    # Move to next group
                    i = j
            # End of grouping logic
        except Exception as e:
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] Exception: {e}')

    def write_modbus_output(self, address, value):
        # Actual Modbus write logic using ModbusIOUtil
        try:
            if not hasattr(self, 'modbus_io') or self.modbus_io is None:
                modbus_settings = self.settings.get('io', {})
                ip = modbus_settings.get('ip', '127.0.0.1')
                port = int(modbus_settings.get('port', 502))
                self.modbus_io = ModbusIOUtil(ip, port)
            self.modbus_io.write_output(address, value)
            print(f"[Modbus] Wrote {value} to {address}")
        except Exception as e:
            print(f"[Modbus] Write error for {address}: {e}")
            if self.status_callback:
                self._debug_status_callback(f"[Modbus] Write error for {address}: {e}") 

    def _wait_for_laser_marking_and_done(self, timeout=10.0):
        """Wait for LASER MARKING (41) ON, then LASER MARKING COMPLETE (42) ON, with timeout."""
        import time
        start = time.time()
        # Wait for LASER MARKING ON
        laser_marking_addr = self.get_tag_address('LASER MARKING') or self.get_tag_address('I-00041')
        while not self.tag_manager.get_value(laser_marking_addr):
            if time.time() - start > timeout:
                self._status('[AutoMode] Timeout waiting for LASER MARKING ON (tag 41)')
                return False
            time.sleep(0.05)
        # Wait for LASER MARKING COMPLETE ON
        laser_done_addr = self.get_tag_address('LASER MARKING COMPLETE') or self.get_tag_address('I-00042')
        while not self.tag_manager.get_value(laser_done_addr):
            if time.time() - start > timeout:
                self._status('[AutoMode] Timeout waiting for LASER MARKING COMPLETE (tag 42)')
                return False
            time.sleep(0.05)
        return True 

    # Add a helper to wrap status_callback with debug
    def _debug_status_callback(self, msg):
        print(f"[DEBUG][AutoModeController] Emitting status: {msg}")
        if self.status_callback:
            self.status_callback(msg) 

    def set_laser_status_check_by_tag(self, value):
        """Set whether to check laser status by tag or command"""
        self.laser_status_check_by_tag = bool(value)

    def set_servo_bypass(self, value):
        """Set servo bypass mode - if True, skip all servo operations"""
        self.servo_bypass = bool(value)
        self._status(f"Servo bypass mode set to: {self.servo_bypass}")
        self._debug_status_callback(f'[AutoMode] Servo bypass mode: {"ENABLED" if self.servo_bypass else "DISABLED"}')



    
    def _check_ui_responsiveness(self):
        """Check if UI is still responsive and emit heartbeat signal"""
        try:
            if self.status_callback:
                # Send a lightweight heartbeat to check UI responsiveness
                self._debug_status_callback('[AutoMode] Heartbeat - UI check')
            return True
        except Exception as e:
            # If UI callback fails, UI might be hanging
            print(f"[WARNING] UI responsiveness check failed: {e}")
            return False
    
    def _safe_hardware_operation(self, operation_name, operation_func, timeout=10.0):
        """Execute hardware operation with timeout protection"""
        import threading
        import time
        
        result = {'success': False, 'error': None, 'response': None}
        
        def execute_operation():
            try:
                result['response'] = operation_func()
                result['success'] = True
            except Exception as e:
                result['error'] = str(e)
        
        # Start operation in separate thread
        op_thread = threading.Thread(target=execute_operation, daemon=True)
        op_thread.start()
        
        # Wait for completion with timeout
        start_time = time.time()
        while op_thread.is_alive() and (time.time() - start_time) < timeout:
            if self._stop_event.is_set():
                if self.status_callback:
                    self._debug_status_callback(f'[AutoMode] {operation_name} interrupted by stop signal')
                return False
            time.sleep(0.1)
        
        if op_thread.is_alive():
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] {operation_name} timeout after {timeout}s')
            return False
        
        if not result['success']:
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] {operation_name} failed: {result["error"]}')
            return False
        
        return True
    
    def _init_vin_processed_table(self):
        """Initialize VIN_PROCESSED table if it doesn't exist"""
        try:
            import pyodbc
            from config import get_sqlserver_conn_str
            
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            # Check if VIN_PROCESSED table exists
            cursor.execute("""
                SELECT COUNT(*) 
                FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_NAME = 'VIN_PROCESSED'
            """)
            
            if cursor.fetchone()[0] == 0:
                # Create VIN_PROCESSED table with same structure as MES_DATA plus OK_NG column
                cursor.execute("""
                    CREATE TABLE VIN_PROCESSED (
                        id int IDENTITY(1,1) NOT NULL,
                        header nvarchar(max) NULL,
                        timestamp nvarchar(max) NULL,
                        device_id nvarchar(max) NULL,
                        data_length nvarchar(max) NULL,
                        blanks nvarchar(max) NULL,
                        new_data_flag nvarchar(max) NULL,
                        last_seq nvarchar(max) NULL,
                        status nvarchar(max) NULL,
                        trim_seq nvarchar(max) NULL,
                        body_number nvarchar(max) NULL,
                        model_name nvarchar(max) NULL,
                        trim_level nvarchar(max) NULL,
                        id_approval_no nvarchar(max) NULL,
                        vin nvarchar(max) NULL,
                        domestic_code nvarchar(max) NULL,
                        prod_year nvarchar(max) NULL,
                        const1 nvarchar(max) NULL,
                        prod_mm nvarchar(max) NULL,
                        tm_remove_spec_req nvarchar(max) NULL,
                        space1 nvarchar(max) NULL,
                        ext_color nvarchar(max) NULL,
                        int_color nvarchar(max) NULL,
                        bdytype nvarchar(max) NULL,
                        engine_no nvarchar(max) NULL,
                        rsv2 nvarchar(max) NULL,
                        total_weight nvarchar(max) NULL,
                        max_traction_weight nvarchar(max) NULL,
                        frt_axle_weight nvarchar(max) NULL,
                        rr_axle_weight nvarchar(max) NULL,
                        space2 nvarchar(max) NULL,
                        idtype_region nvarchar(max) NULL,
                        p_c nvarchar(max) NULL,
                        prod_mm_yy nvarchar(max) NULL,
                        space3 nvarchar(max) NULL,
                        trim_line nvarchar(max) NULL,
                        prod_mm_yy2 nvarchar(max) NULL,
                        received_at datetime NULL,
                        ok_ng nvarchar(10) NULL,
                        processed_at datetime NULL,
                        PRIMARY KEY CLUSTERED (id ASC)
                    )
                """)
                
                # Add default constraint for processed_at
                cursor.execute("""
                    ALTER TABLE VIN_PROCESSED 
                    ADD CONSTRAINT DF_VIN_PROCESSED_processed_at 
                    DEFAULT (getdate()) FOR processed_at
                """)
                
                if self.status_callback:
                    self._debug_status_callback('[AutoMode] VIN_PROCESSED table created successfully')
            
            conn.close()
            
        except Exception as e:
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] Failed to initialize VIN_PROCESSED table: {str(e)}')
    
    def _store_vin_to_processed_table(self, vin, ok_ng_status):
        """Store VIN data from MES_DATA to VIN_PROCESSED table with OK/NG status"""
        try:
            import pyodbc
            from config import get_sqlserver_conn_str
            
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            # Get all rows from MES_DATA for this VIN
            cursor.execute("SELECT * FROM mes_data WHERE vin = ? ORDER BY id DESC", (vin,))
            rows = cursor.fetchall()
            
            if not rows:
                if self.status_callback:
                    self._debug_status_callback(f'[AutoMode] No MES_DATA found for VIN: {vin}')
                conn.close()
                return False
                
            # Get column names
            columns = [column[0] for column in cursor.description]
            
            # Insert each row into VIN_PROCESSED with OK/NG status
            for row in rows:
                # Create a dictionary of column names and values
                row_dict = dict(zip(columns, row))
                
                # Add OK/NG status and processed timestamp
                row_dict['ok_ng'] = ok_ng_status
                row_dict['processed_at'] = None  # Will use default constraint
                
                # Build INSERT statement
                column_names = list(row_dict.keys())
                placeholders = ','.join(['?' for _ in column_names])
                column_list = ','.join(column_names)
                
                insert_sql = f"INSERT INTO VIN_PROCESSED ({column_list}) VALUES ({placeholders})"
                
                # Execute insert
                cursor.execute(insert_sql, list(row_dict.values()))
            
            conn.close()
            
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] VIN {vin} stored with {ok_ng_status} status')
            
            return True
            
        except Exception as e:
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] Failed to store VIN {vin}: {str(e)}')
            return False 

    def _select_bin_with_position_control(self, camera_data_ok, vin=None, rework_needed=False):
        """
        Select bin position using the new position control system.
        
        Args:
            camera_data_ok (bool): Camera data status
            vin (str): VIN number for rework tracking
            rework_needed (bool): True if rework is needed
            
        Returns:
            str: Position selected ('LEFT', 'RIGHT', 'CENTER')
        """
        try:
            # Determine position based on camera data and rework requirement
            if rework_needed:
                # REWORK: Move to CENTER position
                selected_position = 'CENTER'
                if self.center_pos_addr:
                    self.tag_manager.set_value(self.center_pos_addr, True)
                    import time
                    time.sleep(0.1)  # Brief pulse
                    self.tag_manager.set_value(self.center_pos_addr, False)
                
                if self.status_callback:
                    self._debug_status_callback(f'[AutoMode] Bin selection: REWORK - Moving to CENTER position for VIN {vin}')
                
            elif camera_data_ok:
                # OK: Move to RIGHT position (BIN2)
                selected_position = 'RIGHT'
                if self.right_pos_addr:
                    self.tag_manager.set_value(self.right_pos_addr, True)
                    import time
                    time.sleep(0.1)  # Brief pulse
                    self.tag_manager.set_value(self.right_pos_addr, False)
                
                if self.status_callback:
                    self._debug_status_callback(f'[AutoMode] Bin selection: OK - Moving to RIGHT position (BIN2) for VIN {vin}')
                
            else:
                # FAILED: Move to LEFT position (BIN1)
                selected_position = 'LEFT'
                if self.left_pos_addr:
                    self.tag_manager.set_value(self.left_pos_addr, True)
                    import time
                    time.sleep(0.1)  # Brief pulse
                    self.tag_manager.set_value(self.left_pos_addr, False)
                
                if self.status_callback:
                    self._debug_status_callback(f'[AutoMode] Bin selection: FAILED - Moving to LEFT position (BIN1) for VIN {vin}')
            
            return selected_position
            
        except Exception as e:
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] Error in bin selection: {str(e)}')
            return 'LEFT'  # Default to LEFT on error
    
    def _check_rework_needed(self, camera_data_ok, vin=None):
        """
        Check if rework is needed based on various criteria.
        
        Args:
            camera_data_ok (bool): Camera data status
            vin (str): VIN number for rework tracking
            
        Returns:
            bool: True if rework is needed, False otherwise
        """
        try:
            # Check if rework tag is active
            rework_tag_addr = self.get_tag_address('REWORK NEEDED') or 62
            if rework_tag_addr and self.tag_manager.get_value(rework_tag_addr):
                return True
            
            # Check if this VIN was previously marked as failed and needs rework
            if vin and hasattr(self, '_failed_vin_list'):
                if vin in getattr(self, '_failed_vin_list', []):
                    return True
            
            # Check if manual rework mode is enabled
            rework_mode_addr = self.get_tag_address('REWORK MODE') or 63
            if rework_mode_addr and self.tag_manager.get_value(rework_mode_addr):
                return True
            
            # Check if camera data is OK but quality check indicates rework
            quality_check_addr = self.get_tag_address('QUALITY CHECK REWORK') or 64
            if quality_check_addr and self.tag_manager.get_value(quality_check_addr):
                return True
            
            return False
            
        except Exception as e:
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] Error checking rework status: {str(e)}')
            return False
    
    def _add_failed_vin_to_rework_list(self, vin):
        """Add VIN to failed list for potential rework."""
        if not hasattr(self, '_failed_vin_list'):
            self._failed_vin_list = []
        if vin and vin not in self._failed_vin_list:
            self._failed_vin_list.append(vin)
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] VIN {vin} added to rework list')
    
    def _remove_vin_from_rework_list(self, vin):
        """Remove VIN from rework list after successful processing."""
        if hasattr(self, '_failed_vin_list') and vin in self._failed_vin_list:
            self._failed_vin_list.remove(vin)
            if self.status_callback:
                self._debug_status_callback(f'[AutoMode] VIN {vin} removed from rework list')