import sys
import traceback
from datetime import datetime
from PyQt5.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QTabWidget, QMenuBar, QAction, QLabel, QStatusBar, QMessageBox, QDialog, QFileDialog, QInputDialog, QLineEdit, QCheckBox
from PyQt5.QtCore import Qt, QPointF, QTimer
import os
import glob
import json
import globals
# Import project modules
from settings_qt import load_settings, ensure_database
from login_dialog_qt import LoginDialogQt
from tags import TagManager
from alarm_manager_qt import AlarmManager
from unified_modbus_poller import UnifiedModbusPoller
from auto_mode_controller import AutoModeController
from login_dialog_qt import UserManagementDialog
from settings_qt import SettingsDialogQt
from enhanced_servo_control import EnhancedServoControl
from modbus_servo_control import ModbusServoControl
from laser_camera_control import LaserMarkerController, KeyenceCameraController
from modbus_io_util import ModbusIOUtil
from modbus_tag_filter import FilteredTagManager

# Import UI and controller modules
from plant_layout_ui_qt import PlantLayoutUIQt
from tab_access_control_qt import TabAccessControlQt
from tag_management_ui_qt import TagManagementUIQt
from tag_management_ui_qt import ToggleCoilsTabQt
from tag_monitor_ui_qt import TagMonitorUIQt
from io_status_ui_qt import IOStatusUIQt
from alarm_ui_qt import AlarmUIQt, AlarmConfigDialog
from auto_mode_ui_qt import AutoModeUIQt
from logic_controllers_qt import IOManager
from mes_marking import MESMarkingLivePanel


from mes_client_qt import MESClientQt
from mes_data_monitor_ui_qt import MESDataMonitorUIQt
from label_design_tab_qt import LabelDesignTabUIQt
from mes_data_viewer_tab_qt import MESDataViewerTabUIQt
from log_tab_qt import LogTabUIQt
from event_log_tab_qt import EventLogTabUIQt
from performance_tab_qt import PerformanceTabUIQt
from diagnostic_tab_qt import DiagnosticTabUIQt
from lvdt_settings_tab_qt import LvdtSettingsTabQt
from monitor_tab_qt import MonitorTabQt
from auto_monitor_tab_qt import AutoMonitorTabQt
from servo_control_tab_qt import ServoControlTabQt
from lamp_setting import TowerLampControl
from checkbox_config_tab import CheckboxConfigTab

import plant_layout_ui_qt
print("Loaded plant_layout_ui_qt.py from:", plant_layout_ui_qt.__file__)
print("sys.path:", sys.path)

def cleanup_old_crash_logs():
    logs = sorted(glob.glob('crash_log_*.txt'), reverse=True)
    # Keep only the most recent log (if any)
    for log in logs[1:]:
        try:
            os.remove(log)
        except Exception:
            pass

class DeveloperBypassTab(QWidget):
    def __init__(self, interlock_mappings, get_password_callback, bypass_states, parent=None):
        super().__init__(parent)
        self.interlock_mappings = interlock_mappings
        self.get_password_callback = get_password_callback
        self.bypass_states = bypass_states
        layout = QVBoxLayout(self)
        warning = QLabel('<b style="color:red;">DEVELOPER/TESTING ONLY – USE WITH CAUTION!</b>')
        layout.addWidget(warning)
        self.checkboxes = {}
        for desc, addr in interlock_mappings.items():
            cb = QCheckBox(f"Bypass: {desc}")
            cb.setChecked(bypass_states.get(addr, False))
            cb.stateChanged.connect(lambda state, a=addr, d=desc: self._handle_bypass(a, d, state))
            layout.addWidget(cb)
            self.checkboxes[addr] = cb
        layout.addStretch()
    def _handle_bypass(self, addr, desc, state):
        if state:
            pw, ok = QInputDialog.getText(self, "Bypass Interlock", f"Enter password to bypass {desc}", QLineEdit.Password)
            if not ok or not self.get_password_callback(pw):
                QMessageBox.warning(self, "Access Denied", "Incorrect password. Bypass not enabled.")
                self.checkboxes[addr].setChecked(False)
                return
            self.bypass_states[addr] = True
        else:
            self.bypass_states[addr] = False

