from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QGroupBox,QHBoxLayout, QPushButton, QTextEdit, QLabel, QCheckBox, QFrame, QGridLayout, QSizePolicy, QScrollArea)
from PyQt5.QtCore import Qt, QTimer, QRect
from PyQt5.QtGui import QColor, QPainter, QBrush, QPen, QFont, QPixmap 
import os

# Step definitions for the process, with PNG filenames and fallback unicode icons
# Define the real auto mode process steps, no duplicates, correct order
PROCESS_STEPS = [
    {"name": "Label Roller", "desc": "TESA TAPE DETECTION SENSOR", "tag": 36, "icon": "label_roller.png", "fallback": "\U0001F6E0"},
    {"name": "MES Data", "desc": "MES Data Loading", "tag": None, "icon": "mes_data.png", "fallback": "\U0001F4C4"},
    {"name": "Color Sensor", "desc": "COLOR SENSOR (LR-W500C)", "tag": 39, "icon": "color_sensor.png", "fallback": "\U0001F308"},
    {"name": "Send Camera Command", "desc": "Send Camera Command", "icon": "camera_send.png", "fallback": "\u2708"},
    {"name": "Camera Check", "desc": "Camera Label Presence", "tag": 35, "icon": "camera_check.png", "fallback": "\U0001F4F7"},
    {"name": "Send Laser Command", "desc": "Send Laser Command", "icon": "laser_send.png", "fallback": "\u2708"},
    {"name": "Laser Write/Read", "desc": "Laser Data Write/Read", "tag": 41, "icon": "laser_write.png", "fallback": "\U0001F50A"},
    {"name": "Data Compare", "desc": "Camera/Laser Compare", "icon": "data_compare.png", "fallback": "\U0001F504"},
    {"name": "Laser Cross Mark", "desc": "Laser Marking Cross (NG)", "icon": "laser_cross.png", "fallback": "\u274C"},
    {"name": "Cutting", "desc": "Cutting", "tag": 107, "icon": "cutting.png", "fallback": "\U00002702"},
    {"name": "Servo Move/Cut", "desc": "Servo Move/Cut", "tag": 108, "icon": "servo_move.png", "fallback": "\U0001F504"},
    {"name": "Servo Reset", "desc": "Servo Reset/Home", "icon": "servo_reset.png", "fallback": "\U000021A9"},
]

INTERLOCKS = [
    ("TESA TAPE DETECTION SENSOR", 36),
    ("CUTTER COVER SENSOR", 38),
    ("HOME POSITION", 18),
    ("LASER CONTROLLER ERROR", 43),
    ("FUME EXTRACTOR READY", 45),
    ("CONTROLLER AC FEEDBACK", 1),
    ("LASER HEAD AC FEEDBACK", 2),
    ("MODULAR IO POWER 24VDC", 10),
    ("SURGE ARRESTER FEEDBACK", 0),
    ("MES HIGH", 32),
    ("EMERGENCY 1", 27),
    ("EMERGENCY 2", 31),
    ("SMOKE DETECTOR ALARM", 33),
]

