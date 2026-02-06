import sys
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QGridLayout, QPushButton, QScrollArea, QSizePolicy, QFormLayout, QCheckBox
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

class StatusLabel(QWidget):
    """A custom widget for displaying a status with an icon and text."""
    def __init__(self, label_text, tooltip_text, parent=None):
        super().__init__(parent)
        self.icon_label = QLabel("?")
        self.text_label = QLabel(label_text)
        self.value_label = QLabel("Unknown")

        self.icon_label.setFont(QFont("Segoe UI Symbol", 16))
        self.icon_label.setFixedWidth(25)
        self.text_label.setFont(QFont("Segoe UI", 12, QFont.Bold))
        self.value_label.setFont(QFont("Segoe UI", 12, QFont.Bold))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.addWidget(self.icon_label)
        layout.addWidget(self.text_label)
        layout.addWidget(self.value_label)
        layout.addStretch()

        self.setToolTip(tooltip_text)
        self.setAutoFillBackground(True)
        self.update_status("Unknown")

    def update_status(self, status_text):
        status_colors = {
            'OK': ('#4CAF50', '\u2714'),
            'Normal': ('#4CAF50', '\u2714'),
            'FAILED': ('#F44336', '\u2716'),
            'FAULT': ('#F44336', '\u26A0'),
            'NOT READY': ('#FFC107', '\u26A0'),
            'NOT HOME': ('#FFC107', '\u26A0'),
            'EMERGENCY!': ('#F44336', '\u26D4'),
            'FIRE!': ('#F44336', '\u1F525'),
            'LOCKED': ('#F44336', '\u1F512'),
            'Unlocked': ('#4CAF50', '\u1F513'),
            'Unknown': ('#BDBDBD', '?'),
        }
        color, icon = status_colors.get(status_text, ('#BDBDBD', '?'))
        self.value_label.setText(status_text)
        self.icon_label.setText(icon)
        self.icon_label.setStyleSheet(f"color: {color}")
        self.value_label.setStyleSheet(f"color: {color}")

class SystemHealthPanel(QFrame):
    """Panel to display the overall system health statuses."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        main_layout = QVBoxLayout(self)

        title = QLabel("System Health")
        title.setFont(QFont("Segoe UI", 14, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(title)

        grid_layout = QGridLayout()
        self.status_labels = {}

        statuses = {
            'power_up': ("Power-Up", "System power-up sequence status"),
            'ac_health': ("AC", "Controller AC feedback"),
            'laser_health': ("Laser", "Laser head AC feedback"),
            'fume_health': ("Fume", "Fume extractor ready status"),
            'servo_health': ("Servo", "Servo home position status"),
            'emergency': ("Emergency", "Emergency stop input status"),
            'fire_alarm': ("Fire", "Fire alarm input status"),
            'lockout': ("Lockout", "System lockout status"),
        }

        row, col = 0, 0
        for key, (label, tooltip) in statuses.items():
            status_widget = StatusLabel(label, tooltip)
            self.status_labels[key] = status_widget
            grid_layout.addWidget(status_widget, row, col)
            col += 1
            if col > 1:
                col = 0
                row += 1
        
        main_layout.addLayout(grid_layout)
        main_layout.addStretch()

    def update_status(self, key, status_text):
        if key in self.status_labels:
            self.status_labels[key].update_status(status_text)

class TimersPanel(QFrame):
    """Panel to display operational timers."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("background-color: #111; color: white;")
        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.timer_labels = {}
        timers = [
            ('auto_stop_reason', "Auto Stop Reason:"),
            ('manual_stop_reason', "Manual Stop Reason:"),
            ('auto_current_step', "Auto Current Step:"),
            ('manual_current_step', "Manual Current Step:"),
            ('auto', "Auto Time:"),
            ('manual', "Manual Time:"),
            ('total', "Total Time:"),
            ('stopped_reason', "Stopped (Current):"),
            ('auto_stopped_stage', "Auto Stopped Stage:"),
            ('manual_stopped_stage', "Manual Stopped Stage:"),
            ('troubleshoot', "Troubleshoot Time:"),
        ]

        for key, label_text in timers:
            value_label = QLabel("-")
            value_label.setFont(QFont("Consolas", 11, QFont.Bold))
            value_label.setStyleSheet("color: #90ee90;")
            self.timer_labels[key] = value_label
            
            label_widget = QLabel(label_text)
            label_widget.setFont(QFont("Segoe UI", 10))
            layout.addRow(label_widget, value_label)
            
    def update_time(self, key, time_str):
        if key in self.timer_labels:
            self.timer_labels[key].setText(time_str)

    def update_manual_stop_reason(self, reason):
        self.update_time('manual_stop_reason', reason)

    def update_auto_stopped_stage(self, stage):
        self.update_time('auto_stopped_stage', stage)

    def update_manual_stopped_stage(self, stage):
        self.update_time('manual_stopped_stage', stage)

class StatusRow(QWidget):
    """A generic widget for a row with a label and a status indicator."""
    def __init__(self, label_text, parent=None):
        super().__init__(parent)
        self.label = QLabel(label_text)
        self.label.setFont(QFont("Arial", 9))
        self.label.setStyleSheet("color: #bbb;")
        self.label.setWordWrap(True)

        self.status_indicator = QLabel()
        self.status_indicator.setFixedSize(18, 18)
        self.set_status(False)

        layout = QHBoxLayout(self) # Set the layout on the widget itself
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)
        layout.addStretch()
        layout.addWidget(self.status_indicator)

    def set_status(self, is_ok):
        color = "#4CAF50" if is_ok else "#F44336"
        self.status_indicator.setStyleSheet(f"background-color: {color}; border-radius: 9px;")