class MainAppQt(QMainWindow):
    def __init__(self):
        super().__init__()
        self._initialized_successfully = False
        self.settings = load_settings()
        self.db_settings = self.settings.get('database', {})
        self.current_user = None
        self.alarm_configs = self._load_alarm_configs()
        self.modbus_io = None
        self.lvdt_ok = True  # Track LVDT interlock status
        # Ensure DB exists before showing login dialog
        ensure_database(self.db_settings)
        if self._show_login_dialog():
            self._initialize_main_window()
            self._initialized_successfully = True
        else:
            # If login cancelled, close gracefully
            self.close()

    def _show_login_dialog(self):
        db_settings = self.settings.get('database', {})
        login_dialog = LoginDialogQt(db_settings)
        if login_dialog.exec_() == QDialog.Accepted:
            self.current_user = login_dialog.get_user_info()
            # Reload settings in case they were updated during login
            self.settings = load_settings()
            return self.current_user is not None
        return False

    def _load_alarm_configs(self):
        try:
            if os.path.exists('alarms_config.json'):
                with open('alarms_config.json', 'r') as f:
                    return json.load(f)
        except Exception:
            pass
        return []

    def _save_alarm_configs(self):
        try:
            with open('alarms_config.json', 'w') as f:
                json.dump(self.alarm_configs, f, indent=2)
        except Exception:
            pass

    def _initialize_main_window(self):
        self.setWindowTitle(f"SCADA HMI System - Logged in as: {self.current_user['username']} ({self.current_user['role']})")
        self.setGeometry(10, 10, 1920, 1080)
        self.current_theme = 'slate'
        self.modbus_poller = None
        self.modbus_poller_analog = None  # Optional second poller for holding registers

        self.db_settings = self.settings.get('database', {})
        # Ensure SQL Server database and required tables exist
        try:
            ensure_database(self.db_settings)
        except Exception:
            pass
        self.tag_manager = TagManager()
        globals.tag_manager = self.tag_manager
        self.alarm_manager = AlarmManager(self.tag_manager)
        self.tag_manager.load_tags()
        print(f"[DEBUG] Loaded tags in Qt app: {self.tag_manager.tags}")
        self.io_manager = IOManager(self.tag_manager, self.settings)
        # Use actual hardware controllers

        # # Load servo configuration to determine control mode
        # servo_config = self._load_servo_config()
        # servo_mode = servo_config.get('servo_control_mode', 'modbus')
        
        # # Initialize servo control based on configuration
        # try:
        #     if servo_mode == 'direct':
        #         self.servo_control = EnhancedServoControl()
        #         print("[INFO] Enhanced servo control (Direct Advantech) initialized successfully")
        #     else:  # modbus mode
        #         self.servo_control = ModbusServoControl(self.tag_manager, self.modbus_io)
        #         print("[INFO] Modbus servo control (PLC Ladder Logic) initialized successfully")
        # except Exception as e:
        #     print(f"[WARNING] Failed to initialize servo control: {e}")
        #     print("[INFO] Application will continue without servo control functionality")
        #     self.servo_control = None

        self.laser_control = LaserMarkerController()
        self.camera_control = KeyenceCameraController()

        mes_settings = self.settings.get('mes', {})
        self.mes_ip =  mes_settings.get('ip')
        mes_port =  mes_settings.get('port')
        mes_dev_id =  mes_settings.get('device_id')
        self.mes_client = MESClientQt(self.mes_ip,mes_port,mes_dev_id)

        # # --- Create ModbusIOUtil for direct writes BEFORE AutoModeController ---
        # io_settings = self.settings.get('io', {})
        # modbus_settings = self.settings.get('modbus', {})
        # ip = io_settings.get('ip') or modbus_settings.get('ip')
        # port = io_settings.get('port') or modbus_settings.get('port', 502)
        # self.modbus_io = ModbusIOUtil(ip, port)
        
        # # Get poll_interval from settings or use default
        # auto_mode_poll_interval = self.settings.get('auto_mode_poll_interval', 1.0)
        # self.auto_mode_controller = AutoModeController(
        #     self.tag_manager, self.mes_client, self.laser_control, self.camera_control, self.servo_control, self.modbus_io, poll_interval=auto_mode_poll_interval
        # )
        # if self.servo_control is None:
        #     print("[WARNING] Auto mode controller initialized without servo control")
        # self.auto_mode_controller.signals.alarm_update.connect(self.handle_alarm_callback)
        # self.create_banner() # Removed as per edit hint
        self.start_modbus_poller()
        # --- NEW CODE: Start modbus poller and share connection ---
        io_settings = self.settings.get('io', {})
        modbus_settings = self.settings.get('modbus', {})
        ip = io_settings.get('ip') or modbus_settings.get('ip')
        port = io_settings.get('port') or modbus_settings.get('port', 502)
        
        # Start modbus poller first
        self.start_modbus_poller()
        
        # Create ModbusIOUtil using poller's shared connection
        if self.modbus_poller and hasattr(self.modbus_poller, 'get_client'):
            modbus_client = self.modbus_poller.get_client()
            client_lock = self.modbus_poller.get_client_lock()
            if modbus_client:
                self.modbus_io = ModbusIOUtil(modbus_client=modbus_client, client_lock=client_lock)
                print("[INFO] ModbusIOUtil sharing UnifiedModbusPoller connection")
            else:
                # Fallback if poller client not ready yet
                self.modbus_io = ModbusIOUtil(ip, port)
                print("[WARNING] Using separate Modbus connection - poller client not ready")
        else:
            # Fallback: create standalone connection
            self.modbus_io = ModbusIOUtil(ip, port)
            print("[WARNING] Using separate Modbus connection - poller not available")
        # # Load servo configuration to determine control mode
        servo_config = self._load_servo_config()
        servo_mode = servo_config.get('servo_control_mode', 'modbus')
        
        # Initialize servo control based on configuration
        try:
            if servo_mode == 'direct':
                self.servo_control = EnhancedServoControl()
                print("[INFO] Enhanced servo control (Direct Advantech) initialized successfully")
            else:  # modbus mode
                self.servo_control = ModbusServoControl(self.tag_manager, self.modbus_io)
                print("[INFO] Modbus servo control (PLC Ladder Logic) initialized successfully")
        except Exception as e:
            print(f"[WARNING] Failed to initialize servo control: {e}")
            print("[INFO] Application will continue without servo control functionality")
            self.servo_control = None
               
        # Get poll_interval from settings or use default
        auto_mode_poll_interval = self.settings.get('auto_mode_poll_interval', 1.0)
        self.auto_mode_controller = AutoModeController(
            self.tag_manager, self.mes_client, self.laser_control, self.camera_control, self.servo_control, self.modbus_io, poll_interval=auto_mode_poll_interval
        )
        if self.servo_control is None:
            print("[WARNING] Auto mode controller initialized without servo control")
        self.auto_mode_controller.signals.alarm_update.connect(self.handle_alarm_callback)

        self._apply_theme(self.current_theme)
        self.create_menu()
        self.create_status_bar()
        self.create_notebook()
        
        # Start status update timer

        # --- Alarm popup and scroll bar setup ---
        self._init_alarm_bar()
        self.alarm_manager.alarm_triggered.connect(self._on_alarm_triggered)
        self.alarm_manager.alarm_cleared.connect(self._on_alarm_cleared)

        # After notebook/tabs are created, wire up auto mode status monitor
        for i in range(self.notebook.count()):
            tab = self.notebook.widget(i)
            if hasattr(tab, 'update_auto_status_monitor'):
                self.auto_monitor_tab = tab
                break
        if hasattr(self.auto_mode_controller, 'signals') and hasattr(self.auto_mode_controller.signals, 'status_update'):
            self.auto_mode_controller.signals.status_update.connect(self._handle_auto_mode_status_update)

    def _handle_auto_mode_status_update(self, message):
        # Parse message for step/status/stop reason and update auto monitor tab
        # Example: '[AutoMode] Step: Marking', '[AutoMode] Stopped at: Compare, Reason: RX mismatch'
        import re
        step_statuses = {}
        stop_reason = None
        # Simple parsing: look for 'Step: <step>', 'Stopped at: <step>, Reason: <reason>'
        m = re.search(r'Stopped at: ([^,]+), Reason: (.+)', message)
        if m:
            step = m.group(1).strip()
            reason = m.group(2).strip()
            stop_reason = f'Stopped at: {step}\nReason: {reason}'
            step_statuses[step] = f'Error: {reason}'
        elif 'Stopped at:' in message:
            parts = message.split('Stopped at:')
            if len(parts) > 1:
                step = parts[1].strip()
                stop_reason = f'Stopped at: {step}'
                step_statuses[step] = 'Error'
        elif 'Reason:' in message:
            parts = message.split('Reason:')
            if len(parts) > 1:
                reason = parts[1].strip()
                stop_reason = f'Reason: {reason}'
        # For demo, if message contains 'Step: <step>', set that step to 'In Progress...'
        m2 = re.search(r'Step: ([^,\n]+)', message)
        if m2:
            step = m2.group(1).strip()
            step_statuses[step] = 'In Progress...'
        # If message contains 'OK' or 'Success', set all steps to OK
        if 'OK' in message or 'Success' in message:
            if hasattr(self, 'auto_monitor_tab') and self.auto_monitor_tab:
                for step in getattr(self.auto_monitor_tab, 'status_monitor_fields', {}):
                    step_statuses[step] = 'OK'
        # Update the status monitor section
        if hasattr(self, 'auto_monitor_tab') and self.auto_monitor_tab:
            try:
                self.auto_monitor_tab.update_auto_status_monitor(step_statuses, stop_reason)
            except RuntimeError as e:
                print(f"[WARNING] Auto monitor tab UI object deleted: {e}")
        # --- NEW: Append message to both logs ---
        # Plant Layout UI log
        if hasattr(self, 'plant_layout_tab') and self.plant_layout_tab and hasattr(self.plant_layout_tab, 'status_log'):
            try:
                self.plant_layout_tab.status_log.append(message)
            except RuntimeError as e:
                print(f"[WARNING] Plant layout tab status log UI object deleted: {e}")
        # Auto Mode Monitor tab log
        if hasattr(self, 'auto_monitor_tab') and self.auto_monitor_tab and hasattr(self.auto_monitor_tab, 'status_log'):
            try:
                self.auto_monitor_tab.status_log.append(message)
            except RuntimeError as e:
                print(f"[WARNING] Auto monitor tab status log UI object deleted: {e}")

    def start_modbus_poller(self):
        io_settings = self.settings.get('io', {})
        modbus_settings = self.settings.get('modbus', {})
        ip = io_settings.get('ip') or modbus_settings.get('ip')
        port = io_settings.get('port') or modbus_settings.get('port', 502)
        print(f"[DEBUG] Modbus settings: ip={ip}, port={port}")
        print(f"[DEBUG] IO settings: {io_settings}")
        print(f"[DEBUG] Modbus settings: {modbus_settings}")
        if not ip:
            print("Modbus IP not configured. Poller not started.")
            self.statusBar().showMessage("Modbus: IP not configured", 5000)
            return
        try:
            print(f"[DEBUG] Creating UnifiedModbusPoller for {ip}:{port}")
            # Determine if we will run a separate analog poller. If not, include holding_registers in main.
            analog_settings_peek = self.settings.get('analog_io', {}) or {}
            analog_ip_peek = analog_settings_peek.get('ip')
            use_separate_analog = bool(analog_ip_peek)
            include_types_main = ['coil', 'discrete_input', 'input_register']
            if not use_separate_analog:
                include_types_main.append('holding_register')
            # Build filtered tag manager accordingly
            filtered_tm_main = FilteredTagManager(
                self.tag_manager,
                include_types=include_types_main
            )
            self.modbus_poller = UnifiedModbusPoller(
                ip=ip,
                port=port,
                tag_manager=self.tag_manager,
                poll_interval=modbus_settings.get('poll_interval', 0.2),
                implementation=modbus_settings.get('implementation', 'python'),
                service_host=modbus_settings.get('service_host', '127.0.0.1'),
                service_port=modbus_settings.get('service_port', 15020),
                ui_logger=self.log_message
            )
            self.modbus_poller.set_ui_logger(self.log_message)
            print(f"[DEBUG] Starting Modbus poller...")
            self.modbus_poller.start()
            print(f"Modbus poller started for {ip}:{port}.")
            self.statusBar().showMessage(f"Modbus: Started for {ip}:{port}", 3000)
            # Connect the status_changed signal to the slot
            self.modbus_poller.status_notifier.status_changed.connect(self.update_modbus_status)
            print("[DEBUG] Connected status_changed signal to update_modbus_status")
            # self.modbus_io = ModbusIOUtil(ip, port)  # REMOVE this line if present
        except Exception as e:
            error_msg = f"Failed to start Modbus poller: {e}"
            print(f"[ERROR] {error_msg}")
            self.statusBar().showMessage(f"Modbus Error: {error_msg}", 10000)
            QMessageBox.critical(self, "Modbus Error", error_msg)

        # # Optionally start a second poller dedicated to holding registers (analog IO)
        # try:
        #     analog_settings = self.settings.get('analog_io', {}) or {}
        #     analog_ip = analog_settings.get('ip')
        #     analog_port = analog_settings.get('port', 502)
        #     analog_poll_interval = analog_settings.get('poll_interval', modbus_settings.get('poll_interval', 1.0))
        #     analog_impl = analog_settings.get('implementation', modbus_settings.get('implementation', 'python'))
        #     analog_device_label = analog_settings.get('device')  # optional: match tags by tag['device']
        #     if analog_ip:
        #         # Build a filtered tag manager exposing only holding_registers (and optionally matching device label)
        #         def _predicate(tag):
        #             if analog_device_label:
        #                 return (tag.get('device') == analog_device_label)
        #             return True
        #         filtered_tm = FilteredTagManager(self.tag_manager, include_types=['holding_register'], include_predicate=_predicate)
        #         print(f"[DEBUG] Creating Analog UnifiedModbusPoller for {analog_ip}:{analog_port} with {len(filtered_tm.tags)} holding-register tags")
        #         self.modbus_poller_analog = UnifiedModbusPoller(
        #             ip=analog_ip,
        #             port=int(analog_port) if isinstance(analog_port, str) and analog_port.isdigit() else analog_port,
        #             tag_manager=filtered_tm,
        #             poll_interval=analog_poll_interval,
        #             implementation=analog_impl,
        #             service_host=modbus_settings.get('service_host', '127.0.0.1'),
        #             service_port=modbus_settings.get('service_port', 15020),
        #             ui_logger=self.log_message
        #         )
        #         self.modbus_poller_analog.set_ui_logger(self.log_message)
        #         self.modbus_poller_analog.start()
        #         print(f"Analog Modbus poller started for {analog_ip}:{analog_port}.")
        #         self.statusBar().showMessage(f"Analog Modbus: Started for {analog_ip}:{analog_port}", 3000)
        # except Exception as e:
        #     print(f"[ERROR] Failed to start analog Modbus poller: {e}")
    def _load_servo_config(self):
        """Load servo configuration from servo_config.json"""
        try:
            if os.path.exists('servo_config.json'):
                with open('servo_config.json', 'r') as f:
                    return json.load(f)
        except Exception as e:
            print(f"[WARNING] Failed to load servo_config.json: {e}")
        # Return default configuration (Modbus mode)
        return {'servo_control_mode': 'modbus'}

    def handle_alarm_callback(self, message):
        self.statusBar().showMessage(f"ALARM: {message}", 10000)

    def save_project(self):
        # Save plant layout and tag data
        filename, _ = QFileDialog.getSaveFileName(self, "Save Project", "", "Project Files (*.json);;All Files (*)")
        if filename:
            try:
                # Save plant layout (first tab)
                plant_layout_tab = self.notebook.widget(0)
                if hasattr(plant_layout_tab, 'elements'):
                    layout_data = []
                    for element in plant_layout_tab.elements:
                        item = element['item']
                        layout_data.append({
                            'name': item.name, 'icon': item.icon_path, 'tag': item.tag_address,
                            'pos': {'x': item.pos().x(), 'y': item.pos().y()},
                            'size': item.pixmap().width()
                        })
                    with open(filename, 'w') as f:
                        json.dump({'layout': layout_data}, f, indent=4)
                    QMessageBox.information(self, "Success", f"Project saved to {filename}")
                else:
                    QMessageBox.warning(self, "Error", "Plant layout tab not found or invalid.")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to save project: {e}")

    def open_project(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Open Project", "", "Project Files (*.json);;All Files (*)")
        if filename:
            try:
                with open(filename, 'r') as f:
                    data = json.load(f)
                plant_layout_tab = self.notebook.widget(0)
                if hasattr(plant_layout_tab, 'scene') and 'layout' in data:
                    plant_layout_tab.scene.clear()
                    plant_layout_tab.elements.clear()
                    for item in data['layout']:
                        pos = QPointF(item['pos']['x'], item['pos']['y'])
                        plant_layout_tab.add_equipment(item['name'], pos, item['icon'], item['tag'])
                        if 'size' in item and plant_layout_tab.elements:
                            eq_item = plant_layout_tab.elements[-1]['item']
                            pixmap = eq_item.pixmap().scaled(item['size'], item['size'], Qt.KeepAspectRatio, Qt.SmoothTransformation)
                            eq_item.setPixmap(pixmap)
                    QMessageBox.information(self, "Success", f"Project loaded from {filename}")
                else:
                    QMessageBox.warning(self, "Error", "Plant layout tab not found or invalid project file.")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to open project: {e}")

    def _apply_theme(self, theme_name):
        self.current_theme = theme_name
        if theme_name == 'dark':
            # Classic professional dark
            self.setStyleSheet("""
                QMainWindow { background-color: #232629; color: #e6e6e6; }
                QLabel, QMenuBar, QMenu, QStatusBar { color: #e6e6e6; }
                QMenuBar { background: #2b2f33; }
                QMenu { background: #2b2f33; }
                QTabWidget::pane { background: #232629; border: 1px solid #333; }
                QTabBar::tab { background: #3a3f44; color: #e6e6e6; padding: 6px 10px; }
                QTabBar::tab:selected { background: #2b2f33; }
                QPushButton { background: #3a3f44; color: #e6e6e6; border: 1px solid #444; padding: 6px 10px; border-radius: 4px; }
                QPushButton:hover { background: #454b52; }
                QGroupBox { border: 1px solid #444; margin-top: 12px; }
                QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
                QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit { background: #2a2d30; color: #e6e6e6; border: 1px solid #444; border-radius: 3px; }
                QStatusBar { background: #2b2f33; }
            """)
        elif theme_name == 'midnight':
            # Deep charcoal with subtle accents
            self.setStyleSheet("""
                QMainWindow { background-color: #1e1f22; color: #d7dde5; }
                QLabel, QMenuBar, QMenu, QStatusBar { color: #d7dde5; }
                QMenuBar { background: #1b1c1f; }
                QMenu { background: #1b1c1f; }
                QTabWidget::pane { background: #1e1f22; border: 1px solid #2a2b2f; }
                QTabBar::tab { background: #2a2b2f; color: #d7dde5; padding: 6px 10px; }
                QTabBar::tab:selected { background: #212327; }
                QPushButton { background: #2a2b2f; color: #d7dde5; border: 1px solid #3a3c41; padding: 6px 10px; border-radius: 4px; }
                QPushButton:hover { background: #32343a; }
                QGroupBox { border: 1px solid #2a2b2f; margin-top: 12px; }
                QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
                QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit { background: #232529; color: #d7dde5; border: 1px solid #3a3c41; border-radius: 3px; }
                QStatusBar { background: #1b1c1f; }
            """)
        elif theme_name == 'sapphire':
            # Clean blue-accent professional light theme
            self.setStyleSheet("""
                QMainWindow { background-color: #f5f7fb; color: #2a2a2a; }
                QLabel, QMenuBar, QMenu, QStatusBar { color: #2a2a2a; }
                QMenuBar { background: #e9effa; }
                QMenu { background: #ffffff; }
                QTabWidget::pane { background: #ffffff; border: 1px solid #dae2f2; }
                QTabBar::tab { background: #eef3ff; color: #2a2a2a; padding: 6px 10px; border: 1px solid #d6def2; border-bottom: none; }
                QTabBar::tab:selected { background: #ffffff; }
                QPushButton { background: #2f6fed; color: #ffffff; border: 1px solid #2a64d4; padding: 6px 12px; border-radius: 4px; }
                QPushButton:hover { background: #3c7cff; }
                QGroupBox { border: 1px solid #d6def2; margin-top: 12px; }
                QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
                QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit { background: #ffffff; color: #2a2a2a; border: 1px solid #cfd9ee; border-radius: 3px; }
                QStatusBar { background: #e9effa; }
            """)
        elif theme_name == 'slate':
            # Neutral gray professional light
            self.setStyleSheet("""
                QMainWindow { background-color: #f4f4f6; color: #262626; }
                QLabel, QMenuBar, QMenu, QStatusBar { color: #262626; }
                QMenuBar { background: #efeff1; }
                QMenu { background: #ffffff; }
                QTabWidget::pane { background: #ffffff; border: 1px solid #dcdce0; }
                QTabBar::tab { background: #eeeeef; color: #262626; padding: 6px 10px; }
                QTabBar::tab:selected { background: #ffffff; }
                QPushButton { background: #e0e0e3; color: #262626; border: 1px solid #c9c9cd; padding: 6px 10px; border-radius: 4px; }
                QPushButton:hover { background: #d6d6da; }
                QGroupBox { border: 1px solid #dcdce0; margin-top: 12px; }
                QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
                QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit { background: #ffffff; color: #262626; border: 1px solid #cfcfd4; border-radius: 3px; }
                QStatusBar { background: #efeff1; }
            """)
        elif theme_name == 'glass':
            # Glassmorphism-inspired (Qt-compatible, no blur filter)
            # Semi-transparent panels with subtle borders and rounded corners
            self.setStyleSheet("""
                QMainWindow { background-color: #0f141a; color: #e9eef5; }
                QMenuBar { background: rgba(255,255,255,0.05); color: #e9eef5; }
                QMenu { background: rgba(20,24,30,0.85); color: #e9eef5; border: 1px solid rgba(255,255,255,0.10); }
                QStatusBar { background: rgba(255,255,255,0.05); color: #e9eef5; }

                /* Tabs and pane */
                QTabWidget::pane { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12); border-radius: 10px; }
                QTabBar::tab { background: rgba(255,255,255,0.08); color: #e9eef5; padding: 8px 12px; margin: 2px; border: 1px solid rgba(255,255,255,0.12); border-top-left-radius: 8px; border-top-right-radius: 8px; }
                QTabBar::tab:selected { background: rgba(255,255,255,0.12); }

                /* Group panels */
                QGroupBox { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12); border-radius: 10px; margin-top: 12px; }
                QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 2px 6px; background: transparent; color: #f2f6fc; font-weight: 600; }

                /* Inputs */
                QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit {
                    background: rgba(255,255,255,0.10); color: #f2f6fc;
                    border: 1px solid rgba(255,255,255,0.18); border-radius: 8px; padding: 6px 8px;
                }
                QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus {
                    border: 2px solid rgba(99,160,255,0.90); background-color: rgba(99,160,255,0.08);
                }

                /* Buttons */
                QPushButton { background: rgba(255,255,255,0.10); color: #f2f6fc; border: 1px solid rgba(255,255,255,0.18); border-radius: 10px; padding: 6px 12px; font-weight: 600; }
                QPushButton:hover { background: rgba(255,255,255,0.14); }
                QPushButton:pressed { background: rgba(255,255,255,0.18); }
                QPushButton:disabled { color: rgba(255,255,255,0.40); }

                /* Tables */
                QHeaderView::section { background: rgba(255,255,255,0.10); color: #e9eef5; border: 1px solid rgba(255,255,255,0.18); padding: 6px 8px; }
            """)
        elif theme_name == 'high_contrast':
            # Accessibility-friendly high contrast
            self.setStyleSheet("""
                QMainWindow { background-color: #000000; color: #ffffff; }
                QLabel, QMenuBar, QMenu, QStatusBar { color: #ffffff; }
                QMenuBar { background: #000000; }
                QMenu { background: #000000; }
                QTabWidget::pane { background: #000000; border: 2px solid #ffffff; }
                QTabBar::tab { background: #111111; color: #ffffff; padding: 6px 10px; border: 1px solid #ffffff; }
                QTabBar::tab:selected { background: #222222; }
                QPushButton { background: #000000; color: #00ffff; border: 2px solid #00ffff; padding: 6px 10px; border-radius: 4px; }
                QPushButton:hover { background: #111111; }
                QGroupBox { border: 2px solid #ffffff; margin-top: 12px; }
                QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
                QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit { background: #000000; color: #ffffff; border: 1px solid #ffffff; border-radius: 3px; }
                QStatusBar { background: #000000; }
            """)
        else:
            # Default light
            self.setStyleSheet("")
        # Append base UI readability styles (applies across all themes)
        base_css = """
            /* Tabs */
            QTabWidget::tab-bar { left: 8px; right: 8px; }
            QTabBar::tab { font-weight: 600; padding: 10px 18px; min-height: 32px; min-width: 120px; margin-top: 2px; border: 1px solid transparent; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-left: 2px; margin-right: 2px; }
            /* Active tab: light blue background + accent underline */
            QTabBar::tab:selected { background: #e6f0ff; color: #0f2a4d; border-bottom: 3px solid #4c8bf5; }
            /* Inactive tabs have a subtle outline; stronger on hover */
            QTabBar::tab:!selected { border-color: rgba(128,128,128,0.25); }
            QTabBar::tab:!selected:hover { border-color: rgba(76,139,245,0.5); }
            /* Disabled tabs visibly muted */
            QTabBar::tab:disabled { color: #8a8f98; border-color: rgba(128,128,128,0.15); }
            /* Group titles and labels */
            QGroupBox::title { font-weight: 600; }
            QLabel[heading="true"], QLabel#Heading, QLabel.heading { font-weight: 700; font-size: 14px; }
            /* Table headers */
            QHeaderView::section { font-weight: 600; padding: 6px 8px; }
            /* General inputs */
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit { padding: 4px 6px; }
            /* Buttons */
            QPushButton { font-weight: 600; }
        """
        self.setStyleSheet(self.styleSheet() + "\n" + base_css)
        self.statusBar().showMessage(f"Theme set to {theme_name.capitalize()}", 3000)

    def create_menu(self):
        # Clear existing menu bar to prevent duplicates
        self.menuBar().clear()
        menubar = self.menuBar()
        # File menu
        file_menu = menubar.addMenu('&File')
        file_menu.addAction('Settings', self.open_settings)
        file_menu.addSeparator()
        file_menu.addAction('Save Project', self.save_project)
        file_menu.addAction('Open Project', self.open_project)
        file_menu.addSeparator()
        exit_action = QAction('Exit', self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # Theme menu
        theme_menu = menubar.addMenu('&Theme')
        theme_menu.addAction('Light', lambda: self._apply_theme('light'))
        theme_menu.addAction('Dark', lambda: self._apply_theme('dark'))
        theme_menu.addAction('Midnight', lambda: self._apply_theme('midnight'))
        theme_menu.addAction('Sapphire', lambda: self._apply_theme('sapphire'))
        theme_menu.addAction('Slate', lambda: self._apply_theme('slate'))
        theme_menu.addAction('Glass', lambda: self._apply_theme('glass'))
        theme_menu.addAction('High Contrast', lambda: self._apply_theme('high_contrast'))

        # Auto Mode menu
        auto_menu = menubar.addMenu('&Auto Mode')
        auto_menu.addAction('Configure Auto Mode', self.open_auto_mode_config)

        # Alarms menu
        alarm_menu = menubar.addMenu('&Alarms')
        alarm_menu.addAction('Configure Alarms', self.open_alarm_config)

        # Users menu (admin logic will be handled in update_user_menu)
        self.user_menu = menubar.addMenu('&Users')
        self.user_menu.addAction('User Management', self.open_user_management)
        self.user_menu.addAction('Register Fingerprint', self.open_fingerprint_registration)
        self.user_menu.addSeparator()
        self.user_menu.addAction('Logout', self.logout)
        self.update_user_menu()

    # --- Menu action stubs ---
    def open_auto_mode_config(self):
        QMessageBox.information(self, "Auto Mode Config", "Auto Mode configuration dialog not yet implemented.")

    def open_alarm_config(self):
        from alarm_ui_qt import AlarmListDialog
        dlg = AlarmListDialog(self.alarm_configs, self.tag_manager, parent=self)
        if dlg.exec_() == QDialog.Accepted:
            self.alarm_configs = dlg.get_alarms()
            self._save_alarm_configs()
            QMessageBox.information(self, "Alarms Saved", "Alarm configuration updated.")

    def open_user_management(self):
        if self.current_user and self.current_user.get('role') in ['admin', 'engineer']:
            dlg = UserManagementDialog(self.db_settings, parent=self)
            dlg.exec_()
        else:
            QMessageBox.warning(self, "Access Denied", "Only administrators can manage users.")

    def open_fingerprint_registration(self):
        if self.current_user and self.current_user.get('role') == 'admin':
            from login_dialog_qt import FingerprintRegistrationDialogQt
            dlg = FingerprintRegistrationDialogQt(self.db_settings, parent=self)
            dlg.exec_()
        else:
            QMessageBox.warning(self, "Access Denied", "Only administrators can register fingerprints.")

    def logout(self):
        reply = QMessageBox.question(self, "Logout", "Are you sure you want to logout?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            # self.hide()
            # if self.modbus_poller: self.modbus_poller.stop()
            # if hasattr(self, 'modbus_poller_analog') and self.modbus_poller_analog:
            #     try:
            #         self.modbus_poller_analog.stop()
            #     except Exception:
            #         pass
            # if self.auto_mode_controller: self.auto_mode_controller.stop()
            # Clear current user and update UI
            # self.current_user = None
            self.update_user_menu()
            # Show login dialog again
            if self._show_login_dialog():
                # Update window title and status bar with new user info
                self.setWindowTitle(f"SCADA HMI System - Logged in as: {self.current_user['username']} ({self.current_user['role']})")
                if hasattr(self, 'statusBar') and self.statusBar():
                    self.statusBar().showMessage(f"Logged in as: {self.current_user['username']} ({self.current_user['role']})")
                self.update_user_menu()
                # Update tab visibility and permissions based on new user role
                if hasattr(self, 'update_tab_visibility'):
                    self.update_tab_visibility()
                # Update all tabs that need role-based permissions
                self._update_role_based_permissions()
            else:
                sys.exit()

    def update_user_menu(self):
        # Example: disable user management for non-admins
        if hasattr(self, 'current_user') and self.current_user:
            role = self.current_user.get('role', '')
            is_admin_or_engineer = role in ['admin', 'engineer']
            self.user_menu.actions()[0].setEnabled(is_admin_or_engineer)  # User Management
            self.user_menu.actions()[1].setEnabled(is_admin_or_engineer)  # Register Fingerprint
            # Logout should always be enabled when user is logged in
            self.user_menu.actions()[3].setEnabled(True)  # Logout (after separator)
        else:
            # When no user logged in, disable all except logout might not exist yet
            for i, action in enumerate(self.user_menu.actions()):
                action.setEnabled(False)
        
        # Update tab visibility when user changes (only if notebook exists)
        if hasattr(self, 'notebook') and hasattr(self, 'update_tab_visibility'):
            self.update_tab_visibility()

    def create_notebook(self):
        self.notebook = QTabWidget()
        # Ensure tab text is not clipped/elided and allow scrolling when tabs overflow
        try:
            from PyQt5.QtCore import Qt
            self.notebook.setUsesScrollButtons(True)
            self.notebook.setMovable(True)
            if hasattr(self.notebook, 'tabBar') and self.notebook.tabBar():
                self.notebook.tabBar().setElideMode(Qt.ElideNone)
                self.notebook.tabBar().setExpanding(False)
        except Exception:
            pass
        tabs_to_create = {
            'Plant Layout': (PlantLayoutUIQt, [self.tag_manager, self.io_manager, self.auto_mode_controller, self.servo_control, self.laser_control, self.camera_control, self.modbus_poller, self.modbus_io, self], {'mes_client': self.mes_client}),
            'MES Marking': (MESMarkingLivePanel, [self.tag_manager, self.io_manager, self.auto_mode_controller, self.servo_control, self.laser_control, self.camera_control, self.modbus_poller, self.modbus_io, self], {'mes_client': self.mes_client}),
            'Tag Management': (TagManagementUIQt, [self.tag_manager]),
            'Tag Monitor': (TagMonitorUIQt, [self.tag_manager]),
            'IO Status': (IOStatusUIQt, [self.tag_manager]),
            # 'Alarms': (AlarmUIQt, [self.alarm_manager, self.db_settings]),
            # Replace Auto Mode and Monitor tabs with combined tab
            # 'Auto Mode + Monitor': (AutoMonitorTabQt, [self.tag_manager, self.auto_mode_controller]),
            'Servo Control': (ServoControlTabQt, [self.servo_control] if self.servo_control else [None]),
            'Label Settings': (LabelDesignTabUIQt, [self]),
            'MES Data Monitor': (MESDataMonitorUIQt, [self.mes_client]),
            'MES Data Viewer': (MESDataViewerTabUIQt, [self.mes_client]),
            'Alarms': (EventLogTabUIQt, []),
            # 'Log': (LogTabUIQt, []),
            'Performance': (PerformanceTabUIQt, []),
            # 'Diagnostic': (DiagnosticTabUIQt, []),
            # 'Toggle Coils': (ToggleCoilsTabQt, [self.tag_manager, self.modbus_io]),
            'Lamps': (TowerLampControl, [self.modbus_io]),
            'Checkbox Config': (CheckboxConfigTab, [self]),
            'Tab Access Control': (TabAccessControlQt, [self]),
        }
        self.log_tab = None
        self.plant_layout_tab = None
        self.lamps_tab = None
        self.tab_access_control = None
        self.mes_marking = None
        
        # Create all tabs first 
        self.all_tabs = {}
        for name, tab_info in tabs_to_create.items():
            if len(tab_info) == 2:
                creator_class, args = tab_info
                kwargs = {}
            else:
                creator_class, args, kwargs = tab_info
            widget = creator_class(*args, **kwargs)
            self.all_tabs[name] = widget
            if name == 'Log':
                self.log_tab = widget
            elif name == 'Plant Layout':
                self.plant_layout_tab = widget
                # globals.plant_layout_ui = self.plant_layout_tab
                # if 'Plant Layout' in self.all_tabs:
                #    globals.plant_layout_ui =  self.all_tabs['Plant Layout']
            # elif  name == 'MES Marking':
                # self.mes_marking = widget
                # globals.mes_marking_servo_recon_signal = widget.servo_reconect_signal_change
                
            elif name == 'Lamps':
                self.lamps_tab = widget
            elif name == 'Tab Access Control':
                self.tab_access_control = widget
                widget.tab_visibility_changed.connect(self.update_tab_visibility)
            elif name == 'Auto Mode + Monitor':
                self.auto_monitor_tab = widget
            elif name == 'Checkbox Config':
                self.checkbox_config_tab = widget
                # Connect checkbox config changes to MES Marking tab
                if 'MES Marking' in self.all_tabs:
                    widget.checkbox_states_changed.connect(self.all_tabs['MES Marking'].update_checkbox_states)
                    # globals.mes_marking_servo_recon_var  = self.all_tabs['MES Marking'].new_recon
                    
                    
                    
                if 'Plant Layout' in self.all_tabs:
                    widget.checkbox_states_changed.connect(self.all_tabs['Plant Layout'].manual_marking_live_panel.update_checkbox_states)


        # Connect checkbox config to MES Marking if both exist
        if 'Checkbox Config' in self.all_tabs and 'MES Marking' in self.all_tabs:
            self.all_tabs['Checkbox Config'].checkbox_states_changed.connect(
                self.all_tabs['MES Marking'].update_checkbox_states
            )
        
        # Add LVDT Settings tab to all_tabs
        self.lvdt_tab = LvdtSettingsTabQt(self.tag_manager)
        self.lvdt_tab.lvdt_ok_signal.connect(self.on_lvdt_ok_changed)
        self.all_tabs['LVDT Settings'] = self.lvdt_tab
        
        # Add tabs based on user role
        self.update_tab_visibility()
    
    # def update_tab_visibility(self):
    #     """Update tab visibility based on user role and access control settings"""
    #     if not hasattr(self, 'notebook') or not hasattr(self, 'all_tabs'):
    #         return
            
    #     # Remember current tab name before clearing
    #     current_tab_name = None
    #     if self.notebook.count() > 0:
    #         current_index = self.notebook.currentIndex()
    #         if current_index >= 0:
    #             current_tab_name = self.notebook.tabText(current_index)
            
    #     # Clear all tabs first
    #     while self.notebook.count() > 0:
    #         self.notebook.removeTab(0)
        
    #     if not hasattr(self, 'current_user') or not self.current_user:
    #         # No user logged in, show basic tabs
    #         basic_tabs = ['Plant Layout', 'Alarms', 'Event Log']
    #         for tab_name in basic_tabs:
    #             if tab_name in self.all_tabs:
    #                 self.notebook.addTab(self.all_tabs[tab_name], tab_name)
    #         return
        
    #     user_role = self.current_user.get('role', '').lower()
        
    #     # Engineers can see all tabs
    #     if user_role == 'engineer':
    #         for tab_name, widget in self.all_tabs.items():
    #             self.notebook.addTab(widget, tab_name)
    #     else:
    #         # Operators and Admins see only enabled tabs
    #         visible_tabs = []
    #         if self.tab_access_control:
    #             visible_tabs = self.tab_access_control.get_visible_tabs()
    #         else:
    #             # Default: show all tabs if no access control configured
    #             visible_tabs = list(self.all_tabs.keys())
            
    #         # Add visible tabs (excluding Tab Access Control for non-engineers)
    #         for tab_name in visible_tabs:
    #             if tab_name != 'Tab Access Control' and tab_name in self.all_tabs:
    #                 self.notebook.addTab(self.all_tabs[tab_name], tab_name)
        
    #     # --- Add Developer tab for per-interlock bypass ---
    #     if not hasattr(self, 'bypass_states'):
    #         self.bypass_states = {}
    #     def get_password_callback(pw):
    #         # Use admin password check logic (reuse from login or settings)
    #         # For now, accept 'admin' as password (replace with real check)
    #         return pw == 'admin'
    #     interlock_mappings = getattr(self, 'interlock_mappings', None)
    #     if interlock_mappings is None:
    #         # Try to get from PlantLayoutUIQt if not present
    #         if hasattr(self, 'plant_layout_tab'):
    #             interlock_mappings = getattr(self.plant_layout_tab, 'interlock_mappings', {})
    #         else:
    #             interlock_mappings = {
    #                 'TESA TAPE DETECTION SENSOR': 36,
    #                 # 'CUTTER COVER SENSOR': 38,  # Do NOT allow bypass for cutter cover
    #                 'HOME POSITION': 18,
    #                 'LASER CONTROLLER ERROR': 43,
    #                 'FUME EXTRACTOR READY': 45,
    #                 'CONTROLLER AC FEEDBACK': 1,
    #                 'LASER HEAD AC FEEDBACK': 2,
    #                 'MODULAR IO POWER 24VDC': 10,
    #                 'SURGE ARRESTER FEEDBACK': 0,
    #                 'MES HIGH': 32,
    #                 'EMERGENCY 1': 27,
    #                 'EMERGENCY 2': 31,
    #                 'SMOKE DETECTOR ALARM': 33,
    #                 'servo bypass': 85
    #             }
    #     # Remove cutter cover from interlock_mappings if present
    #     interlock_mappings = {k: v for k, v in interlock_mappings.items() if 'CUTTER COVER' not in k.upper()}
    #     from main_app_qt import DeveloperBypassTab
    #     self.developer_tab = DeveloperBypassTab(interlock_mappings, get_password_callback, self.bypass_states)
    #     self.notebook.addTab(self.developer_tab, 'Developer')
    #     self.setCentralWidget(self.notebook)
        
    #     # Restore the previously active tab if it still exists
    #     if current_tab_name:
    #         for i in range(self.notebook.count()):
    #             if self.notebook.tabText(i) == current_tab_name:
    #                 self.notebook.setCurrentIndex(i)
    #                 break

    #     # Connect Lamps tab config_saved -> live headless tower lamp controller
    #     try:
    #         if self.lamps_tab is not None and self.plant_layout_tab is not None:
    #             # Define slot to apply config to live controller
    #             def _apply_lamp_config_to_live(cfg: dict):
    #                 try:
    #                     live = None
    #                     # Prefer VINMarkingLivePanel if present
    #                     if hasattr(self.plant_layout_tab, 'manual_marking_live_panel'):
    #                         live = getattr(self.plant_layout_tab.manual_marking_live_panel, 'tower_lamps', None)
    #                     # Fallback: any attribute named tower_lamps directly
    #                     if live is None and hasattr(self.plant_layout_tab, 'tower_lamps'):
    #                         live = self.plant_layout_tab.tower_lamps
    #                     if live is not None:
    #                         live.config = dict(cfg) if isinstance(cfg, dict) else {}
    #                         live.update_lamps()
    #                 except Exception:
    #                     pass

    #             # Keep a reference to the bound slot to avoid GC in some PyQt versions
    #             self._apply_lamp_config_to_live_slot = _apply_lamp_config_to_live
    #             if hasattr(self.lamps_tab, 'config_saved'):
    #                 self.lamps_tab.config_saved.connect(self._apply_lamp_config_to_live_slot)
    #     except Exception:
    #         pass
        
    #     # Connect servo tab signals to manual marking panel
    #     self._connect_servo_signals_to_manual_panel()
    def update_tab_visibility(self):
        """Update tab visibility based on user role and access control settings"""
        if not hasattr(self, 'notebook') or not hasattr(self, 'all_tabs'):
            return
        
        # Remember current tab name so we can keep selection if still enabled
        current_tab_name = None
        if self.notebook.count() > 0:
            current_index = self.notebook.currentIndex()
            if current_index >= 0:
                current_tab_name = self.notebook.tabText(current_index)

        # Ensure all tabs are added exactly once
        existing_names = {self.notebook.tabText(i) for i in range(self.notebook.count())}
        for tab_name, widget in self.all_tabs.items():
            if tab_name not in existing_names:
                self.notebook.addTab(widget, tab_name)

        # Compute allowed tabs based on role/config without removing any
        if not hasattr(self, 'current_user') or not self.current_user:
            allowed = {'Plant Layout', 'Alarms', 'Event Log'}
        else:
            user_role = self.current_user.get('role', '').lower()
            if user_role == 'engineer':
                allowed = set(self.all_tabs.keys())
            else:
                if self.tab_access_control:
                    allowed = set(self.tab_access_control.get_visible_tabs())
                else:
                    allowed = set(self.all_tabs.keys())
                # Hide access panel from non-engineers
                if 'Tab Access Control' in allowed:
                    allowed.remove('Tab Access Control')

        # Disable click on not-allowed tabs (backend stays alive)
        bar = self.notebook.tabBar()
        for i in range(self.notebook.count()):
            name = self.notebook.tabText(i)
            bar.setTabEnabled(i, name in allowed)

        # --- Add Developer tab for per-interlock bypass --- (add once if missing)
        if not hasattr(self, 'bypass_states'):
            self.bypass_states = {}
        def get_password_callback(pw):
            # Use admin password check logic (reuse from login or settings)
            # For now, accept 'admin' as password (replace with real check)
            return pw == 'admin'
        interlock_mappings = getattr(self, 'interlock_mappings', None)
        if interlock_mappings is None:
            # Try to get from PlantLayoutUIQt if not present
            if hasattr(self, 'plant_layout_tab'):
                interlock_mappings = getattr(self.plant_layout_tab, 'interlock_mappings', {})
            else:
                interlock_mappings = {
                    'TESA TAPE DETECTION SENSOR': 36,
                    # 'CUTTER COVER SENSOR': 38,  # Do NOT allow bypass for cutter cover
                    'HOME POSITION': 18,
                    'LASER CONTROLLER ERROR': 43,
                    'FUME EXTRACTOR READY': 45,
                    'CONTROLLER AC FEEDBACK': 1,
                    'LASER HEAD AC FEEDBACK': 2,
                    'MODULAR IO POWER 24VDC': 10,
                    'SURGE ARRESTER FEEDBACK': 0,
                    'MES HIGH': 32,
                    'EMERGENCY 1': 27,
                    'EMERGENCY 2': 31,
                    'SMOKE DETECTOR ALARM': 33,
                    'servo bypass': 85
                }
        # Remove cutter cover from interlock_mappings if present
        interlock_mappings = {k: v for k, v in interlock_mappings.items() if 'CUTTER COVER' not in k.upper()}
        from main_app_qt import DeveloperBypassTab
        # Add Developer tab only if it's not already present
        names_now = {self.notebook.tabText(i) for i in range(self.notebook.count())}
        if 'Developer' not in names_now:
            self.developer_tab = DeveloperBypassTab(interlock_mappings, get_password_callback, self.bypass_states)
            self.notebook.addTab(self.developer_tab, 'Developer')
        else:
            # If already present, ensure it stays enabled for engineers only (optional)
            for i in range(self.notebook.count()):
                if self.notebook.tabText(i) == 'Developer':
                    # Engineer always enabled; others enabled/disabled per allowed set
                    is_engineer = (
                        getattr(self, 'current_user', None) is not None
                        and isinstance(self.current_user, dict)
                        and str(self.current_user.get('role', '')).lower() == 'engineer'
                    )
                    bar.setTabEnabled(i, ('Developer' in allowed) or is_engineer)
                    break
        self.setCentralWidget(self.notebook)
        
        # Restore the previously active tab if it is still enabled
        if current_tab_name:
            for i in range(self.notebook.count()):
                if self.notebook.tabText(i) == current_tab_name and self.notebook.tabBar().isTabEnabled(i):
                    self.notebook.setCurrentIndex(i)
                    break
        # If current became disabled, switch to first enabled tab
        cur = self.notebook.currentIndex()
        if cur >= 0 and not self.notebook.tabBar().isTabEnabled(cur):
            for i in range(self.notebook.count()):
                if self.notebook.tabBar().isTabEnabled(i):
                    self.notebook.setCurrentIndex(i)
                    break

        # Connect Lamps tab config_saved -> live headless tower lamp controller
        try:
            if self.lamps_tab is not None and self.plant_layout_tab is not None:
                # Define slot to apply config to live controller
                def _apply_lamp_config_to_live(cfg: dict):
                    try:
                        live = None
                        # Prefer VINMarkingLivePanel if present
                        if hasattr(self.plant_layout_tab, 'manual_marking_live_panel'):
                            live = getattr(self.plant_layout_tab.manual_marking_live_panel, 'tower_lamps', None)
                        # Fallback: any attribute named tower_lamps directly
                        if live is None and hasattr(self.plant_layout_tab, 'tower_lamps'):
                            live = self.plant_layout_tab.tower_lamps
                        if live is not None:
                            live.config = dict(cfg) if isinstance(cfg, dict) else {}
                            live.update_lamps()
                    except Exception:
                        pass

                # Keep a reference to the bound slot to avoid GC in some PyQt versions
                self._apply_lamp_config_to_live_slot = _apply_lamp_config_to_live
                if hasattr(self.lamps_tab, 'config_saved'):
                    self.lamps_tab.config_saved.connect(self._apply_lamp_config_to_live_slot)
        except Exception:
            pass
        
        # Connect servo tab signals to manual marking panel
        self._connect_servo_signals_to_manual_panel()

    def create_status_bar(self):
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage(f"Logged in as: {self.current_user['username']} ({self.current_user['role']})")

    
    def open_settings(self):
        dlg = SettingsDialogQt(self.settings, self)
        if dlg.exec_() == QDialog.Accepted:
            # Reload settings after save
            self.settings = dlg.settings
            QMessageBox.information(self, "Settings", "Settings have been updated. Please restart the app for all changes to take effect.")


    
    def closeEvent(self, event):
        reply = QMessageBox.question(self, 'Exit Confirmation', "Are you sure you want to exit?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            if self.modbus_poller: self.modbus_poller.stop()
            if hasattr(self, 'modbus_poller_analog') and self.modbus_poller_analog:
                try:
                    self.modbus_poller_analog.stop()
                except Exception:
                    pass
            if self.auto_mode_controller: self.auto_mode_controller.stop()
            event.accept()
        else:
            event.ignore()



    def log_message(self, message):
        """Log message to status bar and log tab"""
        print(f"[LOG] {message}")
        try:
            if hasattr(self, 'statusBar') and self.statusBar():
                self.statusBar().showMessage(message, 5000)
            if hasattr(self, 'log_tab') and self.log_tab:
                self.log_tab.append_log(message)
        except RuntimeError:
            # Object has been deleted, ignore
            pass

    def update_modbus_status(self, status_str, color):
        """
        Slot: Update Modbus status display in both the main status bar and Plant Layout tab.
        Called by the poller's status_changed signal.
        """
        print(f"[DEBUG] update_modbus_status called with: {status_str}, {color}")
        try:
            if hasattr(self, 'statusBar') and self.statusBar():
                self.statusBar().showMessage(f"Modbus: {status_str}", 5000)
        except RuntimeError:
            # Object has been deleted, ignore
            pass
        # Propagate to Plant Layout tab (if it exists)
        if hasattr(self, 'notebook'):
            plant_layout_tab = self.notebook.widget(0)  # First tab
            if hasattr(plant_layout_tab, 'update_modbus_status'):
                plant_layout_tab.update_modbus_status(status_str, color)
        # Show popup alert if Modbus error (color is red)
        if color == 'red':
            self._show_modbus_error_popup(status_str)

    def _show_modbus_error_popup(self, message):
        from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton
        dlg = QDialog(self)
        dlg.setWindowTitle('Modbus Connection Error')
        dlg.setWindowFlags(dlg.windowFlags() | Qt.FramelessWindowHint | Qt.Tool)
        dlg.setAttribute(Qt.WA_TranslucentBackground)
        layout = QHBoxLayout(dlg)
        # Add icon
        icon_label = QLabel()
        icon_label.setStyleSheet('background: #c00; border-radius: 8px;')
        icon_label.setFixedSize(32, 32)
        layout.addWidget(icon_label)
        # Add message
        msg_label = QLabel(f"<b>MODBUS ERROR:</b> {message}")
        msg_label.setStyleSheet('color: #fff; background: #c00; font-size: 14px; padding: 8px; border-radius: 8px;')
        layout.addWidget(msg_label)
        # Add close button
        close_btn = QPushButton('Close')
        close_btn.setStyleSheet('background: #fff; color: #c00; font-weight: bold; border-radius: 6px; padding: 4px 12px;')
        close_btn.clicked.connect(dlg.accept)
        layout.addWidget(close_btn)
        dlg.setModal(False)
        dlg.adjustSize()
        # Position at top right
        screen = QApplication.primaryScreen().availableGeometry()
        dlg_width = dlg.sizeHint().width()
        dlg_height = dlg.sizeHint().height()
        margin = 20
        x = screen.right() - dlg_width - margin
        y = screen.top() + margin
        dlg.move(x, y)
        dlg.show()
        # Auto-close after 8 seconds
        QTimer.singleShot(8000, dlg.close)
    def _init_alarm_bar(self):
        # Add a scrolling alarm bar at the bottom of the main window
        from PyQt5.QtWidgets import QLabel
        self.alarm_bar = QLabel()
        self.alarm_bar.setStyleSheet('background: #c00; color: #fff; font-size: 16px; padding-left: 12px;')
        self.alarm_bar.setFixedHeight(32)
        self.alarm_bar.setText('')
        self.alarm_bar_timer = QTimer(self)
        self.alarm_bar_timer.timeout.connect(self._scroll_alarm_bar)
        self.alarm_bar_timer.start(120)
        self._alarm_bar_text = ''
        self._alarm_bar_pos = 0
        self.statusBar().setSizeGripEnabled(False)
        self.setStatusBar(self.statusBar())
        self.statusBar().addPermanentWidget(self.alarm_bar, 1)

    def _on_alarm_triggered(self, alarm):
        # Show a professional popup
        self._show_alarm_popup(alarm)
        # Update alarm bar
        self._update_alarm_bar()

    def _on_alarm_cleared(self, alarm):
        self._update_alarm_bar()

    def _show_alarm_popup(self, alarm):
        from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel
        dlg = QDialog(self)
        dlg.setWindowTitle('Alarm Notification')
        dlg.setWindowFlags(dlg.windowFlags() | Qt.FramelessWindowHint | Qt.Tool)
        dlg.setAttribute(Qt.WA_TranslucentBackground)
        layout = QHBoxLayout(dlg)
        # Add icon
        icon_label = QLabel()
        icon_label.setStyleSheet('background: #c00; border-radius: 8px;')
        icon_label.setFixedSize(48, 48)
        layout.addWidget(icon_label)
        # Add message
        msg_label = QLabel(f"<b>ALARM:</b> {alarm.get('message','')}")
        msg_label.setStyleSheet('color: #fff; background: #c00; font-size: 16px; padding: 8px; border-radius: 8px;')
        layout.addWidget(msg_label)
        dlg.setModal(False)
        dlg.adjustSize()
        # Position at top right
        screen = QApplication.primaryScreen().availableGeometry()
        dlg_width = dlg.sizeHint().width()
        dlg_height = dlg.sizeHint().height()
        margin = 20
        x = screen.right() - dlg_width - margin
        y = screen.top() + margin
        dlg.move(x, y)
        dlg.show()
        QTimer.singleShot(4000, dlg.close)

    def _update_alarm_bar(self):
        # Compose a scrolling string of all active alarms
        active_msgs = [a['message'] for a in self.alarm_manager.active_alarms if a['status'] == 'Active']
        if active_msgs:
            self._alarm_bar_text = '   |   '.join(active_msgs)
            self._alarm_bar_pos = 0
        else:
            self._alarm_bar_text = ''
            self._alarm_bar_pos = 0
        self._scroll_alarm_bar()

    def _scroll_alarm_bar(self):
        if self._alarm_bar_text:
            bar = self._alarm_bar_text
            pos = self._alarm_bar_pos
            display = bar[pos:] + '   ' + bar[:pos]
            self.alarm_bar.setText(display[:120])
            self._alarm_bar_pos = (pos + 1) % len(bar)
            self.alarm_bar.setStyleSheet('background: #c00; color: #fff; font-size: 16px; padding-left: 12px;')
        else:
            self.alarm_bar.setText('')

    def on_lvdt_ok_changed(self, ok):
        self.lvdt_ok = ok
        # Update the Plant Layout tab's LVDT status label
        if hasattr(self, 'notebook'):
            plant_layout_tab = self.notebook.widget(0)  # Assuming Plant Layout is the first tab
            if hasattr(plant_layout_tab, 'update_lvdt_status_label'):
                plant_layout_tab.update_lvdt_status_label(ok)

    def _connect_servo_signals_to_manual_panel(self):
        """Connect servo control tab signals to manual marking panel and auto mode UI"""
        try:
            # Find servo control tab
            servo_tab = None
            for i in range(self.notebook.count()):
                tab = self.notebook.widget(i)
                if hasattr(tab, '__class__') and 'ServoControlTabQt' in str(tab.__class__):
                    servo_tab = tab
                    break
            
            if not servo_tab:
                print("[WARNING] Could not find servo control tab for signal connection")
                return
            
            # Find plant layout tab (which contains manual marking panel)
            plant_layout_tab = None
            for i in range(self.notebook.count()):
                tab = self.notebook.widget(i)
                if hasattr(tab, '__class__') and 'PlantLayoutUIQt' in str(tab.__class__):
                    plant_layout_tab = tab
                    break
            
            # Connect signals to manual marking panel and servo monitor tab if plant layout tab exists
            if plant_layout_tab:
                # Find manual marking panel within plant layout
                for child in plant_layout_tab.findChildren(QWidget):
                    if hasattr(child, 'connect_servo_tab_signals'):
                        child.connect_servo_tab_signals(servo_tab)
                        print("[INFO] Connected servo tab signals to manual marking panel")
                        break
                
                # Connect signals to servo monitor tab within plant layout
                if hasattr(plant_layout_tab, 'servo_monitor_tab'):
                    if hasattr(plant_layout_tab.servo_monitor_tab, 'connect_servo_tab_signals'):
                        plant_layout_tab.servo_monitor_tab.connect_servo_tab_signals(servo_tab)
                        print("[INFO] Connected servo tab signals to plant layout servo monitor tab")
            
            # Find auto mode UI tab
            auto_mode_ui_tab = None
            for i in range(self.notebook.count()):
                tab = self.notebook.widget(i)
                if hasattr(tab, '__class__') and 'AutoModeUIQt' in str(tab.__class__):
                    auto_mode_ui_tab = tab
                    break
            
            # Connect signals to auto mode UI if it exists
            if auto_mode_ui_tab:
                if hasattr(auto_mode_ui_tab, 'connect_servo_tab_signals'):
                    auto_mode_ui_tab.connect_servo_tab_signals(servo_tab)
                    print("[INFO] Connected servo tab signals to auto mode UI")
            
            # Find auto monitor tab (combined auto mode + monitor)
            auto_monitor_tab = None
            for i in range(self.notebook.count()):
                tab = self.notebook.widget(i)
                if hasattr(tab, '__class__') and 'AutoMonitorTabQt' in str(tab.__class__):
                    auto_monitor_tab = tab
                    break
            
            # Connect signals to auto monitor tab if it exists
            if auto_monitor_tab:
                if hasattr(auto_monitor_tab, 'connect_servo_tab_signals'):
                    auto_monitor_tab.connect_servo_tab_signals(servo_tab)
                    print("[INFO] Connected servo tab signals to auto monitor tab")
            

                
        except Exception as e:
            print(f"[ERROR] Failed to connect servo signals: {e}")

    def _update_role_based_permissions(self):
        """Update permissions for all tabs based on current user role"""
        try:
            if not hasattr(self, 'current_user') or not self.current_user:
                return
            
            user_role = self.current_user.get('role', '').lower()
            is_admin = user_role == 'admin' or   user_role == 'engineer'
            
            # Update label design tab buttons
            for i in range(self.notebook.count()):
                tab = self.notebook.widget(i)
                tab_name = self.notebook.tabText(i)
                
                # Update Label Design tab buttons
                if 'Label Design' in tab_name or hasattr(tab, '__class__') and 'LabelDesignTabUIQt' in str(tab.__class__):
                    if hasattr(tab, '_update_button_permissions'):
                        tab._update_button_permissions(is_admin)
                
                # Update MES Marking tab buttons
                elif 'MES' in tab_name or hasattr(tab, '__class__') and 'MesMarking' in str(tab.__class__):
                    if hasattr(tab, '_update_button_permissions'):
                        tab._update_button_permissions(is_admin)
                        
        except Exception as e:
            print(f"[ERROR] Failed to update role-based permissions: {e}")

def setup_single_instance(app_name):
    """Check if another instance is running and show warning if needed."""
    import ctypes
    from PyQt5.QtWidgets import QMessageBox, QApplication
    import sys
    
    # Create a unique mutex name
    mutex_name = f"Global\\{app_name}_Mutex"
    
    # Try to create a mutex
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
    last_error = ctypes.windll.kernel32.GetLastError()
    
    # If the mutex already exists, another instance is running
    if last_error == 183:  # ERROR_ALREADY_EXISTS
        # Try to find and bring the existing window to front
        hwnd = ctypes.windll.user32.FindWindowW(None, "MES Application")  # Match your window title
        if hwnd:
            # Restore if minimized
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE = 9
            # Bring to front
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        
        # Show message
        app = QApplication.instance() or QApplication(sys.argv)
        msg = QMessageBox()
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle("Application Already Running")
        msg.setText(f"{app_name} is already running.")
        msg.setInformativeText("The application is already running. Switching to the existing instance.")
        msg.setStandardButtons(QMessageBox.Ok)
        msg.exec_()
        return False
    
    # Clean up the mutex when the application exits
    import atexit
    atexit.register(ctypes.windll.kernel32.ReleaseMutex, mutex)
    atexit.register(ctypes.windll.kernel32.CloseHandle, mutex)
    
    return True

if __name__ == '__main__':
    import sys
    import os
    
    # Set the application name for instance checking
    app_name = "MainApp"
    
    # Check for existing instance
    if not setup_single_instance(app_name):
        sys.exit(1)
        
    # Hide console window when running as .exe
    if getattr(sys, 'frozen', False):
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    
    # sys.excepthook = log_uncaught_exception  # Disable crash log file creation
    app = QApplication(sys.argv)
    cleanup_old_crash_logs() # Call cleanup at startup
    main_app = MainAppQt()

    if main_app._initialized_successfully:
        main_app.show()
        sys.exit(app.exec_())
    else:
        sys.exit()