class FlowStepWidget(QFrame):
    def __init__(self, step, idx, parent=None):
        super().__init__(parent)
        self.step = step
        self.idx = idx  # Step index for numbering
        self.status = 'waiting'  # 'ok', 'fail', 'waiting', 'bypassed', 'active'
        self.group_count = 1
        self.active = False
        self.setMinimumHeight(80)  # Slightly increased for label
        self.setMaximumWidth(80)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        # Try to load the PNG icon for this step
        self.icon_pixmap = None
        if step.get("icon") and os.path.exists(step["icon"]):
            self.icon_pixmap = QPixmap(step["icon"])

    def set_status(self, status, group_count=1, active=False):
        self.status = status
        self.group_count = group_count
        self.active = active
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        w = self.width()
        h = self.height()
        # Color logic
        color_map = {
            'ok': QColor(0, 200, 0),
            'fail': QColor(220, 0, 0),
            'waiting': QColor(180, 180, 180),
            'bypassed': QColor(120, 120, 120),
            'active': QColor(255, 215, 0),
        }
        color = color_map.get(self.status, QColor(180, 180, 180))
        # Draw highlight for active step
        if self.active:
            painter.setBrush(QBrush(QColor(255, 255, 120, 180)))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(0, 0, w, h, 12, 12)
        # Draw colored circle
        circle_size = 36
        circle_x = (w - circle_size) // 2
        circle_y = 6
        painter.setBrush(QBrush(color))
        painter.setPen(QPen(Qt.black, 2))
        painter.drawEllipse(circle_x, circle_y, circle_size, circle_size)
        # Draw icon or fallback inside the circle
        icon_margin = 6
        icon_size = circle_size - 2*icon_margin
        if self.icon_pixmap:
            painter.drawPixmap(circle_x+icon_margin, circle_y+icon_margin, icon_size, icon_size, self.icon_pixmap)
        else:
            # Draw fallback unicode icon centered
            painter.setPen(Qt.black)
            font = QFont('Segoe UI Symbol', 14)
            painter.setFont(font)
            fallback = self.step.get("fallback", "?")
            rect = painter.boundingRect(circle_x+icon_margin, circle_y+icon_margin, icon_size, icon_size, Qt.AlignCenter, fallback)
            painter.drawText(rect, Qt.AlignCenter, fallback)
        # Draw step number and name below the circle, centered, allow wrapping
        painter.setPen(Qt.black)
        font = QFont('Arial', 8, QFont.Bold)
        painter.setFont(font)
        label_text = f"{self.idx+1}. {self.step['name']}"
        label_rect = QRect(circle_x-14, circle_y + circle_size + 2, circle_size+28, 28)
        painter.drawText(label_rect, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, label_text)
        # Draw group count for cutting step
        if self.step["name"] == "Cutting":
            painter.setFont(QFont('Arial', 8, QFont.Bold))
            painter.setPen(Qt.darkBlue)
            painter.drawText(circle_x+circle_size+10, circle_y+circle_size//2, f"G:{self.group_count}")
        # Draw cross for fail in compare step
        if self.step["name"] == "Data Compare" and self.status == 'fail':
            painter.setPen(QPen(Qt.red, 3))
            painter.drawLine(circle_x+8, circle_y+8, circle_x+circle_size-8, circle_y+circle_size-8)
            painter.drawLine(circle_x+circle_size-8, circle_y+8, circle_x+8, circle_y+circle_size-8)

    def draw_step(self, painter, x, y, radius, color, icon_pixmap, fallback_icon, label_text, highlight=False):
        # Draw the colored circle
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor('#333') if not highlight else QColor('#0078d7'))
        pen.setWidth(3 if highlight else 2)
        painter.setPen(pen)
        painter.setBrush(QBrush(color))
        painter.drawEllipse(x, y, radius, radius)
        # Draw the icon (PNG or fallback) centered in the circle
        icon_size = int(radius * 0.6)
        icon_x = x + (radius - icon_size) // 2
        icon_y = y + (radius - icon_size) // 2
        if icon_pixmap:
            painter.drawPixmap(icon_x, icon_y, icon_size, icon_size, icon_pixmap)
        else:
            font = QFont()
            font.setPointSize(int(icon_size * 0.6))
            painter.setFont(font)
            painter.setPen(QPen(Qt.black))
            painter.drawText(x, y, radius, radius, Qt.AlignCenter, fallback_icon)
        # Draw the label below the circle, centered
        label_font = QFont()
        label_font.setPointSize(10)
        painter.setFont(label_font)
        painter.setPen(QPen(Qt.black))
        label_rect = QRect(x, y + radius + 6, radius, 22)
        painter.drawText(label_rect, Qt.AlignHCenter | Qt.AlignTop, label_text)

