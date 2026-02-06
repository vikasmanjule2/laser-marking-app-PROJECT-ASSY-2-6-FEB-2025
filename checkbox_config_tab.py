"""
Checkbox Configuration Tab
Manages all checkbox states for the MES Marking system with JSON persistence and PyQt signals.
"""

import json
import os
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QCheckBox, QGroupBox, 
    QScrollArea, QLabel, QPushButton, QMessageBox
)
from PyQt5.QtCore import pyqtSignal, QTimer, Qt

class CheckboxConfigTab(QWidget):
    # Signal emitted when checkbox states change
    checkbox_states_changed = pyqtSignal(dict)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_app = parent  # Store reference to main app for role checking
        self.config_file = 'checkbox_config.json'
        self.checkbox_states = {}
        self.checkboxes = {}
        
        # Flag to prevent access control during initialization
        self._loading_config = False
        
        # Initialize auto-save timer first
        self.save_timer = QTimer(self)  # Pass parent to ensure proper initialization
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save_config)
        
        self.init_ui()
        self.load_config()
    
    def _check_admin_access(self):
        """Check if current user has admin role"""
        try:
            if (hasattr(self, 'parent_app') and self.parent_app and 
                hasattr(self.parent_app, 'current_user') and self.parent_app.current_user):
                user_role = self.parent_app.current_user.get('role', '').lower()
                return user_role in ['admin', 'engineer']
            return False
        except Exception:
            return False
    
    def _show_access_denied(self):
        """Show access denied message"""
        QMessageBox.warning(
            self, 
            "Access Denied", 
            "Only Administrators and Engineers can modify checkbox configurations.\n\nCurrent action requires elevated privileges."
        )
        
    def init_ui(self):
        """Initialize the UI"""
        main_layout = QVBoxLayout(self)
        
        # Title
        title = QLabel("Checkbox Configuration")
        title.setStyleSheet("font-size: 16px; font-weight: bold; margin: 10px;")
        main_layout.addWidget(title)
        
        # Access level indicator
        access_level = "Admin/Engineer Access" if self._check_admin_access() else "Read-Only Access"
        access_color = "#27ae60" if self._check_admin_access() else "#e74c3c"
        access_label = QLabel(f"🔐 {access_level}")
        access_label.setStyleSheet(f"color: {access_color}; font-weight: bold; margin: 5px; text-align: center;")
        access_label.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(access_label)
        
        # Scroll area for checkboxes
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout(scroll_widget)
        
        # Define checkbox groups and their checkboxes
        self.checkbox_definitions = {
            "Retentive Settings": [
                ("retentive_checkbox", "Retentive (resume from last step after fault reset)", True),
                ("latch_on_fault_checkbox", "Latch on Fault (Retentive)", True)
            ],
            "Bypass Controls": [
                ("servo_bypass_check", "Servo bypass", False),
                ("Camera_bypass_check", "Camera OCR Data Check", True),
                ("label_present_bypass_check", "Label Present check", False),
                ("color_sensor_bypass_check", "Label Joint Check bypass", False),
                ("job_bypass_check", "Job bypass", False)
            ],
            "Interlock Bypasses": [
                ("interlocks_bypass_check", "Interlocks Bypass", True),
                ("tesa_tape_bypass_check", "TESA Tape Bypass", False),
                ("laser_ready_bypass_check", "Laser Ready Bypass", False),
                ("laser_error_bypass_check", "Laser Error Bypass", False),
                ("servo_ready_bypass_check", "Servo Ready Bypass", False),
                ("laser_marking_bypass_check", "Laser Marking Bypass", False)
            ],
            "Door Bypasses": [
                ("door1_bypass_check", "Door-1 Bypass", True),
                ("door2_bypass_check", "Door-2 Bypass", True),
                ("door3_bypass_check", "Door-3 Bypass", True),
                ("lvdt_bypass_check", "LVDT Bypass", True)
            ],
            "Authentication": [
                ("fault_reset_auth_check", "Require Authentication for Fault Reset", False)
            ]
        }
        
        # Create checkbox groups
        for group_name, checkboxes in self.checkbox_definitions.items():
            group_box = QGroupBox(group_name)
            group_layout = QVBoxLayout()
            
            for checkbox_id, label, default_value in checkboxes:
                checkbox = QCheckBox(label)
                checkbox.setChecked(default_value)
                checkbox.stateChanged.connect(lambda state, cb_id=checkbox_id: self.on_checkbox_changed(cb_id, state))
                
                # Apply special styling for critical bypasses
                if "bypass" in checkbox_id.lower() and "door" not in checkbox_id.lower():
                    checkbox.setStyleSheet("color: #ff6b6b; font-weight: bold;")
                elif "auth" in checkbox_id.lower():
                    checkbox.setStyleSheet("color: #ff9800; font-weight: bold;")
                
                self.checkboxes[checkbox_id] = checkbox
                self.checkbox_states[checkbox_id] = default_value
                if "job" in checkbox_id.lower():
                    checkbox.setEnabled(False)
                    
                group_layout.addWidget(checkbox)
            
            group_box.setLayout(group_layout)
            scroll_layout.addWidget(group_box)
        
        scroll_layout.addStretch()
        scroll.setWidget(scroll_widget)
        main_layout.addWidget(scroll)
        
        # Control buttons
        button_layout = QHBoxLayout()
        
        save_btn = QPushButton("Save Configuration")
        save_btn.clicked.connect(self._save_config_with_permission_check)
        save_btn.setStyleSheet("QPushButton { background-color: #4CAF50; color: white; padding: 8px 16px; border-radius: 4px; }")
        
        load_btn = QPushButton("Reload Configuration")
        load_btn.clicked.connect(self._load_config_with_permission_check)
        load_btn.setStyleSheet("QPushButton { background-color: #2196F3; color: white; padding: 8px 16px; border-radius: 4px; }")
        
        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.clicked.connect(self._reset_to_defaults_with_permission_check)
        reset_btn.setStyleSheet("QPushButton { background-color: #FF9800; color: white; padding: 8px 16px; border-radius: 4px; }")
        
        button_layout.addWidget(save_btn)
        button_layout.addWidget(load_btn)
        button_layout.addWidget(reset_btn)
        button_layout.addStretch()
        
        main_layout.addLayout(button_layout)
    
    def _save_config_with_permission_check(self):
        """Save configuration with admin permission check"""
        if not self._check_admin_access():
            self._show_access_denied()
            return
        self.save_config(show_success=True)
    
    def _load_config_with_permission_check(self):
        """Load configuration with admin permission check"""
        if not self._check_admin_access():
            self._show_access_denied()
            return
        self.load_config()
        QMessageBox.information(self, "Success", "Configuration reloaded successfully!")
    
    def _reset_to_defaults_with_permission_check(self):
        """Reset to defaults with admin permission check"""
        if not self._check_admin_access():
            self._show_access_denied()
            return
        self.reset_to_defaults()
        
    def on_checkbox_changed(self, checkbox_id, state):
        """Handle checkbox state changes"""
        # Skip access control during config loading
        if not self._loading_config:
            # Check admin access for checkbox changes
            if not self._check_admin_access():
                # Revert the checkbox to its previous state
                if checkbox_id in self.checkboxes:
                    previous_state = self.checkbox_states.get(checkbox_id, False)
                    self.checkboxes[checkbox_id].setChecked(previous_state)
                self._show_access_denied()
                return
            
        self.checkbox_states[checkbox_id] = bool(state)
        
        # Emit signal with current states
        self.checkbox_states_changed.emit(self.checkbox_states.copy())
        
        # Schedule auto-save (with safety check)
        if hasattr(self, 'save_timer') and self.save_timer is not None:
            self.save_timer.start(2000)  # Save after 2 seconds of inactivity
        else:
            # Fallback: save immediately if timer is not available
            self.save_config()
        
    def save_config(self, show_success=False):
        """Save checkbox states to JSON file"""
        try:
            with open(self.config_file, 'w') as f:
                json.dump(self.checkbox_states, f, indent=2)
            print(f"[INFO] Checkbox configuration saved to {self.config_file}")
            
            if show_success:
                QMessageBox.information(self, "Success", "Checkbox configuration saved successfully!")
                
        except Exception as e:
            print(f"[ERROR] Failed to save checkbox configuration: {e}")
            QMessageBox.warning(self, "Save Error", f"Failed to save configuration: {e}")
    
    def load_config(self):
        """Load checkbox states from JSON file"""
        try:
            # Set loading flag to prevent access control during initialization
            self._loading_config = True
            
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r') as f:
                    saved_states = json.load(f)
                
                # Update checkbox states and UI
                for checkbox_id, state in saved_states.items():
                    if checkbox_id in self.checkboxes:
                        self.checkbox_states[checkbox_id] = state
                        self.checkboxes[checkbox_id].setChecked(state)
                
                # Emit signal with loaded states
                self.checkbox_states_changed.emit(self.checkbox_states.copy())
                print(f"[INFO] Checkbox configuration loaded from {self.config_file}")
            else:
                print(f"[INFO] No existing configuration file found, using defaults")
                
        except Exception as e:
            print(f"[ERROR] Failed to load checkbox configuration: {e}")
            QMessageBox.warning(self, "Load Error", f"Failed to load configuration: {e}")
        finally:
            # Clear loading flag after configuration is loaded
            self._loading_config = False
    
    def reset_to_defaults(self):
        """Reset all checkboxes to their default values"""
        reply = QMessageBox.question(
            self, "Reset Configuration", 
            "Are you sure you want to reset all checkboxes to their default values?",
            QMessageBox.Yes | QMessageBox.No, 
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            # Reset to defaults
            for group_name, checkboxes in self.checkbox_definitions.items():
                for checkbox_id, label, default_value in checkboxes:
                    if checkbox_id in self.checkboxes:
                        self.checkbox_states[checkbox_id] = default_value
                        self.checkboxes[checkbox_id].setChecked(default_value)
            
            # Emit signal and save
            self.checkbox_states_changed.emit(self.checkbox_states.copy())
            self.save_config()
    
    def get_checkbox_state(self, checkbox_id):
        """Get the current state of a specific checkbox"""
        return self.checkbox_states.get(checkbox_id, False)
    
    def set_checkbox_state(self, checkbox_id, state):
        """Set the state of a specific checkbox"""
        if checkbox_id in self.checkboxes:
            self.checkbox_states[checkbox_id] = bool(state)
            self.checkboxes[checkbox_id].setChecked(bool(state))
            self.checkbox_states_changed.emit(self.checkbox_states.copy())
    
    def get_all_states(self):
        """Get all checkbox states as a dictionary"""
        return self.checkbox_states.copy()