class InterfacePanel(QFrame):
    """Panel for displaying hardware interface statuses (Laser, Camera, Servo)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        layout.setContentsMargins(0,0,0,0)

        title = QLabel("Interface")
        title.setFont(QFont("Arial", 12, QFont.Bold))
        title.setStyleSheet("color: white;")
        layout.addWidget(title)

        self.status_widgets = {}
        interfaces = [
            ('laser_ready', "Laser Ready"),
            ('laser_error', "Laser Error"),
            ('camera_ready', "Camera Ready"),
            ('camera_error', "Camera Error"),
            ('servo_ready', "Servo Ready"),
            ('servo_error', "Servo Error"),
        ]
        for key, text in interfaces:
            widget = StatusRow(text)
            self.status_widgets[key] = widget
            layout.addWidget(widget)

    def set_status(self, key, is_ok):
        if key in self.status_widgets:
            self.status_widgets[key].set_status(is_ok)

class InterlocksPanel(QFrame):
    """Panel for displaying all system interlocks."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        layout.setContentsMargins(0,0,0,0)

        title = QLabel("All Interlocks")
        title.setFont(QFont("Arial", 12, QFont.Bold))
        title.setStyleSheet("color: white;")
        layout.addWidget(title)

        self.interlock_widgets = {}
        interlock_descs = [
            'TESA TAPE DETECTION SENSOR',
            'CUTTER COVER SENSOR',
            'HOME POSITION',
            'LASER CONTROLLER ERROR',
            'FUME EXTRACTOR READY',
            'CONTROLLER AC FEEDBACK',
            'LASER HEAD AC FEEDBACK',
            'MODULAR IO POWER 24VDC',
            'SURGE ARRESTER FEEDBACK',
            'MES HIGH',
            'EMERGENCY 1',
            'EMERGENCY 2',
            'SMOKE DETECTOR ALARM',
        ]
        for name in interlock_descs:
            widget = StatusRow(name.title())
            self.interlock_widgets[name] = widget
            layout.addWidget(widget)

    def set_status(self, key, is_ok):
        # print(f"[DEBUG] InterlocksPanel.set_status: '{key}' -> {is_ok}")  # DEBUG
        if key in self.interlock_widgets:
            self.interlock_widgets[key].set_status(is_ok)
        else:
            print(f"[DEBUG] Key '{key}' not found in interlock_widgets")  # DEBUG

class ManualControlPanel(QFrame):
    """Panel for all manual control buttons."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.setFixedWidth(250)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)

        # Title
        title = QLabel("MANUAL MODE")
        title.setFont(QFont("Segoe UI", 14, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(title)

        # Removed RUNTIME toggle and Add/Save/Load buttons for cleaner UI

        # Scroll Area for Buttons
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        main_layout.addWidget(scroll_area)

        scroll_content = QWidget()
        buttons_layout = QGridLayout(scroll_content)
        buttons_layout.setSpacing(5)

        self.buttons = {}
        button_specs = [
            # ("SERVO ON", 0, 0), ("SERVO OFF", 0, 1),
            # ("SERVO RESET", 1, 0),
             ("SERVO HOME", 1, 1),
            # ("LASER ON", 2, 0), ("LASER OFF", 2, 1),
            # ("GUIDE ON", 3, 0), ("GUIDE OFF", 3, 1),
            ("CUTTER UP", 4, 0), ("CUTTER DOWN", 4, 1),
            # ("SERVO FWD", 5, 0), ("SERVO REV", 5, 1),
            # ("TAPE CUT", 6, 0, 1, 2), # Span 1 row, 2 columns
            ("FUME ON", 7, 0), ("FUME OFF", 7, 1),
            ("LIGHT ON", 8, 0), ("LIGHT OFF", 8, 1),
            # ("IONIZER ON", 9, 0), ("IONIZER OFF", 9, 1),
            ("AC ON ", 10, 0), ("AC OFF ", 10, 1),
        ]

        for spec in button_specs:
            text, row, col = spec[0], spec[1], spec[2]
            rowspan = spec[3] if len(spec) > 3 else 1
            colspan = spec[4] if len(spec) > 4 else 1

            button = QPushButton(text)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            buttons_layout.addWidget(button, row, col, rowspan, colspan)
            self.buttons[text] = button

        scroll_area.setWidget(scroll_content)
        
        # Add checkboxes below the buttons
        # checkbox_layout = QHBoxLayout()
        
        # # Create checkboxes (these will be connected from the main UI)
        # # self.servo_control_mode_checkbox = QCheckBox("Servo ON by tag")
        # # self.servo_control_mode_checkbox.setChecked(False)
        
        # # self.laser_control_mode_checkbox = QCheckBox("Laser ON by tag")
        # # self.laser_control_mode_checkbox.setChecked(False)
        
        # # checkbox_layout.addWidget(self.servo_control_mode_checkbox)
        # # checkbox_layout.addWidget(self.laser_control_mode_checkbox)
        
        # # Add checkbox layout to main layout
        # main_layout.addLayout(checkbox_layout)

# Example usage:
if __name__ == '__main__':
    app = QApplication(sys.argv)
    main_widget = QWidget()
    main_layout = QHBoxLayout(main_widget)
    main_widget.setStyleSheet("background-color: #333;")

    # Left side panels
    left_panel_container = QVBoxLayout()
    left_panel_container.addWidget(SystemHealthPanel())
    left_panel_container.addWidget(TimersPanel())
    left_panel_container.addWidget(InterfacePanel())
    left_panel_container.addWidget(InterlocksPanel())
    left_panel_container.addStretch()
    main_layout.addLayout(left_panel_container)

    # Right side panel
    manual_panel = ManualControlPanel()
    main_layout.addWidget(manual_panel)

    main_widget.show()
    sys.exit(app.exec_())
