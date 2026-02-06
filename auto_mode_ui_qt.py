from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTextEdit, QLabel, QTableWidget, QTableWidgetItem, QHeaderView, QCheckBox)
from PyQt5.QtCore import pyqtSlot, QTimer

class AutoModeUIQt(QWidget):
    def __init__(self, auto_mode_controller, parent=None):
        super().__init__(parent)
        self.auto_mode_controller = auto_mode_controller

        self.setWindowTitle("Auto Mode Control")
        main_layout = QVBoxLayout(self)

        # --- Camera Bypass Checkbox --- #
        self.camera_bypass_checkbox = QCheckBox("Bypass Camera (if checked, camera errors will be ignored)")
        self.camera_bypass_checkbox.stateChanged.connect(self.on_camera_bypass_changed)
        main_layout.addWidget(self.camera_bypass_checkbox)

        # --- Controls --- #
        control_layout = QHBoxLayout()
        self.start_button = QPushButton("Start Auto Mode")
        self.start_button.clicked.connect(self.start_auto_mode)
        self.stop_button = QPushButton("Stop Auto Mode")
        self.stop_button.clicked.connect(self.stop_auto_mode)
        self.stop_button.setEnabled(False)
        self.clear_log_button = QPushButton("Clear Log")
        self.clear_log_button.clicked.connect(self.clear_log)
        
        control_layout.addWidget(self.start_button)
        control_layout.addWidget(self.stop_button)
        control_layout.addStretch()
        control_layout.addWidget(self.clear_log_button)
        main_layout.addLayout(control_layout)

        # --- Status Log --- #
        log_label = QLabel("<b>Status Log</b>")
        main_layout.addWidget(log_label)
        self.status_log = QTextEdit()
        self.status_log.setReadOnly(True)
        main_layout.addWidget(self.status_log)

        # --- Interlock/Process Status Table --- #
        self.status_table = QTableWidget(0, 2)
        self.status_table.setHorizontalHeaderLabels(["Interlock/Process", "Status"])
        self.status_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        main_layout.addWidget(QLabel("<b>Interlock & Process Status</b>"))
        main_layout.addWidget(self.status_table)
        # Example interlocks/processes (replace with real ones as needed)
        self.status_items = [
            {"name": "Servo Ready", "tag": "ServoReady"},
            {"name": "Laser Ready", "tag": "LaserReady"},
            {"name": "Camera Ready", "tag": "CameraReady"},
            {"name": "Safety Interlock", "tag": "SafetyInterlock"},
            {"name": "Auto Mode Enabled", "tag": "AutoModeEnabled"},
        ]
        self.status_table.setRowCount(len(self.status_items))
        # Timer to update status
        self.status_update_timer = QTimer(self)
        self.status_update_timer.timeout.connect(self.update_status_table)
        self.status_update_timer.start(1000)
        self.update_status_table()

        # --- Servo Monitor Section ---
        from PyQt5.QtWidgets import QGroupBox, QGridLayout
        servo_monitor_group = QGroupBox("Servo Monitor")
        servo_monitor_layout = QVBoxLayout(servo_monitor_group)
        
        # Status indicators grid
        status_grid = QGridLayout()
        
        # Connection status
        conn_label = QLabel("Connection:")
        conn_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.auto_servo_conn_status = QLabel("Unknown")
        self.auto_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #222; padding: 4px; border-radius: 3px;")
        status_grid.addWidget(conn_label, 0, 0)
        status_grid.addWidget(self.auto_servo_conn_status, 0, 1)
        
        # Servo ON/OFF status
        servo_on_label = QLabel("Servo ON:")
        servo_on_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.auto_servo_on_status = QLabel("Unknown")
        self.auto_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #222; padding: 4px; border-radius: 3px;")
        status_grid.addWidget(servo_on_label, 0, 2)
        status_grid.addWidget(self.auto_servo_on_status, 0, 3)
        
        # Servo state
        state_label = QLabel("State:")
        state_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.auto_servo_state_status = QLabel("Unknown")
        self.auto_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #222; padding: 4px; border-radius: 3px;")
        status_grid.addWidget(state_label, 1, 0)
        status_grid.addWidget(self.auto_servo_state_status, 1, 1)
        
        # Position display
        pos_label = QLabel("Position:")
        pos_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.auto_servo_position_status = QLabel("0.00")
        self.auto_servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
        status_grid.addWidget(pos_label, 1, 2)
        status_grid.addWidget(self.auto_servo_position_status, 1, 3)
        
        # Velocity display
        vel_label = QLabel("Velocity:")
        vel_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.auto_servo_velocity_status = QLabel("0.00")
        self.auto_servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
        status_grid.addWidget(vel_label, 2, 0)
        status_grid.addWidget(self.auto_servo_velocity_status, 2, 1)
        
        # Error status
        error_label = QLabel("Error:")
        error_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.auto_servo_error_status = QLabel("None")
        self.auto_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
        status_grid.addWidget(error_label, 2, 2)
        status_grid.addWidget(self.auto_servo_error_status, 2, 3)
        
        servo_monitor_layout.addLayout(status_grid)
        
        # Refresh button
        refresh_servo_btn = QPushButton("Refresh Servo Status")
        refresh_servo_btn.setStyleSheet("background: #0090ff; color: white; font-weight: bold; padding: 4px;")
        refresh_servo_btn.clicked.connect(self._refresh_servo_status)
        servo_monitor_layout.addWidget(refresh_servo_btn)
        
        main_layout.addWidget(servo_monitor_group)
        
        # Initialize servo status cache
        self.auto_servo_status_cache = {
            'connected': False,
            'servo_on': False,
            'position': 0.0,
            'velocity': 0.0,
            'state': 0,
            'state_name': 'Unknown',
            'error_status': False,
            'error_message': 'None'
        }
        
        # Start servo status update timer
        self.auto_servo_status_timer = QTimer(self)
        self.auto_servo_status_timer.timeout.connect(self._update_servo_status)
        self.auto_servo_status_timer.start(500)  # Update every 500ms

        # Connect the controller's signal to our logging slot
        if self.auto_mode_controller:
            self.auto_mode_controller.signals.status_update.connect(self.log_status_message)

    def start_auto_mode(self):
        if self.auto_mode_controller:
            self.auto_mode_controller.start()
            self.start_button.setEnabled(False)
            self.stop_button.setEnabled(True)
            self.log_message("Auto mode initiated.")
            self.log_status_message("Auto mode initiated.")

    def stop_auto_mode(self):
        if self.auto_mode_controller:
            self.auto_mode_controller.stop()
            self.start_button.setEnabled(True)
            self.stop_button.setEnabled(False)
            self.log_status_message("Auto mode stopped by user.")

    def clear_log(self):
        self.status_log.clear()

    @pyqtSlot(str)
    def log_status_message(self, message):
        # This method is thread-safe because it's a slot connected to a signal
        self.status_log.append(message)

    def log_message(self, message):
        self.log_status_message(message)

    def update_status_table(self):
        tag_manager = getattr(self.auto_mode_controller, 'tag_manager', None)
        for i, item in enumerate(self.status_items):
            self.status_table.setItem(i, 0, QTableWidgetItem(item["name"]))
            status = "Unknown"
            if tag_manager:
                value = tag_manager.get_value(item["tag"])
                if value is True:
                    status = "ON"
                elif value is False:
                    status = "OFF"
            self.status_table.setItem(i, 1, QTableWidgetItem(status))

    def on_camera_bypass_changed(self, state):
        # Set a flag on the controller to bypass camera checks
        if hasattr(self.auto_mode_controller, 'camera_bypass'):
            self.auto_mode_controller.camera_bypass = bool(state)
        else:
            setattr(self.auto_mode_controller, 'camera_bypass', bool(state))

    def closeEvent(self, event):
        self.stop_auto_mode() # Ensure controller stops when tab is closed
        super().closeEvent(event)

    # --- Servo Monitor Methods ---
    
    def connect_servo_tab_signals(self, servo_tab):
        """Connect to servo control tab signals for status updates"""
        try:
            if servo_tab and hasattr(servo_tab, 'servo_status_updated'):
                servo_tab.servo_status_updated.connect(self._on_servo_status_updated)
                self.log_message("Auto mode UI connected to servo tab signals")
            else:
                self.log_message("Warning: Servo tab not available for signal connection")
        except Exception as e:
            self.log_message(f"Error connecting to servo tab signals: {e}")

    def _on_servo_status_updated(self, status_dict):
        """Handle servo status updates from servo control tab"""
        try:
            # Update internal status cache
            self.auto_servo_status_cache.update(status_dict)
            
            # Trigger UI update
            self._update_servo_status()
        except Exception as e:
            self.log_message(f"Error handling servo status update: {e}")

    def _update_servo_status(self):
        """Update servo status display in real-time"""
        try:
            # Use cached status data
            status = self.auto_servo_status_cache
            
            # Update connection status
            if status['connected']:
                self.auto_servo_conn_status.setText("Connected")
                self.auto_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_servo_conn_status.setText("Disconnected")
                self.auto_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update servo ON/OFF status
            if status['servo_on']:
                self.auto_servo_on_status.setText("ON")
                self.auto_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_servo_on_status.setText("OFF")
                self.auto_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update servo state
            state_text = "Ready" if status['state'] == 1 else "Not Ready" if status['state'] == 0 else f"State {status['state']}"
            if status['state'] == 1:
                self.auto_servo_state_status.setText(state_text)
                self.auto_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_servo_state_status.setText(state_text)
                self.auto_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update position
            self.auto_servo_position_status.setText(f"{status['position']:.2f}")
            self.auto_servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

            # Update velocity
            self.auto_servo_velocity_status.setText(f"{status['velocity']:.2f}")
            self.auto_servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

            # Update error status
            if status['error_status']:
                self.auto_servo_error_status.setText("Error")
                self.auto_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_servo_error_status.setText("None")
                self.auto_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

        except Exception as e:
            self.log_message(f"Error updating servo status display: {e}")
            # Set all status to error state
            self.auto_servo_conn_status.setText("Error")
            self.auto_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_servo_on_status.setText("Error")
            self.auto_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_servo_state_status.setText("Error")
            self.auto_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_servo_position_status.setText("Error")
            self.auto_servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_servo_velocity_status.setText("Error")
            self.auto_servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_servo_error_status.setText("Error")
            self.auto_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

    def _refresh_servo_status(self):
        """Manual refresh of servo status"""
        self._update_servo_status()
        self.log_message("Servo status refreshed manually")

    def get_servo_status_for_auto_mode(self):
        """Get current servo status for auto mode operations"""
        try:
            # Return cached status if available
            if hasattr(self, 'auto_servo_status_cache'):
                return self.auto_servo_status_cache
            
            # Fallback to direct servo controller calls
            if hasattr(self.auto_mode_controller, 'servo_control') and self.auto_mode_controller.servo_control:
                servo_control = self.auto_mode_controller.servo_control
                return {
                    'connected': getattr(servo_control, 'is_connected', False),
                    'servo_on': getattr(servo_control, 'is_servo_on', False),
                    'position': getattr(servo_control, 'get_position', lambda: 0.0)(),
                    'velocity': getattr(servo_control, 'get_velocity', lambda: 0.0)(),
                    'state': getattr(servo_control, 'get_state', lambda: 0)(),
                    'state_name': getattr(servo_control, 'get_state_name', lambda: 'Unknown')(),
                    'error_status': getattr(servo_control, 'get_error_status', lambda: False)(),
                    'error_message': getattr(servo_control, 'get_last_error', lambda: 'None')()
                }
            
            return None
        except Exception as e:
            self.log_message(f"Error getting servo status: {e}")
            return None
