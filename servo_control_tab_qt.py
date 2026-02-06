import sys
import time
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, 
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QGroupBox, QTabWidget,
    QMessageBox, QTextEdit, QCheckBox, QFrame, QSlider, QProgressBar,
    QTableWidget, QTableWidgetItem, QHeaderView, QSplitter
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
import threading
from PyQt5.QtGui import QFont, QPalette, QColor


from enhanced_servo_control import EnhancedServoControl, STATE_NAMES

class ServoControlTabQt(QWidget):
    """
    Comprehensive servo control tab with professional UI and all functionality from s11.py
    """
    
    # Signals for servo status updates
    servo_status_updated = pyqtSignal(dict)  # Emits complete servo status dictionary
    connection_status_changed = pyqtSignal(bool)  # Emits connection status
    servo_on_status_changed = pyqtSignal(bool)  # Emits servo ON/OFF status
    position_changed = pyqtSignal(float)  # Emits current position
    velocity_changed = pyqtSignal(float)  # Emits current velocity
    state_changed = pyqtSignal(int, str)  # Emits state number and name
    error_status_changed = pyqtSignal(bool, str)  # Emits error status and message
    
    def __init__(self, servo_control=None, parent=None):
        super().__init__(parent)
        self.servo_control = servo_control or EnhancedServoControl()
        self.init_ui()
        self.connect_signals()
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self.update_display)
        
        self.update_timer.start(100)  # Update every 100ms
        # Auto-connect on launch, then turn servo ON after 5 seconds (non-blocking)
        QTimer.singleShot(5000, self._auto_connect_on_launch)

        # self.servo_con_timer.timeout.connect(self.servo_con_timer_fun)
        # self.servo_con_timer.start(100)

        self._connect_in_progress = False
        # Reflect initial connection state (in case already connected)
        try:
            self.on_connection_changed(bool(getattr(self.servo_control, 'is_connected', False)))
        except Exception:
            pass
        
        # Jog state tracking
        self.jogging_positive = False
        self.jogging_negative = False
        
        # Initialize display
        self.update_display()
    
    def init_ui(self):
        """Initialize the user interface"""
        main_layout = QVBoxLayout(self)
        
        # Create tab widget for different control sections
        self.tab_widget = QTabWidget()
        main_layout.addWidget(self.tab_widget)
        
        # Create tabs
        self.create_motion_control_tab()
        self.create_parameters_tab()
        self.create_status_tab()
        self.create_log_tab()
        
        # Status bar at bottom
        self.create_status_bar()
    
    def create_motion_control_tab(self):
        """Create the main motion control tab"""
        motion_widget = QWidget()
        motion_layout = QVBoxLayout(motion_widget)
        
        # Connection and basic control section
        connection_group = QGroupBox("Connection & Basic Control")
        connection_layout = QGridLayout(connection_group)
        
        # Connection controls
        self.connection_status_label = QLabel("Disconnected")
        self.connection_status_label.setStyleSheet("color: red; font-weight: bold;")
        connection_layout.addWidget(QLabel("Status:"), 0, 0)
        connection_layout.addWidget(self.connection_status_label, 0, 1)
        
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.clicked.connect(self.connect_servo)
        connection_layout.addWidget(self.connect_btn, 0, 2)
        
        self.disconnect_btn = QPushButton("Disconnect")
        self.disconnect_btn.clicked.connect(self.disconnect_servo)
        self.disconnect_btn.setEnabled(False)
        connection_layout.addWidget(self.disconnect_btn, 0, 3)
        
        # Servo control
        self.servo_status_label = QLabel("OFF")
        self.servo_status_label.setStyleSheet("color: red; font-weight: bold;")
        connection_layout.addWidget(QLabel("Servo:"), 1, 0)
        connection_layout.addWidget(self.servo_status_label, 1, 1)
        
        self.servo_on_btn = QPushButton("Servo ON")
        self.servo_on_btn.clicked.connect(self.servo_on)
        self.servo_on_btn.setEnabled(False)
        connection_layout.addWidget(self.servo_on_btn, 1, 2)
        
        self.servo_off_btn = QPushButton("Servo OFF")
        self.servo_off_btn.clicked.connect(self.servo_off)
        self.servo_off_btn.setEnabled(False)
        connection_layout.addWidget(self.servo_off_btn, 1, 3)
        
        # Error control
        self.reset_error_btn = QPushButton("Reset Error")
        self.reset_error_btn.clicked.connect(self.reset_error)
        self.reset_error_btn.setEnabled(False)
        connection_layout.addWidget(self.reset_error_btn, 2, 2)
        
        self.clear_error_btn = QPushButton("Clear Error")
        self.clear_error_btn.clicked.connect(self.clear_error)
        self.clear_error_btn.setEnabled(False)
        connection_layout.addWidget(self.clear_error_btn, 2, 3)
        
        # Retry connection button
        self.retry_connect_btn = QPushButton("Retry Connection")
        self.retry_connect_btn.clicked.connect(self.retry_connection)
        self.retry_connect_btn.setStyleSheet("background-color: #ffa500; color: white; font-weight: bold;")
        connection_layout.addWidget(self.retry_connect_btn, 2, 0, 1, 2)
        connection_layout.addWidget(self.clear_error_btn, 2, 3)
        
        motion_layout.addWidget(connection_group)
        
        # Position and motion control section
        position_group = QGroupBox("Position & Motion Control")
        position_layout = QGridLayout(position_group)
        
        # Current position display
        self.position_label = QLabel("0.000")
        self.position_label.setStyleSheet("font-size: 16px; font-weight: bold; color: blue;")
        position_layout.addWidget(QLabel("Current Position:"), 0, 0)
        position_layout.addWidget(self.position_label, 0, 1)
        
        # Target position input
        self.target_position_input = QDoubleSpinBox()
        self.target_position_input.setRange(-1000000, 1000000)
        self.target_position_input.setDecimals(3)
        self.target_position_input.setValue(0)
        position_layout.addWidget(QLabel("Target Position:"), 1, 0)
        position_layout.addWidget(self.target_position_input, 1, 1)
        
        # Move buttons
        self.move_abs_btn = QPushButton("Move Absolute")
        self.move_abs_btn.clicked.connect(self.move_absolute)
        self.move_abs_btn.setEnabled(False)
        position_layout.addWidget(self.move_abs_btn, 1, 2)
        
        self.move_rel_btn = QPushButton("Move Relative")
        self.move_rel_btn.clicked.connect(self.move_relative)
        self.move_rel_btn.setEnabled(False)
        position_layout.addWidget(self.move_rel_btn, 1, 3)
        
        # Home button
        self.home_btn = QPushButton("Home")
        self.home_btn.clicked.connect(self.home_servo)
        self.home_btn.setEnabled(False)
        position_layout.addWidget(self.home_btn, 2, 2)
        
        # Stop buttons
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self.stop_motion)
        self.stop_btn.setEnabled(False)
        position_layout.addWidget(self.stop_btn, 2, 3)
        
        self.emergency_stop_btn = QPushButton("EMERGENCY STOP")
        self.emergency_stop_btn.setStyleSheet("background-color: red; color: white; font-weight: bold;")
        self.emergency_stop_btn.clicked.connect(self.emergency_stop)
        self.emergency_stop_btn.setEnabled(False)
        position_layout.addWidget(self.emergency_stop_btn, 3, 2, 1, 2)
        
        motion_layout.addWidget(position_group)
        
        # Jog control section
        jog_group = QGroupBox("Jog Control")
        jog_layout = QHBoxLayout(jog_group)
        
        self.jog_positive_btn = QPushButton("Jog +")
        self.jog_positive_btn.setCheckable(True)
        self.jog_positive_btn.pressed.connect(lambda: self.start_jog(True))
        self.jog_positive_btn.released.connect(self.stop_jog)
        self.jog_positive_btn.setEnabled(False)
        jog_layout.addWidget(self.jog_positive_btn)
        
        self.jog_negative_btn = QPushButton("Jog -")
        self.jog_negative_btn.setCheckable(True)
        self.jog_negative_btn.pressed.connect(lambda: self.start_jog(False))
        self.jog_negative_btn.released.connect(self.stop_jog)
        self.jog_negative_btn.setEnabled(False)
        jog_layout.addWidget(self.jog_negative_btn)
        
        self.stop_jog_btn = QPushButton("Stop Jog")
        self.stop_jog_btn.clicked.connect(self.stop_jog)
        self.stop_jog_btn.setEnabled(False)
        jog_layout.addWidget(self.stop_jog_btn)
        
        motion_layout.addWidget(jog_group)
        
        # Quick position buttons
        quick_group = QGroupBox("Quick Positions")
        quick_layout = QGridLayout(quick_group)
        
        positions = [0, 1000, 2000, 5000, 10000]
        for i, pos in enumerate(positions):
            btn = QPushButton(f"Move to {pos}")
            btn.clicked.connect(lambda checked, p=pos: self.quick_move(p))
            btn.setEnabled(False)
            quick_layout.addWidget(btn, i // 3, i % 3)
            setattr(self, f'quick_pos_{i}_btn', btn)
        
        motion_layout.addWidget(quick_group)
        
        self.tab_widget.addTab(motion_widget, "Motion Control")
    
    def create_parameters_tab(self):
        """Create the parameters configuration tab"""
        params_widget = QWidget()
        params_layout = QVBoxLayout(params_widget)
        
        # Motion parameters
        motion_params_group = QGroupBox("Motion Parameters")
        motion_params_layout = QGridLayout(motion_params_group)
        
        self.vel_low_spin = QSpinBox()
        self.vel_low_spin.setRange(0, 1000000)
        self.vel_low_spin.setValue(200)
        motion_params_layout.addWidget(QLabel("Velocity Low:"), 0, 0)
        motion_params_layout.addWidget(self.vel_low_spin, 0, 1)
        
        self.vel_high_spin = QSpinBox()
        self.vel_high_spin.setRange(0, 1000000)
        self.vel_high_spin.setValue(800)
        motion_params_layout.addWidget(QLabel("Velocity High:"), 0, 2)
        motion_params_layout.addWidget(self.vel_high_spin, 0, 3)
        
        self.acc_spin = QSpinBox()
        self.acc_spin.setRange(0, 1000000)
        self.acc_spin.setValue(1000)
        motion_params_layout.addWidget(QLabel("Acceleration:"), 1, 0)
        motion_params_layout.addWidget(self.acc_spin, 1, 1)
        
        self.dec_spin = QSpinBox()
        self.dec_spin.setRange(0, 1000000)
        self.dec_spin.setValue(10000)
        motion_params_layout.addWidget(QLabel("Deceleration:"), 1, 2)
        motion_params_layout.addWidget(self.dec_spin, 1, 3)
        
        self.jerk_spin = QSpinBox()
        self.jerk_spin.setRange(0, 1000000)
        self.jerk_spin.setValue(0)
        motion_params_layout.addWidget(QLabel("Jerk:"), 2, 0)
        motion_params_layout.addWidget(self.jerk_spin, 2, 1)
        
        self.apply_motion_params_btn = QPushButton("Apply Motion Parameters")
        self.apply_motion_params_btn.clicked.connect(self.apply_motion_params)
        motion_params_layout.addWidget(self.apply_motion_params_btn, 2, 2, 1, 2)
        
        params_layout.addWidget(motion_params_group)
        
        # Home parameters
        home_params_group = QGroupBox("Home Parameters")
        home_params_layout = QGridLayout(home_params_group)
        
        self.home_cross_distance_spin = QSpinBox()
        self.home_cross_distance_spin.setRange(0, 10000)
        self.home_cross_distance_spin.setValue(100)
        home_params_layout.addWidget(QLabel("Cross Distance:"), 0, 0)
        home_params_layout.addWidget(self.home_cross_distance_spin, 0, 1)
        
        self.home_mode_spin = QSpinBox()
        self.home_mode_spin.setRange(0, 255)
        self.home_mode_spin.setValue(137)
        home_params_layout.addWidget(QLabel("Home Mode:"), 0, 2)
        home_params_layout.addWidget(self.home_mode_spin, 0, 3)
        
        self.home_direction_spin = QSpinBox()
        self.home_direction_spin.setRange(0, 1)
        self.home_direction_spin.setValue(0)
        home_params_layout.addWidget(QLabel("Home Direction:"), 1, 0)
        home_params_layout.addWidget(self.home_direction_spin, 1, 1)
        
        self.apply_home_params_btn = QPushButton("Apply Home Parameters")
        self.apply_home_params_btn.clicked.connect(self.apply_home_params)
        home_params_layout.addWidget(self.apply_home_params_btn, 1, 2, 1, 2)
        
        params_layout.addWidget(home_params_group)
        
        # Jog parameters
        jog_params_group = QGroupBox("Jog Parameters")
        jog_params_layout = QGridLayout(jog_params_group)
        
        self.jog_time_spin = QSpinBox()
        self.jog_time_spin.setRange(0, 10000)
        self.jog_time_spin.setValue(200)
        jog_params_layout.addWidget(QLabel("Jog Time:"), 0, 0)
        jog_params_layout.addWidget(self.jog_time_spin, 0, 1)
        
        self.apply_jog_params_btn = QPushButton("Apply Jog Parameters")
        self.apply_jog_params_btn.clicked.connect(self.apply_jog_params)
        jog_params_layout.addWidget(self.apply_jog_params_btn, 0, 2, 1, 2)
        
        params_layout.addWidget(jog_params_group)
        
        params_layout.addStretch()
        self.tab_widget.addTab(params_widget, "Parameters")
    
    def create_status_tab(self):
        """Create the status monitoring tab"""
        status_widget = QWidget()
        status_layout = QVBoxLayout(status_widget)
        
        # Status display
        status_group = QGroupBox("Real-time Status")
        status_layout_group = QGridLayout(status_group)
        
        # Connection status
        self.status_connection_label = QLabel("Disconnected")
        self.status_connection_label.setStyleSheet("color: red; font-weight: bold;")
        status_layout_group.addWidget(QLabel("Connection:"), 0, 0)
        status_layout_group.addWidget(self.status_connection_label, 0, 1)
        
        # Servo status
        self.status_servo_label = QLabel("OFF")
        self.status_servo_label.setStyleSheet("color: red; font-weight: bold;")
        status_layout_group.addWidget(QLabel("Servo:"), 1, 0)
        status_layout_group.addWidget(self.status_servo_label, 1, 1)
        
        # State
        self.status_state_label = QLabel("Unknown")
        self.status_state_label.setStyleSheet("font-weight: bold;")
        status_layout_group.addWidget(QLabel("State:"), 2, 0)
        status_layout_group.addWidget(self.status_state_label, 2, 1)
        
        # Position
        self.status_position_label = QLabel("0.000")
        self.status_position_label.setStyleSheet("font-size: 14px; font-weight: bold; color: blue;")
        status_layout_group.addWidget(QLabel("Position:"), 3, 0)
        status_layout_group.addWidget(self.status_position_label, 3, 1)
        
        # Command position
        self.status_cmd_position_label = QLabel("0.000")
        status_layout_group.addWidget(QLabel("Command Position:"), 4, 0)
        status_layout_group.addWidget(self.status_cmd_position_label, 4, 1)
        
        # Velocity
        self.status_velocity_label = QLabel("0.000")
        self.status_velocity_label.setStyleSheet("font-weight: bold; color: green;")
        status_layout_group.addWidget(QLabel("Velocity:"), 5, 0)
        status_layout_group.addWidget(self.status_velocity_label, 5, 1)
        
        # Motion complete
        self.status_motion_complete_label = QLabel("Unknown")
        status_layout_group.addWidget(QLabel("Motion Complete:"), 6, 0)
        status_layout_group.addWidget(self.status_motion_complete_label, 6, 1)
        
        status_layout.addWidget(status_group)
        
        # Status summary table
        summary_group = QGroupBox("Status Summary")
        summary_layout = QVBoxLayout(summary_group)
        
        self.status_table = QTableWidget()
        self.status_table.setColumnCount(2)
        self.status_table.setHorizontalHeaderLabels(["Property", "Value"])
        self.status_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.status_table.setRowCount(8)
        
        # Set up table rows
        properties = ["Connected", "Servo ON", "Position", "Velocity", "State", "State Name", "Motion Complete", "Last Error"]
        for i, prop in enumerate(properties):
            self.status_table.setItem(i, 0, QTableWidgetItem(prop))
            self.status_table.setItem(i, 1, QTableWidgetItem("Unknown"))
        
        summary_layout.addWidget(self.status_table)
        status_layout.addWidget(summary_group)
        
        self.tab_widget.addTab(status_widget, "Status")
    
    def create_log_tab(self):
        """Create the log tab"""
        log_widget = QWidget()
        log_layout = QVBoxLayout(log_widget)
        
        # Log display
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(300)
        log_layout.addWidget(QLabel("Event Log:"))
        log_layout.addWidget(self.log_text)
        
        # Log controls
        log_controls_layout = QHBoxLayout()
        
        self.clear_log_btn = QPushButton("Clear Log")
        self.clear_log_btn.clicked.connect(self.clear_log)
        log_controls_layout.addWidget(self.clear_log_btn)
        
        self.save_log_btn = QPushButton("Save Log")
        self.save_log_btn.clicked.connect(self.save_log)
        log_controls_layout.addWidget(self.save_log_btn)
        
        log_layout.addLayout(log_controls_layout)
        log_layout.addStretch()
        
        self.tab_widget.addTab(log_widget, "Log")
    
    def create_status_bar(self):
        """Create status bar at bottom"""
        status_bar_layout = QHBoxLayout()
        
        self.status_message_label = QLabel("Ready")
        self.status_message_label.setStyleSheet("color: blue; font-weight: bold;")
        status_bar_layout.addWidget(self.status_message_label)
        
        status_bar_layout.addStretch()
        
        # Auto-refresh checkbox
        self.auto_refresh_checkbox = QCheckBox("Auto Refresh")
        self.auto_refresh_checkbox.setChecked(True)
        self.auto_refresh_checkbox.stateChanged.connect(self.toggle_auto_refresh)
        status_bar_layout.addWidget(self.auto_refresh_checkbox)
        
        self.layout().addLayout(status_bar_layout)
    
    def connect_signals(self):
        """Connect servo control signals to UI handlers"""
        if self.servo_control:
            self.servo_control.connection_changed.connect(self.on_connection_changed)
            self.servo_control.status_changed.connect(self.on_status_changed)
            self.servo_control.position_changed.connect(self.on_position_changed)
            self.servo_control.velocity_changed.connect(self.on_velocity_changed)
            self.servo_control.state_changed.connect(self.on_state_changed)
            self.servo_control.error_occurred.connect(self.on_error_occurred)
    
    def connect_servo(self):
        """Connect to servo device"""
        try:
            # If already connected, inform and return
            if getattr(self.servo_control, 'is_connected', False):
                QMessageBox.information(self, "Connection Status", "Already connected to servo device.")
                self.log_message("Connect pressed: already connected")
                return
            # Check if servo control is properly initialized
            if not self.servo_control.is_initialized():
                QMessageBox.warning(self, "Initialization Error", 
                    "Servo control not properly initialized. Please check if Advantech DLL is available.")
                self.log_message("Connection failed: Servo control not initialized")
                return
            # Non-blocking connect
            self._connect_async(user_action_label="Connect")
        except Exception as e:
            QMessageBox.critical(self, "Connection Error", f"Failed to connect: {str(e)}")
            self.log_message(f"Connection failed: {str(e)}")
    
    def disconnect_servo(self):
        """Disconnect from servo device"""
        try:
            self.servo_control.disconnect()
            self.log_message("Disconnected from servo device")
        except Exception as e:
            QMessageBox.critical(self, "Disconnection Error", f"Failed to disconnect: {str(e)}")
            self.log_message(f"Disconnection failed: {str(e)}")
    
    def retry_connection(self):
        """Retry connection to servo device"""
        try:
            self.log_message("Retrying connection...")
            # First disconnect if connected
            if self.servo_control.is_connected:
                self.servo_control.disconnect()
                self.log_message("Disconnected for retry")
            # If still connected, inform and return
            if self.servo_control.is_connected:
                self.log_message("Already connected")
                QMessageBox.information(self, "Connection Status", "Already connected to servo device.")
                return True
            # Non-blocking connect
            self._connect_async(user_action_label="Retry Connection")
        except Exception as e:
            QMessageBox.critical(self, "Retry Error", f"Retry connection failed: {str(e)}")
            self.log_message(f"Retry connection failed: {str(e)}")
        return False

    def _connect_async(self, user_action_label: str = "Connect"):
        """Run servo connect in a background thread to avoid UI hangs."""
        if self._connect_in_progress:
            QMessageBox.information(self, "Connection", f"{user_action_label} already in progress...")
            return
        self._connect_in_progress = True
        self.status_message_label.setText(f"{user_action_label} in progress...")
        self.status_message_label.setStyleSheet("color: #cc8800; font-weight: bold;")
        # init_succes = self.servo_control.check_and_reinitialize()
    
    
        # try:
        #     # self.update_timer.stop()
        #     # self.servo_control.close()
        #     # del  self.servo_control
        #     # import gc
        #     # gc.collect()
        #     # QMessageBox.information(self, "Connection Status", "servo deleted")  
        #     def _auto_connect_on_launch2(self):
        #          init_succes = self.servo_control.check_and_reinitialize()
        #          if not init_succes:
        #                QMessageBox.information(self, "Connection Status", "Servo Dll File inittialization Failed")
        #                self._connect_in_progress = False
        #                return
        #          if init_succes:    
        #              QMessageBox.information(self, "Connection Status", "Servo Dll File inittialization Successs")  
        #              QTimer.singleShot(1600, self._auto_connect_on_launch)
        #          # success = self.servo_control.connect()
        #          if getattr(self.servo_control, 'is_connected', False):
        #                  # Already connected; still ensure servo ON after delay
        #                  QTimer.singleShot(5000, self._attempt_servo_on_after_connect)
        #                  return
        #          self._connect_in_progress = False  
        #     self.servo_control = EnhancedServoControl()
        #     QTimer.singleShot(1600, self._auto_connect_on_launch2)

        # except Exception as e:
        #   self.log_message(f"Auto-connect error: {e}")
        #   QMessageBox.information(self, "servo delet ", f"servo deleted{e}") 
      

        def worker():
            success = False
            error_msg = None
            try:

                success = self.servo_control.connect()
            except Exception as e:
                error_msg = str(e)
                QMessageBox.information(self, "Connection Status", f"Servo conectiion {e}")

            def finish():
                self._connect_in_progress = False
                if error_msg:
                    QMessageBox.critical(self, "Connection Error", f"Failed to connect: {error_msg}")
                    self.log_message(f"{user_action_label} failed: {error_msg}")
                    self.status_message_label.setText("Ready")
                    self.status_message_label.setStyleSheet("color: blue; font-weight: bold;")
                    return
                if success:
                    self.log_message("Connected to servo device")
                    self.status_message_label.setText("Connected")
                    self.status_message_label.setStyleSheet("color: green; font-weight: bold;")
                    # Ensure UI buttons/labels reflect connected state immediately
                    self.on_connection_changed(True)
                    # Schedule servo ON after 5 seconds
                    QTimer.singleShot(5000, self._attempt_servo_on_after_connect)
                else:
                    self.log_message("Connection failed: No compatible devices found")
                    QMessageBox.information(self, "Connection Status", "No compatible Advantech devices found. Please check hardware connection.")
                    self.status_message_label.setText("Ready")
                    self.status_message_label.setStyleSheet("color: blue; font-weight: bold;")

            QTimer.singleShot(0, finish)

        threading.Thread(target=worker, daemon=True).start()
    
    def _auto_connect_on_launch(self):
        """Auto-connect shortly after tab loads; then auto servo ON after 5s."""
        # QMessageBox.information(self, "Connection Status", "Auto-connect launched") 
        try:
            if getattr(self.servo_control, 'is_connected', False):
                # Already connected; still ensure servo ON after delay
                QTimer.singleShot(5000, self._attempt_servo_on_after_connect)
                return
            if not self.servo_control.is_initialized():
                self.log_message("Auto-connect skipped: not initialized")
                # QMessageBox.information(self, "Connection Status", "Auto-connect skipped: not initialized")  
                return
            success = self.servo_control.connect()
            if success:
                self.log_message("Auto-connected to servo device")
                # QMessageBox.information(self, "Connection Status", "Auto-connected to servo device")  
                QTimer.singleShot(5000, self._attempt_servo_on_after_connect)
            else:
                self.log_message("Auto-connect failed: device not found")
                # QMessageBox.information(self, "Connection Status", "Auto-connect failed: device not found")  
        except Exception as e:
            self.log_message(f"Auto-connect error: {e}")

    def _attempt_servo_on_after_connect(self):
        """Best-effort servo ON after connection; show message if already ON."""
        try:
            if not getattr(self.servo_control, 'is_connected', False):
                self.log_message("Auto servo ON skipped: not connected")
                # QMessageBox.information(self, "Connection Status", "Auto servo ON skipped: not connected") 
                return
            if getattr(self.servo_control, 'is_servo_on', False):
                self.log_message("Auto servo ON: already ON")
                self.update_timer.start(100)
                # QMessageBox.information(self, "Connection Status", "Auto servo ON: already ON") 
                return
            self.servo_control.servo_on(True)
            self.log_message("Auto servo ON executed")
            # QMessageBox.information(self, "Connection Status", "Auto servo ON executed") 
        except Exception as e:
            self.log_message(f"Auto servo ON failed: {e}")
    
    def servo_on(self):
        """Turn servo ON"""
        try:
            if not self.servo_control.is_connected:
                # QMessageBox.warning(self, "Connection Required", "Please connect to servo device first.")
                self.log_message("Servo ON failed: Not connected")
                return
            
            self.servo_control.servo_on(True)
            self.log_message("Servo turned ON")
        except Exception as e:
            QMessageBox.critical(self, "Servo Error", f"Failed to turn servo ON: {str(e)}")
            self.log_message(f"Servo ON failed: {str(e)}")
    
    def servo_off(self):
        """Turn servo OFF"""
        try:
            self.servo_control.servo_on(False)
            self.log_message("Servo turned OFF")
        except Exception as e:
            QMessageBox.critical(self, "Servo Error", f"Failed to turn servo OFF: {str(e)}")
            self.log_message(f"Servo OFF failed: {str(e)}")
    
    def reset_error(self):
        """Reset servo error"""
        try:
            self.servo_control.reset_error()
            self.log_message("Error reset")
        except Exception as e:
            QMessageBox.critical(self, "Error Reset Failed", f"Failed to reset error: {str(e)}")
            self.log_message(f"Error reset failed: {str(e)}")
    
    def clear_error(self):
        """Clear servo error"""
        try:
            self.servo_control.clear_error()
            self.log_message("Error cleared")
        except Exception as e:
            QMessageBox.critical(self, "Error Clear Failed", f"Failed to clear error: {str(e)}")
            self.log_message(f"Error clear failed: {str(e)}")
    
    def move_absolute(self):
        """Move to absolute position"""
        try:
            position = self.target_position_input.value()
            self.servo_control.move_absolute(position)
            self.log_message(f"Moving to absolute position {position}")
        except Exception as e:
            QMessageBox.critical(self, "Move Error", f"Failed to move absolute: {str(e)}")
            self.log_message(f"Absolute move failed: {str(e)}")
    
    def move_relative(self):
        """Move by relative distance"""
        try:
            distance = self.target_position_input.value()
            self.servo_control.move_relative(distance)
            self.log_message(f"Moving by relative distance {distance}")
        except Exception as e:
            QMessageBox.critical(self, "Move Error", f"Failed to move relative: {str(e)}")
            self.log_message(f"Relative move failed: {str(e)}")
    
    def home_servo(self):
        """Home the servo"""
        try:
            self.servo_control.home()
            self.log_message("Homing started")
        except Exception as e:
            QMessageBox.critical(self, "Home Error", f"Failed to home: {str(e)}")
            self.log_message(f"Home failed: {str(e)}")
    
    def stop_motion(self):
        """Stop motion"""
        try:
            self.servo_control.stop()
            self.log_message("Motion stopped")
        except Exception as e:
            QMessageBox.critical(self, "Stop Error", f"Failed to stop: {str(e)}")
            self.log_message(f"Stop failed: {str(e)}")
    
    def emergency_stop(self):
        """Emergency stop"""
        try:
            self.servo_control.emergency_stop()
            self.log_message("Emergency stop activated")
        except Exception as e:
            QMessageBox.critical(self, "Emergency Stop Error", f"Failed to emergency stop: {str(e)}")
            self.log_message(f"Emergency stop failed: {str(e)}")
    
    def start_jog(self, positive=True):
        """Start jogging"""
        try:
            direction = 1 if positive else 0
            self.servo_control.jog(direction)
            if positive:
                self.jogging_positive = True
                self.jogging_negative = False
            else:
                self.jogging_positive = False
                self.jogging_negative = True
            self.log_message(f"Jogging {'positive' if positive else 'negative'}")
        except Exception as e:
            QMessageBox.critical(self, "Jog Error", f"Failed to start jog: {str(e)}")
            self.log_message(f"Jog start failed: {str(e)}")
    
    def stop_jog(self):
        """Stop jogging"""
        try:
            self.servo_control.stop_jog()
            self.jogging_positive = False
            self.jogging_negative = False
            self.jog_positive_btn.setChecked(False)
            self.jog_negative_btn.setChecked(False)
            self.log_message("Jog stopped")
        except Exception as e:
            QMessageBox.critical(self, "Jog Error", f"Failed to stop jog: {str(e)}")
            self.log_message(f"Jog stop failed: {str(e)}")
    
    def quick_move(self, position):
        """Quick move to predefined position"""
        try:
            self.servo_control.move_absolute(position)
            self.log_message(f"Quick move to position {position}")
        except Exception as e:
            QMessageBox.critical(self, "Quick Move Error", f"Failed to quick move: {str(e)}")
            self.log_message(f"Quick move failed: {str(e)}")
    
    def apply_motion_params(self):
        """Apply motion parameters"""
        try:
            self.servo_control.set_motion_params(
                vel_low=self.vel_low_spin.value(),
                vel_high=self.vel_high_spin.value(),
                acc=self.acc_spin.value(),
                dec=self.dec_spin.value(),
                jerk=self.jerk_spin.value()
            )
            self.log_message("Motion parameters applied")
        except Exception as e:
            QMessageBox.critical(self, "Parameter Error", f"Failed to apply motion parameters: {str(e)}")
            self.log_message(f"Motion parameters failed: {str(e)}")
    
    def apply_home_params(self):
        """Apply home parameters"""
        try:
            self.servo_control.set_home_params(
                cross_distance=self.home_cross_distance_spin.value(),
                mode=self.home_mode_spin.value(),
                direction=self.home_direction_spin.value()
            )
            self.log_message("Home parameters applied")
        except Exception as e:
            QMessageBox.critical(self, "Parameter Error", f"Failed to apply home parameters: {str(e)}")
            self.log_message(f"Home parameters failed: {str(e)}")
    
    def apply_jog_params(self):
        """Apply jog parameters"""
        try:
            self.servo_control.set_jog_params(
                time=self.jog_time_spin.value()
            )
            self.log_message("Jog parameters applied")
        except Exception as e:
            QMessageBox.critical(self, "Parameter Error", f"Failed to apply jog parameters: {str(e)}")
            self.log_message(f"Jog parameters failed: {str(e)}")
    
    def clear_log(self):
        """Clear the log"""
        self.log_text.clear()
        self.log_message("Log cleared")
    
    def save_log(self):
        """Save the log to file"""
        try:
            from PyQt5.QtWidgets import QFileDialog
            filename, _ = QFileDialog.getSaveFileName(self, "Save Log", "", "Text Files (*.txt)")
            if filename:
                with open(filename, 'w') as f:
                    f.write(self.log_text.toPlainText())
                self.log_message(f"Log saved to {filename}")
        except Exception as e:
            QMessageBox.critical(self, "Save Error", f"Failed to save log: {str(e)}")
    
    def toggle_auto_refresh(self, state):
        """Toggle auto refresh"""
        if state == Qt.Checked:
            self.update_timer.start(100)
            self.log_message("Auto refresh enabled")
        else:
            self.update_timer.stop()
            self.log_message("Auto refresh disabled")
    
    def on_connection_changed(self, connected):
        """Handle connection status change"""
        if connected:
            self.connection_status_label.setText("Connected")
            self.connection_status_label.setStyleSheet("color: green; font-weight: bold;")
            self.status_connection_label.setText("Connected")
            self.status_connection_label.setStyleSheet("color: green; font-weight: bold;")
            
            self.connect_btn.setEnabled(False)
            self.disconnect_btn.setEnabled(True)
            self.servo_on_btn.setEnabled(True)
            self.servo_off_btn.setEnabled(True)
            self.reset_error_btn.setEnabled(True)
            self.clear_error_btn.setEnabled(True)
            self.move_abs_btn.setEnabled(True)
            self.move_rel_btn.setEnabled(True)
            self.home_btn.setEnabled(True)
            self.stop_btn.setEnabled(True)
            self.emergency_stop_btn.setEnabled(True)
            self.jog_positive_btn.setEnabled(True)
            self.jog_negative_btn.setEnabled(True)
            self.stop_jog_btn.setEnabled(True)
            
            # Enable quick position buttons
            for i in range(5):
                getattr(self, f'quick_pos_{i}_btn').setEnabled(True)
        else:
            self.connection_status_label.setText("Disconnected")
            self.connection_status_label.setStyleSheet("color: red; font-weight: bold;")
            self.status_connection_label.setText("Disconnected")
            self.status_connection_label.setStyleSheet("color: red; font-weight: bold;")
            
            self.connect_btn.setEnabled(True)
            self.disconnect_btn.setEnabled(False)
            self.servo_on_btn.setEnabled(False)
            self.servo_off_btn.setEnabled(False)
            self.reset_error_btn.setEnabled(False)
            self.clear_error_btn.setEnabled(False)
            self.move_abs_btn.setEnabled(False)
            self.move_rel_btn.setEnabled(False)
            self.home_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)
            self.emergency_stop_btn.setEnabled(False)
            self.jog_positive_btn.setEnabled(False)
            self.jog_negative_btn.setEnabled(False)
            self.stop_jog_btn.setEnabled(False)
            
            # Disable quick position buttons
            for i in range(5):
                getattr(self, f'quick_pos_{i}_btn').setEnabled(False)
    
    def on_status_changed(self, status):
        """Handle status change"""
        self.status_message_label.setText(status)
    
    def on_position_changed(self, position):
        """Handle position change"""
        self.position_label.setText(f"{position:.3f}")
        self.status_position_label.setText(f"{position:.3f}")
    
    def on_velocity_changed(self, velocity):
        """Handle velocity change"""
        self.status_velocity_label.setText(f"{velocity:.3f}")
    
    def on_state_changed(self, state, state_name):
        """Handle state change"""
        self.status_state_label.setText(f"{state} ({state_name})")
        
        # Update motion complete status
        motion_complete = self.servo_control.is_motion_complete()
        self.status_motion_complete_label.setText("Yes" if motion_complete else "No")
    
    def on_error_occurred(self, error):
        """Handle error occurrence"""
        self.log_message(f"ERROR: {error}")
        self.status_message_label.setText(f"Error: {error}")
        self.status_message_label.setStyleSheet("color: red; font-weight: bold;")
    
    def update_display(self):
        """Update all display elements and emit status signals"""
        if not self.servo_control:
            return
        
        try:
            # Get connection status
            is_connected = self.servo_control.is_connected
            
            # Get servo ON/OFF status
            is_servo_on = self.servo_control.is_servo_on
            
            # Get position
            position = self.servo_control.get_position()
            
            # Get velocity
            velocity = self.servo_control.get_velocity()
            
            # Get state
            state = self.servo_control.get_state()
            state_name = self.servo_control.get_state_name()
            
            # Get error status
            error_status = self.servo_control.get_error_status()
            error_message = self.servo_control.get_last_error() or "None"
            
            # Update servo status display
            if is_servo_on:
                self.servo_status_label.setText("ON")
                self.servo_status_label.setStyleSheet("color: green; font-weight: bold;")
                self.status_servo_label.setText("ON")
                self.status_servo_label.setStyleSheet("color: green; font-weight: bold;")
            else:
                self.servo_status_label.setText("OFF")
                self.servo_status_label.setStyleSheet("color: red; font-weight: bold;")
                self.status_servo_label.setText("OFF")
                self.status_servo_label.setStyleSheet("color: red; font-weight: bold;")
            
            # Update position display
            self.position_label.setText(f"{position:.3f}")
            self.status_position_label.setText(f"{position:.3f}")
            
            # Update command position
            cmd_position = self.servo_control.get_command_position()
            self.status_cmd_position_label.setText(f"{cmd_position:.3f}")
            
            # Update velocity display
            self.status_velocity_label.setText(f"{velocity:.3f}")
            
            # Update state display
            self.status_state_label.setText(f"{state} ({state_name})")
            
            # Update motion complete
            motion_complete = self.servo_control.is_motion_complete()
            self.status_motion_complete_label.setText("Yes" if motion_complete else "No")
            
            # Update status table
            summary = self.servo_control.get_status_summary()
            self.status_table.setItem(0, 1, QTableWidgetItem("Yes" if summary['connected'] else "No"))
            self.status_table.setItem(1, 1, QTableWidgetItem("Yes" if summary['servo_on'] else "No"))
            self.status_table.setItem(2, 1, QTableWidgetItem(f"{summary['position']:.3f}"))
            self.status_table.setItem(3, 1, QTableWidgetItem(f"{velocity:.3f}"))
            self.status_table.setItem(4, 1, QTableWidgetItem(str(summary['state'])))
            self.status_table.setItem(5, 1, QTableWidgetItem(summary['state_name']))
            self.status_table.setItem(6, 1, QTableWidgetItem("Yes" if motion_complete else "No"))
            self.status_table.setItem(7, 1, QTableWidgetItem(summary['last_error'] or "None"))
            
            # Emit signals for external monitoring
            self.connection_status_changed.emit(is_connected)
            self.servo_on_status_changed.emit(is_servo_on)
            self.position_changed.emit(position)
            self.velocity_changed.emit(velocity)
            self.state_changed.emit(state, state_name)
            self.error_status_changed.emit(error_status, error_message)
            
            # Emit complete status dictionary
            status_dict = {
                'connected': is_connected,
                'servo_on': is_servo_on,
                'position': position,
                'velocity': velocity,
                'state': state,
                'state_name': state_name,
                'error_status': error_status,
                'error_message': error_message,
                'motion_complete': motion_complete,
                'command_position': cmd_position
            }
            self.servo_status_updated.emit(status_dict)
            
        except Exception as e:
            # Don't show error for display updates to avoid spam
            pass
    
    def log_message(self, message):
        """Add message to log"""
        timestamp = time.strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        # Auto-scroll to bottom
        self.log_text.verticalScrollBar().setValue(self.log_text.verticalScrollBar().maximum())
    
    def closeEvent(self, event):
        """Handle close event"""
        if self.servo_control:
            self.servo_control.close()
        event.accept() 