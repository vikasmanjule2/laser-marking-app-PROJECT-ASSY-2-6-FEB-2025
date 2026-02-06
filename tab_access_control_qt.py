import json
import os
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFrame, QGridLayout,
    QGroupBox, QScrollArea, QSizePolicy, QMessageBox, QCheckBox
)
from PyQt5.QtCore import Qt, pyqtSignal


class TabAccessControlQt(QWidget):
    """Tab Access Control for Engineers - Controls which tabs are visible to operators/admins"""
    
    tab_visibility_changed = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_app = parent
        self.config_file = "tab_access_config.json"
        self.tab_checkboxes = {}
        self.init_ui()
        self.load_config()
    
    def init_ui(self):
        """Initialize the UI"""
        layout = QVBoxLayout(self)
        
        # Title
        title = QLabel("Tab Access Control")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #2c3e50; margin: 10px;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # Info label
        info_label = QLabel("Control which tabs are visible to Operators and Admins.\nEngineers can always see all tabs.")
        info_label.setStyleSheet("color: #7f8c8d; margin: 5px; font-style: italic;")
        info_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(info_label)
        
        # Scroll area for checkboxes
        scroll = QScrollArea()
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout(scroll_widget)
        
        # Tab visibility group
        visibility_group = QGroupBox("Tab Visibility Settings")
        visibility_layout = QGridLayout(visibility_group)
        
        # Define all tabs that can be controlled
        self.controllable_tabs = [
            'Plant Layout',
            'Tag Management', 
            'Tag Monitor',
            'IO Status',
            'Alarms',
            'Auto Mode + Monitor',
            'Servo Control',
            'Label Settings',
            'MES Data Monitor',
            'MES Data Viewer',
            'Event Log',
            'Log',
            'Performance',
            'Diagnostic',
            'MES Marking',
            'Toggle Coils',
            'Lamps',
            'LVDT Settings',
            'Checkbox Config'
        ]
        
        # Create checkboxes for each tab
        row = 0
        col = 0
        for tab_name in self.controllable_tabs:
            checkbox = QCheckBox(tab_name)
            checkbox.setChecked(True)  # Default: all tabs visible
            checkbox.stateChanged.connect(self.on_checkbox_changed)
            
            self.tab_checkboxes[tab_name] = checkbox
            visibility_layout.addWidget(checkbox, row, col)
            
            col += 1
            if col >= 3:  # 3 columns
                col = 0
                row += 1
        
        scroll_layout.addWidget(visibility_group)
        
        # Control buttons
        button_layout = QHBoxLayout()
        
        self.select_all_btn = QPushButton("Select All")
        self.select_all_btn.clicked.connect(self.select_all_tabs)
        
        self.select_none_btn = QPushButton("Select None")
        self.select_none_btn.clicked.connect(self.select_no_tabs)
        
        self.save_btn = QPushButton("Save Configuration")
        self.save_btn.clicked.connect(self.save_config)
        self.save_btn.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; padding: 8px;")
        
        button_layout.addWidget(self.select_all_btn)
        button_layout.addWidget(self.select_none_btn)
        button_layout.addStretch()
        button_layout.addWidget(self.save_btn)
        
        scroll_layout.addLayout(button_layout)
        
        scroll.setWidget(scroll_widget)
        layout.addWidget(scroll)
    
    def on_checkbox_changed(self):
        """Handle checkbox state changes"""
        self.tab_visibility_changed.emit()
    
    def select_all_tabs(self):
        """Select all tab checkboxes"""
        for checkbox in self.tab_checkboxes.values():
            checkbox.setChecked(True)
    
    def select_no_tabs(self):
        """Deselect all tab checkboxes"""
        for checkbox in self.tab_checkboxes.values():
            checkbox.setChecked(False)
    
    def get_visible_tabs(self):
        """Get list of tabs that should be visible to operators/admins"""
        visible_tabs = []
        for tab_name, checkbox in self.tab_checkboxes.items():
            if checkbox.isChecked():
                visible_tabs.append(tab_name)
        return visible_tabs
    
    def save_config(self):
        """Save tab visibility configuration to file"""
        try:
            config = {}
            for tab_name, checkbox in self.tab_checkboxes.items():
                config[tab_name] = checkbox.isChecked()
            
            with open(self.config_file, 'w') as f:
                json.dump(config, f, indent=2)
            
            QMessageBox.information(self, "Success", "Tab access configuration saved successfully!")
            self.tab_visibility_changed.emit()
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save configuration: {e}")
    
    def load_config(self):
        """Load tab visibility configuration from file"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r') as f:
                    config = json.load(f)
                
                for tab_name, is_visible in config.items():
                    if tab_name in self.tab_checkboxes:
                        self.tab_checkboxes[tab_name].setChecked(is_visible)
                        
        except Exception as e:
            print(f"Warning: Could not load tab access config: {e}")
            # Use defaults (all tabs visible)