class AutoMonitorTabQt(QWidget):
    def __init__(self, tag_manager, auto_mode_controller, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.auto_mode_controller = auto_mode_controller
        print("[DEBUG] TagManager id in AutoMonitorTabQt:", id(self.tag_manager))
        self.camera_bypass = False
        self.current_step = 0
        self.group_count = 1
        self.init_ui()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        self.timer.start(800)
        # Register callback for command sent
        self.auto_mode_controller.command_sent_callback = self.command_sent_callback
        self.command_flash = {"laser": False, "camera": False}
        self.command_flash_timer = QTimer(self)
        self.command_flash_timer.timeout.connect(self._clear_command_flash)
        # --- Status Monitor Section ---
        self.status_monitor_fields = {}
        self.status_monitor_layout = QVBoxLayout()
        for step in PROCESS_STEPS:
            status_edit = QTextEdit('Pending')
            status_edit.setReadOnly(True)
            status_edit.setLineWrapMode(QTextEdit.WidgetWidth)
            status_edit.setFixedHeight(32)
            status_edit.setStyleSheet('color: orange; font-weight: bold; background: #222;')
            self.status_monitor_layout.addWidget(status_edit)
            self.status_monitor_fields[step['name']] = status_edit
        # Stop reason/status field
        self.auto_stop_reason_label = QTextEdit()
        self.auto_stop_reason_label.setReadOnly(True)
        self.auto_stop_reason_label.setLineWrapMode(QTextEdit.WidgetWidth)
        self.auto_stop_reason_label.setFixedHeight(48)
        self.status_monitor_layout.addWidget(self.auto_stop_reason_label)
        self.layout().addLayout(self.status_monitor_layout)

        # --- Connect to auto mode status_update signal for stepwise animation ---
        if hasattr(self.auto_mode_controller, 'signals') and hasattr(self.auto_mode_controller.signals, 'status_update'):
            self.auto_mode_controller.signals.status_update.connect(self.handle_auto_mode_status_message)

        # --- Track step status for bottom fields ---
        self._step_statuses = ['Pending'] * len(PROCESS_STEPS)
        self._last_step_idx = None

    def init_ui(self):
        # Main layout with proper spacing
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # --- Controls Section ---
        controls_frame = QFrame()
        controls_frame.setFrameStyle(QFrame.StyledPanel)
        controls_frame.setStyleSheet("QFrame { background-color: #f5f5f5; border-radius: 8px; padding: 8px; }")
        controls_layout = QHBoxLayout(controls_frame)
        controls_layout.setSpacing(15)
        
        # Camera bypass checkbox
        self.camera_bypass_checkbox = QCheckBox("Bypass Camera")
        self.camera_bypass_checkbox.setStyleSheet("QCheckBox { font-weight: bold; color: #333; }")
        self.camera_bypass_checkbox.stateChanged.connect(self.on_camera_bypass_changed)
        controls_layout.addWidget(self.camera_bypass_checkbox)
        
        # Laser status check checkbox
        self.laser_status_check_by_tag = True
        self.laser_status_check_checkbox = QCheckBox("Tag-based Laser Check")
        self.laser_status_check_checkbox.setStyleSheet("QCheckBox { font-weight: bold; color: #333; }")
        self.laser_status_check_checkbox.setChecked(True)
        def on_laser_status_check_changed(state):
            self.laser_status_check_by_tag = bool(state)
            if hasattr(self.auto_mode_controller, 'set_laser_status_check_by_tag'):
                self.auto_mode_controller.set_laser_status_check_by_tag(self.laser_status_check_by_tag)
        self.laser_status_check_checkbox.stateChanged.connect(on_laser_status_check_changed)
        controls_layout.addWidget(self.laser_status_check_checkbox)
        
        controls_layout.addStretch()
        
        # Start/Stop buttons with better styling
        self.start_button = QPushButton("▶ Start Auto Mode")
        self.start_button.setStyleSheet("""
            QPushButton {
                background-color: #28a745;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 6px;
                border: none;
                min-width: 120px;
            }
            QPushButton:hover {
                background-color: #218838;
            }
            QPushButton:disabled {
                background-color: #6c757d;
            }
        """)
        self.start_button.clicked.connect(self.start_auto_mode)
        
        self.stop_button = QPushButton("⏹ Stop Auto Mode")
        self.stop_button.setStyleSheet("""
            QPushButton {
                background-color: #dc3545;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 6px;
                border: none;
                min-width: 120px;
            }
            QPushButton:hover {
                background-color: #c82333;
            }
            QPushButton:disabled {
                background-color: #6c757d;
            }
        """)
        self.stop_button.clicked.connect(self.stop_auto_mode)
        self.stop_button.setEnabled(False)
        
        controls_layout.addWidget(self.start_button)
        controls_layout.addWidget(self.stop_button)
        main_layout.addWidget(controls_frame)
        
        # --- Main Content Area with Split Layout ---
        content_layout = QHBoxLayout()
        content_layout.setSpacing(15)
        
        # --- Left Panel: Process Flow ---
        left_panel = QVBoxLayout()
        left_panel.setSpacing(10)
        
        # Process Flow Header
        flow_header = QLabel("🔄 Process Flow")
        flow_header.setStyleSheet("font-size: 16px; font-weight: bold; color: #333; padding: 8px; background: #e9ecef; border-radius: 6px;")
        left_panel.addWidget(flow_header)
        
        # Animated Flowchart in Scroll Area with better styling
        self.flow_widgets = []
        flow_grid = QGridLayout()
        flow_grid.setSpacing(8)
        steps_per_row = (len(PROCESS_STEPS) + 1) // 2
        
        for idx, step in enumerate(PROCESS_STEPS):
            w = FlowStepWidget(step, idx)
            self.flow_widgets.append(w)
            row = idx // steps_per_row
            col = idx % steps_per_row
            flow_grid.addWidget(w, row, col)
        
        flow_frame = QFrame()
        flow_frame.setLayout(flow_grid)
        flow_frame.setStyleSheet("QFrame { background-color: white; border: 2px solid #dee2e6; border-radius: 8px; padding: 10px; }")
        
        flow_scroll = QScrollArea()
        flow_scroll.setWidgetResizable(True)
        flow_scroll.setWidget(flow_frame)
        flow_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        flow_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        flow_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        flow_scroll.setMinimumHeight(300)
        left_panel.addWidget(flow_scroll)
        
        content_layout.addLayout(left_panel, 2)  # 2 parts width
        
        # --- Right Panel: Status Information ---
        right_panel = QVBoxLayout()
        right_panel.setSpacing(10)
        
        # --- Servo Monitor Section ---
        servo_monitor_group = QGroupBox("⚙️ Servo Monitor")
        servo_monitor_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                font-size: 14px;
                color: #333;
                border: 2px solid #007bff;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        servo_monitor_layout = QVBoxLayout(servo_monitor_group)
        servo_monitor_layout.setSpacing(8)
        
        # Status indicators grid with better layout
        status_grid = QGridLayout()
        status_grid.setSpacing(6)
        
        # Connection status
        conn_label = QLabel("Connection:")
        conn_label.setStyleSheet("font-weight: bold; color: #495057;")
        self.auto_monitor_servo_conn_status = QLabel("Unknown")
        self.auto_monitor_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #f8f9fa; padding: 6px; border-radius: 4px; border: 1px solid #dee2e6;")
        self.auto_monitor_servo_conn_status.setAlignment(Qt.AlignCenter)
        status_grid.addWidget(conn_label, 0, 0)
        status_grid.addWidget(self.auto_monitor_servo_conn_status, 0, 1)
        
        # Servo ON/OFF status
        servo_on_label = QLabel("Servo ON:")
        servo_on_label.setStyleSheet("font-weight: bold; color: #495057;")
        self.auto_monitor_servo_on_status = QLabel("Unknown")
        self.auto_monitor_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #f8f9fa; padding: 6px; border-radius: 4px; border: 1px solid #dee2e6;")
        self.auto_monitor_servo_on_status.setAlignment(Qt.AlignCenter)
        status_grid.addWidget(servo_on_label, 0, 2)
        status_grid.addWidget(self.auto_monitor_servo_on_status, 0, 3)
        
        # Servo state
        state_label = QLabel("State:")
        state_label.setStyleSheet("font-weight: bold; color: #495057;")
        self.auto_monitor_servo_state_status = QLabel("Unknown")
        self.auto_monitor_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #f8f9fa; padding: 6px; border-radius: 4px; border: 1px solid #dee2e6;")
        self.auto_monitor_servo_state_status.setAlignment(Qt.AlignCenter)
        status_grid.addWidget(state_label, 1, 0)
        status_grid.addWidget(self.auto_monitor_servo_state_status, 1, 1)
        
        # Position display
        pos_label = QLabel("Position:")
        pos_label.setStyleSheet("font-weight: bold; color: #495057;")
        self.auto_monitor_servo_position_status = QLabel("0.00")
        self.auto_monitor_servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: #0c0; background: #f8f9fa; padding: 6px; border-radius: 4px; border: 1px solid #dee2e6;")
        self.auto_monitor_servo_position_status.setAlignment(Qt.AlignCenter)
        status_grid.addWidget(pos_label, 1, 2)
        status_grid.addWidget(self.auto_monitor_servo_position_status, 1, 3)
        
        # Velocity display
        vel_label = QLabel("Velocity:")
        vel_label.setStyleSheet("font-weight: bold; color: #495057;")
        self.auto_monitor_servo_velocity_status = QLabel("0.00")
        self.auto_monitor_servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #f8f9fa; padding: 6px; border-radius: 4px; border: 1px solid #dee2e6;")
        self.auto_monitor_servo_velocity_status.setAlignment(Qt.AlignCenter)
        status_grid.addWidget(vel_label, 2, 0)
        status_grid.addWidget(self.auto_monitor_servo_velocity_status, 2, 1)
        
        # Error status
        error_label = QLabel("Error:")
        error_label.setStyleSheet("font-weight: bold; color: #495057;")
        self.auto_monitor_servo_error_status = QLabel("None")
        self.auto_monitor_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #f8f9fa; padding: 6px; border-radius: 4px; border: 1px solid #dee2e6;")
        self.auto_monitor_servo_error_status.setAlignment(Qt.AlignCenter)
        status_grid.addWidget(error_label, 2, 2)
        status_grid.addWidget(self.auto_monitor_servo_error_status, 2, 3)
        
        servo_monitor_layout.addLayout(status_grid)
        
        # Refresh button with better styling
        refresh_servo_btn = QPushButton("🔄 Refresh Servo Status")
        refresh_servo_btn.setStyleSheet("""
            QPushButton {
                background-color: #007bff;
                color: white;
                font-weight: bold;
                padding: 8px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #0056b3;
            }
        """)
        refresh_servo_btn.clicked.connect(self._refresh_servo_status)
        servo_monitor_layout.addWidget(refresh_servo_btn)
        
        right_panel.addWidget(servo_monitor_group)
        
        # --- Interlock Status Section ---
        interlock_group = QGroupBox("🔒 Interlock Status")
        interlock_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                font-size: 14px;
                color: #333;
                border: 2px solid #28a745;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        interlock_layout = QVBoxLayout(interlock_group)
        
        # Create scrollable interlock area
        interlock_scroll = QScrollArea()
        interlock_scroll.setWidgetResizable(True)
        interlock_scroll.setMaximumHeight(200)
        interlock_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        
        interlock_widget = QWidget()
        self.interlock_grid = QGridLayout(interlock_widget)
        self.interlock_grid.setSpacing(4)
        self.interlock_labels = []
        
        for i, (desc, addr) in enumerate(INTERLOCKS):
            lbl = QLabel(desc)
            lbl.setStyleSheet("background: #f8f9fa; padding: 6px; border: 1px solid #dee2e6; border-radius: 4px; font-weight: bold; color: #495057;")
            status = QLabel("?")
            status.setAlignment(Qt.AlignCenter)
            status.setFixedWidth(50)
            status.setStyleSheet("background: #6c757d; color: white; padding: 4px; border-radius: 4px; font-weight: bold;")
            self.interlock_grid.addWidget(lbl, i, 0)
            self.interlock_grid.addWidget(status, i, 1)
            self.interlock_labels.append((lbl, status))
        
        interlock_scroll.setWidget(interlock_widget)
        interlock_layout.addWidget(interlock_scroll)
        right_panel.addWidget(interlock_group)
        
        # --- Status Log Section ---
        log_group = QGroupBox("📋 Status Log")
        log_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                font-size: 14px;
                color: #333;
                border: 2px solid #ffc107;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        log_layout = QVBoxLayout(log_group)
        
        self.status_log = QTextEdit()
        self.status_log.setReadOnly(True)
        self.status_log.setMaximumHeight(150)
        self.status_log.setStyleSheet("""
            QTextEdit {
                background-color: #f8f9fa;
                border: 1px solid #dee2e6;
                border-radius: 4px;
                padding: 8px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 11px;
            }
        """)
        log_layout.addWidget(self.status_log)
        right_panel.addWidget(log_group)
        
        content_layout.addLayout(right_panel, 1)  # 1 part width
        main_layout.addLayout(content_layout)
        
        # Initialize servo status cache
        self.auto_monitor_servo_status_cache = {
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
        self.auto_monitor_servo_status_timer = QTimer(self)
        self.auto_monitor_servo_status_timer.timeout.connect(self._update_servo_status)
        self.auto_monitor_servo_status_timer.start(500)  # Update every 500ms

    def on_camera_bypass_changed(self, state):
        self.camera_bypass = bool(state)
        if hasattr(self.auto_mode_controller, 'camera_bypass'):
            self.auto_mode_controller.camera_bypass = self.camera_bypass
        else:
            setattr(self.auto_mode_controller, 'camera_bypass', self.camera_bypass)

    def start_auto_mode(self):
        if self.auto_mode_controller:
            self.auto_mode_controller.start()
            self.start_button.setEnabled(False)
            self.stop_button.setEnabled(True)
            self.log_message("Auto mode initiated.")

    def stop_auto_mode(self):
        if self.auto_mode_controller:
            self.auto_mode_controller.stop()
            self.start_button.setEnabled(True)
            self.stop_button.setEnabled(False)
            self.log_message("Auto mode stopped by user.")

    def log_message(self, message):
        self.status_log.append(message)

    def update_status(self):
        # Only update tag-based indicators for equipment health/status here
        # The process stepper and status fields are now updated ONLY by handle_auto_mode_status_message
        print("[DEBUG] TagManager id in update_status:", id(self.tag_manager))
        # --- Tag-driven process stepper/status update logic (DISABLED) ---
        # Disabled: Stepper/status fields are now updated only by status messages, not tag values.
        # --- Step 1: Label Roller ---
        # label_roller = self.tag_manager.get_value(36)
        # self.flow_widgets[0].set_status('ok' if label_roller else 'waiting', active=True)
        # --- Step 2: MES Data ---
        # mes_loaded = bool(label_roller)
        # self.flow_widgets[1].set_status('ok' if mes_loaded else 'waiting', active=mes_loaded and not self.camera_bypass)
        # --- Step 3: Color Sensor ---
        # color_sensor = self.tag_manager.get_value(39)
        # self.flow_widgets[2].set_status('ok' if color_sensor else 'waiting', active=color_sensor)
        # --- Step 4: Send Camera Command ---
        # send_camera_cmd = self.tag_manager.get_value(35) # Assuming 35 is the tag for camera command sent
        # self.flow_widgets[3].set_status('ok' if send_camera_cmd else 'waiting', active=send_camera_cmd)
        # --- Step 5: Camera Check ---
        # if self.camera_bypass:
        #     self.flow_widgets[4].set_status('bypassed', active=False)
        # else:
        #     camera_ready = self.tag_manager.get_value(35)
        #     self.flow_widgets[4].set_status('ok' if camera_ready else 'waiting', active=camera_ready)
        # --- Step 6: Send Laser Command ---
        # send_laser_cmd = self.tag_manager.get_value(41) # Assuming 41 is the tag for laser command sent
        # self.flow_widgets[5].set_status('ok' if send_laser_cmd else 'waiting', active=send_laser_cmd)
        # --- Step 7: Laser Write/Read ---
        # laser_marking = self.tag_manager.get_value(41)
        # self.flow_widgets[6].set_status('ok' if laser_marking else 'waiting', active=laser_marking)
        # --- Step 8: Data Compare ---
        # compare_ok = (laser_marking and (self.camera_bypass or camera_ready))
        # self.flow_widgets[7].set_status('ok' if compare_ok else 'fail' if laser_marking else 'waiting', active=compare_ok)
        # --- Step 9: Laser Cross Mark (NG) ---
        # cross_tag_addr = None
        # for tag in self.tag_manager.list_tags():
        #     if tag.get('description') in ('PRINTING NOT OK', 'O-00076'):
        #         cross_tag_addr = tag['address']
        #         break
        # cross_mark = False
        # if cross_tag_addr is not None:
        #     cross_mark = self.tag_manager.get_value(cross_tag_addr)
        # self.flow_widgets[8].set_status('ok' if cross_mark else 'waiting', active=cross_mark)
        # --- Step 10: Cutting (group logic) ---
        # group_count = getattr(self.auto_mode_controller, 'current_group_count', 1)
        # cutting = self.tag_manager.get_value(107)
        # self.flow_widgets[9].set_status('ok' if cutting else 'waiting', group_count=group_count, active=cutting)
        # --- Step 11: Servo Move/Cut ---
        # servo_cut = self.tag_manager.get_value(108)
        # self.flow_widgets[10].set_status('ok' if servo_cut else 'waiting', active=servo_cut)
        # --- Step 12: Servo Reset ---
        # servo_home = self.tag_manager.get_value(0) or self.tag_manager.get_value(18)
        # self.flow_widgets[11].set_status('ok' if servo_home else 'waiting', active=servo_home)
        # --- End of disabled tag-driven logic ---
        # --- Interlock status ---
        for i, (desc, addr) in enumerate(INTERLOCKS):
            value = self.tag_manager.get_value(addr)
            status_lbl = self.interlock_labels[i][1]
            if value is True:
                status_lbl.setText("OK")
                status_lbl.setStyleSheet("background: #cfc; color: #080; font-weight: bold;")
            elif value is False:
                status_lbl.setText("FAIL")
                status_lbl.setStyleSheet("background: #fcc; color: #800; font-weight: bold;")
            else:
                status_lbl.setText("?")
                status_lbl.setStyleSheet("background: #eee; color: #888;")
        # Do NOT update self.flow_widgets or self.status_monitor_fields here

    def command_sent_callback(self, device, command):
        # Animate the command sent step (flash/highlight)
        self.command_flash[device] = True
        self.update()
        self.command_flash_timer.start(600)  # Flash for 600ms
    def _clear_command_flash(self):
        self.command_flash = {"laser": False, "camera": False}
        self.update()
        self.command_flash_timer.stop() 

    def update_auto_status_monitor(self, step_statuses, stop_reason=None):
        """Update the status monitor section with stepwise statuses and stop reason."""
        for step_name, status in step_statuses.items():
            edit = self.status_monitor_fields.get(step_name)
            if edit:
                edit.setPlainText(status)
                if status == 'OK':
                    edit.setStyleSheet('color: green; font-weight: bold; background: #222;')
                elif status.startswith('Error') or status == 'FAIL':
                    edit.setStyleSheet('color: red; font-weight: bold; background: #222;')
                elif status == 'In Progress...':
                    edit.setStyleSheet('color: blue; font-weight: bold; background: #222;')
                else:
                    edit.setStyleSheet('color: orange; font-weight: bold; background: #222;')
        if stop_reason:
            self.auto_stop_reason_label.setPlainText(stop_reason)
        else:
            self.auto_stop_reason_label.setPlainText("") 

    def handle_auto_mode_status_message(self, message):
        print(f"[DEBUG] handle_auto_mode_status_message called with message: {message}")
        # Map step/command keywords to PROCESS_STEPS indices
        step_map = {
            'Label Roller': 0,
            'MES Data': 1,
            'Color Sensor': 2,
            'Camera Check': 4,
            'Send Camera Command': 3,
            'Send Laser Command': 5,
            'Laser Write/Read': 6,
            'Data Compare': 7,
            'Laser Cross Mark': 8,
            'Cutting': 9,
            'Servo Move/Cut': 10,
            'Servo Reset': 11,
        }
        import re
        step_idx = None
        # Reset at start of each cycle
        if '=== Starting label processing cycle ===' in message:
            print("[DEBUG] Detected start of new cycle, resetting step statuses.")
            self._step_statuses = ['Pending'] * len(PROCESS_STEPS)
            self._last_step_idx = None
            for i, step in enumerate(PROCESS_STEPS):
                edit = self.status_monitor_fields.get(step['name'])
                if edit:
                    edit.setPlainText('Pending')
                    edit.setStyleSheet('color: orange; font-weight: bold; background: #222;')
                self.flow_widgets[i].set_status('waiting', active=False)
        # Step: ...
        m = re.search(r'\[AutoMode\] Step: ([^\n\r]+)', message)
        if m:
            step_name = m.group(1).strip()
            print(f"[DEBUG] Detected step: {step_name}")
            for idx, step in enumerate(PROCESS_STEPS):
                if step_name.lower() in step['name'].lower() or step['name'].lower() in step_name.lower():
                    step_idx = idx
                    print(f"[DEBUG] Matched step '{step_name}' to index {idx} ({step['name']})")
                    break
        # Command: ...
        m2 = re.search(r'\[AutoMode\] (.+) Command:', message)
        if m2:
            cmd_type = m2.group(1).strip()
            print(f"[DEBUG] Detected command type: {cmd_type}")
            if 'WX' in message:
                step_idx = 5  # Send Laser Command
                print("[DEBUG] WX command, setting step_idx = 5 (Send Laser Command)")
            elif 'RX' in message:
                step_idx = 6  # Laser Write/Read
                print("[DEBUG] RX command, setting step_idx = 6 (Laser Write/Read)")
            elif 'Camera' in cmd_type:
                if 'CW' in message:
                    step_idx = 3  # Send Camera Command
                    print("[DEBUG] Camera CW command, setting step_idx = 3 (Send Camera Command)")
                elif 'CR' in message:
                    step_idx = 4  # Camera Check
                    print("[DEBUG] Camera CR command, setting step_idx = 4 (Camera Check)")
                else:
                    step_idx = 3  # Default to Send Camera Command
                    print("[DEBUG] Camera command, defaulting step_idx = 3 (Send Camera Command)")
        # Error/Fail detection and stop reason extraction
        is_error = any(word in message.lower() for word in ['failed', 'error', 'mismatch', 'not detected', 'abort', 'timeout'])
        stop_reason = None
        import re
        m_stop = re.search(r'\[AutoMode\] Stopped at: ([^,]+), Reason: (.+)', message)
        if m_stop:
            stop_step = m_stop.group(1).strip()
            stop_reason = m_stop.group(2).strip()
            # Find the step index for the stopped step
            for idx, step in enumerate(PROCESS_STEPS):
                if stop_step.lower() in step['name'].lower() or step['name'].lower() in stop_step.lower():
                    step_idx = idx
                    break
        print(f"[DEBUG] Final step_idx: {step_idx}, is_error: {is_error}")
        # Animate the flowchart and update bottom fields
        for i, w in enumerate(self.flow_widgets):
            if step_idx is not None:
                if i == step_idx:
                    if is_error or stop_reason:
                        w.set_status('fail', active=True)
                        self._step_statuses[i] = 'FAIL'
                        edit = self.status_monitor_fields.get(PROCESS_STEPS[i]['name'])
                        if edit:
                            if stop_reason:
                                edit.setPlainText(f'FAIL: {stop_reason}')
                            else:
                                edit.setPlainText('FAIL')
                            edit.setStyleSheet('color: red; font-weight: bold; background: #222;')
                    else:
                        w.set_status('active', active=True)
                        self._step_statuses[i] = 'In Progress...'
                        edit = self.status_monitor_fields.get(PROCESS_STEPS[i]['name'])
                        if edit:
                            edit.setPlainText('In Progress...')
                            edit.setStyleSheet('color: blue; font-weight: bold; background: #222;')
                elif i < step_idx:
                    w.set_status('ok', active=False)
                    if self._step_statuses[i] != 'OK':
                        self._step_statuses[i] = 'OK'
                        edit = self.status_monitor_fields.get(PROCESS_STEPS[i]['name'])
                        if edit:
                            edit.setPlainText('OK')
                            edit.setStyleSheet('color: green; font-weight: bold; background: #222;')
                else:
                    w.set_status('waiting', active=False)
                    if self._step_statuses[i] != 'Pending':
                        self._step_statuses[i] = 'Pending'
                        edit = self.status_monitor_fields.get(PROCESS_STEPS[i]['name'])
                        if edit:
                            edit.setPlainText('Pending')
                            edit.setStyleSheet('color: orange; font-weight: bold; background: #222;')
        self._last_step_idx = step_idx
        self.log_message(message)
    
    def connect_servo_tab_signals(self, servo_tab):
        """Connect to servo control tab signals for status updates"""
        try:
            if servo_tab and hasattr(servo_tab, 'servo_status_updated'):
                servo_tab.servo_status_updated.connect(self._on_servo_status_updated)
                self.log_message("Auto monitor tab connected to servo tab signals")
            else:
                self.log_message("Warning: Servo tab not available for signal connection")
        except Exception as e:
            self.log_message(f"Error connecting to servo tab signals: {e}")

    def _on_servo_status_updated(self, status_dict):
        """Handle servo status updates from servo control tab"""
        try:
            # Update internal status cache
            self.auto_monitor_servo_status_cache.update(status_dict)
            
            # Trigger UI update
            self._update_servo_status()
        except Exception as e:
            self.log_message(f"Error handling servo status update: {e}")

    def _update_servo_status(self):
        """Update servo status display in real-time"""
        try:
            # Use cached status data
            status = self.auto_monitor_servo_status_cache
            
            # Update connection status
            if status['connected']:
                self.auto_monitor_servo_conn_status.setText("Connected")
                self.auto_monitor_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_monitor_servo_conn_status.setText("Disconnected")
                self.auto_monitor_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update servo ON/OFF status
            if status['servo_on']:
                self.auto_monitor_servo_on_status.setText("ON")
                self.auto_monitor_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_monitor_servo_on_status.setText("OFF")
                self.auto_monitor_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update servo state
            state_text = "Ready" if status['state'] == 1 else "Not Ready" if status['state'] == 0 else f"State {status['state']}"
            if status['state'] == 1:
                self.auto_monitor_servo_state_status.setText(state_text)
                self.auto_monitor_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_monitor_servo_state_status.setText(state_text)
                self.auto_monitor_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update position
            self.auto_monitor_servo_position_status.setText(f"{status['position']:.2f}")
            self.auto_monitor_servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

            # Update velocity
            self.auto_monitor_servo_velocity_status.setText(f"{status['velocity']:.2f}")
            self.auto_monitor_servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

            # Update error status
            if status['error_status']:
                self.auto_monitor_servo_error_status.setText("Error")
                self.auto_monitor_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.auto_monitor_servo_error_status.setText("None")
                self.auto_monitor_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

        except Exception as e:
            self.log_message(f"Error updating servo status display: {e}")
            # Set all status to error state
            self.auto_monitor_servo_conn_status.setText("Error")
            self.auto_monitor_servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_monitor_servo_on_status.setText("Error")
            self.auto_monitor_servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_monitor_servo_state_status.setText("Error")
            self.auto_monitor_servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_monitor_servo_position_status.setText("Error")
            self.auto_monitor_servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_monitor_servo_velocity_status.setText("Error")
            self.auto_monitor_servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.auto_monitor_servo_error_status.setText("Error")
            self.auto_monitor_servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

    def _refresh_servo_status(self):
        """Manual refresh of servo status"""
        self._update_servo_status()
        self.log_message("Servo status refreshed manually")

    def get_servo_status_for_auto_monitor(self):
        """Get current servo status for auto monitor operations"""
        try:
            # Return cached status if available
            if hasattr(self, 'auto_monitor_servo_status_cache'):
                return self.auto_monitor_servo_status_cache
            
            # Fallback to direct servo controller calls
            if hasattr(self.auto_mode_controller, 'servo_controller') and self.auto_mode_controller.servo_controller:
                servo_controller = self.auto_mode_controller.servo_controller
                return {
                    'connected': getattr(servo_controller, 'is_connected', False),
                    'servo_on': getattr(servo_controller, 'is_servo_on', False),
                    'position': getattr(servo_controller, 'get_position', lambda: 0.0)(),
                    'velocity': getattr(servo_controller, 'get_velocity', lambda: 0.0)(),
                    'state': getattr(servo_controller, 'get_state', lambda: 0)(),
                    'state_name': getattr(servo_controller, 'get_state_name', lambda: 'Unknown')(),
                    'error_status': getattr(servo_controller, 'get_error_status', lambda: False)(),
                    'error_message': getattr(servo_controller, 'get_last_error', lambda: 'None')()
                }
            
            return None
        except Exception as e:
            self.log_message(f"Error getting servo status: {e}")
            return None 