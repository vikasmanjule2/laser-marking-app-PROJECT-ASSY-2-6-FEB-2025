"""
Mes marking panel (duplicate of VINMarkingLivePanel with new name MesMarking).
Auto-generated to allow MES-specific modifications without touching original UI class.
"""

from ast import Pass
import sys
import json
import os
import time
import datetime
import re
import pyodbc
import sqlite3

from PyQt5.QtWidgets import (
    QApplication, QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QFrame, QLabel,
    QDialog, QGroupBox, QGridLayout, QMessageBox, QLineEdit, QCheckBox, QFormLayout,
    QComboBox, QScrollArea, QTextEdit, QSizePolicy, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QHeaderView, QScrollBar, QSpinBox, QInputDialog
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPixmap, QPainter, QPen
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, 
                           QLineEdit, QDialogButtonBox, QMessageBox, QCheckBox, QComboBox)


class EditReprintDialog(QDialog):
    def __init__(self, row_data, parent=None):
        super().__init__(parent)
        self.row_data = row_data
        self.setWindowTitle("Edit Reprint Entry")
        self.setMinimumWidth(800)  # Increased width for two columns
        self.setMaximumHeight(600)  # Limit maximum height
        
        self.fields = {}
        main_layout = QVBoxLayout(self)
        
        # Create a scroll area for the form
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll_widget = QWidget()
        
        # Create a grid layout for two columns
        form_layout = QGridLayout(scroll_widget)
        form_layout.setVerticalSpacing(10)
        form_layout.setHorizontalSpacing(20)
        
        # Calculate how many fields per column
        fields = [col for col in row_data.items() 
                 if col[0].lower() not in ['id', 'processed_at', 'created_at']]
        half = (len(fields) + 1) // 2  # Split fields into two columns
        
        # Add fields to the grid layout
        for i, (col_name, value) in enumerate(fields):
            field = QLineEdit(str(value) if value is not None else '')
            field.setStyleSheet("QLineEdit { min-width: 200px; max-width: 300px; }")
            self.fields[col_name] = field
            
            # Place in first or second column
            row = i % half
            col = 0 if i < half else 1
            
            # Add label and field to the grid
            label = QLabel(f"{col_name}:")
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            form_layout.addWidget(label, row, col * 2)
            form_layout.addWidget(field, row, col * 2 + 1)
        
        # Set column stretch to make columns equal width
        form_layout.setColumnStretch(0, 1)
        form_layout.setColumnStretch(1, 1)
        form_layout.setColumnStretch(2, 2)
        form_layout.setColumnStretch(3, 2)
        
        # Set up scroll area
        scroll.setWidget(scroll_widget)
        main_layout.addWidget(scroll)
        
        # Add buttons at the bottom
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel,
            Qt.Horizontal, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        main_layout.addWidget(buttons)
    
    def get_updated_data(self):
        """Return a dictionary of updated field values."""
        return {col: field.text().strip() or None 
                for col, field in self.fields.items()}

from mes_data_viewer_tab_qt import get_sqlserver_conn_str
from lamp_setting import TowerLampControl
from enhanced_servo_control import ServoError
from event_logger import log_event

# --- New: constants for MES auto-fetch grouping ---
MAX_GROUP_SIZE = 3  # limit of consecutive items per cycle

class MesMarking(QWidget):
    currentStepChanged = pyqtSignal(int)
    current_step_status_signal = pyqtSignal(str, bool, str)
    vin_processed_signal = pyqtSignal(str, str)  # Signal for VIN processed with status
    cycleRunningChanged = pyqtSignal(bool)       # Emits True when cycle running (step != 1)
    # New signals for UI header/state
    cycleStateChanged = pyqtSignal(bool, bool, str, int, int)  # active, ready_26_30, source, queue_len, current_index
    currentVinChanged = pyqtSignal(str)

    def __init__(self, *args, **kwargs):
        """Backward-compatible constructor.
        Supports both the new signature and the legacy instantiation used in main_app_qt.py.
        Expected legacy positional order:
          [tag_manager, io_manager, auto_mode_controller, servo_control, laser_control, camera_control, modbus_poller, modbus_io, parent]
        New-style keyword args are also supported.
        """
        # Pull from kwargs first
        parent = kwargs.get('parent')
        tag_manager = kwargs.get('tag_manager')
        io_manager = kwargs.get('io_manager')
        auto_mode_controller = kwargs.get('auto_mode_controller')
        servo_control = kwargs.get('servo_control')
        laser_control = kwargs.get('laser_control')
        camera_control = kwargs.get('camera_control')
        modbus_poller = kwargs.get('modbus_poller')
        modbus_io = kwargs.get('modbus_io')
        mes_client = kwargs.get('mes_client')  # Get MES client from kwargs

        # Map legacy positional args if provided
        if args:
            # If last arg looks like a QWidget, treat it as parent
            try:
                if parent is None and isinstance(args[-1], QWidget):
                    parent = args[-1]
            except Exception:
                pass
            # Map by known order used in main_app_qt.py
            if len(args) >= 1 and tag_manager is None:
                tag_manager = args[0]
            if len(args) >= 2 and io_manager is None:
                io_manager = args[1]
            if len(args) >= 3 and auto_mode_controller is None:
                auto_mode_controller = args[2]
            if len(args) >= 4 and servo_control is None:
                servo_control = args[3]
            if len(args) >= 5 and laser_control is None:
                laser_control = args[4]
            if len(args) >= 6 and camera_control is None:
                camera_control = args[5]
            if len(args) >= 7 and modbus_poller is None:
                modbus_poller = args[6]
            if len(args) >= 8 and modbus_io is None:
                modbus_io = args[7]
            # If parent still None and there are 9+ args, try args[8] as parent
            try:
                if parent is None and len(args) >= 9 and isinstance(args[8], QWidget):
                    parent = args[8]
            except Exception:
                pass

        super().__init__(parent)
        # Store references (may be None if not supplied)
        self.tag_manager = tag_manager
        self.io_manager = io_manager
        self.auto_mode_controller = auto_mode_controller
        self.laser_control = laser_control
        self.servo_control = servo_control
        self.camera_control = camera_control
        self.modbus_poller = modbus_poller
        self.modbus_io = modbus_io
        self.mes_client = mes_client  # Store MES client instance
        # Ensure status label mapping exists immediately so any early status updates are safe
        try:
            self.status_labels = {}
        except Exception:
            self.status_labels = {}
        # Ensure a default group size exists before any UI references it
        try:
            if not hasattr(self, '_group_size') or self._group_size is None:
                self._group_size = MAX_GROUP_SIZE
        except Exception:
            self._group_size = MAX_GROUP_SIZE
        # Headless tower lamp controller using lamp_config.json
        try:
            self.tower_lamps = TowerLampControl(modbus_io=self.modbus_io, parent=self, allow_writes=True)
            # Set a safe default operation
            self.tower_lamps.current_operation = "STOP"
            self.tower_lamps.update_lamps()
        except Exception as e:
            # Fail-safe: if tower lamp widget cannot be created, continue without lamps
            self.tower_lamps = None
        # Use a dedicated root layout and a separate content container since this widget is a subtab
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setSpacing(8)
        self._content_root = QWidget(self)
        self.layout = QVBoxLayout(self._content_root)
        self.layout.setSpacing(8)
        self._root_layout.addWidget(self._content_root)
        # Track cycle running state for timing integration
        self._was_running = False
        # --- Live Status Timer & Controls (placed at top for visibility) ---
        try:
            self.timer = QTimer(self)
            self.timer.timeout.connect(self._update_live_status)
            live_timer_bar = QHBoxLayout()
            self.btn_live_start = QPushButton("START LIVE")
            self.btn_live_start.setStyleSheet("background:#1976d2;color:white;font-weight:bold;")
            self.btn_live_stop = QPushButton("STOP LIVE")
            self.btn_live_stop.setStyleSheet("background:#616161;color:white;font-weight:bold;")
            self.btn_live_start.clicked.connect(lambda: self.timer.start(500))
            self.btn_live_stop.clicked.connect(self.timer.stop)
            live_timer_bar.addWidget(self.btn_live_start)
            live_timer_bar.addWidget(self.btn_live_stop)
            # Quick fix button to reset view/splitter if panes look off
            try:
                self.btn_reset_view = QPushButton("RESET VIEW")
                self.btn_reset_view.setStyleSheet("background:#455a64;color:white;font-weight:bold;")
                self.btn_reset_view.clicked.connect(lambda: QTimer.singleShot(0, self._apply_default_splitter_sizes))
                live_timer_bar.addWidget(self.btn_reset_view)
            except Exception:
                pass
            # Keep a reference so we can preserve it above the splitter during layout rebuild
            self._live_timer_bar = live_timer_bar
            # Add to root layout so it remains visible above the splitter/left pane
            try:
                self._root_layout.insertLayout(0, live_timer_bar)
            except Exception:
                self._root_layout.addLayout(live_timer_bar)
            # New: simple status header just below live bar
            try:
                self._status_bar = QHBoxLayout()
                # Labels for cycle state
                self.lblCycleActive = QLabel("IDLE")
                self.lblCycleActive.setStyleSheet("font-weight:bold;color:#fff;background:#333;padding:4px;border-radius:4px;")
                self.lblSource = QLabel("-")
                self.lblQueueCount = QLabel("0")
                self.lblIndex = QLabel("0/0")
                self.lblCurrentVIN = QLabel("Current VIN: -")
                for w in (self.lblCycleActive, QLabel(" | Source:"), self.lblSource,
                          QLabel(" | Queue:"), self.lblQueueCount,
                          QLabel(" | Index:"), self.lblIndex,
                          QLabel(" | "), self.lblCurrentVIN):
                    self._status_bar.addWidget(w)
                # Place below the live bar
                self._root_layout.insertLayout(1, self._status_bar)
            except Exception:
                pass
        except Exception:
            pass
        # Ensure the two-column layout (with left scroll area) is built even if earlier blocks failed
        try:
            QTimer.singleShot(0, self._rebuild_two_column_layout_if_needed)
        except Exception:
            pass
        
        # Initialize/ensure DB tables and columns (guarded for safety if methods are missing)
        try:
            self._init_vin_processed_table()
        except Exception as e:
            print(f"[WARN] _init_vin_processed_table unavailable or failed: {e}")
        try:
            self._init_reprint_table()
        except Exception as e:
            print(f"[WARN] _init_reprint_table unavailable or failed: {e}")
        try:
            self._init_final_processed_table()
        except Exception as e:
            print(f"[WARN] _init_final_processed_table unavailable or failed: {e}")
        # Ensure reprint table has superset of columns from VIN_PROCESSED and FINAL_PROCESSED
        try:
            self._ensure_reprint_columns_from('VIN_PROCESSED')
        except Exception as e:
            print(f"[WARN] _ensure_reprint_columns_from(VIN_PROCESSED) failed: {e}")
        try:
            self._ensure_reprint_columns_from('FINAL_PROCESSED')
        except Exception as e:
            print(f"[WARN] _ensure_reprint_columns_from(FINAL_PROCESSED) failed: {e}")
        try:
            self._ensure_processed_status_columns()
        except Exception as e:
            print(f"[WARN] _ensure_processed_status_columns unavailable or failed: {e}")

        # New: top tables UI (2x2 grid) + actions
        try:
            self._build_top_tables_ui()
        except Exception as e:
            print(f"[WARN] Top tables UI init failed: {e}")

        # Bridge auto signals to PlantLayout timers panel if parent exposes handlers
        try:
            parent_for_bridge = self.parent()
            if parent_for_bridge and hasattr(parent_for_bridge, '_on_mode_step_changed') and hasattr(parent_for_bridge, '_on_mode_step_status'):
                self.currentStepChanged.connect(lambda s: parent_for_bridge._on_mode_step_changed('auto', s))
                self.current_step_status_signal.connect(lambda k, ok, msg: parent_for_bridge._on_mode_step_status('auto', k, ok, msg))
                # Optional: running state bridge
                if hasattr(parent_for_bridge, '_on_mode_running_changed'):
                    self.cycleRunningChanged.connect(lambda r: parent_for_bridge._on_mode_running_changed('auto', r))
        except Exception:
            pass

        # New: auto-fetch cycle state (kept orthogonal to existing logic)
        self._cycle_active = False
        self._cycle_ready_for_26_30 = False
        self._cycle_source = None  # 'mes_data' or 'reprint'
        self._cycle_queue = []     # list of dict rows
        self._current_cycle_index = 0
        if not hasattr(self, 'vin_memory'):
            self.vin_memory = None

        # Add these timer variables at the class level (in __init__)
        self.home_timer = QTimer(self)
        self.home_timer.timeout.connect(self._on_home_timer_timeout)
        # self.home_timer.setSingleShot(True)  # Timer will only trigger once
        
        self.rev_move_timer = QTimer(self)
        self.rev_move_timer.timeout.connect(self._on_rev_move_timer_timeout)
        # self.rev_move_timer.setSingleShot(True)

        self.step29_timer = QTimer(self)
        self.step29_timer.timeout.connect(self._on_step29_timer_timeout)
        # self.step29_timer.setSingleShot(True)
    
        
        # --- Use existing centralized ServoStatusManager ---
        # The servo status manager is already initialized in PlantLayoutUIQt
        # We'll get access to it through the parent
        
        # --- Initialize counter_layout to fix UnboundLocalError ---
        counter_layout = QHBoxLayout()
        
        self.current_step_label = QLabel("Current Step: 1")
        self.current_step_label.setStyleSheet("color: #90ee90; font-weight: bold; font-size: 14px; background-color: #222; padding: 4px; border-radius: 4px;")
        self.cur_step_layout = QVBoxLayout()
        self.fault_reset_layout = QVBoxLayout()

        self.cur_step_layout.addWidget(self.current_step_label)
        # Add collection tray timeout config (for step 28)
        tray_cfg_layout = QHBoxLayout()
        tray_cfg_label = QLabel("Collection Tray Timeout (s):")
        self.collection_tray_timeout_input = QLineEdit()
        self.collection_tray_timeout_input.setFixedWidth(60)
        self.collection_tray_timeout_input.setText("10")
        self.collection_tray_timeout_input.setPlaceholderText("10")
        tray_cfg_layout.addWidget(tray_cfg_label)
        tray_cfg_layout.addWidget(self.collection_tray_timeout_input)
        tray_cfg_layout.addStretch(1)
        self.fault_reset_layout.addLayout(tray_cfg_layout)
        self.layout.addLayout(self.cur_step_layout)
        self.layout.addLayout(counter_layout)
        self.layout.addLayout(self.fault_reset_layout)
        # Try mounting fault controls to top status bar for visibility (no logic change)
        try:
            self._mount_fault_controls_to_top()
        except Exception:
            pass
        # Connect signal to slot
        self.currentStepChanged.connect(self.update_current_step_label)
        self.current_step_status_signal.connect(self._set_status)
        try:
            self.vin_processed_signal.connect(self._on_vin_processed)
        except Exception as e:
            print(f"[WARN] _on_vin_processed not available: {e}")
        # Connect new signals to header updaters (safe even if header missing)
        try:
            self.cycleStateChanged.connect(self.on_cycle_state_changed)
            self.currentVinChanged.connect(self.on_current_vin_changed)
        except Exception:
            pass

        # --- Add current step label ---
        
        self.current_step_label.setStyleSheet("color: #90ee90; font-weight: bold; font-size: 14px; background-color: #222; padding: 4px; border-radius: 4px;")
       
        # --- Add fault blink timer for fault latch UI feedback ---
        
        self.fault_blink_timer = QTimer(self)
        self.fault_blink_timer.timeout.connect(lambda: None)  # No-op or connect to a blink method if you want
        
        # --- Initialize bypass checkboxes for critical steps ---
        self.interlocks_bypass_enabled = False
        self.tesa_tape_bypass_enabled = False
        self.color_sensor_bypass_enabled = False
        self.laser_ready_bypass_enabled = False
        self.laser_error_bypass_enabled = False
        self.servo_ready_bypass_enabled = False
        self.laser_marking_bypass_enabled = False
        
        # --- VIN Processing Status Group ---
        vin_status_group = QGroupBox("VIN Processing Status")
        vin_status_layout = QVBoxLayout()
        vin_status_group.setLayout(vin_status_layout)
        
        # OK/NG Count Display
        count_layout = QHBoxLayout()
        
        # OK Count
        ok_layout = QVBoxLayout()
        ok_label = QLabel("Total OK Labels Cut:")
        ok_label.setStyleSheet("font-weight: bold; color: #0c0;")
        self.ok_count_label = QLabel("0")
        self.ok_count_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #0c0; background: #222; padding: 8px; border-radius: 4px;")
        ok_layout.addWidget(ok_label)
        ok_layout.addWidget(self.ok_count_label)
        count_layout.addLayout(ok_layout)
        
        # NG Count
        ng_layout = QVBoxLayout()
        ng_label = QLabel("Total NG Labels Cut:")
        ng_label.setStyleSheet("font-weight: bold; color: #c00;")
        self.ng_count_label = QLabel("0")
        self.ng_count_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #c00; background: #222; padding: 8px; border-radius: 4px;")
        ng_layout.addWidget(ng_label)
        ng_layout.addWidget(self.ng_count_label)
        count_layout.addLayout(ng_layout)
        
        vin_status_layout.addLayout(count_layout)
        
        # Refresh button
        refresh_btn = QPushButton("Refresh Counts")
        refresh_btn.setStyleSheet("background: #0090ff; color: white; font-weight: bold; padding: 4px;")
        refresh_btn.clicked.connect(self._refresh_vin_counts)
        vin_status_layout.addWidget(refresh_btn)
        
        self.layout.addWidget(vin_status_group)
        
        # --- New UI: Cross Command Text Box ---
        # try:
        #     from PyQt5.QtWidgets import QSpinBox
        #     grp_row = QHBoxLayout()
        #     grp_row.addWidget(QLabel('Group Size:'))
        #     self.spin_group_size = QSpinBox()
        #     self.spin_group_size.setRange(1, 50)
        #     self.spin_group_size.setValue(self._group_size)
        #     self.spin_group_size.valueChanged.connect(lambda v: setattr(self, '_group_size', int(v)))
        #     grp_row.addWidget(self.spin_group_size)
        #     self.layout.addLayout(grp_row)
        # except Exception:
        #     pass
        laser_mark_row = QVBoxLayout()
        cross_label = QLabel("Cross Command:")
        self.cross_command_edit = QLineEdit()
        self.cross_command_edit.setPlaceholderText('Enter WX,CROSS... command')

        laser_mark_cmd = QLabel("laser mark Command:")
        self.laser_mark_cmd_edit = QLineEdit()
        self.laser_mark_cmd_edit.setPlaceholderText('Enter WX,Start Mark... command')

        laser_mark_row.addWidget(cross_label)
        laser_mark_row.addWidget(self.cross_command_edit)

        laser_mark_row.addWidget(laser_mark_cmd)
        laser_mark_row.addWidget(self.laser_mark_cmd_edit)
        self.layout.addLayout(laser_mark_row)
        grp_row = QVBoxLayout()
        grp_row.addWidget(QLabel('Group Size:'))
        self.spin_group_size = QSpinBox()
        self.spin_group_size.setRange(1, 50)
        self.spin_group_size.setValue(self._group_size)
        self.spin_group_size.valueChanged.connect(lambda v: setattr(self, '_group_size', int(v)))
        grp_row.addWidget(self.spin_group_size)
        self.layout.addLayout(grp_row)
        # Property for code access
        self.cross_command = ''
        self.cross_command_edit.textChanged.connect(lambda text: setattr(self, 'cross_command', text))
        self.laser_Mark_command = ''
        self.laser_mark_cmd_edit.textChanged.connect(lambda text: setattr(self, 'laser_Mark_command', text))

        # --- New UI: Retentive Mode Checkbox ---
        self.retentive_row = QVBoxLayout()
        self.retentive_checkbox = QCheckBox("Retentive (resume from last step after fault reset)")
        self.retentive_checkbox.setChecked(True)
        
        self.servo_bypass_check = QCheckBox("Servo bypass")
        self.servo_bypass_check.setChecked(False)

        self.Camera_bypass_check = QCheckBox("Camera OCR Data Check")
        self.Camera_bypass_check.setChecked(True)

        self.label_present_bypass_check = QCheckBox("Label Present check")
        self.label_present_bypass_check.setChecked(False)  
        # --- Latch on Fault Checkbox (NEW) ---
        self.latch_on_fault_checkbox = QCheckBox("Latch on Fault (Retentive)")
        self.latch_on_fault_checkbox.setChecked(True)

        self.retentive_row.addWidget(self.latch_on_fault_checkbox)
        # --- End Latch on Fault Checkbox (NEW) ---

        self.retentive_row.addWidget(self.retentive_checkbox)
        self.retentive_row.addWidget(self.servo_bypass_check)
      
        self.retentive_row.addWidget(self.Camera_bypass_check)

        self.retentive_row.addWidget(self.label_present_bypass_check)

        self.color_sensor_bypass_check = QCheckBox("Label Joint Check bypass")
        self.color_sensor_bypass_check.setChecked(False)

        self.retentive_row.addWidget(self.color_sensor_bypass_check)

        self.job_bypass_check = QCheckBox("Job bypass")
        self.job_bypass_check.setChecked(True)
        
        self.retentive_row.addWidget(self.job_bypass_check)
        # --- Critical Step Bypass Checkboxes ---

        self.bypass_group_for_all = QHBoxLayout()
        self.bypass_group = QGroupBox("Critical Step Bypasses")
        bypass_layout = QVBoxLayout()
        self.bypass_group.setLayout(bypass_layout)
        self.bypass_group2 = QGroupBox("Door Bypass")
        self.bypass_layout2 = QVBoxLayout()
        self.bypass_group2.setLayout(self.bypass_layout2)
        
        # Interlocks bypass
        self.interlocks_bypass_check = QCheckBox("Interlocks Bypass")
        self.interlocks_bypass_check.setChecked(False)
        self.interlocks_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        bypass_layout.addWidget(self.interlocks_bypass_check)
        
        # TESA Tape bypass
        self.tesa_tape_bypass_check = QCheckBox("TESA Tape Bypass")
        self.tesa_tape_bypass_check.setChecked(False)
        self.tesa_tape_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        bypass_layout.addWidget(self.tesa_tape_bypass_check)
        
        # Laser Ready bypass
        self.laser_ready_bypass_check = QCheckBox("Laser Ready Bypass")
        self.laser_ready_bypass_check.setChecked(False)
        self.laser_ready_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        bypass_layout.addWidget(self.laser_ready_bypass_check)
        
        # Laser Error bypass
        self.laser_error_bypass_check = QCheckBox("Laser Error Bypass")
        self.laser_error_bypass_check.setChecked(False)
        self.laser_error_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        bypass_layout.addWidget(self.laser_error_bypass_check)
        
        # Servo Ready bypass
        self.servo_ready_bypass_check = QCheckBox("Servo Ready Bypass")
        self.servo_ready_bypass_check.setChecked(False)
        self.servo_ready_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        bypass_layout.addWidget(self.servo_ready_bypass_check)
        
        # Laser Marking bypass
        self.laser_marking_bypass_check = QCheckBox("Laser Marking Bypass")
        self.laser_marking_bypass_check.setChecked(False)
        self.laser_marking_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        bypass_layout.addWidget(self.laser_marking_bypass_check)



            # Door1 bypass
        self.door1_bypass_check = QCheckBox("Door-1 Bypass")
        self.door1_bypass_check.setChecked(True)
        self.door1_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        
        self.bypass_layout2.addWidget(self.door1_bypass_check)  
        self.door1_bypass_check_mode = True
        self.door1_bypass_check.stateChanged.connect(lambda state: setattr(self, 'door1_bypass_check_mode', bool(state)))


            # Door1 bypass
        self.door2_bypass_check = QCheckBox("Door-2 Bypass")
        self.door2_bypass_check.setChecked(True)
        self.door2_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        
        self.bypass_layout2.addWidget(self.door2_bypass_check)  
        self.door2_bypass_check_mode = True
        self.door2_bypass_check.stateChanged.connect(lambda state: setattr(self, 'door2_bypass_check_mode', bool(state)))

            # Door3 bypass
        self.door3_bypass_check = QCheckBox("Door-3 Bypass")
        self.door3_bypass_check.setChecked(True)
        self.door3_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        
        self.bypass_layout2.addWidget(self.door3_bypass_check)  
        self.door3_bypass_check_mode = True
        # Wire door3 bypass state
        self.door3_bypass_check.stateChanged.connect(lambda state: setattr(self, 'door3_bypass_check_mode', bool(state)))

        # Additional LVDT bypass and assemble bypass groups
        self.lvdt_bypass_check = QCheckBox("LVDT Bypass")
        self.lvdt_bypass_check.setChecked(True)
        self.lvdt_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        self.bypass_layout2.addWidget(self.lvdt_bypass_check)
        
        # Fault Reset Authentication checkbox
        self.fault_reset_auth_check = QCheckBox("Require Authentication for Fault Reset")
        self.fault_reset_auth_check.setChecked(False)
        self.fault_reset_auth_check.setStyleSheet("color: #ff9800; font-weight: bold;")
        self.fault_reset_auth_check.stateChanged.connect(lambda state: setattr(self, 'require_fault_reset_auth', bool(state)))
        self.bypass_layout2.addWidget(self.fault_reset_auth_check)
        self.lvdt_bypass_check_mode = True
        self.lvdt_bypass_check.stateChanged.connect(lambda state: setattr(self, 'lvdt_bypass_check_mode', bool(state)))

        # Put both bypass groups side-by-side and add to the retentive block
        self.bypass_group_for_all.addWidget(self.bypass_group)
        self.bypass_group_for_all.addWidget(self.bypass_group2)
        bypass_widget = QWidget()
        bypass_widget.setLayout(self.bypass_group_for_all)
        # Keep a reference so we can reason about placement later if needed
        try:
            self.bypass_widget = bypass_widget
        except Exception:
            pass
        self.retentive_row.addWidget(bypass_widget)



        # Connect critical step bypass checkboxes
        self.interlocks_bypass_check.stateChanged.connect(lambda state: setattr(self, 'interlocks_bypass_check_mode', bool(state)))
        self.tesa_tape_bypass_check.stateChanged.connect(lambda state: setattr(self, 'tesa_tape_bypass_check_mode', bool(state)))
        self.laser_ready_bypass_check.stateChanged.connect(lambda state: setattr(self, 'laser_ready_bypass_check_mode', bool(state)))
        self.laser_error_bypass_check.stateChanged.connect(lambda state: setattr(self, 'laser_error_bypass_check_mode', bool(state)))
        self.servo_ready_bypass_check.stateChanged.connect(lambda state: setattr(self, 'servo_ready_bypass_check_mode', bool(state)))
        self.laser_marking_bypass_check.stateChanged.connect(lambda state: setattr(self, 'laser_marking_bypass_check_mode', bool(state)))

        # Property for code access
        self.color_sensor_bypass_check_mode = False
        self.color_sensor_bypass_check.stateChanged.connect(lambda state: setattr(self, 'color_sensor_bypass_check_mode', bool(state)))
        
        
        self.label_present_bypass_check_mode = False
        # Add retentive section to layout
        self.layout.addLayout(self.retentive_row)

        self.job_bypass_check_mode = False
        self.job_bypass_check.stateChanged.connect(lambda state: setattr(self, 'job_bypass_check_mode', bool(state)))
   
        self.door3_bypass_check.stateChanged.connect(lambda state: setattr(self, 'door3_bypass_check_mode', bool(state)))
       
        self.lvdt_bypass_check = QCheckBox("LVDT Bypass")
        self.lvdt_bypass_check.setChecked(True)
        self.lvdt_bypass_check.setStyleSheet("color: #ff6b6b; font-weight: bold;")
        

       

        
        
        # Connect critical step bypass checkboxes (same pattern as servo/camera bypass)
        self.interlocks_bypass_check.stateChanged.connect(lambda state: setattr(self, 'interlocks_bypass_check_mode', bool(state)))
        self.tesa_tape_bypass_check.stateChanged.connect(lambda state: setattr(self, 'tesa_tape_bypass_check_mode', bool(state)))
        self.laser_ready_bypass_check.stateChanged.connect(lambda state: setattr(self, 'laser_ready_bypass_check_mode', bool(state)))
        self.laser_error_bypass_check.stateChanged.connect(lambda state: setattr(self, 'laser_error_bypass_check_mode', bool(state)))
        self.servo_ready_bypass_check.stateChanged.connect(lambda state: setattr(self, 'servo_ready_bypass_check_mode', bool(state)))
        self.laser_marking_bypass_check.stateChanged.connect(lambda state: setattr(self, 'laser_marking_bypass_check_mode', bool(state)))
        
        # Property for code access
        self.color_sensor_bypass_check_mode = False
        self.color_sensor_bypass_check.stateChanged.connect(lambda state: setattr(self, 'color_sensor_bypass_check_mode', bool(state)))

        # Property for code access
        self.retentive_mode = True
        self.servo_bypass_check_mode = False
        self.camera_bypass_check_mode = False
        # Critical step bypass modes (same pattern as servo/camera bypass)
        self.interlocks_bypass_check_mode = False
        self.tesa_tape_bypass_check_mode = False
        self.laser_ready_bypass_check_mode = False
        self.laser_error_bypass_check_mode = False
        self.servo_ready_bypass_check_mode = False
        self.laser_marking_bypass_check_mode = False


        self.retentive_checkbox.stateChanged.connect(lambda state: setattr(self, 'retentive_mode', bool(state)))
        self.servo_bypass_check.stateChanged.connect(lambda state: setattr(self, 'servo_bypass_check_mode', bool(state)))
        self.Camera_bypass_check.stateChanged.connect(lambda state: setattr(self, 'camera_bypass_check_mode', bool(state)))
        self.label_present_bypass_check.stateChanged.connect(lambda state: setattr(self, 'label_present_bypass_check_mode', bool(state)))
       

        # --- Compact Label Counting UI (restored) ---
        self.compact_counting_basis = "collection_tray"
        self.compact_fail_detection_method = "laser_error"
        self.compact_total_count_val = 0
        self.compact_fail_count_val = 0
        self.compact_last_collection_tray_state = False
        self.compact_last_laser_marking_state = False
        self.compact_last_laser_complete_state = False
        # counter_layout = QVBoxLayout()
        self.compact_basis_dropdown = QComboBox()
        self.compact_basis_dropdown.addItems(["Collection Tray", "Laser Marking", "Laser Complete"])
        self.compact_basis_dropdown.setFixedWidth(130)
        self.compact_basis_dropdown.setStyleSheet("font-size: 12px;")
        self.compact_basis_dropdown.currentTextChanged.connect(self.on_compact_basis_changed)
        counter_layout.addWidget(QLabel("Count Basis:"))
        counter_layout.addWidget(self.compact_basis_dropdown)
        self.compact_fail_method_dropdown = QComboBox()
        self.compact_fail_method_dropdown.addItems(["Laser Error", "Laser Warning", "Camera Error"])
        self.compact_fail_method_dropdown.setFixedWidth(130)
        self.compact_fail_method_dropdown.setStyleSheet("font-size: 12px;")
        self.compact_fail_method_dropdown.currentTextChanged.connect(self.on_compact_fail_method_changed)
        counter_layout.addWidget(QLabel("Fail Method:"))
        counter_layout.addWidget(self.compact_fail_method_dropdown)
        self.compact_total_count = QLabel("0")
        self.compact_total_count.setStyleSheet("font-size: 14px; font-weight: bold; color: #0078d7;")
        counter_layout.addWidget(QLabel("Total:"))
        counter_layout.addWidget(self.compact_total_count)
        self.compact_fail_count = QLabel("0")
        self.compact_fail_count.setStyleSheet("font-size: 14px; color: #c00;")
        counter_layout.addWidget(QLabel("Fails:"))
        counter_layout.addWidget(self.compact_fail_count)
        self.compact_success_count = QLabel("0")
        self.compact_success_count.setStyleSheet("font-size: 14px; color: #090;")
        counter_layout.addWidget(QLabel("Success:"))
        counter_layout.addWidget(self.compact_success_count)
        self.compact_reset_btn = QPushButton("Reset Count")
        self.compact_reset_btn.setStyleSheet("font-size: 12px; background: #eee; color: #222; border-radius: 4px; padding: 2px 8px;")
        self.compact_reset_btn.clicked.connect(self.reset_compact_counts)
        counter_layout.addWidget(self.compact_reset_btn)

        self.step_reset_btn = QPushButton("Step Reset")
        self.step_reset_btn.setStyleSheet("font-size: 14px; background: orange; color: white; font-weight: bold; border-radius: 6px; padding: 6px 18px;")
        self.step_reset_btn.setVisible(True)  # Hide initially - only show when fault occurs
        self.step_reset_btn.clicked.connect(self.on_step_reset_clicked)
        counter_layout.addWidget(self.step_reset_btn, alignment=Qt.AlignRight)
        
        self.fault_reset_layout = QVBoxLayout()
        # Remove all previous Fault Reset buttons
        # Add a single Fault Reset button at the bottom
        self.fault_reset_btn = QPushButton("Fault Reset")
        self.fault_reset_btn.setStyleSheet("font-size: 14px; background: orange; color: white; font-weight: bold; border-radius: 6px; padding: 6px 18px;")
        self.fault_reset_btn.setVisible(False)  # Hide initially - only show when fault occurs
        self.fault_reset_btn.clicked.connect(self.on_fault_reset_clicked)



 

        # --- Initialize resume option dropdown for fault latch functionality ---
        self.resume_option_dropdown = QComboBox()
        self.resume_option_dropdown.addItems(["Resume from where stopped", "Restart from beginning"])
        self.resume_option_dropdown.setFixedWidth(200)
        self.resume_option_dropdown.setStyleSheet("font-size: 12px;")
        self.resume_option_dropdown.setVisible(False)  # Initially hidden
        
        self.fault_reset_layout.addWidget(self.fault_reset_btn, alignment=Qt.AlignLeft)

        self.fault_reset_layout.addWidget(self.resume_option_dropdown, alignment=Qt.AlignRight)

        self.layout.addLayout(counter_layout)
        self.layout.addLayout(self.fault_reset_layout)

        # --- Timer for live monitoring ---
        self.timer2 = QTimer(self)
        # self.timer.timeout.connect(self._update_live_status)
        self.timer2.timeout.connect(self.update_compact_counts)
        self.timer2.timeout.connect(self._refresh_vin_counts)  # Auto-refresh VIN counts
        self.timer2.start(500)

        
        # --- Step Status Labels ---
        self.status_labels = {}
        steps = [
            ("Step-1 Auto Mode", "auto_mode"),
            ("Step-2 Auto Start", "auto_start"),
            ("Step-3 Scan Trigger", "scan_trigger"),
            ("Step-4 VIN Present", "vin_present"),
            ("Step-5 All Interlocks OK", "interlocks_ok"),
            ("Step-6 TESA Tape", "tesa_tape"),
            ("Step-7 Color Sensor", "color_sensor"),
            ("Step-8 Laser Ready", "laser_ready"),
            ("Step-9 Laser Error", "laser_error"),
            ("Step-10 Servo Ready", "servo_ready"),
            ("Step-11 White Detect", "white_detect"),
            ("Step-12 WX Command Built", "wx_built"),
            ("Step-13 Job Change", "job_change"),
            ("Step-14 Camera Program Change", "camera_prog"),
            ("Step-15 Camera Compare", "camera_compare"),
            ("Step-16 Camera TRG", "camera_trg"),
            ("Step-17 WX Sent", "wx_sent"),
            ("Step-18 WX Compare", "wx_compare"),
            ("Step-19A laser Mark Trigger", "mark_command"),
            ("Step-19B laser Mark Trigger", "laser_mark_trigger"),
            ("Step-19C Fume Ext On", "fume_ext_on"),
            ("Step-20 Camera program change2", "camera_prog2"),
            ("Step-21 Camera TRG2", "camera_trg2"),
            ("Step-22A Camera Data Compare", "camera_data_compare"),
            ("Step-22B laser Mark Trigger", "mark_cross_command"),
            ("Step-22C Servo Move", "servo_move"),
            ("Step-22D Position Verification", "position_verification"),
            ("Step-22E Cutting", "cutting"),
            ("Step-22F Bin Selection", "bin_select"),
            ("Step-23 fume suction", "fume_suction_off"),            
            ("Step-24 Laser busy", "system_busy"),
            ("Step-25 Laser Marking", "laser_marking"),
            ("Step-26 Laser Complete", "laser_complete"),
            ("Step-27 Fume Suction On", "fume_suction_on"),
            ("Step-28 Collection Tray", "collection_tray"),
            ("Step-29 Collection Tray", "collection_tray"),


        ]
        for label, key in steps:
            lbl = QLabel(f"{label}:")
            lbl.setStyleSheet("font-size: 13px; font-weight: bold;")
            self.layout.addWidget(lbl)
            self.status_labels[key] = lbl

        # --- VIN Input ---
        self.vin_input = QLineEdit()
        self.vin_input.setPlaceholderText('Scan or enter VIN...')
        self.layout.addWidget(self.vin_input)
        self._last_marked_vin = None

        # --- WX Command Display ---
        self.wx_display = QTextEdit()
        self.wx_display.setReadOnly(True)
        self.wx_display.setFixedHeight(48)
        self.layout.addWidget(self.wx_display)
    # # --- Cutting Counter UI ---
    #     self.cutting_count = 0
    #     self.total_count = 0
    #     self.fail_count = 0
    #     self.counter_layout = QHBoxLayout()
     

        

        # ========= New: Top Tables UI (MES, VIN_PROCESSED, REPRINT, FINAL_PROCESSED) =========
    def _build_top_tables_ui(self):
        try:
            # Ensure a two-column layout so steps are on the left and tables on the right
            self._rebuild_two_column_layout_if_needed()
            # Local imports for safety (in case not imported at module level)
            try:
                from PyQt5.QtWidgets import QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem, QHeaderView, QLabel, QPushButton, QGroupBox, QGridLayout, QHBoxLayout
            except Exception:
                pass
            top_group = QGroupBox("MES Tables")
            top_group.setObjectName("MesTablesGroup")
            grid = QGridLayout(top_group)
            # Layout polish
            grid.setContentsMargins(8, 8, 8, 8)
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(3)
            # Make columns and table rows stretch to fill space
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)

            # Modern, scoped stylesheet for this group
            top_group.setStyleSheet(
                """
                QGroupBox#MesTablesGroup { font-weight: 600; border: 1px solid #e6e9ef; border-radius: 6px; margin-top: 8px; }
                QGroupBox#MesTablesGroup::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; background: transparent; }

                QLineEdit, QDateTimeEdit, QComboBox {
                    background: #ffffff; border: 1px solid #cfd6e4; border-radius: 4px; padding: 4px 6px; font-size: 11px;
                }
                QLineEdit:focus, QDateTimeEdit:focus, QComboBox:focus {
                    border: 2px solid #4c8bf5; background-color: rgba(76,139,245,0.06);
                }
                QCheckBox { spacing: 6px; }
                QCheckBox::indicator { width: 14px; height: 14px; }

                QPushButton {
                    background: #f3f6fb; border: 1px solid #d7ddea; border-radius: 6px; padding: 5px 10px; font-weight: 600; color: #2c3e50;
                }
                QPushButton:hover { background: #e9effa; }
                QPushButton:pressed { background: #dfe7f7; }
                QPushButton:disabled { color: #99a3b0; background: #f5f7fa; }
                """
            )

            # ---- Per-table filter rows ----
            from PyQt5.QtWidgets import QDateTimeEdit, QLineEdit, QCheckBox
            from PyQt5.QtCore import QDateTime
            # mes_data filters
            self.mes_filt_bar = QHBoxLayout()
            self.mes_from = QDateTimeEdit(); self.mes_from.setCalendarPopup(True); self.mes_from.setDateTime(QDateTime.currentDateTime().addDays(-1))
            self.mes_to = QDateTimeEdit(); self.mes_to.setCalendarPopup(True); self.mes_to.setDateTime(QDateTime.currentDateTime().addDays(1))
            self.mes_chk_time = QCheckBox('Use Time')
            self.mes_model = QLineEdit(); self.mes_model.setPlaceholderText('model_name')
            self.mes_region = QLineEdit(); self.mes_region.setPlaceholderText('idtype_region')
            self.mes_trimline = QLineEdit(); self.mes_trimline.setPlaceholderText('trim_line')
            self.btn_mes_search = QPushButton('Search')
            self.btn_mes_clear = QPushButton('Clear')
            for w in (QLabel('From:'), self.mes_from, QLabel('To:'), self.mes_to, self.mes_chk_time, self.mes_model, self.mes_region, self.mes_trimline, self.btn_mes_search, self.btn_mes_clear):
                self.mes_filt_bar.addWidget(w)
            # Compact the filter bar
            self.mes_filt_bar.setContentsMargins(0, 0, 0, 0)
            self.mes_filt_bar.setSpacing(6)
            for w in (self.mes_from, self.mes_to, self.mes_model, self.mes_region, self.mes_trimline, self.btn_mes_search, self.btn_mes_clear):
                try:
                    w.setFixedHeight(26)
                except Exception:
                    pass
            # Make text inputs wider and expanding
            for w in (self.mes_model, self.mes_region, self.mes_trimline):
                try:
                    w.setClearButtonEnabled(True)
                    w.setMinimumWidth(220)
                    sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                    w.setSizePolicy(sp)
                except Exception:
                    pass
            grid.addLayout(self.mes_filt_bar, 1, 0)

            # VIN_PROCESSED filters
            self.vp_filt_bar = QHBoxLayout()
            self.vp_from = QDateTimeEdit(); self.vp_from.setCalendarPopup(True); self.vp_from.setDateTime(QDateTime.currentDateTime().addDays(-1))
            self.vp_to = QDateTimeEdit(); self.vp_to.setCalendarPopup(True); self.vp_to.setDateTime(QDateTime.currentDateTime().addDays(1))
            self.vp_chk_time = QCheckBox('Use Time')
            self.vp_model = QLineEdit(); self.vp_model.setPlaceholderText('model_name')
            self.vp_region = QLineEdit(); self.vp_region.setPlaceholderText('idtype_region')
            self.vp_trimline = QLineEdit(); self.vp_trimline.setPlaceholderText('trim_line')
            self.btn_vp_search = QPushButton('Search')
            self.btn_vp_clear = QPushButton('Clear')
            for w in (QLabel('From:'), self.vp_from, QLabel('To:'), self.vp_to, self.vp_chk_time, self.vp_model, self.vp_region, self.vp_trimline, self.btn_vp_search, self.btn_vp_clear):
                self.vp_filt_bar.addWidget(w)
            self.vp_filt_bar.setContentsMargins(0, 0, 0, 0)
            self.vp_filt_bar.setSpacing(6)
            for w in (self.vp_from, self.vp_to, self.vp_model, self.vp_region, self.vp_trimline, self.btn_vp_search, self.btn_vp_clear):
                try:
                    w.setFixedHeight(26)
                except Exception:
                    pass
            for w in (self.vp_model, self.vp_region, self.vp_trimline):
                try:
                    w.setClearButtonEnabled(True)
                    w.setMinimumWidth(220)
                    sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                    w.setSizePolicy(sp)
                except Exception:
                    pass
            grid.addLayout(self.vp_filt_bar, 1, 1)

            # reprint filters
            self.rp_filt_bar = QHBoxLayout()
            self.rp_from = QDateTimeEdit(); self.rp_from.setCalendarPopup(True); self.rp_from.setDateTime(QDateTime.currentDateTime().addDays(-1))
            self.rp_to = QDateTimeEdit(); self.rp_to.setCalendarPopup(True); self.rp_to.setDateTime(QDateTime.currentDateTime().addDays(1))
            self.rp_chk_time = QCheckBox('Use Time')
            self.rp_model = QLineEdit(); self.rp_model.setPlaceholderText('model_name')
            self.rp_region = QLineEdit(); self.rp_region.setPlaceholderText('idtype_region')
            self.rp_trimline = QLineEdit(); self.rp_trimline.setPlaceholderText('trim_line')
            self.btn_rp_search = QPushButton('Search')
            self.btn_rp_clear = QPushButton('Clear')
            for w in (QLabel('From:'), self.rp_from, QLabel('To:'), self.rp_to, self.rp_chk_time, self.rp_model, self.rp_region, self.rp_trimline, self.btn_rp_search, self.btn_rp_clear):
                self.rp_filt_bar.addWidget(w)
            self.rp_filt_bar.setContentsMargins(0, 0, 0, 0)
            self.rp_filt_bar.setSpacing(6)
            for w in (self.rp_from, self.rp_to, self.rp_model, self.rp_region, self.rp_trimline, self.btn_rp_search, self.btn_rp_clear):
                try:
                    w.setFixedHeight(26)
                except Exception:
                    pass
            for w in (self.rp_model, self.rp_region, self.rp_trimline):
                try:
                    w.setClearButtonEnabled(True)
                    w.setMinimumWidth(220)
                    sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                    w.setSizePolicy(sp)
                except Exception:
                    pass
            grid.addLayout(self.rp_filt_bar, 3, 0)

            # FINAL_PROCESSED filters
            self.fp_filt_bar = QHBoxLayout()
            self.fp_from = QDateTimeEdit(); self.fp_from.setCalendarPopup(True); self.fp_from.setDateTime(QDateTime.currentDateTime().addDays(-1))
            self.fp_to = QDateTimeEdit(); self.fp_to.setCalendarPopup(True); self.fp_to.setDateTime(QDateTime.currentDateTime().addDays(1))
            self.fp_chk_time = QCheckBox('Use Time')
            self.fp_model = QLineEdit(); self.fp_model.setPlaceholderText('model_name')
            self.fp_region = QLineEdit(); self.fp_region.setPlaceholderText('idtype_region')
            self.fp_trimline = QLineEdit(); self.fp_trimline.setPlaceholderText('trim_line')
            self.btn_fp_search = QPushButton('Search')
            self.btn_fp_clear = QPushButton('Clear')
            for w in (QLabel('From:'), self.fp_from, QLabel('To:'), self.fp_to, self.fp_chk_time, self.fp_model, self.fp_region, self.fp_trimline, self.btn_fp_search, self.btn_fp_clear):
                self.fp_filt_bar.addWidget(w)
            self.fp_filt_bar.setContentsMargins(0, 0, 0, 0)
            self.fp_filt_bar.setSpacing(6)
            for w in (self.fp_from, self.fp_to, self.fp_model, self.fp_region, self.fp_trimline, self.btn_fp_search, self.btn_fp_clear):
                try:
                    w.setFixedHeight(26)
                except Exception:
                    pass
            for w in (self.fp_model, self.fp_region, self.fp_trimline):
                try:
                    w.setClearButtonEnabled(True)
                    w.setMinimumWidth(220)
                    sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                    w.setSizePolicy(sp)
                except Exception:
                    pass
            grid.addLayout(self.fp_filt_bar, 3, 1)
            # Tables
            self.tbl_mes_data = QTableWidget()
            self.tbl_vin_processed = QTableWidget()
            self.tbl_reprint = QTableWidget()
            self.tbl_final_processed = QTableWidget()
            for tbl in (self.tbl_mes_data, self.tbl_vin_processed, self.tbl_reprint, self.tbl_final_processed):
                # Interaction
                tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
                tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
                tbl.setSelectionMode(QAbstractItemView.ExtendedSelection)
                tbl.setShowGrid(True)
                tbl.setAlternatingRowColors(True)
                tbl.setWordWrap(False)
                # Headers
                hh = tbl.horizontalHeader()
                vh = tbl.verticalHeader()
                if hh is not None:
                    hh.setStretchLastSection(False)
                    hh.setSectionResizeMode(QHeaderView.ResizeToContents)
                    hh.setHighlightSections(False)
                if vh is not None:
                    vh.setVisible(False)
                    vh.setDefaultSectionSize(24)
                # Sizing
                sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                tbl.setSizePolicy(sp)
                tbl.setMinimumHeight(160)
                # Scrolling: prefer horizontal scrollbar over compressing columns
                try:
                    tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
                except Exception:
                    pass
                # Style
                tbl.setStyleSheet(
                    """
                    QTableWidget { font-size: 11px; border: 1px solid #e6e9ef; border-radius: 6px; alternate-background-color: #fafbfd; gridline-color: #e6e9ef; }
                    QHeaderView::section { background: #f5f7fb; padding: 6px; font-weight: 600; border: 1px solid #e1e5ee; }
                    QTableWidget::item { padding: 3px 8px; }
                    QTableWidget::item:selected { background: #e6f0ff; color: #0f1419; }
                    QTableWidget::item:hover { background: #f2f6ff; }
                    """
                )

            # Bold labels for clarity and visible titles above each table
            lbl_mes = QLabel("mes_data"); lbl_mes.setStyleSheet("font-weight:600;")
            lbl_vp = QLabel("VIN_PROCESSED"); lbl_vp.setStyleSheet("font-weight:600;")
            lbl_rp = QLabel("reprint"); lbl_rp.setStyleSheet("font-weight:600;")
            lbl_fp = QLabel("FINAL_PROCESSED"); lbl_fp.setStyleSheet("font-weight:600;")

            # Group label + table to avoid overlap in grid cells
            col_mes = QVBoxLayout(); col_mes.setContentsMargins(0,0,0,0); col_mes.setSpacing(4)
            col_mes.addWidget(lbl_mes)
            col_mes.addWidget(self.tbl_mes_data)
            grid.addLayout(col_mes, 2, 0)

            col_vp = QVBoxLayout(); col_vp.setContentsMargins(0,0,0,0); col_vp.setSpacing(4)
            col_vp.addWidget(lbl_vp)
            col_vp.addWidget(self.tbl_vin_processed)
            grid.addLayout(col_vp, 2, 1)

            col_rp = QVBoxLayout(); col_rp.setContentsMargins(0,0,0,0); col_rp.setSpacing(4)
            col_rp.addWidget(lbl_rp)
            col_rp.addWidget(self.tbl_reprint)
            grid.addLayout(col_rp, 4, 0)

            col_fp = QVBoxLayout(); col_fp.setContentsMargins(0,0,0,0); col_fp.setSpacing(4)
            col_fp.addWidget(lbl_fp)
            col_fp.addWidget(self.tbl_final_processed)
            grid.addLayout(col_fp, 4, 1)
            # Allow table rows to take more vertical space relative to filter rows
            grid.setRowStretch(2, 1)
            grid.setRowStretch(4, 1)
            # Actions Toolbar (compact, top, avoids horizontal scrolling)
            from PyQt5.QtWidgets import QToolBar, QAction
            from PyQt5.QtGui import QKeySequence
            self.toolbar_actions = QToolBar("MES Actions")
            try:
                from PyQt5.QtCore import QSize, Qt
                # Bigger icons for operator visibility
                self.toolbar_actions.setIconSize(QSize(28, 28))
                # Show text labels beside icons for clarity
                self.toolbar_actions.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            except Exception:
                pass
            # Icons
            style = self.style()
            try:
                from PyQt5.QtWidgets import QStyle
                from PyQt5.QtGui import QIcon, QPixmap, QPainter, QPen, QColor
                ico_refresh = style.standardIcon(QStyle.SP_BrowserReload)
                ico_add = style.standardIcon(QStyle.SP_FileDialogNewFolder)
                ico_send = style.standardIcon(QStyle.SP_ArrowRight)
                # Build a custom red cross icon for Delete
                pm = QPixmap(64, 64)
                pm.fill(Qt.transparent)
                p = QPainter(pm)
                pen = QPen(QColor('#d32f2f'))
                pen.setWidth(10)
                p.setPen(pen)
                p.drawLine(12, 12, 52, 52)
                p.drawLine(52, 12, 12, 52)
                p.end()
                ico_delete = QIcon(pm)
            except Exception:
                ico_refresh = ico_add = ico_send = ico_delete = None
            # Toolbar actions
            act_refresh_all = QAction(ico_refresh, "Refresh", self)
            act_refresh_all.setShortcut(QKeySequence("F5"))
            act_refresh_all.triggered.connect(self._refresh_all_tables)
            self.toolbar_actions.addAction(act_refresh_all)

            act_send_vp = QAction(ico_send, "Remark", self)
            act_send_vp.triggered.connect(lambda: self._copy_selected_to_reprint('VIN_PROCESSED', self.tbl_vin_processed))
            self.toolbar_actions.addAction(act_send_vp)

            act_send_fp = QAction(ico_send, "Send Final Table To Reprint", self)
            act_send_fp.triggered.connect(lambda: self._copy_selected_to_reprint('FINAL_PROCESSED', self.tbl_final_processed))
            self.toolbar_actions.addAction(act_send_fp)

            act_add_rp = QAction(ico_add, "Add VIN→RP", self)
            act_add_rp.triggered.connect(self._on_add_vin_to_reprint)
            # self.toolbar_actions.addAction(act_add_rp)

            self.toolbar_actions.addSeparator()

            # Add Edit button for reprint table
            style = QApplication.style()
            ico_edit = style.standardIcon(QStyle.SP_FileDialogDetailedView) if style else None
            act_edit = QAction(ico_edit, "Edit Selected (Reprint)", self)
            act_edit.triggered.connect(self._edit_selected_reprint)
            self.toolbar_actions.addAction(act_edit)

            act_delete = QAction(ico_delete, "Delete Selected", self)
            act_delete.setShortcut(QKeySequence.Delete)
            act_delete.triggered.connect(self._delete_focused_table_selection)
            self.toolbar_actions.addAction(act_delete)

            # Place toolbar: if right column layout exists, add above scroll area so it stays sticky.
            placed_toolbar_in_parent = False
            try:
                if hasattr(self, 'right_col_layout') and self.right_col_layout is not None:
                    self.right_col_layout.addWidget(self.toolbar_actions)
                    placed_toolbar_in_parent = True
            except Exception:
                placed_toolbar_in_parent = False
            if not placed_toolbar_in_parent:
                # Fallback: place inside grid
                grid.addWidget(self.toolbar_actions, 0, 0, 1, 2)

            # Selection helpers (retain for future use but don't place in a wide single row)
            self.btn_select_top10_mes = QPushButton("Select Top 10 (mes)")
            self.btn_select_top10_mes.clicked.connect(lambda: self._select_top_n(self.tbl_mes_data, 10))
            self.btn_clear_sel_mes = QPushButton("Clear Selection (mes)")
            self.btn_clear_sel_mes.clicked.connect(lambda: self.tbl_mes_data.clearSelection())
            self.btn_select_top10_vp = QPushButton("Select Top 10 (VIN_PROCESSED)")
            self.btn_select_top10_vp.clicked.connect(lambda: self._select_top_n(self.tbl_vin_processed, 10))
            self.btn_clear_sel_vp = QPushButton("Clear Selection (VIN_PROCESSED)")
            self.btn_clear_sel_vp.clicked.connect(lambda: self.tbl_vin_processed.clearSelection())
            self.btn_select_top10_rp = QPushButton("Select Top 10 (reprint)")
            self.btn_select_top10_rp.clicked.connect(lambda: self._select_top_n(self.tbl_reprint, 10))
            self.btn_clear_sel_rp = QPushButton("Clear Selection (reprint)")
            self.btn_clear_sel_rp.clicked.connect(lambda: self.tbl_reprint.clearSelection())
            self.btn_select_top10_fp = QPushButton("Select Top 10 (FINAL)")
            self.btn_select_top10_fp.clicked.connect(lambda: self._select_top_n(self.tbl_final_processed, 10))
            self.btn_clear_sel_fp = QPushButton("Clear Selection (FINAL)")
            self.btn_clear_sel_fp.clicked.connect(lambda: self.tbl_final_processed.clearSelection())
            # Delete actions per table
            self.btn_delete_mes = QPushButton("Delete Selected (mes_data)")
            self.btn_delete_mes.clicked.connect(lambda: self._delete_selected_from('mes_data', self.tbl_mes_data))
            self.btn_delete_vp = QPushButton("Delete Selected (VIN_PROCESSED)")
            self.btn_delete_vp.clicked.connect(lambda: self._delete_selected_from('VIN_PROCESSED', self.tbl_vin_processed))
            self.btn_delete_rp = QPushButton("Delete Selected (reprint)")
            self.btn_delete_rp.clicked.connect(lambda: self._delete_selected_from('reprint', self.tbl_reprint))
            self.btn_delete_fp = QPushButton("Delete Selected (FINAL_PROCESSED)")
            self.btn_delete_fp.clicked.connect(lambda: self._delete_selected_from('FINAL_PROCESSED', self.tbl_final_processed))
            # Style: red buttons with cross/trash icon
            try:
                from PyQt5.QtCore import QSize, Qt
                from PyQt5.QtGui import QIcon, QPixmap, QPainter, QPen, QColor
                red_css = (
                    "QPushButton { background-color: #d32f2f; color: #ffffff; border: 1px solid #b71c1c;"
                    " padding: 6px 10px; border-radius: 4px; font-weight:600; }"
                    "QPushButton:hover { background-color: #b71c1c; }"
                )
                # Custom red cross icon
                pm = QPixmap(64, 64)
                pm.fill(Qt.transparent)
                p = QPainter(pm)
                pen = QPen(QColor('#ffffff'))
                pen.setWidth(10)
                p.setPen(pen)
                p.drawLine(12, 12, 52, 52)
                p.drawLine(52, 12, 12, 52)
                p.end()
                icon = QIcon(pm)
                for btn in (self.btn_delete_mes, self.btn_delete_vp, self.btn_delete_rp, self.btn_delete_fp):
                    btn.setStyleSheet(red_css)
                    try:
                        btn.setIcon(icon)
                        btn.setIconSize(QSize(24, 24))
                    except Exception:
                        pass
            except Exception:
                pass
            # Optional: per-table mini toolbars could be added near each label if desired
            # Add to RIGHT column, wrapped in a scroll area to avoid hiding steps
            if hasattr(self, 'right_col_layout'):
                sa = QScrollArea()
                sa.setWidget(top_group)
                sa.setWidgetResizable(True)
                sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
                sa.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
                # Let the right-side tables grow; the left column is already scrollable
                sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                sa.setSizePolicy(sp)
                # Toggle
                toggle_bar = QHBoxLayout()
                self.btn_toggle_tables = QPushButton("Hide MES Tables")
                self.btn_toggle_tables.setCheckable(True)
                self.btn_toggle_tables.setChecked(True)
                def _on_toggle(chk):
                    sa.setVisible(chk)
                    self.btn_toggle_tables.setText("Hide MES Tables" if chk else "Show MES Tables")
                self.btn_toggle_tables.toggled.connect(_on_toggle)
                toggle_bar.addWidget(self.btn_toggle_tables)
                toggle_bar.addStretch()
                self.right_col_layout.addLayout(toggle_bar)
                self.right_col_layout.addWidget(sa)
            # wire filters per table
            self.btn_mes_search.clicked.connect(self._refresh_mes_table)
            self.btn_mes_clear.clicked.connect(lambda: self._clear_filters_ctx('mes'))
            self.btn_vp_search.clicked.connect(self._refresh_vin_processed_table_ui)
            self.btn_vp_clear.clicked.connect(lambda: self._clear_filters_ctx('vp'))
            self.btn_rp_search.clicked.connect(self._refresh_reprint_table)
            self.btn_rp_clear.clicked.connect(lambda: self._clear_filters_ctx('rp'))
            self.btn_fp_search.clicked.connect(self._refresh_final_processed_table_ui)
            self.btn_fp_clear.clicked.connect(lambda: self._clear_filters_ctx('fp'))

            # initial data
            self._refresh_all_tables()
        except Exception as e:
            print(f"[WARN] _build_top_tables_ui failed: {e}")

    def _rebuild_two_column_layout_if_needed(self):
        try:
            if getattr(self, '_two_col_built', False):
                return
            if not hasattr(self, 'layout') or self.layout is None:
                return
            # Local imports for safety
            try:
                from PyQt5.QtWidgets import QSplitter, QWidget
                from PyQt5.QtCore import Qt
            except Exception:
                pass
            # Create left/right column layouts
            left_col = QVBoxLayout()
            right_col = QVBoxLayout()
            # Move existing items from the dedicated content layout into left_col
            items = []
            try:
                src_layout = self.layout  # content layout on self._content_root
            except Exception:
                src_layout = None
            if src_layout is not None:
                while src_layout.count():
                    items.append(src_layout.takeAt(0))
            for it in items:
                if it.widget() is not None:
                    left_col.addWidget(it.widget())
                elif it.layout() is not None:
                    left_col.addLayout(it.layout())
                else:
                    # spacer/item
                    left_col.addItem(it)
            # If nothing was migrated (likely due to earlier guarded blocks), move the entire content widget
            try:
                if (len(items) == 0) and hasattr(self, '_content_root') and self._content_root is not None:
                    left_col.addWidget(self._content_root)
            except Exception:
                pass
            # Put layouts into QWidget containers for splitter
            left_widget = QWidget()
            # Prevent underlying tabs from bleeding through: make background opaque
            try:
                left_widget.setAutoFillBackground(True)
                left_widget.setStyleSheet("background:#ffffff;")
            except Exception:
                pass
            try:
                # Ensure the content widget expands horizontally and grows vertically with its layout
                left_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            except Exception:
                pass
            left_scroll = QScrollArea()
            left_scroll.setWidgetResizable(True)
            left_scroll.setWidget(left_widget)
            left_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
            # Ensure vertical scroll always visible and left pane wide enough
            try:
                left_scroll.setMinimumWidth(520)
            except Exception:
                pass
            # Tidy spacing so content sizes correctly and scrollbars appear when needed
            try:
                left_col.setContentsMargins(8, 8, 8, 8)
                left_col.setSpacing(6)
            except Exception:
                pass
            left_widget.setLayout(left_col)
            # Add stretch at the end so the content stacks naturally and enables scrolling for tall forms
            try:
                left_col.addStretch(1)
            except Exception:
                pass
            left_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            # Keep vertical scrollbar always visible so deep content is reachable
            # Do not change vertical policy again here
            try:
                left_scroll.setMinimumWidth(520)  # Ensure reasonable minimum width
                left_scroll.setMinimumHeight(400)  # Ensure enough viewport to show scrollbar area
                # Explicitly show the vertical scrollbar in case of platform-specific behavior
                if left_scroll.verticalScrollBar() is not None:
                    left_scroll.verticalScrollBar().setVisible(True)
                # Ensure scrollbar not collapsed by global styles
                left_scroll.setStyleSheet("QScrollBar:vertical{width:14px;} QScrollBar::handle:vertical{background:#b0b0b0;border-radius:4px;} QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical{height:0px;}")
            except Exception:
                pass
            
            right_widget = QWidget()
            # Prevent bleed-through on right pane as well
            try:
                right_widget.setAutoFillBackground(True)
                right_widget.setStyleSheet("background:#ffffff;")
            except Exception:
                pass
            right_widget.setLayout(right_col)
            splitter = QSplitter(Qt.Horizontal)
            splitter.addWidget(left_scroll)
            splitter.addWidget(right_widget)
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 2)
            splitter.setHandleWidth(6)
            try:
                splitter.setCollapsible(0, False)
                splitter.setCollapsible(1, False)
            except Exception:
                pass
            try:
                splitter.setSizes([1200, 700])
            except Exception:
                pass
            splitter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            # Replace the old content container with the splitter in the root layout
            root_layout = self._root_layout if hasattr(self, '_root_layout') else self.layout
            try:
                if hasattr(self, '_content_root') and self._content_root is not None:
                    # Remove from root layout but keep the widget (it may have been moved into left_col)
                    try:
                        root_layout.removeWidget(self._content_root)
                    except Exception:
                        pass
                    # Do NOT delete; it may now live under left_col
            except Exception:
                pass
            try:
                # Keep header (e.g., live bar) at index 0, insert splitter right after
                root_layout.insertWidget(1, splitter)
            except Exception:
                root_layout.addWidget(splitter)
            # Ensure the splitter takes remaining space (header stays compact)
            try:
                root_layout.setStretch(0, 0)
                root_layout.setStretch(1, 1)
            except Exception:
                pass
            # Keep references for later adjustments
            self._splitter = splitter
            self._left_scroll = left_scroll
            self._right_widget = right_widget
            # Apply default sizes once the widget is shown
            try:
                QTimer.singleShot(0, self._apply_default_splitter_sizes)
            except Exception:
                pass
            # Expose references for later targeted additions
            self.left_col_layout = left_col
            self.right_col_layout = right_col
            # Keep root layout; but ensure any subsequent self.layout.add... goes into left column
            self._root_layout = root_layout
            self.layout = self.left_col_layout
            self._two_col_built = True
            # Ensure steps group is placed after the retentive/bypass block after rebuild
            # try:
            #     QTimer.singleShot(0, self._place_steps_after_retentive)
            #     QTimer.singleShot(300, self._place_steps_after_retentive)
            #     QTimer.singleShot(800, self._place_steps_after_retentive)
            #     # Final safety pass: place at absolute end in case more items were added late
            #     QTimer.singleShot(1500, self._place_steps_group_last)
            # except Exception:
            #     pass
        except Exception as e:
            print(f"[WARN] _rebuild_two_column_layout_if_needed: {e}")

    def _apply_default_splitter_sizes(self):
        try:
            if hasattr(self, '_splitter') and self._splitter is not None:
                # Favor left content pane by default
                try:
                    self._splitter.setSizes([400, 1600])
                except Exception:
                    pass
                # Prevent accidental collapsing and ensure visibility
                try:
                    self._splitter.setCollapsible(0, False)
                    self._splitter.setCollapsible(1, False)
                except Exception:
                    pass
                # Ensure left scroll stays visible with AlwaysOn policy
                try:
                    if hasattr(self, '_left_scroll') and self._left_scroll is not None:
                        self._left_scroll.show()
                        self._left_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
                        # Make sure it has some minimum width so it can't disappear
                        try:
                            self._left_scroll.setMinimumWidth(420)
                        except Exception:
                            pass
                except Exception:
                    pass
        except Exception:
            pass

    def _place_steps_group_last(self):
        try:
            if not hasattr(self, 'steps_group'):
                return
            # Prefer the left column layout; fallback to self.layout
            target_layout = None
            if hasattr(self, 'left_col_layout') and self.left_col_layout is not None:
                target_layout = self.left_col_layout
            elif hasattr(self, 'layout') and self.layout is not None:
                target_layout = self.layout
            if target_layout is None:
                return
            try:
                # Detach from any previous parent/layout to avoid duplication
                self.steps_group.setParent(None)
            except Exception:
                pass
            try:
                target_layout.addWidget(self.steps_group)
            except Exception:
                pass
        except Exception as e:
            print(f"[WARN] _place_steps_group_last: {e}")

    # def _place_steps_after_retentive(self):
    #     """Place the steps group just after the retentive/bypass row if present; else at the end."""
    #     try:
    #         if not hasattr(self, 'steps_group'):
    #             return
    #         # Determine target layout (left column)
    #         layout = None
    #         if hasattr(self, 'left_col_layout') and self.left_col_layout is not None:
    #             layout = self.left_col_layout
    #         elif hasattr(self, 'layout') and self.layout is not None:
    #             layout = self.layout
    #         if layout is None:
    #             return

    #         # Identify the retentive/bypass container object(s) if available
    #         candidates = []
    #         for name in ['retentive_row', 'retentive_layout', 'bypass_row', 'bypass_layout']:
    #             if hasattr(self, name) and getattr(self, name) is not None:
    #                 candidates.append(getattr(self, name))
    #         # Also consider an explicit bypass widget holder if present
    #         if hasattr(self, 'bypass_widget') and getattr(self, 'bypass_widget') is not None:
    #             candidates.append(getattr(self, 'bypass_widget'))

    #         insert_idx = -1
    #         # Scan the layout items to find the furthest index among candidates
    #         try:
    #             from PyQt5.QtWidgets import QWidget
    #         except Exception:
    #             QWidget = None
    #         count = layout.count()
    #         for i in range(count):
    #             it = layout.itemAt(i)
    #             w = it.widget()
    #             l = it.layout()
    #             for obj in candidates:
    #                 if obj is None:
    #                     continue
    #                 if w is not None and w is obj:
    #                     insert_idx = max(insert_idx, i + 1)
    #                 if l is not None and l is obj:
    #                     insert_idx = max(insert_idx, i + 1)

    #         # Remove steps_group from current parent to avoid duplicates
    #         try:
    #             self.steps_group.setParent(None)
    #         except Exception:
    #             pass

    #         if insert_idx != -1:
    #             try:
    #                 layout.insertWidget(insert_idx, self.steps_group)
    #                 return
    #             except Exception:
    #                 pass

    #         # Fallback: place at the end
    #         try:
    #             layout.addWidget(self.steps_group)
    #         except Exception:
    #             pass
    #     except Exception as e:
    #         print(f"[WARN] _place_steps_after_retentive: {e}")

    # ---------- Table refresh helpers ----------
    def _refresh_all_tables(self):
        try:
            self._refresh_mes_table()
            self._refresh_vin_processed_table_ui()
            self._refresh_reprint_table()
            self._refresh_final_processed_table_ui()
        except Exception as e:
            print(f"[WARN] _refresh_all_tables: {e}")

    def _conn(self):
        conn_str = get_sqlserver_conn_str()
        return pyodbc.connect(conn_str)

    def _query_to_table(self, table_widget, sql):
        try:
            with self._conn() as conn:
                cur = conn.cursor()
                # Choose filter context based on table widget
                def build_ctx(prefix):
                    try:
                        use_time = getattr(self, f'{prefix}_chk_time').isChecked()
                    except Exception:
                        use_time = False
                    ctx = {
                        'use_time': use_time,
                        'from': getattr(self, f'{prefix}_from').dateTime().toString('yyyy-MM-dd HH:mm:ss') if hasattr(self, f'{prefix}_from') else None,
                        'to': getattr(self, f'{prefix}_to').dateTime().toString('yyyy-MM-dd HH:mm:ss') if hasattr(self, f'{prefix}_to') else None,
                        'model': getattr(self, f'{prefix}_model').text().strip() if hasattr(self, f'{prefix}_model') else '',
                        'region': getattr(self, f'{prefix}_region').text().strip() if hasattr(self, f'{prefix}_region') else '',
                        'trim': getattr(self, f'{prefix}_trimline').text().strip() if hasattr(self, f'{prefix}_trimline') else '',
                    }
                    return ctx

                prefix = None
                if table_widget is self.tbl_mes_data:
                    prefix = 'mes'
                elif table_widget is self.tbl_vin_processed:
                    prefix = 'vp'
                elif table_widget is self.tbl_reprint:
                    prefix = 'rp'
                elif table_widget is self.tbl_final_processed:
                    prefix = 'fp'

                where = []
                params = []
                if prefix is not None:
                    ctx = build_ctx(prefix)
                    if ctx['use_time'] and (ctx['from'] and ctx['to']):
                        where.append("(COALESCE(received_at, processed_at) BETWEEN ? AND ?)")
                        params.extend([ctx['from'], ctx['to']])
                    if ctx['model']:
                        where.append("(model_name LIKE ?)")
                        params.append('%' + ctx['model'] + '%')
                    if ctx['region']:
                        where.append("(idtype_region LIKE ?)")
                        params.append('%' + ctx['region'] + '%')
                    if ctx['trim']:
                        where.append("(trim_line LIKE ?)")
                        params.append('%' + ctx['trim'] + '%')

                base_sql = sql
                if where:
                    up = sql.upper()
                    ob_idx = up.rfind(' ORDER BY ')
                    clause = ' WHERE ' + ' AND '.join(where) + ' '
                    if ob_idx != -1:
                        base_sql = sql[:ob_idx] + clause + sql[ob_idx:]
                    else:
                        base_sql = sql + clause

                cur.execute(base_sql, params)
                cols = [c[0] for c in cur.description]
                rows = cur.fetchall()
            table_widget.clear()
            table_widget.setColumnCount(len(cols))
            table_widget.setRowCount(len(rows))
            table_widget.setHorizontalHeaderLabels(cols)
            for r, row in enumerate(rows):
                for c, val in enumerate(row):
                    item = QTableWidgetItem(str(val) if val is not None else '')
                    table_widget.setItem(r, c, item)
        except Exception as e:
            print(f"[WARN] _query_to_table: {e}")

    def _refresh_mes_table(self):
        self._query_to_table(self.tbl_mes_data, "SELECT TOP 100 * FROM mes_data ORDER BY id ASC")

    def _refresh_vin_processed_table_ui(self):
        self._query_to_table(self.tbl_vin_processed, "SELECT TOP 100 * FROM VIN_PROCESSED ORDER BY id DESC")

    def _refresh_reprint_table(self):
        self._query_to_table(self.tbl_reprint, "SELECT TOP 100 * FROM reprint ORDER BY id ASC")

    def _refresh_final_processed_table_ui(self):
        self._query_to_table(self.tbl_final_processed, "SELECT TOP 100 * FROM FINAL_PROCESSED ORDER BY id DESC")

    def _clear_filters_ctx(self, which):
        try:
            if which == 'mes':
                self.mes_model.clear(); self.mes_region.clear(); self.mes_trimline.clear(); self.mes_chk_time.setChecked(False)
                self._refresh_mes_table()
            elif which == 'vp':
                self.vp_model.clear(); self.vp_region.clear(); self.vp_trimline.clear(); self.vp_chk_time.setChecked(False)
                self._refresh_vin_processed_table_ui()
            elif which == 'rp':
                self.rp_model.clear(); self.rp_region.clear(); self.rp_trimline.clear(); self.rp_chk_time.setChecked(False)
                self._refresh_reprint_table()
            elif which == 'fp':
                self.fp_model.clear(); self.fp_region.clear(); self.fp_trimline.clear(); self.fp_chk_time.setChecked(False)
                self._refresh_final_processed_table_ui()
        except Exception:
            pass

    def _select_top_n(self, table_widget, n):
        try:
            table_widget.clearSelection()
            rows = min(n, table_widget.rowCount())
            if rows <= 0:
                return
            for r in range(rows):
                for c in range(table_widget.columnCount()):
                    item = table_widget.item(r, c)
                    if item:
                        item.setSelected(True)
        except Exception:
            pass

    # ---------- Delete helpers ----------
    def _get_selected_ids(self, table_widget):
        try:
            # find 'id' column (case-insensitive)
            id_col = -1
            for c in range(table_widget.columnCount()):
                hdr = table_widget.horizontalHeaderItem(c)
                name = hdr.text().strip().lower() if hdr else ''
                if name == 'id':
                    id_col = c
                    break
            if id_col == -1:
                return []
            selected_rows = set(idx.row() for idx in table_widget.selectedIndexes())
            ids = []
            for r in selected_rows:
                it = table_widget.item(r, id_col)
                if it:
                    try:
                        ids.append(int(it.text()))
                    except Exception:
                        # keep as raw text if cannot parse int
                        t = it.text().strip()
                        if t:
                            ids.append(t)
            return ids
        except Exception:
            return []

    def _delete_selected_from(self, table_name, table_widget):
        try:
            ids = self._get_selected_ids(table_widget)
            if not ids:
                try:
                    self.append_status_log(f"No rows selected or 'id' column missing for {table_name}")
                except Exception:
                    print(f"[INFO] No rows selected or 'id' column missing for {table_name}")
                return
            # Ask for confirmation
            try:
                from PyQt5.QtWidgets import QMessageBox
                msg = f"Delete {len(ids)} row(s) from {table_name}?\nThis action cannot be undone."
                res = QMessageBox.question(self, "Confirm Deletion", msg,
                                           QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if res != QMessageBox.Yes:
                    return
            except Exception:
                # If QMessageBox is unavailable, proceed without UI confirmation
                pass
            placeholders = ','.join(['?'] * len(ids))
            sql = f"DELETE FROM {table_name} WHERE id IN ({placeholders})"
            with self._conn() as conn:
                cur = conn.cursor()
                cur.execute(sql, ids)
                conn.commit()
            # refresh the affected table
            if table_widget is self.tbl_mes_data:
                self._refresh_mes_table()
            elif table_widget is self.tbl_vin_processed:
                self._refresh_vin_processed_table_ui()
            elif table_widget is self.tbl_reprint:
                self._refresh_reprint_table()
            elif table_widget is self.tbl_final_processed:
                self._refresh_final_processed_table_ui()
            try:
                self.append_status_log(f"Deleted {len(ids)} row(s) from {table_name}")
            except Exception:
                print(f"[INFO] Deleted {len(ids)} row(s) from {table_name}")
        except Exception as e:
            try:
                self.append_status_log(f"Delete failed for {table_name}: {e}")
            except Exception:
                print(f"[WARN] Delete failed for {table_name}: {e}")

    def _get_focused_or_selected_table(self):
        try:
            tables = [
                ('mes_data', self.tbl_mes_data),
                ('VIN_PROCESSED', self.tbl_vin_processed),
                ('reprint', self.tbl_reprint),
                ('FINAL_PROCESSED', self.tbl_final_processed),
            ]
            try:
                from PyQt5.QtWidgets import QApplication
                fw = QApplication.focusWidget()
            except Exception:
                fw = None
            # Prefer focused table
            for name, tbl in tables:
                try:
                    if fw is tbl or (fw is not None and tbl.isAncestorOf(fw)):
                        return name, tbl
                except Exception:
                    pass
            # Fallback: any table with a selection
            for name, tbl in tables:
                try:
                    if len(tbl.selectedIndexes()) > 0:
                        return name, tbl
                except Exception:
                    pass
            # Default to mes_data
            return tables[0]
        except Exception:
            return ('mes_data', getattr(self, 'tbl_mes_data', None))

    def _edit_selected_reprint(self):
        """Open edit dialog for selected reprint entry."""
        try:
            # Get selected rows from reprint table
            selected = self.tbl_reprint.selectionModel().selectedRows()
            if not selected:
                QMessageBox.information(self, 'No Selection', 'Please select a row to edit.')
                return
                
            # For now, only allow single row edit
            if len(selected) > 1:
                QMessageBox.information(self, 'Edit', 'Please select only one row to edit.')
                return
                
            # Get the row data
            row = selected[0].row()
            model = self.tbl_reprint.model()
            
            # Create a dictionary of column names and values
            row_data = {}
            for col in range(model.columnCount()):
                index = model.index(row, col)
                column_name = model.headerData(col, Qt.Horizontal)
                row_data[column_name] = index.data()
            
            # Create and show edit dialog
            dialog = EditReprintDialog(row_data, self)
            if dialog.exec_() == QDialog.Accepted:
                # Get updated data from dialog
                updated_data = dialog.get_updated_data()
                
                # Update the database
                self._update_reprint_entry(row_data['id'], updated_data)
                
                # Refresh the table
                self._refresh_reprint_table()
                
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Failed to edit reprint entry: {str(e)}')
            print(f'[ERROR] _edit_selected_reprint: {e}')
    
    def _update_reprint_entry(self, entry_id, data):
        """Update reprint entry in SQL Server database."""
        try:
            conn_str = get_sqlserver_conn_str()
            with pyodbc.connect(conn_str, autocommit=True) as conn:
                cursor = conn.cursor()
                
                # Prepare data for update
                set_parts = []
                params = []
                
                for col, value in data.items():
                    # Handle datetime fields
                    if 'date' in col.lower() or 'at' in col.lower():
                        try:
                            # If it's a string that looks like a datetime, convert it
                            if isinstance(value, str) and value.strip():
                                # Try to parse the datetime string
                                from datetime import datetime
                                dt = datetime.strptime(value, '%Y-%m-%d %H:%M:%S')[:-3]
                                set_parts.append(f'[{col}] = ?')
                                params.append(dt)
                            else:
                                set_parts.append(f'[{col}] = ?')
                                params.append(value)
                        except ValueError:
                            # If conversion fails, keep the original value
                            set_parts.append(f'[{col}] = ?')
                            params.append(value)
                    else:
                        set_parts.append(f'[{col}] = ?')
                        params.append(value)
                
                # Add the WHERE clause parameter
                params.append(entry_id)
                
                # Build and execute the query
                set_clause = ', '.join(set_parts)
                query = f'UPDATE reprint SET {set_clause} WHERE id = ?'
                cursor.execute(query, params)
                
            QMessageBox.information(self, 'Success', 'Reprint entry updated successfully.')
            
        except Exception as e:
            error_msg = str(e).replace('\n', ' ').replace('\r', '')
            QMessageBox.critical(self, 'Error', f'Failed to update reprint entry: {error_msg}')
            print(f'[ERROR] _update_reprint_entry: {e}')
            import traceback
            traceback.print_exc()
            raise

    def _delete_focused_table_selection(self):
        try:
            name, tbl = self._get_focused_or_selected_table()
            if tbl is None:
                return
            self._delete_selected_from(name, tbl)
        except Exception:
            pass

    # --- Auto start/stop handlers ---
    def _set_auto_start(self, enable):
        try:
            auto_start_tag = self.tag_manager.get_address_by_description('AUTO START', 19)
            if auto_start_tag is None:
                self.append_status_log("AUTO START tag not found")
                return
            if enable:
                # Turn ON
                if hasattr(self, 'modbus_io') and self.modbus_io:
                    self.modbus_io.write_output(auto_start_tag, True)
                self.tag_manager.set_value(auto_start_tag, True)
                self.append_status_log("AUTO START set ON")
            else:
                # Turn OFF
                if hasattr(self, 'modbus_io') and self.modbus_io:
                    self.modbus_io.write_output(auto_start_tag, False)
                self.tag_manager.set_value(auto_start_tag, False)
                self.append_status_log("AUTO START set OFF")
        except Exception as e:
            self.append_status_log(f"AUTO START toggle failed: {e}")

    # ---------- Reprint actions ----------
    def _get_table_columns_and_types(self, table_name):
        try:
            with self._conn() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT COLUMN_NAME, DATA_TYPE
                    FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_NAME = ?
                    ORDER BY ORDINAL_POSITION
                    """,
                    (table_name,),
                )
                return [(row[0], row[1]) for row in cur.fetchall()]
        except Exception as e:
            print(f"[WARN] _get_table_columns_and_types({table_name}): {e}")
            return []

    def _ensure_reprint_columns_from(self, source_table):
        """Ensure all columns from source_table exist in reprint (except identity/id)."""
        try:
            src_cols = [name for name, _ in self._get_table_columns_and_types(source_table)]
            tgt_cols = set(self._get_table_columns('reprint'))
            if not src_cols:
                return
            # Exclude typical identity columns
            exclude_cols = {'id'}
            missing = [c for c in src_cols if c not in tgt_cols and c not in exclude_cols]
            if not missing:
                return
            with self._conn() as conn:
                cur = conn.cursor()
                for col in missing:
                    # Use NVARCHAR(MAX) as generic to avoid type mismatches
                    cur.execute(f"ALTER TABLE reprint ADD [{col}] NVARCHAR(MAX) NULL")
                conn.commit()
            print(f"[INFO] reprint table synchronized with {source_table}: added {len(missing)} column(s)")
        except Exception as e:
            print(f"[WARN] _ensure_reprint_columns_from({source_table}): {e}")
    def _get_table_columns(self, table_name):
        try:
            with self._conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ? ORDER BY ORDINAL_POSITION", (table_name,))
                return [row[0] for row in cur.fetchall()]
        except Exception as e:
            print(f"[WARN] _get_table_columns({table_name}): {e}")
            return []

    def _copy_selected_to_reprint(self, source_table, table_widget):
        """Copy selected rows from source_table to reprint using DB columns, not UI text.

        Strategy:
        - Ensure reprint has all columns present in source_table (except identity/id)
        - Identify selected row IDs via the UI 'id' column (case-insensitive)
        - Compute column intersection between source_table and reprint, excluding identity/system columns
        - Insert via INSERT INTO reprint(cols...) SELECT cols... FROM source_table WHERE id=?
          plus optional literals for received_at (GETDATE) and processed_status ('PENDING') if needed
        """
        try:
            # Ensure target table has at least the columns from the selected source
            self._ensure_reprint_columns_from(source_table)

            # Determine selected IDs from UI table
            headers = [table_widget.horizontalHeaderItem(i).text() for i in range(table_widget.columnCount())]
            headers_lc = {h.lower(): i for i, h in enumerate(headers) if h}
            id_col_idx = headers_lc.get('id')
            if id_col_idx is None:
                # Fallback: try to locate VIN and use that (less ideal if VIN duplicates)
                vin_idx = headers_lc.get('vin')
            else:
                vin_idx = None
            selected_rows = sorted(list({idx.row() for idx in table_widget.selectedIndexes()}))
            if not selected_rows:
                return

            selected_ids = []
            selected_vins = []
            for r in selected_rows:
                if id_col_idx is not None:
                    itm = table_widget.item(r, id_col_idx)
                    if itm is not None and itm.text().strip():
                        try:
                            selected_ids.append(int(itm.text()))
                        except Exception:
                            pass
                elif vin_idx is not None:
                    itm = table_widget.item(r, vin_idx)
                    if itm is not None and itm.text().strip():
                        selected_vins.append(itm.text().strip())

            if not selected_ids and not selected_vins:
                return

            # Build column intersection
            src_cols = self._get_table_columns(source_table)
            tgt_cols = self._get_table_columns('reprint')
            if not src_cols or not tgt_cols:
                return
            excluded = {'id'}
            common_cols = [c for c in src_cols if c in tgt_cols and c not in excluded]

            # Optional literals
            include_received_at = ('received_at' in tgt_cols) and ('received_at' not in common_cols)
            include_status = ('processed_status' in tgt_cols) and ('processed_status' not in common_cols)

            insert_cols = list(common_cols)
            if include_received_at:
                insert_cols.append('received_at')
            if include_status:
                insert_cols.append('processed_status')

            select_cols_expr = ', '.join(f"[{c}]" for c in common_cols)
            if include_received_at:
                select_cols_expr += ", GETDATE()"
            if include_status:
                select_cols_expr += ", 'PENDING'"

            with self._conn() as conn:
                cur = conn.cursor()
                if selected_ids:
                    for row_id in selected_ids:
                        sql = f"INSERT INTO reprint ({', '.join('['+c+']' for c in insert_cols)}) SELECT {select_cols_expr} FROM {source_table} WHERE id = ?"
                        cur.execute(sql, (row_id,))
                elif selected_vins:
                    for vin in selected_vins:
                        sql = f"INSERT INTO reprint ({', '.join('['+c+']' for c in insert_cols)}) SELECT {select_cols_expr} FROM {source_table} WHERE vin = ?"
                        cur.execute(sql, (vin,))
                conn.commit()
            self._refresh_reprint_table()
        except Exception as e:
            print(f"[WARN] _copy_selected_to_reprint: {e}")

    def _on_add_vin_to_reprint(self):
        try:
            # Try to use any current VIN or ask via a simple input dialog alternative
            vin = ''
            try:
                vin = self._current_vin()
            except Exception:
                vin = ''
            if not vin and hasattr(self, 'vin_input') and self.vin_input is not None:
                vin = (self.vin_input.text() or '').strip()
            if not vin:
                # If no VIN available, do nothing quietly
                return
            with self._conn() as conn:
                cur = conn.cursor()
                cur.execute("INSERT INTO reprint (vin, received_at, processed_status) VALUES (?, GETDATE(), 'PENDING')", (vin,))
                conn.commit()
            self._refresh_reprint_table()
        except Exception as e:
            print(f"[WARN] _on_add_vin_to_reprint: {e}")

    # ---------- DB ensure helpers ----------
    def _init_reprint_table(self):
        try:
            with self._conn() as conn:
                cur = conn.cursor()
                cur.execute("""
IF OBJECT_ID('dbo.reprint','U') IS NULL
BEGIN
    CREATE TABLE dbo.reprint (
        id INT IDENTITY(1,1) PRIMARY KEY,
        vin NVARCHAR(50) NOT NULL,
        trim_line NVARCHAR(50) NULL,
        received_at DATETIME2 NOT NULL DEFAULT(GETDATE()),
        processed_status NVARCHAR(20) NULL
    );
END
                """)
                conn.commit()
            print("[INFO] reprint table ready")
        except Exception as e:
            print(f"[WARN] _init_reprint_table: {e}")

    def _init_final_processed_table(self):
        try:
            with self._conn() as conn:
                cur = conn.cursor()
                cur.execute("""
IF OBJECT_ID('dbo.FINAL_PROCESSED','U') IS NULL
BEGIN
    CREATE TABLE dbo.FINAL_PROCESSED (
        id INT IDENTITY(1,1) PRIMARY KEY,
        vin NVARCHAR(50) NOT NULL,
        ok_ng_status NVARCHAR(10) NULL,
        processed_at DATETIME2 NOT NULL DEFAULT(GETDATE())
    );
END
                """)
                conn.commit()
            print("[INFO] FINAL_PROCESSED table ready")
        except Exception as e:
            print(f"[WARN] _init_final_processed_table: {e}")

    def _ensure_processed_status_columns(self):
        try:
            with self._conn() as conn:
                cur = conn.cursor()
                cur.execute("IF COL_LENGTH('dbo.mes_data','processed_status') IS NULL ALTER TABLE dbo.mes_data ADD processed_status NVARCHAR(20) NULL;")
                cur.execute("IF COL_LENGTH('dbo.reprint','processed_status') IS NULL ALTER TABLE dbo.reprint ADD processed_status NVARCHAR(20) NULL;")
                conn.commit()
            print("[INFO] processed_status columns ensured")
        except Exception as e:
            print(f"[WARN] _ensure_processed_status_columns: {e}")

        # # Ensure steps are positioned after all checkboxes/inputs; schedule a couple of late passes
        # try:
        #     QTimer.singleShot(0, self._place_steps_after_retentive)
        #     QTimer.singleShot(300, self._place_steps_after_retentive)
        #     QTimer.singleShot(800, self._place_steps_after_retentive)
        # except Exception:
        #     pass



      
        # # --- Servo Position Input ---
        # self.servo_pos_input = QLineEdit()
        # self.servo_pos_input.setPlaceholderText('Servo Cut Position')
        # self.layout.addWidget(self.servo_pos_input)

    
        # --- Group Size (settable) ---
        try:
            # Load from settings.json if present
            import json
            with open('settings.json', 'r') as _sf:
                _s = json.load(_sf)
            self._group_size = int(_s.get('mes_group_size', MAX_GROUP_SIZE))
        except Exception:
            self._group_size = MAX_GROUP_SIZE
        # # UI spinbox to adjust on the fly
        # try:
        #     from PyQt5.QtWidgets import QSpinBox
        #     grp_row = QHBoxLayout()
        #     grp_row.addWidget(QLabel('Group Size:'))
        #     self.spin_group_size = QSpinBox()
        #     self.spin_group_size.setRange(1, 50)
        #     self.spin_group_size.setValue(self._group_size)
        #     self.spin_group_size.valueChanged.connect(lambda v: setattr(self, '_group_size', int(v)))
        #     grp_row.addWidget(self.spin_group_size)
        #     self.layout.addLayout(grp_row)
        # except Exception:
        #     pass

    def _show_servo_popup(self, title, message, popup_type="info"):
        """Show servo-related popup in left bottom corner"""
        try:
            # Add to queue
            self.servo_popup_queue.append({
                'title': title,
                'message': message,
                'type': popup_type,
                'timestamp': time.time()
            })
            
            # Show next popup if none active
            if not self.servo_popup_active:
                self._show_next_servo_popup()
                
        except Exception as e:
            print(f"Error adding servo popup to queue: {e}")
    
    def _show_next_servo_popup(self):
        """Show the next servo popup in the queue"""
        if not self.servo_popup_queue or self.servo_popup_active:
            return
            
        self.servo_popup_active = True
        popup_data = self.servo_popup_queue.pop(0)
        
        # Create popup dialog
        popup = QDialog(self)
        popup.setWindowTitle(popup_data['title'])
        popup.setFixedSize(300, 150)
        popup.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
        
        # Position in left bottom corner
        screen_geometry = QApplication.desktop().screenGeometry()
        popup_x = screen_geometry.x() + 20
        popup_y = screen_geometry.y() + screen_geometry.height() - 170
        popup.move(popup_x, popup_y)
        
        # Set style based on type
        if popup_data['type'] == 'error':
            popup.setStyleSheet("""
                QDialog { background-color: #ffebee; border: 2px solid #f44336; border-radius: 8px; }
                QLabel { color: #c62828; font-weight: bold; }
                QPushButton { background-color: #f44336; color: white; border: none; padding: 8px; border-radius: 4px; }
            """)
        elif popup_data['type'] == 'warning':
            popup.setStyleSheet("""
                QDialog { background-color: #fff3e0; border: 2px solid #ff9800; border-radius: 8px; }
                QLabel { color: #e65100; font-weight: bold; }
                QPushButton { background-color: #ff9800; color: white; border: none; padding: 8px; border-radius: 4px; }
            """)
        else:  # info
            popup.setStyleSheet("""
                QDialog { background-color: #e3f2fd; border: 2px solid #2196f3; border-radius: 8px; }
                QLabel { color: #1565c0; font-weight: bold; }
                QPushButton { background-color: #2196f3; color: white; border: none; padding: 8px; border-radius: 4px; }
            """)    
    def _init_vin_processed_table(self):
        """
        Initialize VIN_PROCESSED table if it doesn't exist.
        
        This table stores all VIN data from MES_DATA with an additional OK_NG column
        to track the processing status of each VIN after marking and cutting operations.
        """
        try:
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            # Check if table exists
            cursor.execute("""
                SELECT COUNT(*) 
                FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_NAME = 'VIN_PROCESSED'
            """)
            
            if cursor.fetchone()[0] == 0:
                # Create VIN_PROCESSED table with same structure as MES_DATA plus OK_NG column
                cursor.execute("""
                    CREATE TABLE [dbo].[VIN_PROCESSED](
                        [id] [int] IDENTITY(1,1) NOT NULL,
                        [header] [nvarchar](max) NULL,
                        [timestamp] [nvarchar](max) NULL,
                        [device_id] [nvarchar](max) NULL,
                        [data_length] [nvarchar](max) NULL,
                        [blanks] [nvarchar](max) NULL,
                        [new_data_flag] [nvarchar](max) NULL,
                        [last_seq] [nvarchar](max) NULL,
                        [status] [nvarchar](max) NULL,
                        [trim_seq] [nvarchar](max) NULL,
                        [body_number] [nvarchar](max) NULL,
                        [model_name] [nvarchar](max) NULL,
                        [trim_level] [nvarchar](max) NULL,
                        [id_approval_no] [nvarchar](max) NULL,
                        [vin] [nvarchar](max) NULL,
                        [domestic_code] [nvarchar](max) NULL,
                        [prod_year] [nvarchar](max) NULL,
                        [const1] [nvarchar](max) NULL,
                        [prod_mm] [nvarchar](max) NULL,
                        [tm_remove_spec_req] [nvarchar](max) NULL,
                        [space1] [nvarchar](max) NULL,
                        [ext_color] [nvarchar](max) NULL,
                        [int_color] [nvarchar](max) NULL,
                        [bdytype] [nvarchar](max) NULL,
                        [engine_no] [nvarchar](max) NULL,
                        [rsv2] [nvarchar](max) NULL,
                        [total_weight] [nvarchar](max) NULL,
                        [max_traction_weight] [nvarchar](max) NULL,
                        [frt_axle_weight] [nvarchar](max) NULL,
                        [rr_axle_weight] [nvarchar](max) NULL,
                        [space2] [nvarchar](max) NULL,
                        [idtype_region] [nvarchar](max) NULL,
                        [p_c] [nvarchar](max) NULL,
                        [prod_mm_yy] [nvarchar](max) NULL,
                        [space3] [nvarchar](max) NULL,
                        [trim_line] [nvarchar](max) NULL,
                        [prod_mm_yy2] [nvarchar](max) NULL,
                        [received_at] [datetime] NULL,
                        [ok_ng] [nvarchar](10) NULL,
                        [processed_at] [datetime] NULL,
                    PRIMARY KEY CLUSTERED 
                    (
                        [id] ASC
                    )WITH (PAD_INDEX = OFF, STATISTICS_NORECOMPUTE = OFF, IGNORE_DUP_KEY = OFF, ALLOW_ROW_LOCKS = ON, ALLOW_PAGE_LOCKS = ON, OPTIMIZE_FOR_SEQUENTIAL_KEY = OFF) ON [PRIMARY]
                    ) ON [PRIMARY] TEXTIMAGE_ON [PRIMARY]
                """)
                
                # Add default values
                cursor.execute("""
                    ALTER TABLE [dbo].[VIN_PROCESSED] ADD  DEFAULT (getdate()) FOR [received_at]
                """)
                cursor.execute("""
                    ALTER TABLE [dbo].[VIN_PROCESSED] ADD  DEFAULT (getdate()) FOR [processed_at]
                """)
                
                print("[INFO] VIN_PROCESSED table created successfully")
            else:
                print("[INFO] VIN_PROCESSED table already exists")
                
            conn.close()
            
        except Exception as e:
            print(f"[ERROR] Failed to initialize VIN_PROCESSED table: {e}")
            
    def _store_vin_to_processed_table(self, vin, ok_ng_status):
        """Store VIN data from MES_DATA to VIN_PROCESSED table with OK/NG status"""
        try:
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            # Decide source table for reading original row(s)
            source_table = 'mes_data'
            if getattr(self, '_cycle_source', None) == 'reprint':
                source_table = 'reprint'
            # Get all rows from source table for this VIN
            cursor.execute(f"SELECT * FROM {source_table} WHERE vin = ? ORDER BY id DESC", (vin,))
            rows = cursor.fetchall()
            
            if not rows:
                print(f"[WARNING] No MES_DATA found for VIN: {vin}")
                conn.close()
                return False
                
            # Get column names
            columns = [column[0] for column in cursor.description]
            
            # Decide destination table
            dest_table = 'VIN_PROCESSED' if source_table == 'mes_data' else 'FINAL_PROCESSED'

            # Insert each row into destination with OK/NG status
            inserted_ids = []
            for row in rows:
                # Create a dictionary of column names and values
                row_dict = dict(zip(columns, row))
                
                # Exclude 'id' column from INSERT (it's auto-increment primary key)
                # Also check if 'ok_ng' already exists in source columns
                insert_columns = [col for col in columns if col.lower() not in ['id', 'ok_ng']]
                insert_values = [row[i] for i, col in enumerate(columns) if col.lower() not in ['id', 'ok_ng']]
                
                # Add ok_ng and processed_at if they don't exist
                if 'ok_ng' not in [col.lower() for col in columns]:
                    columns_str = ', '.join(insert_columns + ['ok_ng', 'processed_at'])
                    placeholders = ', '.join(['?'] * len(insert_columns) + ['?', '?'])
                    values = insert_values + [ok_ng_status, datetime.datetime.now()]
                else:
                    # If ok_ng exists in source, update its value in the row
                    columns_str = ', '.join(insert_columns + ['ok_ng', 'processed_at'])
                    placeholders = ', '.join(['?'] * len(insert_columns) + ['?', '?'])
                    values = insert_values + [ok_ng_status, datetime.datetime.now()]
                    
                    # Also update the ok_ng value in the row data if it exists
                    if 'ok_ng' in [col.lower() for col in columns]:
                        ok_ng_index = [col.lower() for col in columns].index('ok_ng')
                        values[ok_ng_index] = ok_ng_status
                
                # Insert into destination table (no need for identity_insert since we're excluding id)
                cursor.execute(f"INSERT INTO {dest_table} ({columns_str}) VALUES ({placeholders})", values)
                try:
                    inserted_ids.append(row_dict.get('id'))
                except Exception:
                    pass
                
            # Delete from source only if at least one row inserted
            try:
                if inserted_ids:
                    for sid in inserted_ids:
                        if sid is not None:
                            cursor.execute(f"DELETE FROM {source_table} WHERE id = ?", (sid,))
                else:
                    # mark as failed store
                    cursor.execute(f"UPDATE {source_table} SET processed_status = ? WHERE vin = ?", ('FAILED_STORE', vin))
            except Exception as de:
                print(f"[WARN] Source cleanup/flag failed: {de}")

            conn.close()
            print(f"[INFO] Stored VIN {vin} with status {ok_ng_status} to {dest_table} table")
            
            # Emit signal to update UI
            self.vin_processed_signal.emit(vin, ok_ng_status)
            
            return True
            
        except Exception as e:
            QMessageBox.information(self, "sql error vin proceed table", f"sql: {e}")
            print(f"[ERROR] Failed to store VIN to processed table: {e}")
            return False
            
    def _commit_pending_store_if_any(self):
        """Commit deferred OK/NG store for the current VIN, if pending.
        Returns True if a pending store existed and succeeded, else False.
        """
        try:
            status = getattr(self, '_pending_store_result', None)
            if not status:
                return False

            # Resolve VIN safely
            vin = None
            try:
                if isinstance(self.vin_memory, str) and self.vin_memory.strip():
                    vin = self.vin_memory.strip()
                elif hasattr(self, 'vin_input') and self.vin_input is not None:
                    txt = self.vin_input.text().strip()
                    vin = txt if txt else None
            except Exception:
                pass

            if not vin:
                # Cannot commit without a VIN; keep pending for later
                if hasattr(self, 'append_status_log'):
                    self.append_status_log("[WARN] No VIN available to commit pending store; will retry later")
                return False

            ok = self._store_vin_to_processed_table(vin, status)
            if ok:
                # Clear pending only on success
                self._pending_store_result = None
                if hasattr(self, 'append_status_log'):
                    self.append_status_log(f"Committed deferred store for VIN {vin} with status {status}")
                return True
            else:
                if hasattr(self, 'append_status_log'):
                    self.append_status_log(f"[WARN] Deferred store commit failed for VIN {vin}; will retry later")
                return False
        except Exception as e:
            try:
                if hasattr(self, 'append_status_log'):
                    self.append_status_log(f"[ERROR] commit pending store: {e}")
            except Exception:
                pass
            return False
            
    def _on_vin_processed(self, vin, status):
        """Slot to handle VIN processed signal"""
        self._refresh_vin_counts()
        self.append_status_log(f"VIN {vin} processed with status {status} - counts updated")
            
    def _refresh_vin_counts(self):
        """Refresh OK/NG count display from VIN_PROCESSED table"""
        try:
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            # Check if table exists first
            cursor.execute("""
                SELECT COUNT(*) 
                FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_NAME = 'VIN_PROCESSED'
            """)
            
            if cursor.fetchone()[0] == 0:
                # Table doesn't exist yet, set counts to 0
                self.ok_count_label.setText("0")
                self.ng_count_label.setText("0")
                conn.close()
                return
            
            # Count OK labels
            cursor.execute("SELECT COUNT(*) FROM VIN_PROCESSED WHERE ok_ng = 'OK'")
            ok_count = cursor.fetchone()[0]
            
            # Count NG labels
            cursor.execute("SELECT COUNT(*) FROM VIN_PROCESSED WHERE ok_ng = 'NG'")
            ng_count = cursor.fetchone()[0]
            
            # Update UI
            self.ok_count_label.setText(str(ok_count))
            self.ng_count_label.setText(str(ng_count))
            
            conn.close()
            
        except Exception as e:
            print(f"[ERROR] Failed to refresh VIN counts: {e}")
            self.ok_count_label.setText("0")
            self.ng_count_label.setText("0")

    # ===== New: table creation for reprint and final processed =====
    def _init_reprint_table(self):
        try:
            conn = pyodbc.connect(get_sqlserver_conn_str(), autocommit=True)
            cur = conn.cursor()
            cur.execute(
                """
                IF NOT EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME='reprint')
                BEGIN
                    SELECT TOP 0 * INTO reprint FROM mes_data;
                    IF COL_LENGTH('reprint','added_at') IS NULL
                        ALTER TABLE reprint ADD added_at datetime NULL CONSTRAINT DF_reprint_added_at DEFAULT (getdate());
                END
                """
            )
            conn.close()
        except Exception as e:
            print(f"[ERROR] _init_reprint_table: {e}")

    def _init_final_processed_table(self):
        try:
            conn = pyodbc.connect(get_sqlserver_conn_str(), autocommit=True)
            cur = conn.cursor()
            cur.execute(
                """
                IF NOT EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME='FINAL_PROCESSED')
                BEGIN
                    SELECT TOP 0 * INTO FINAL_PROCESSED FROM VIN_PROCESSED;
                END
                """
            )
            conn.close()
        except Exception as e:
            print(f"[ERROR] _init_final_processed_table: {e}")

    # ===== New: cycle helpers using settings.json credentials =====
    def _select_source_table(self):
        """Return 'reprint' if it has any rows, else 'mes_data'."""
        try:
            conn = pyodbc.connect(get_sqlserver_conn_str(), autocommit=True)
            cur = conn.cursor()
            # Valid SQL; selecting a constant is sufficient to test for existence of at least one row
            cur.execute("SELECT TOP 1 1 FROM reprint WITH (NOLOCK)")
            has_reprint = cur.fetchone() is not None
            conn.close()
            return 'reprint' if has_reprint else 'mes_data'
        except Exception as e:
            print(f"[WARN] _select_source_table defaulting to mes_data: {e}")
            return 'mes_data'

    # def _on_tray_timer_step28(self):
    #     """Timer callback for collection tray guard in step 28.
    #     Latches if sensor remains active for the configured timeout."""
    #     try:
    #         # Increment elapsed seconds
    #         self._tray_elapsed_step28 = getattr(self, '_tray_elapsed_step28', 0) + 1
    #         timeout_s = max(1, int(getattr(self, '_tray_timeout_step28', 10)))

    #         if self._tray_elapsed_step28 >= timeout_s:
    #             # Check current sensor state
    #             try:
    #                 tray_addr = self.tag_manager.get_address_by_description('LABEL DETECTION COLLECTION TRAY SENSOR (E3FA-DP22)', 38)
    #                 tray_val = bool(self.tag_manager.get_value(tray_addr))
    #             except Exception:
    #                 tray_val = False

    #             if tray_val:
    #                 # Latch fault and stop timer
    #                 self._tray_latched_step28 = True
    #                 if hasattr(self, '_latch_fault'):
    #                     self._latch_fault(f"Collection tray blocked for {timeout_s}s. Clear obstruction.")
    #                 if self.tray_timer_step28.isActive():
    #                     self.tray_timer_step28.stop()
    #                 if hasattr(self, 'emit_step_status'):
    #                     self.emit_step_status("collection_tray", False, f"Collection tray latched after {timeout_s}s - clear obstruction")
    #                 # Pulse an output coil to notify PLC/stack after timeout
    #                 try:
    #                     self._trigger_tray_timeout_output_pulse()
    #                 except Exception as _e:
    #                     try:
    #                         self.append_status_log(f"[WARN] Tray timeout pulse failed: {_e}")
    #                     except Exception:
    #                         pass
    #             else:
    #                 # Clear waiting state, stop timer
    #                 if self.tray_timer_step28.isActive():
    #                     self.tray_timer_step28.stop()
    #                 self._tray_check_started_step28 = False
    #                 self._tray_elapsed_step28 = 0
    #     except Exception as e:
    #         try:
    #             if hasattr(self, 'append_status_log'):
    #                 self.append_status_log(f"[ERROR] _on_tray_timer_step28: {e}")
    #         except Exception:
    #             pass

    # def _trigger_tray_timeout_output_pulse(self):
    #     """Turn ON a coil when tray timeout occurs, then turn it OFF after 5 seconds.
    #     Uses 'AIR BLOWER' output (address 105) or raw '105'."""
    #     try:
    #         # Resolve output address: prefer custom description, then AIR BLOWER, then raw '105'
    #         addr = None
    #         try:
    #             addr = self.tag_manager.get_address_by_description('AIR BLOWER',105)
    #         except Exception:
    #             addr = None
    #         if addr is None:
    #             # Last resort: literal address string '105'
    #             addr = '105'
    #         # If still not resolved to a valid tag, continue; tag_manager may accept raw '105'
    #         try:
    #             out_addr = None
    #             try:
    #                 out_addr = int(addr)
    #             except Exception:
    #                 out_addr = 105
    #             if hasattr(self, 'modbus_io') and self.modbus_io:
    #                 self.modbus_io.write_output(out_addr, True)
    #                 try:
    #                     # Mirror to tag manager for UI consistency
    #                     self.tag_manager.set_value(out_addr, True)
    #                 except Exception:
    #                     pass
    #                 try:
    #                     self.append_status_log("Collection tray timeout output ON (5s pulse)")
    #                 except Exception:
    #                     pass
    #             else:
    #                 try:
    #                     self.append_status_log("[WARN] modbus_io not available; cannot write tray timeout output")
    #                 except Exception:
    #                     pass
    #         except Exception as e:
    #             try:
    #                 self.append_status_log(f"[ERROR] Failed to set tray timeout output ON: {e}")
    #             except Exception:
    #                 pass
    #             return

    #         # Lazy-create a single-shot timer to turn OFF
    #         if not hasattr(self, 'tray_timeout_pulse_timer'):
    #             self.tray_timeout_pulse_timer = QTimer(self)
    #             self.tray_timeout_pulse_timer.setSingleShot(True)
    #             self.tray_timeout_pulse_timer.timeout.connect(self._on_tray_timeout_pulse_off)
    #         # Cache the last address used
    #         self._tray_timeout_output_addr_cached = addr
    #         self.tray_timeout_pulse_timer.start(5000)  # 5 seconds
    #     except Exception as e:
    #         try:
    #             self.append_status_log(f"[ERROR] _trigger_tray_timeout_output_pulse: {e}")
    #         except Exception:
    #             pass

    # def _on_tray_timeout_pulse_off(self):
    #     """Turn OFF the previously pulsed tray-timeout output coil."""
    #     try:
    #         addr = getattr(self, '_tray_timeout_output_addr_cached', None)
    #         if addr is None:
    #             # Resolve again using the same strategy (AIR BLOWER -> '105')
    #             try:
    #                 addr = self.tag_manager.get_address_by_description('AIR BLOWER',105)
    #             except Exception:
    #                 addr = None
    #             if addr is None:
    #                 addr = '105'
    #         try:
    #             out_addr = None
    #             try:
    #                 out_addr = int(addr)
    #             except Exception:
    #                 out_addr = 105
    #             if hasattr(self, 'modbus_io') and self.modbus_io:
    #                 self.modbus_io.write_output(out_addr, False)
    #                 try:
    #                     # Mirror to tag manager for UI consistency
    #                     self.tag_manager.set_value(out_addr, False)
    #                 except Exception:
    #                     pass
    #                 try:
    #                     self.append_status_log("Collection tray timeout output OFF")
    #                 except Exception:
    #                     pass
    #             else:
    #                 try:
    #                     self.append_status_log("[WARN] modbus_io not available; cannot clear tray timeout output")
    #                 except Exception:
    #                     pass
    #         except Exception as e:
    #             try:
    #                 self.append_status_log(f"[ERROR] Failed to set tray timeout output OFF: {e}")
    #             except Exception:
    #                 pass
    #     except Exception as e:
    #         try:
    #             self.append_status_log(f"[ERROR] _on_tray_timeout_pulse_off: {e}")
    #         except Exception:
    #             pass

    def _fetch_top_consecutive_group(self, max_n=MAX_GROUP_SIZE):
        """Fetch top consecutive rows (same trim_line) from chosen source table.
        Returns (source_table, rows_as_dicts)."""
        source = self._select_source_table()
        try:
            conn = pyodbc.connect(get_sqlserver_conn_str(), autocommit=True)
            cur = conn.cursor()
            # Get top few in chronological order for head-grouping
            try:
                cur.execute(f"SELECT TOP 10 * FROM {source}  WHERE processed_status = 'PENDING' or  processed_status IS NULL OR processed_status = 'NULL' or processed_status = '' ORDER BY received_at ASC, id ASC")
            except Exception:
                cur.execute(f"SELECT TOP 10 * FROM {source} WHERE processed_status = 'PENDING' or processed_status IS NULL OR processed_status = 'NULL' or processed_status = '' ORDER BY id ASC ")
            rows = cur.fetchall()
            if not rows:
                conn.close()
                return source, []
            columns = [c[0] for c in cur.description]
            # Build consecutive head-group based on first row's trim_line
            first = dict(zip(columns, rows[0]))
            line = first.get('trim_line')
            group = [first]
            for r in rows[1:]:
                d = dict(zip(columns, r))
                if d.get('trim_line') == line and len(group) < max_n:
                    group.append(d)
                else:
                    break
            conn.close()
            return source, group
        except Exception as e:
            QMessageBox.information(self, "sql error", f"sql: {e}")
            print(f"[ERROR] _fetch_top_consecutive_group: {e}")
            return source, []

    def _set_current_vin_from_cycle(self):
        try:
            item = self._cycle_queue[self._current_cycle_index]
            vin = item.get('vin') if isinstance(item, dict) else None
            self.vin_memory = vin
            # QMessageBox.information(self, "Current VIN", f"Current VIN: {vin}")
            # Mirror into any existing input field to keep downstream logic intact
            if hasattr(self, 'vin_input') and self.vin_input is not None and vin:
                try:
                    self.vin_input.setText(vin)
                except Exception:
                    pass
            # Emit current VIN for UI header
            try:
                self.currentVinChanged.emit(str(vin or ''))
            except Exception:
                pass
        except Exception as e:
            print(f"[ERROR] _set_current_vin_from_cycle: {e}")
            try:
                self.currentVinChanged.emit("")
            except Exception:
                pass

    def _maybe_start_cycle(self):
        # QMessageBox.information(self, "Current VIN", f"Current VIN: {self.vin_memory}")
        """Start a cycle if idle and conditions allow. Non-intrusive to existing logic."""
        if getattr(self, '_cycle_active', False):
            return
        # # Require starting from step 1 to keep sequence intact
        # if getattr(self, '_current_step', 1) != 1:
        #      return
        # Machine must be in AUTO and started
        try:
            auto_mode_tag = self.tag_manager.get_address_by_description('AUTO')
            auto_mode = bool(self.tag_manager.get_value(auto_mode_tag)) if auto_mode_tag is not None else False
            auto_start_tag = self.tag_manager.get_address_by_description('AUTO START', 19)
            auto_start = bool(self.tag_manager.get_value(auto_start_tag)) if auto_start_tag is not None else False
        except Exception:
            auto_mode = False
            auto_start = False
        if not auto_mode :
            return
        # Fetch head-group (use UI-set group size if available)
        source, group = self._fetch_top_consecutive_group(max_n=getattr(self, '_group_size', MAX_GROUP_SIZE))
        if not group:
            return
        # QMessageBox.information(self, "Current grp", f"Current grp: {group}")
       
        self._cycle_active = True
        self._cycle_ready_for_26_30 = False
        self._cycle_source = source
        self._cycle_queue = group
        self._current_cycle_index = 0
        # Emit cycle state to update header
        try:
            self.cycleStateChanged.emit(
                self._cycle_active,
                self._cycle_ready_for_26_30,
                str(self._cycle_source or ""),
                len(self._cycle_queue or []),
                self._current_cycle_index
            )
        except Exception:
            pass
        self._set_current_vin_from_cycle()

    def emit_step_status(self, key, ok, msg=""):
        self.current_step_status_signal.emit(key, ok, msg)

    def _reset_counters(self):
        self.cutting_count = 0
        self.total_count = 0
        self.fail_count = 0
        self._update_counter_labels()

    def _update_counter_labels(self):
        self.cutting_counter_label.setText(f"Label Cuts: {self.cutting_count}")
        self.total_counter_label.setText(f"Total: {self.total_count}")
        self.fail_counter_label.setText(f"Fails: {self.fail_count}")

    def _set_status(self, key, ok, msg=""):
        icon = "✅" if ok else "❌"
        # Ensure mapping exists
        if not hasattr(self, 'status_labels') or self.status_labels is None:
            self.status_labels = {}
        # Lazily create steps group if missing
        if not hasattr(self, 'steps_group') or self.steps_group is None:
            try:
                from PyQt5.QtWidgets import QGroupBox
                self.steps_group = QGroupBox("Live Steps")
                self.steps_group.setStyleSheet("QGroupBox{font-weight:bold;}")
                self.step_list_layout = QVBoxLayout(self.steps_group)
                self.step_list_layout.setContentsMargins(6, 6, 6, 6)
                self.step_list_layout.setSpacing(4)
                # Attach to left layout
                target_layout = self.left_col_layout if hasattr(self, 'left_col_layout') and self.left_col_layout is not None else self.layout
                if target_layout is not None:
                    target_layout.addWidget(self.steps_group)
            except Exception:
                pass
        # Create label on-demand if key not present
        if key not in self.status_labels:
            try:
                title = key.replace('_', ' ').title()
                lbl_new = QLabel(f"{title}:")
                lbl_new.setStyleSheet("font-size: 13px; font-weight: bold;")
                # Add to UI if we have a steps layout
                if hasattr(self, 'step_list_layout') and self.step_list_layout is not None:
                    self.step_list_layout.addWidget(lbl_new)
                self.status_labels[key] = lbl_new
            except Exception:
                # As a last resort, skip UI but keep an entry
                self.status_labels[key] = QLabel(f"{key}:")
        lbl = self.status_labels.get(key)
        if lbl is None:
            return
        try:
            base = lbl.text().split(':')[0]
        except Exception:
            base = key
        lbl.setText(f"{base}: {icon} {msg}")
        lbl.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {'#0c0' if ok else '#c00'};")

    # --- New: slots for status header updates ---
    def on_cycle_state_changed(self, active, ready_26_30, source, queue_len, current_index):
        try:
            if hasattr(self, 'lblCycleActive') and self.lblCycleActive is not None:
                self.lblCycleActive.setText("ACTIVE" if active else "IDLE")
            if hasattr(self, 'lblSource') and self.lblSource is not None:
                self.lblSource.setText(str(source))
            if hasattr(self, 'lblQueueCount') and self.lblQueueCount is not None:
                self.lblQueueCount.setText(str(queue_len))
            if hasattr(self, 'lblIndex') and self.lblIndex is not None:
                total = max(int(queue_len or 0), 1)
                self.lblIndex.setText(f"{int(current_index)+1}/{total}")
        except Exception:
            pass

    def on_current_vin_changed(self, vin):
        try:
            if hasattr(self, 'lblCurrentVIN') and self.lblCurrentVIN is not None:
                shown = str(vin) if vin else '-'
                self.lblCurrentVIN.setText(f"Current VIN: {shown}")
        except Exception:
            pass

    def _mount_fault_controls_to_top(self):
        """Place Fault Reset button and Resume dropdown in the top status bar without changing their logic."""
        try:
            if hasattr(self, '_status_bar') and self._status_bar is not None:
                if hasattr(self, 'fault_reset_btn') and self.fault_reset_btn is not None:
                    self.fault_reset_btn.setMaximumHeight(26)
                if hasattr(self, 'resume_option_dropdown') and self.resume_option_dropdown is not None:
                    self.resume_option_dropdown.setMaximumHeight(26)
                # Right-align these controls in the status bar
                self._status_bar.addStretch(1)
                if hasattr(self, 'fault_reset_btn') and self.fault_reset_btn is not None:
                    self._status_bar.addWidget(self.fault_reset_btn)
                if hasattr(self, 'resume_option_dropdown') and self.resume_option_dropdown is not None:
                    self._status_bar.addWidget(self.resume_option_dropdown)
        except Exception:
            pass


        

    def _update_live_status(self):

        # --- Tower Lamp State Handling (early) ---
        # Map machine conditions to lamp operations defined in lamp_config.json
        try:
            if hasattr(self, 'tower_lamps') and self.tower_lamps is not None:
                # Global guard to prevent conflicting updates from other modules
                from lamp_setting import TowerLampControl as _TLC
                if getattr(_TLC, '_global_update_in_progress', False):
                    return
                setattr(_TLC, '_global_update_in_progress', True)
                try:
                    # Emergency stop / latched fault => ERROR
                    is_fault_latched = bool(getattr(self, '_fault_latched', False))
                    emg_tag = self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP', 78)
                    is_emergency = bool(self.tag_manager.get_value(emg_tag)) if emg_tag is not None else False

                    if is_fault_latched or is_emergency:
                        self.tower_lamps.current_operation = "ERROR"
                        self.tower_lamps.update_lamps()
                        if is_fault_latched:
                            return

                    # Auto mode and power-up conditions
                    auto_mode_tag = self.tag_manager.get_address_by_description('AUTO')
                    auto_mode = bool(self.tag_manager.get_value(auto_mode_tag)) if auto_mode_tag is not None else False

                    # Power enable states (MS01..MS04)
                    ms01 = self.tag_manager.get_address_by_description('CONTROLLER AC MS01', 80)
                    ms02 = self.tag_manager.get_address_by_description('LASER HEAD AC MS02', 81)
                    # ms03 = self.tag_manager.get_address_by_description('FUME EXTRACTOR MS03', 82)
                    ms04 = self.tag_manager.get_address_by_description('SERVO ON MS04', 83)
                    ms01_v = bool(self.tag_manager.get_value(ms01)) if ms01 is not None else False
                    ms02_v = bool(self.tag_manager.get_value(ms02)) if ms02 is not None else False
                    ms03_v = bool(self.tag_manager.get_value(ms03)) if ms03 is not None else False
                    ms04_v = bool(self.tag_manager.get_value(ms04)) if ms04 is not None else False
                    all_power_on = ms01_v and ms02_v and ms03_v and ms04_v

                      # AUTO START pulse -> latch AUTO RUN
                    auto_start_tag = self.tag_manager.get_address_by_description('AUTO START', 19)
                    auto_start_now = bool(self.tag_manager.get_value(auto_start_tag)) if auto_start_tag is not None else False
                    
                    # Rising-edge detect (pulse)
                    if auto_mode and all_power_on and (auto_start_now and not self._prev_auto_start):
                        self._auto_run_latched = True
                    
                    # Clear latch on stop/fault/emergency
                    if not auto_mode or is_fault_latched or is_emergency:
                        self._auto_run_latched = False
                    
                    # Save for edge detection
                    self._prev_auto_start = auto_start_now
                    
                    # Priority-based lamp driving
                    if is_fault_latched or is_emergency:
                        self.tower_lamps.current_operation = "ERROR"
                        self.tower_lamps.current_operation = "STOP"
                        self.tower_lamps.update_lamps()
                        return
                    
                    if not auto_mode:
                        self.tower_lamps.current_operation = "STOP"
                        self.tower_lamps.update_lamps()
                    else:
                        if not all_power_on:
                            self.tower_lamps.current_operation = "INITIALIZING"
                            self.tower_lamps.update_lamps()
                        else:
                            # Green stays on via latch until cleared by conditions above
                            self.tower_lamps.current_operation = "AUTO RUN" if self._auto_run_latched else "STOP"
                            self.tower_lamps.update_lamps()
                finally:
                    # Release global guard
                    setattr(_TLC, '_global_update_in_progress', False)
        except Exception:
            # Do not break live loop due to lamp issues
            pass
     
        # Latch logic: if fault is latched, do not proceed
        if getattr(self, '_fault_latched', False):
            return

        self._maybe_start_cycle()   
        
        # if getattr(self, '_poll_marking_done_callback_running', False):
        #     self.emit_step_status("system_busy", False, "OK marking callback is running - waiting for completion...")
        #     return  # Don't execute any steps while callback is running
            
        # ✅ CHECK: If OK marking callback is running, don't proceed with any steps
        if getattr(self, '_ok_marking_callback_running', False):
            self.emit_step_status("system_busy", False, "OK marking callback is running - waiting for completion...")
            return  # Don't execute any steps while callback is running
            
        # ✅ CHECK: If cross marking callback is running, don't proceed with any steps
        if getattr(self, '_cross_marking_callback_running', False):
            self.emit_step_status("system_busy", False, "Cross marking callback is running - waiting for completion...")
            return  # Don't execute any steps while callback is running

        # New: attempt to start a cycle if eligible. No effect on existing flow if already active.

            
        # Initialize step tracking if not exists
        if not hasattr(self, '_current_step'):
            self._current_step = 1

        # Initialize previous states for edge detection
        if not hasattr(self, '_prev_fault_reset'):
            self._prev_fault_reset = False
            
        # Monitor FAULT RESET modbus input (address 22) for rising edge
        fault_reset_tag = self.tag_manager.get_address_by_description('FAULT RESET', 22)
        fault_reset_now = bool(self.tag_manager.get_value(fault_reset_tag)) if fault_reset_tag is not None else False
        
        # Rising edge detection: OFF->ON transition triggers fault reset
        if fault_reset_now and not self._prev_fault_reset:
            self.on_fault_reset_clicked()  # Call existing fault reset function
            
        self._prev_fault_reset = fault_reset_now
            
        # Initialize VIN tracking for preventing re-marking
        if not hasattr(self, '_last_marked_vin'):
            self._last_marked_vin = None
            
        # Initialize marking completion tracking
        if not hasattr(self, '_marking_completed'):
            self._marking_completed = False
            
        # Always emit signal for current step at the start
        self.currentStepChanged.emit(self._current_step)
        # Running-state edge detection: running when step > 1 and not faulted
        try:
            is_running_now = (self._current_step != 1) and (not getattr(self, '_fault_latched', False))
            if is_running_now != getattr(self, '_was_running', False):
                self._was_running = is_running_now
                self.cycleRunningChanged.emit(bool(is_running_now))
        except Exception:
            pass
                        # LVDT check before marking
        # lvdt_ok = True
        # if hasattr(self, 'lvdt_status_label'):  # Assume this is updated elsewhere
        #     lvdt_ok = self.lvdt_status_label
        # if not lvdt_ok:
        #     if self.laser_control:
                
        #         self.laser_control._send_raw(b'WX,Stopmarking\r')
        #     self.emit_step_status("laser_mark_trigger", False, "LVDT not OK, marking stopped.")
        #     self._current_step = 19
        #     self.currentStepChanged.emit(self._current_step)
        #     return
        
        # # Send mark command to laser
        # main_win = self._get_mainwindow_with_interlocks()
        # if main_win and main_win._check_interlocks():
        #     marking = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING', 41))
          
        #     if self.laser_control:
                      
        #         if marking:
        #            self.laser_control._send_raw(b'WX,Stopmarking\r')
        #            self.emit_step_status("laser_mark_trigger", False, "Interlock triggered, marking stopped.")
        #         else:
        #             self.emit_step_status("laser_mark_trigger", False, "Interlock triggered, marking Not Done yet.")
        #         self._latch_fault("Interlock during marking")

        tag80 = self.tag_manager.get_address_by_description('CONTROLLER AC MS01',80)
        tag80_value= bool(self.tag_manager.get_value(tag80))
        if not tag80_value:
            self.modbus_io.write_output(tag80, True)
            self.tag_manager.set_value(tag80, True)
        
        tag81 = self.tag_manager.get_address_by_description('LASER HEAD AC MS02',81)
        tag81_value= bool(self.tag_manager.get_value(tag81))
        if not tag81_value:
           self.modbus_io.write_output(tag81, True)
           self.tag_manager.set_value(tag81, True)

        tag82 = self.tag_manager.get_address_by_description('FUME EXTRACTOR MS03',82)
        tag82_value= bool(self.tag_manager.get_value(tag82))
        if not tag82_value:
            self.modbus_io.write_output(tag82, True)
            self.tag_manager.set_value(tag82, True)

        tag83 = self.tag_manager.get_address_by_description('SERVO ON MS04',83)
        tag83_value= bool(self.tag_manager.get_value(tag83))
        if not tag83_value:
            self.modbus_io.write_output(tag83, True)
            self.tag_manager.set_value(tag83, True)

        tag64 = self.tag_manager.get_address_by_description('CONTROL POWER ON',64)
        tag64_value= bool(self.tag_manager.get_value(tag64))
        tag31 = self.tag_manager.get_address_by_description('CONTROL ON F/B',31)
        tag31_value = bool(self.tag_manager.get_value(tag64))
        if not tag64_value and tag31_value:
            self.modbus_io.write_output(tag64, True)
            self.tag_manager.set_value(tag64, True)

        if not hasattr(self, '_isDoor2Bypass'):
           self._isDoor2Bypass = False

        if not hasattr(self, '_isDoor3Bypass'):
                self._isDoor3Bypass = False                      
        if not hasattr(self, '_islvdtBypass'):
                self._islvdtBypass = False              
        #Door Fault
        if getattr(self, 'door2_bypass_check_mode', False):
              if not self._isDoor2Bypass:
                 self._isDoor2Bypass = True
                 QMessageBox.warning(self, "Door2 Bypass", "Door 2 bypass has been activated")
        else:
              if self._isDoor2Bypass:
                 self._isDoor2Bypass = False
                 QMessageBox.warning(self, "Door2 Bypass", "Door 2 bypass has been DE activated")   

        if getattr(self, 'door3_bypass_check_mode', False):
              if not self._isDoor3Bypass:
                 self._isDoor3Bypass = True
                 QMessageBox.warning(self, "Door3 Bypass", "Door 3 bypass has been activated")
        else:
              if self._isDoor3Bypass:
                 self._isDoor3Bypass = False
                 QMessageBox.warning(self, "Door3 Bypass", "Door 3 bypass has been DE activated")   


        if getattr(self, 'lvdt_bypass_check_mode', False):
              if not self._islvdtBypass:
                 self._islvdtBypass = True
                 QMessageBox.warning(self, "lvdt Bypass", "lvdt bypass has been activated")
        else:
              if self._islvdtBypass:
                 self._islvdtBypass = False
                 QMessageBox.warning(self, "lvdt Bypass", "lvdt bypass has been DE activated")   




        lvdt_ok = True
        if hasattr(self, 'lvdt_status_label'):  # Assume this is updated elsewhere
            lvdt_ok = self.lvdt_status_label
                # self.emit_step_status("interlocks_ok", True, "Bypass active - interlocks skipped")

        tag57_addr = self.tag_manager.get_address_by_description('Roll Change active',57)
        tag57_value2 = bool(self.tag_manager.get_value(tag57_addr))


        tag50 = self.tag_manager.get_address_by_description('DOOR LOCK 3',50)
        tag50_value = bool(self.tag_manager.get_value(tag50))
        
        tag90 = self.tag_manager.get_address_by_description('CONTROLLER SHUTTER',90)
        tag90_value = bool(self.tag_manager.get_value(tag90))

        tag49 = self.tag_manager.get_address_by_description('DOOR LOCK 2',49)
        tag49_value= bool(self.tag_manager.get_value(tag49))
        if tag57_value2:
            self._latch_fault(f"ROLLER Change Mode:\n f{"ROLLER Change Mode ON"}")
            self.modbus_io.write_output(tag90, False)
            self.tag_manager.set_value(tag90, False)

        elif( not lvdt_ok and not self._islvdtBypass ) and tag90_value and ( (not self._isDoor2Bypass and not tag49_value ) or (not self._isDoor3Bypass and  not tag50_value)):
            self.modbus_io.write_output(tag90, False)
            self.tag_manager.set_value(tag90, False)

            if not lvdt_ok:
               self._latch_fault(f"LVDT Fault:\n f{"Check LVDT movement"}")   
            if not tag49_value:
               self._latch_fault(f"Door 2 open Fault:\n f{"DOOR 2 is Open in MES Mode, Value = ",tag49_value}")
            if not tag50_value:
               self._latch_fault(f"Door 3 open Fault:\n f{"DOOR 3 is Open, in MES Mode =",tag50_value}")
        else :
            self.modbus_io.write_output(tag90, True)
            self.tag_manager.set_value(tag90, True)

        #           Emergency Fault
        tag78 = self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP',78)
        tag78_value = bool(self.tag_manager.get_value(tag78))
        if tag78_value :
            self._latch_fault(f"Emergency stop Fault:\n f{"Check Output 79",tag78_value}")

        #           AIR PRESSURE FAULT
        # tag56 = self.tag_manager.get_address_by_description('AIR PRESSURE FAULT',56)
        # tag56_value = bool(self.tag_manager.get_value(tag56))
        # if not tag56_value :
        #     self._latch_fault(f"Air Pressure Fault:\n f{"Check Output 57",tag56_value}")

        # Step 1: Check auto mode input tag
        if self._current_step == 1:
            auto_mode_tag = self.tag_manager.get_address_by_description('AUTO')
            auto_mode = bool(self.tag_manager.get_value(auto_mode_tag))
            self.emit_step_status("auto_mode", auto_mode, "" if auto_mode else "AUTO input OFF")
            
            auto_start_lmp_tag = self.tag_manager.get_address_by_description('AUTO START LMP',66)
            self.modbus_io.write_output(auto_start_lmp_tag, False)
            self.tag_manager.set_value(auto_start_lmp_tag, False) 

            if not auto_mode:
                self._current_step = 1
                self.currentStepChanged.emit(self._current_step)
                return
                                # If compare failed, turn BIN2 ON as requested
            try:
               bin1_addr_fwd = self.tag_manager.get_address_by_description('BIN1 SELECT', 103)
               bin1_fwd_val= bool(self.tag_manager.get_value(bin1_addr_fwd))
               bin2_addr_rev = self.tag_manager.get_address_by_description('BIN2 SELECT', 104)
               bin2_rev_val= bool(self.tag_manager.get_value(bin2_addr_rev))
               if not  bin2_rev_val:
                      self.modbus_io.write_output(bin2_addr_rev, True)
                      self.tag_manager.set_value(bin2_addr_rev, True)
                      self.emit_step_status("bin_select", True, "Bin1 selected")
               if  bin1_fwd_val  :
                     self.modbus_io.write_output(bin1_addr_fwd, False)
                     self.tag_manager.set_value(bin1_addr_fwd, False)
                    #  self.emit_step_status("bin_select", True, "Bin2 selected")
                          
            except Exception:
                pass               
            self._current_step = 2
            self.currentStepChanged.emit(self._current_step)

        # Step 2: Check auto start
        if self._current_step == 2:
            auto_start_tag = self.tag_manager.get_address_by_description('AUTO START',19)
            auto_start = bool(self.tag_manager.get_value(auto_start_tag))
            # Single emit with reason when false
            self.emit_step_status("auto_start", auto_start, "" if auto_start else "AUTO START not asserted")
            if not auto_start:
                self._current_step = 2
                self.currentStepChanged.emit(self._current_step)
                return
            auto_start_lmp_tag = self.tag_manager.get_address_by_description('AUTO START LMP',66)
            self.modbus_io.write_output(auto_start_lmp_tag, True)
            self.tag_manager.set_value(auto_start_lmp_tag, True)
            self.emit_step_status("auto_start", auto_start, "auto start Done")
            self._current_step = 3
            self.currentStepChanged.emit(self._current_step)

        # Step 3: Check scan trigger
        if self._current_step == 3:
            scan_tag = self.tag_manager.get_address_by_description('MES HIGH',28)
            scan_trigger = bool(self.tag_manager.get_value(scan_tag))
            self.emit_step_status("scan_trigger", scan_trigger, "" if scan_trigger else "MES HIGH not present")
            if not scan_trigger:
                self._current_step = 3
                self.currentStepChanged.emit(self._current_step)
                return
            self._current_step = 4
            self.currentStepChanged.emit(self._current_step)

        # Step 4: VIN present and validation
        if self._current_step == 4:
            # ✅ CHECK: If cross marking timer is still active, don't proceed - wait for cutting to complete
            if hasattr(self, 'marking_timer_for_cross') and self.marking_timer_for_cross.isActive():
                self.emit_step_status("vin_present", False, "Waiting for cross marking and cutting completion...")
                return  # Stay in step 4 until cross marking timer completes
            
            vin = self.vin_input.text().strip() if hasattr(self, 'vin_input') else None
            vin_present = bool(vin and vin.strip() != "")
            # Store the actual VIN string for later steps
            self.vin_memory = vin if vin_present else None
            # Check if VIN is empty
            if not vin_present:
                self.emit_step_status("vin_present", False, "VIN cannot be empty.")
                self.vin_input.clear()
                self._cycle_active = False
                self._maybe_start_cycle()
                self._current_step = 4
                self.currentStepChanged.emit(self._current_step)
                return
                
            # Allow duplicate VINs - no restriction on re-marking
            # VIN validation only checks if VIN is present and not empty
                
            # VIN is valid and new - proceed
            self._last_marked_vin = vin.strip()
            self._marking_completed = False  # Reset marking completion flag
            self.emit_step_status("vin_present", True, f"VIN {vin.strip()} validated")
            self._current_step = 5
            self.currentStepChanged.emit(self._current_step)
        # Step 5: All interlocks - Use actual interlock addresses from tags.json
        if self._current_step == 5:
            # Check if interlocks bypass is enabled at START of step (same pattern as servo/camera bypass)
            if getattr(self, 'interlocks_bypass_check_mode', False):
                self.emit_step_status("interlocks_ok", True, "Bypass active - interlocks skipped")
                self._current_step = 6
                self.currentStepChanged.emit(self._current_step)
            else:
                # Use the same interlock mappings as the parent class
                if hasattr(self.parent, 'interlock_mappings'):
                    interlock_mappings = self.parent.interlock_mappings
                    interlock_names = list(interlock_mappings.keys())
                    interlock_addrs = list(interlock_mappings.values())
                else:
                    # Use actual tag descriptions from tags.json
                    interlock_descriptions = [
                        'TESA TAPE DETECTION SENSOR', 'CUTTER COVER SENSOR', 'HOME POSITION',
                        'LASER CONTROLLER ERROR', 'FUME EXTRACTOR READY', 'CONTROLLER AC FEEDBACK',
                        'LASER HEAD AC FEEDBACK', 'MODULAR IO POWER 24VDC', 'SURGE ARRESTER FEEDBACK',
                        'MES HIGH', 'EMERGENCY 1', 'EMERGENCY 2', 'SMOKE DETECTOR ALARM'
                    ]
                    interlock_names = interlock_descriptions
                    interlock_addrs = []
                    for desc in interlock_descriptions:
                        addr = self.tag_manager.get_address_by_description(desc)
                        if addr is not None:
                            interlock_addrs.append(addr)
                        else:
                            # Fallback to known addresses if tag not found
                            fallback_map = {
                                'TESA TAPE DETECTION SENSOR': 37,
                                'CUTTER COVER SENSOR': 39,
                                'HOME POSITION PB LAMP': 70,
                                'LASER CONTROLLER ERROR': 41,
                                'FUME EXTRACTOR READY': 46,
                                'CONTROLLER AC FEEDBACK': 1,
                                'LASER HEAD AC FEEDBACK': 2,
                                'MODULAR IO POWER 24VDC': 10,
                                'SURGE ARRESTER FEEDBACK': 0,
                                'MES HIGH': 28,
                                'EMERGENCY 1': 15,
                                'EMERGENCY 2': 32,
                                'SMOKE DETECTOR ALARM': 34
                            }
                            interlock_addrs.append(fallback_map.get(desc, 0))
                
                # Check each interlock individually to identify which one is failing
                failed_interlocks = []
                for i, addr in enumerate(interlock_addrs):
                    if i < len(interlock_names):
                        interlock_name = interlock_names[i]
                        interlock_value = self.tag_manager.get_value(addr)
                        if interlock_name == "TESA TAPE DETECTION SENSOR" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")
                        if interlock_name == "CUTTER COVER SENSOR" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")
                        if interlock_name == "HOME POSITION PB LAMP" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        if interlock_name == "LASER CONTROLLER ERROR" and interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")          
                        # if interlock_name == "FUME EXTRACTOR READY" and not interlock_value:
                        #     failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        if interlock_name == "CONTROLLER AC FEEDBACK" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})") 
                        if interlock_name == "LASER HEAD AC FEEDBACK" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")          
                        if interlock_name == "MODULAR IO POWER 24VDC" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        if interlock_name == "SURGE ARRESTER FEEDBACK" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})") 
                        if interlock_name == "MES HIGH" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")          
                        if interlock_name == "EMERGENCY 1" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        if interlock_name == "EMERGENCY 2" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})") 
                        if interlock_name == "SMOKE DETECTOR ALARM" and interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})") 


                interlocks_ok = len(failed_interlocks) == 0
                
                if interlocks_ok:
                    self.emit_step_status("interlocks_ok", True, "All interlocks OK")
                else:
                    # Show detailed failure information
                    failed_list = "\n".join(failed_interlocks)
                    error_msg = f"Interlock failures detected:\n{failed_list}"
                    self.emit_step_status("interlocks_ok", False, error_msg)
                    
                    # CRITICAL FAULT: Interlock failure - latch fault and stop processing
                    self._latch_fault(f"Critical interlock failure detected:\n{failed_list}")
                    return
            
            self._current_step = 6
            self.currentStepChanged.emit(self._current_step)
        # Step 6: TESA Tape - Use actual tag from tags.json
        if self._current_step == 6:
            # Check if TESA tape bypass is enabled at START of step (same pattern as servo/camera bypass)
            if getattr(self, 'tesa_tape_bypass_check_mode', False):
                self.emit_step_status("tesa_tape", True, "Bypass active - TESA tape skipped")
                self._current_step = 7
                self.currentStepChanged.emit(self._current_step)
                return
            
            tesa_addr = self.tag_manager.get_address_by_description('TESA TAPE DETECTION SENSOR', 36)
            tesa_ok = bool(self.tag_manager.get_value(tesa_addr))
            
            if tesa_ok:
                self.emit_step_status("tesa_tape", True, f"TESA tape detected (Address: {tesa_addr})")
            else:
                error_msg = f"TESA tape not detected (Address: {tesa_addr})"
                self.emit_step_status("tesa_tape", False, error_msg)
                
                # Check if TESA tape bypass is enabled
                if getattr(self, 'tesa_tape_bypass_enabled', False):
                    self.emit_step_status("tesa_tape", True, "Bypass active - TESA tape skipped")
                else:
                    self._current_step = 6
                    self.currentStepChanged.emit(self._current_step)
                    return
                
            self._current_step = 7
            self.currentStepChanged.emit(self._current_step)
        # Step 7: Color Sensor - Use actual tag from tags.json
        if self._current_step == 7:
            # Check if color sensor bypass is enabled at START of step (same pattern as servo/camera bypass)
            # if getattr(self, 'color_sensor_bypass_check_mode', False):
            #     self.emit_step_status("color_sensor", True, "Bypass active - color sensor skipped")
            #     self._current_step = 8
            #     self.currentStepChanged.emit(self._current_step)
            #     return
            
            color_addr = self.tag_manager.get_address_by_description('COLOR SENSOR (LR-W500C)', 101)
            color_ok = bool(self.tag_manager.get_value(color_addr))
            
            if color_ok:
                self.emit_step_status("color_sensor", True, f"Color sensor detected (Address: {color_addr})")
            else:
                self.emit_step_status("color_sensor", True, f"Color sensor not detected (Address: {color_addr})")
            
            self._current_step = 8
            self.currentStepChanged.emit(self._current_step)
        # Step 8: Laser Ready
        if self._current_step == 8:
            # Check if laser ready bypass is enabled at START of step (same pattern as servo/camera bypass)
            if getattr(self, 'laser_ready_bypass_check_mode', False):
                self.emit_step_status("laser_ready", True, "Bypass active - laser ready check skipped")
                self._current_step = 9
                self.currentStepChanged.emit(self._current_step)
                return
            
            tag43 = self.tag_manager.get_address_by_description('LASER TRIGGER READY',43)
            tag43_value = bool(self.tag_manager.get_value(tag43))
            
            if tag43_value:
                self.emit_step_status("laser_ready", True, f"Laser trigger ready (Address: {tag43})")
                self._current_step = 9
                self.currentStepChanged.emit(self._current_step)
                return
            else:
                self.emit_step_status("laser_ready", False, f"Laser trigger not ready (Address: {tag43})")
                self._current_step = 8
                self.currentStepChanged.emit(self._current_step)
                return
            
        # Step 9: Laser Error
        if self._current_step == 9:
            # Check if laser error bypass is enabled at START of step (same pattern as servo/camera bypass)
            if getattr(self, 'laser_error_bypass_check_mode', False):
                self.emit_step_status("laser_error", True, "Bypass active - laser error check skipped")
                self._current_step = 10
                self.currentStepChanged.emit(self._current_step)
                return
            
            tag41 = self.tag_manager.get_address_by_description('LASER CONTROLLER ERROR',41)
            tag41_value = bool(self.tag_manager.get_value(tag41))
            
            if tag41_value:
                self.emit_step_status("laser_error", False, f"Laser in error (Address: {tag41})")
                self._current_step = 9
                self.currentStepChanged.emit(self._current_step)
                return
            else:
                self.emit_step_status("laser_error", True, f"Laser healthy (Address: {tag41})")
                self._current_step = 10
                self.currentStepChanged.emit(self._current_step)
                return

        # Step 10: Servo Ready
        if self._current_step == 10:
            # Check if servo ready bypass is enabled at START of step (same pattern as servo/camera bypass)
            if getattr(self, 'servo_ready_bypass_check_mode', False):
                self.emit_step_status("servo_ready", True, "Bypass active - servo ready check skipped")
                self._current_step = 11
                self.currentStepChanged.emit(self._current_step)
                return
            
            servo_ready = self._check_servo_ready()
            self.emit_step_status("servo_ready", servo_ready)
            if not servo_ready: 
                # CRITICAL FAULT: Servo not ready - latch fault and stop processing
                self._latch_fault("Servo system not ready. Check servo connection and power.")
                return
            self._current_step = 11
            self.currentStepChanged.emit(self._current_step)
        # Step 11: If color sensor true, move servo and cut
        # if self._current_step == 11:
        #     vin = self.vin_input.text().strip()
        #     color_addr = self.tag_manager.get_address_by_description('COLOR SENSOR (LR-W500C)')
        #     if color_addr is None:
        #         self.append_status_log("Warning: color sensor tag not found. Cutting coil not set.")
        #         return False
        #     color_ok = bool(self.tag_manager.get_value(color_addr))
            
        #     if not color_ok:
        #         if getattr(self, 'color_sensor_bypass_check_mode', False):
        #             self.emit_step_status("white_detect", True, "White detection mode bypass, skipping step.")
        #             self._current_step = 12
        #         else:   
        #             # ✅ COMPREHENSIVE SERVO SAFETY CHECKS BEFORE MOVEMENT
        #             servo_ready = self._check_servo_ready_with_popups()
        #             if not servo_ready:
        #                 self.emit_step_status("white_detect", False, "Servo not ready - safety checks failed")
        #                 self._current_step = 11
        #                 self.currentStepChanged.emit(self._current_step)
        #                 return
                    
        #             # Get position from label configuration based on color sensor
        #             # vin = self.vin_input.text().strip()
        #             wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
        #             # wx_cmd, label_cfg, mes_row = self._build_wx_command(vin)
                    
        #             # Determine position based on color sensor (black/white)
        #             if color_ok:  # Color sensor detected (likely black)
        #                 pos = label_cfg.get('cut_pos_black', '0') if label_cfg else '10'
        #                 color_type = "black"
        #             else:  # No color detected (likely white)
        #                 pos = label_cfg.get('cut_pos_white', '0') if label_cfg else '10'
        #                 color_type = "white"
                    
        #             # ✅ SAFE SERVO MOVEMENT WITH ERROR HANDLING
        #             try:
        #                 self.servo_control.move_absolute(pos)
        #                 self.emit_step_status("servo_move", True, f"Moved to position {pos} for {color_type} label")
        #             except Exception as e:
        #                 error_msg = f"Servo movement failed: {str(e)}"
        #                 self.emit_step_status("servo_move", False, error_msg)
        #                 self._show_servo_popup("Servo Movement Error", error_msg, "error")
        #                 self._current_step = 11
        #                 self.currentStepChanged.emit(self._current_step)
        #                 return
                    
        #                         # --- Bin1 select coil output ---
        #             bin1_addr = self.tag_manager.get_address_by_description('BIN1 SELECT')
        #             if bin1_addr is not None:
        #                 # Method 1: Direct hardware write
        #                 if self.modbus_io:
        #                     result = self.modbus_io.write_output(bin1_addr, True)
        #                     print(f"[DEBUG] Auto Mode Write: BIN1 SELECT -> address {bin1_addr}, value True, result: {result}")
                        
        #                 # Method 2: Update tag manager
        #                 self.tag_manager.set_value(bin1_addr, True)
        #                 QTimer.singleShot(500, lambda: self._clear_bin1_selection(bin1_addr))
        #             else:
        #                 self.append_status_log("Warning: BIN1 SELECT tag not found. Bin1 coil not set.")
        #             self.emit_step_status("bin_select", True, "Bin1 selected")
            
        #     def after_cut():
        #         # ✅ HOME POSITION AFTER CUTTING COMPLETED
        #         try:
        #             if self.servo_control:
        #                 self.servo_control.home()
        #                 self.append_status_log("Servo returned to home position after cutting")
        #                 self._show_servo_popup("Servo Home", "Servo returned to home position", "info")
        #         except Exception as e:
        #             error_msg = f"Servo home failed after cutting: {str(e)}"
        #             self.append_status_log(error_msg)
        #             self._show_servo_popup("Servo Home Error", error_msg, "warning")
                
        #         # Marking cycle completed - reset to step 1 for next cycle
        #         # Clear stored VIN and input to avoid reusing previous VIN on next cycle
        #         try:
        #             self.vin_memory = None
        #             if hasattr(self, 'vin_input') and self.vin_input is not None:
        #                 self.vin_input.clear()
        #         except Exception:
        #             pass
        #         self._current_step = 1
        #         self.append_status_log(f"Marking cycle completed for VIN: {vin}")
            
        #     if not self._trigger_cut(on_cut_complete=after_cut, step_name="Step 11"):
        #         return
        #     self._current_step = 12
        #     self.currentStepChanged.emit(self._current_step)
        if self._current_step == 11:
            # vin = self.vin_input.text().strip()
            # color_addr = self.tag_manager.get_address_by_description('COLOR SENSOR (LR-W500C)')
            # if color_addr is None:
            #     self.append_status_log("Warning: color sensor tag not found. Cutting coil not set.")
            #     return False
            # color_ok = bool(self.tag_manager.get_value(color_addr))
            if getattr(self, 'color_sensor_bypass_check_mode', False):
        #                 self.ocr_data_bypass_check_mode = False
        # self.label_present_bypass_check_modegg = False
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_prog", True, "Bypass active, camera program change skipped")
                self._current_step = 111
                self.currentStepChanged.emit(self._current_step)
            else:
                # Camera bypass mode is not active; proceed with camera program change
                try:
                    vin_for_wx = self.vin_memory if (isinstance(self.vin_memory, str) and self.vin_memory.strip()) else (self.vin_input.text().strip() if hasattr(self, 'vin_input') else "")
                    if not vin_for_wx:
                       self.emit_step_status("wx_built", False, "VIN missing for WX build")
                       self._current_step = 11
                       self.currentStepChanged.emit(self._current_step)
                       return
                                # Pause MES client during WX command building to prevent race conditions
                    mes_client = getattr(self, 'mes_client', None)
                    if mes_client and hasattr(mes_client, 'stop'):
                        mes_client.stop()
                        
                    try:   
                       self.wx_cmd, self.label_cfg, self.mes_row = self._build_wx_command(vin_for_wx)
                    finally:
                       # Always restart MES client, even if there was an error
                       if mes_client and hasattr(mes_client, 'start'):
                           mes_client.start()
                    # prog_label_present = int(label_cfg.get('cam_prog_cmd_for_present', 999)) if label_cfg else 1
                    # prog_label_present = str(label_cfg.get('camera', {}).get('cam_prog_cmd_for_present', "99")) if label_cfg else "99"
                   
                    # QMessageBox.information(self, "Camera Program Change", f"Changing camera program to: {prog_label_present}")
                    self.prog_label_present1 = None
                    self.prog_label_present1 = "99"
                    camera_prog_ok,prog_label_present = self._camera_program_change(self.prog_label_present1)
                    self.emit_step_status("camera_prog", camera_prog_ok,prog_label_present)

                    if not camera_prog_ok:
                        # self.vin_input.clear()
                        self._current_step = 11
                        self.currentStepChanged.emit(self._current_step)
                        return
                    self._current_step = 111
                    self.currentStepChanged.emit(self._current_step)
                except Exception as e:
                    # Error occurred during camera program change
                    self.emit_step_status("camera_prog", False, f"Error: {str(e)}")
                    # self.vin_input.clear()
                    self._current_step = 11
                    self.currentStepChanged.emit(self._current_step)
                    return
        # Step 111: Camera Compare prog
        if self._current_step == 111:
            if getattr(self, 'color_sensor_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_compare", True, "Bypass active, camera compare skipped")
                self._current_step = 112
                self.currentStepChanged.emit(self._current_step)
            else:
               prog_label = "" 
               camera_compare_ok = self._camera_compare(self.prog_label_present1)
               self.emit_step_status("camera_compare", camera_compare_ok )
               if not camera_compare_ok:
                #    self.vin_input.clear()
                   self._current_step = 111
                   self.currentStepChanged.emit(self._current_step)
                   return
               self._current_step = 112
               self.currentStepChanged.emit(self._current_step)
 
        # Step 112: Camera TRG 
        if self._current_step == 112:
            if getattr(self, 'color_sensor_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self._set_status("camera_trg", True, "Bypass active, TRIGGER skipped")
                self._current_step = 12          
            else:
               
              ok_trg, trg_data = self._camera_trg(trg_ok=True, trg_data=None)
              time.sleep(3)  # Wait for camera to stabilize

              if  "1" in  trg_data:
                 ok_trg = True
              elif "0" in  trg_data:
                  ok_trg = False
              else:
                   ok_trg = False 
              self._set_status("camera_trg", ok_trg, f"resposne: {trg_data}")
              if not ok_trg: 
                    self._current_step = 112
                    self._latch_fault("Label Joint  Present. Label Joint  Present.")
               
                    return
                  
              self._current_step = 12

            # if not color_ok:
            #     if getattr(self, 'color_sensor_bypass_check_mode', False):
            #         self.emit_step_status("white_detect", True, "White detection mode bypass, skipping step.")
            #         self._current_step = 12
            #     else:   
            #         # ✅ COMPREHENSIVE SERVO SAFETY CHECKS BEFORE MOVEMENT
            #         servo_ready = self._check_servo_ready_with_popups()
            #         if not servo_ready:
            #             self.emit_step_status("white_detect", False, "Servo not ready - safety checks failed")
            #             self._current_step = 11
            #             self.currentStepChanged.emit(self._current_step)
            #             return
                    
            #         # Get position from label configuration based on color sensor
            #         # vin = self.vin_input.text().strip()
            #         wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
            #         # wx_cmd, label_cfg, mes_row = self._build_wx_command(vin)
                    
            #         # Determine position based on color sensor (black/white)
            #         if color_ok:  # Color sensor detected (likely black)
            #             pos = label_cfg.get('cut_pos_black', '0') if label_cfg else '10'
            #             color_type = "black"
            #         else:  # No color detected (likely white)
            #             pos = label_cfg.get('cut_pos_white', '0') if label_cfg else '10'
            #             color_type = "white"
                    
            #         # ✅ SAFE SERVO MOVEMENT WITH ERROR HANDLING
            #         try:
            #             self.servo_control.move_absolute(pos)
            #             self.emit_step_status("servo_move", True, f"Moved to position {pos} for {color_type} label")
            #         except Exception as e:
            #             error_msg = f"Servo movement failed: {str(e)}"
            #             self.emit_step_status("servo_move", False, error_msg)
            #             self._show_servo_popup("Servo Movement Error", error_msg, "error")
            #             self._current_step = 11
            #             self.currentStepChanged.emit(self._current_step)
            #             return
                    
            #                     # --- Bin1 select coil output ---
            #         bin1_addr = self.tag_manager.get_address_by_description('BIN1 SELECT')
            #         if bin1_addr is not None:
            #             # Method 1: Direct hardware write
            #             if self.modbus_io:
            #                 result = self.modbus_io.write_output(bin1_addr, True)
            #                 print(f"[DEBUG] Auto Mode Write: BIN1 SELECT -> address {bin1_addr}, value True, result: {result}")
                        
            #             # Method 2: Update tag manager
            #             self.tag_manager.set_value(bin1_addr, True)
            #             QTimer.singleShot(500, lambda: self._clear_bin1_selection(bin1_addr))
            #         else:
            #             self.append_status_log("Warning: BIN1 SELECT tag not found. Bin1 coil not set.")
            #         self.emit_step_status("bin_select", True, "Bin1 selected")
            
            # def after_cut():
            #     # ✅ HOME POSITION AFTER CUTTING COMPLETED
            #     try:
            #         if self.servo_control:
            #             self.servo_control.home()
            #             self.append_status_log("Servo returned to home position after cutting")
            #             self._show_servo_popup("Servo Home", "Servo returned to home position", "info")
            #     except Exception as e:
            #         error_msg = f"Servo home failed after cutting: {str(e)}"
            #         self.append_status_log(error_msg)
            #         self._show_servo_popup("Servo Home Error", error_msg, "warning")
                
            #     # Marking cycle completed - reset to step 1 for next cycle
            #     # Clear stored VIN and input to avoid reusing previous VIN on next cycle
            #     try:
            #         self.vin_memory = None
            #         if hasattr(self, 'vin_input') and self.vin_input is not None:
            #             self.vin_input.clear()
            #     except Exception:
            #         pass
            #     self._current_step = 1
            #     self.append_status_log(f"Marking cycle completed for VIN: {vin}")
            
            # if not self._trigger_cut(on_cut_complete=after_cut, step_name="Step 11"):
            #     return
            # self._current_step = 12
            # self.currentStepChanged.emit(self._current_step)
        # Step 12: Build WX command
        if self._current_step == 12:
            # Guard: ensure we have a valid VIN string
            vin_for_wx = self.vin_memory if (isinstance(self.vin_memory, str) and self.vin_memory.strip()) else (self.vin_input.text().strip() if hasattr(self, 'vin_input') else "")
            if not vin_for_wx:
                self.emit_step_status("wx_built", False, "VIN missing for WX build")
                self._current_step = 12
                self.currentStepChanged.emit(self._current_step)
                return
            # Pause MES client during WX command building to prevent race conditions
            mes_client = getattr(self, 'mes_client', None)
            was_running = False
            
            # Only stop if client is running (check _stop_event)
            if mes_client and hasattr(mes_client, '_stop_event') and not mes_client._stop_event.is_set():
                was_running = True
                if hasattr(mes_client, 'stop'):
                    mes_client.stop()
            
            try:
                # Store results in instance variables for later use
                self.wx_cmd, self.label_cfg, self.mes_row = self._build_wx_command(vin_for_wx)
                self.wx_display.setPlainText(self.wx_cmd)
                wx_built = bool(self.wx_cmd)
                self.emit_step_status("wx_built", wx_built)
                if not wx_built: 
                    self._current_step = 12
                    self.currentStepChanged.emit(self._current_step)
                    return
            finally:
                # Restart MES client only if it was running before
                if mes_client and was_running and hasattr(mes_client, 'start'):
                    mes_client.start()
            self._current_step = 13
            self.currentStepChanged.emit(self._current_step)

        # Step 13: Job Change
        if self._current_step == 13:
            if getattr(self, 'job_bypass_check_mode', False):
                # Job bypass mode is active; skip job change
                self.emit_step_status("job_change", True, "Bypass active, job change skipped")
                
                self._current_step = 14
                self.currentStepChanged.emit(self._current_step)
            else:
                # Use stored values from instance variables
                if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                    self.emit_step_status("job_change", False, "Missing WX command data")
                    self._current_step = 12  # Go back to step 12 to rebuild WX command
                    self.currentStepChanged.emit(self._current_step)
                    return
                    
                job_change_ok = self._job_change(self.label_cfg, type="normal")
                # self.emit_step_status("job_change", job_change_ok, "")
                self.memory_wx = ""
                self.memory_wx = self.wx_cmd
                if not job_change_ok:
                    self._current_step = 13
                    self.currentStepChanged.emit(self._current_step)
                    return
                self._current_step = 14
                self.currentStepChanged.emit(self._current_step)

        # Step 14: Camera Program Change (for label present)
        if self._current_step == 14:
            if getattr(self, 'label_present_bypass_check_mode', False):
        #                 self.ocr_data_bypass_check_mode = False
        # self.label_present_bypass_check_modegg = False
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_prog", True, "Bypass active, camera program change skipped")
                self._current_step = 15
                self.currentStepChanged.emit(self._current_step)
            else:
                # Camera bypass mode is not active; proceed with camera program change
                try:
                    # Use stored instance variables
                    if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                        error_msg = "Missing WX command data in camera program change"
                        self.emit_step_status("camera_prog", False, error_msg)
                        self._latch_fault(error_msg)
                        self._current_step = 12  # Go back to step 12 to rebuild WX command
                        self.currentStepChanged.emit(self._current_step)
                        return
                    self.prog_label_present2 = None
                    self.prog_label_present2 = str(self.label_cfg.get('camera', {}).get('cam_prog_cmd_for_present', "999")) if self.label_cfg else "999"
                    # QMessageBox.information(self, "Camera Program Change", f"Changing camera program to: {prog_label_present}")
                    camera_prog_ok,prog_label_present = self._camera_program_change(self.prog_label_present2)
                    self.emit_step_status("camera_prog", camera_prog_ok,prog_label_present)

                    if not camera_prog_ok:
                        # self.vin_input.clear()
                        self._current_step = 14
                        self.currentStepChanged.emit(self._current_step)
                        return
                    self._current_step = 15
                    self.currentStepChanged.emit(self._current_step)
                except Exception as e:
                    # Error occurred during camera program change
                    self.emit_step_status("camera_prog", False, f"Error: {str(e)}")
                    # self.vin_input.clear()
                    self._current_step = 14
                    self.currentStepChanged.emit(self._current_step)
                    return

        # Step 15: Camera Compare
        if self._current_step == 15:
            if getattr(self, 'label_present_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_compare", True, "Bypass active, camera compare skipped")
                self._current_step = 16
                self.currentStepChanged.emit(self._current_step)
            else:
               # Use stored instance variables
               if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                   error_msg = "Missing WX command data in camera compare"
                   self.emit_step_status("camera_compare", False, error_msg)
                   self._latch_fault(error_msg)
                   self._current_step = 12  # Go back to step 12 to rebuild WX command
                   self.currentStepChanged.emit(self._current_step)
                   return
               prog_label_present = str(self.label_cfg.get('camera', {}).get('cam_prog_cmd_for_present', "999")) if self.label_cfg else "999"
               prog_label = "" 
               camera_compare_ok = self._camera_compare(prog_label_present)
               self.emit_step_status("camera_compare", camera_compare_ok )
               if not camera_compare_ok:
                #    self.vin_input.clear()
                   self._current_step = 15
                   self.currentStepChanged.emit(self._current_step)
                   return
               self._current_step = 16
               self.currentStepChanged.emit(self._current_step)
 
        # Step 16: Camera TRG
        if self._current_step == 16:
            if getattr(self, 'label_present_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self._set_status("camera_trg", True, "Bypass active, TRIGGER skipped")
                self._current_step = 17           
            else:
               
              ok_trg, trg_data = self._camera_trg(trg_ok=True, trg_data=None)
              time.sleep(3)  # Wait for camera to stabilize

              if  "1" in  trg_data:
                 ok_trg = True
              elif "0" in  trg_data:
                  ok_trg = False
              else:
                   ok_trg = False 
              self._set_status("camera_trg", ok_trg, f"resposne: {trg_data}")
              if not ok_trg: 
                    self._current_step = 16
                    return
                  
              self._current_step = 17

        # Step 17: WX Sent
        if self._current_step == 17:
            # Use stored instance variables
            if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                error_msg = "Missing WX command data in WX send"
                self.emit_step_status("wx_sent", False, error_msg)
                self._latch_fault(error_msg)
                self._current_step = 12  # Go back to step 12 to rebuild WX command
                self.currentStepChanged.emit(self._current_step)
                return
            wx_sent_ok = self._send_wx_command(self.wx_cmd)

            self.emit_step_status("wx_sent", wx_sent_ok)
            if not wx_sent_ok: 
                # self.vin_input.clear()
                self._current_step = 17
                self.currentStepChanged.emit(self._current_step)
                return
            self._current_step = 18
            self.currentStepChanged.emit(self._current_step)

        # Step 18: WX Compare
        if self._current_step == 18:
            # Use stored instance variables
            if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                error_msg = "Missing WX command data in WX compare"
                self.emit_step_status("wx_compare", False, error_msg)
                self._latch_fault(error_msg)
                self._current_step = 12  # Go back to step 12 to rebuild WX command
                self.currentStepChanged.emit(self._current_step)
                return
            wx_compare_ok, resp = self._compare_wx_command_with_rx(self.wx_cmd, resp=None)
            self.emit_step_status("wx_compare", wx_compare_ok ,f"Response: {resp}")
            if not wx_compare_ok: 
                # self.vin_input.clear()
                self._current_step = 18
                self.currentStepChanged.emit(self._current_step)
                return
            self._current_step = 19
            self.currentStepChanged.emit(self._current_step)

        # Step 19:laser markign after step 18 ok 
        if self._current_step == 19:        
            mark_cmd = None            
            if getattr(self, 'laser_marking_bypass_check_mode', False):
                self.emit_step_status("laser_mark_trigger", True, "Bypass active - laser marking skipped")
                self._current_step = 20
                self.currentStepChanged.emit(self._current_step)
                return
            else:                
                if self.laser_control:
                    if not mark_cmd:
                        mark_cmd = "WX,StartMarking=1\r"  # Fallback command
                    success, response = self.laser_control._send_raw(mark_cmd.encode())
                    trigger_resp = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                    if "OK" in trigger_resp:
                        self.emit_step_status("mark_command",success,trigger_resp)
                    else:
                        self.emit_step_status("mark_command",False,trigger_resp)
                    try:
                              printing_ok_addr = self.tag_manager.get_address_by_description('PRINTING OK', 71)
                              printing_ok_val= bool(self.tag_manager.get_value(printing_ok_addr))
                              printing_not_ok_addr = self.tag_manager.get_address_by_description('PRINTING NOT OK', 75)
                              printing_not_ok_val= bool(self.tag_manager.get_value(printing_not_ok_addr))
                                 
                              if printing_not_ok_val  :
                                    self.modbus_io.write_output(printing_not_ok_addr, False)
                                    self.tag_manager.set_value(printing_not_ok_addr, False)
                              if not printing_ok_val:
                                     self.modbus_io.write_output(printing_ok_addr, True)
                                     self.tag_manager.set_value(printing_ok_addr, True)
                    except Exception:
                         pass                            
                    fume_ext_addr = self.tag_manager.get_address_by_description('FUME EXTRACTOR START', 84)
                    fume_ext_addr_value = bool(self.tag_manager.get_value(fume_ext_addr))
                    if not fume_ext_addr_value:
                        self.modbus_io.write_output(fume_ext_addr, True)
                        self.tag_manager.set_value(fume_ext_addr, True)
                        self.emit_step_status("fume_ext_on", True, f"Fume extractor started (Address: {fume_ext_addr})")
                    
                    self._current_step = 191 
                    self.currentStepChanged.emit(self._current_step)
                    return


        if self._current_step == 191:#
            # ✅ CHECK: If marking timer is still active, step 19 is still running - don't proceed
            if hasattr(self, 'marking_timer_for_ok') and self.marking_timer_for_ok.isActive():
                self.emit_step_status("laser_mark_trigger", True, "Waiting for marking completion from step 191...")
                return  # Stay in step 19 until marking timer completes
            self.marking_poll_count_for_ok = 0
            self.max_marking_polls_for_ok = 120  # 15 seconds (500ms x 20)
            # self._marking_done_callback_for_ok = self._after_marking_done_for_ok
            self.marking_timer_for_ok = QTimer(self)
            self.marking_timer_for_ok.timeout.connect(self._poll_marking_done_for_ok)
            self.marking_timer_for_ok.start(500)  # Poll every 500ms for 10 seconds total
            self.append_status_log("Laser marking started - waiting up to 10 seconds for completion detection")    
            return



                
        # Step 20: Camera Program Change (for data acquisition)
        if self._current_step == 20:#

            if getattr(self, 'camera_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_prog2", True, "Bypass active 2, Camera prog. change skipped")
                self._current_step = 21 

            else:    
               # Use stored instance variables
               if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                   error_msg = "Missing WX command data in camera program 2"
                   self.emit_step_status("camera_prog2", False, error_msg)
                   self._latch_fault(error_msg)
                   self._current_step = 12  # Go back to step 12 to rebuild WX command
                   self.currentStepChanged.emit(self._current_step)
                   return
                   
               prog_data = str(self.label_cfg.get('camera', {}).get('cam_prog_cmd_for_data', "2")) if self.label_cfg else "2"
               print(f"[debug camera program change number]={prog_data}")
               #prog_data = "2"
               camera_prog_data_ok = self._camera_program_change(prog_data)
               if not camera_prog_data_ok: 
                   self._current_step = 20
                   self.currentStepChanged.emit(self._current_step)
                   self.emit_step_status("camera_prog2", False, f"Program {prog_data }not changed in step : {self._current_step}")
                   return
               self._current_step = 21
               self.currentStepChanged.emit(self._current_step)
               self.emit_step_status("camera_prog2", True, f"Program {prog_data } changed in step : {self._current_step}")


        if self._current_step == 21:     
            if getattr(self, 'camera_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self._set_status("camera_trg2", True, "Bypass active 2, Cam trigger skipped")
                self._current_step = 22
            else:
                time.sleep(5)  # Wait for camera to stabilize
                camera_trg_ok, camera_data2 = self._camera_trg(trg_ok=True, trg_data=None)
                # QMessageBox.information(self, "Camera TRG", f"Camera TRG response: {camera_data2}")
                self._camera_data2 = camera_data2
                if "TRG" in camera_data2:
                    camera_trg_ok = True
                else:
                    camera_trg_ok = False
                self._set_status("camera_trg2", camera_trg_ok,camera_data2)


                if not camera_trg_ok: 
                    self._current_step = 21
                    return
                self._current_step = 22

        # Step 22: Camera Data Compare
        if self._current_step == 22:
            if hasattr(self, 'marking_timer_for_cross') and self.marking_timer_for_cross.isActive():
                           self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 22...")
                           self._current_step = 23
                           return  # Stay in step 22 until marking timer completes
           

            if getattr(self, 'camera_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_data_compare", True, "Bypass active, TRIGGER skipped")
                self._current_step = 23
                self.currentStepChanged.emit(self._current_step)
            else:
                camera_data_ok, wx_cmd3, camera_data3 = self._compare_camera_data(self.memory_wx, self._camera_data2)
                self.emit_step_status("camera_data_compare", camera_data_ok,f"Camera Data Compare response:\nWX: {wx_cmd3}\nCamera: {camera_data3}")
                
                # --- New logic: If camera_data_ok is False, send WX,CROSS... and handle marking/cutting/stop ---
                if not camera_data_ok:
                    # If compare failed, turn BIN2 ON as requested
                    try:
                       bin1_addr_fwd = self.tag_manager.get_address_by_description('BIN1 SELECT', 103)
                       bin1_fwd_val= bool(self.tag_manager.get_value(bin1_addr_fwd))
                       bin2_addr_rev = self.tag_manager.get_address_by_description('BIN2 SELECT', 104)
                       bin2_rev_val= bool(self.tag_manager.get_value(bin2_addr_rev))
                       if not  bin1_fwd_val:
                              self.modbus_io.write_output(bin1_addr_fwd, True)
                              self.tag_manager.set_value(bin1_addr_fwd, True)
                              self.emit_step_status("bin_select", True, "Bin1 selected")
                       if  bin2_rev_val  :
                             self.modbus_io.write_output(bin2_addr_rev, False)
                             self.tag_manager.set_value(bin2_addr_rev, False)
                    except Exception:
                        self.emit_step_status("bin_select", False, "Bin select failed")

                    try:
                       ocr_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN OK', 72)
                       ocr_ok_val= bool(self.tag_manager.get_value(ocr_ok_addr))
                       ocr_not_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN OK', 76)
                       ocr_not_ok_val= bool(self.tag_manager.get_value(ocr_not_ok_addr))
                       if ocr_ok_val:
                              self.modbus_io.write_output(ocr_ok_addr, False)
                              self.tag_manager.set_value(ocr_ok_addr, False)
                          
                       if not ocr_not_ok_val  :
                             self.modbus_io.write_output(ocr_not_ok_addr, True)
                             self.tag_manager.set_value(ocr_not_ok_addr, True)
                    except Exception:
                        self.emit_step_status("camera_data_compare", False, "Ocr not ok failed")  

                    if getattr(self, 'job_bypass_check_mode', False):
                        # Job bypass mode is active; skip job change
                        self.emit_step_status("job_change", True, "Bypass active, job change skipped")
                        self._current_step = 24
                    else:
                        # job_change_cmd_for_cross = "0000"
                        # Use stored instance variables
                        if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                            error_msg = "Missing WX command data in job change"
                            self.emit_step_status("job_change", False, error_msg)
                            self._latch_fault(error_msg)
                            self._current_step = 12  # Go back to step 12 to rebuild WX command
                            self.currentStepChanged.emit(self._current_step)
                            return
                        job_change_ok2 = self._job_change(self.label_cfg, type="cross")

                        self.emit_step_status("job_change", job_change_ok2)
                        if not job_change_ok2: 
                            self._current_step = 22
                            self.currentStepChanged.emit(self._current_step)
                            return

                    if self.laser_control:
                        cross_cmd = "WX,StartMarking=1\r"
                        success, response = self.laser_control._send_raw(cross_cmd.encode())
                        cross_resp = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                        self.emit_step_status("mark_cross_command", success, cross_resp)
                        self._current_step = 23
                        # ✅ SUCCESS - Proceed with cross marking
                        # self._last_marked_vin = self.vin_memory
                        # Non-blocking wait for marking done using QTimer
                        # self.marking_poll_count_for_cross = 0
                        # self.max_marking_polls_for_cross = 140  # 10 seconds (500ms x 20)
                        # self._marking_done_callback_for_cross = self._after_marking_done_for_cross
                        # self.marking_timer_for_cross = QTimer(self)
                        # self.marking_timer_for_cross.timeout.connect(self._poll_marking_done_for_cross)
                        # self.marking_timer_for_cross.start(500)  # Poll every 500ms for 10 seconds total
                        # self.append_status_log("Cross marking started - waiting up to 10 seconds for completion detection")
                        # self._show_laser_popup("Cross Marking Started", "Cross marking operation initiated - waiting for completion", "info")
                        # self.vin_input.clear()
                        try:
                                  printing_ok_addr = self.tag_manager.get_address_by_description('PRINTING OK', 71)
                                  printing_ok_val= bool(self.tag_manager.get_value(printing_ok_addr))
                                  printing_not_ok_addr = self.tag_manager.get_address_by_description('PRINTING NOT OK', 75)
                                  printing_not_ok_val= bool(self.tag_manager.get_value(printing_not_ok_addr))
                                     
                                  if not printing_not_ok_val  :
                                        self.modbus_io.write_output(printing_not_ok_addr, True)
                                        self.tag_manager.set_value(printing_not_ok_addr, True)
                                  if printing_ok_val:
                                         self.modbus_io.write_output(printing_ok_addr, False)
                                         self.tag_manager.set_value(printing_ok_addr, False)
                        except Exception:
                             pass    

                        if self.vin_memory:
                               self._pending_store_result = "NG"
                  
                    return
                elif camera_data_ok:
 
                             try:
                                ocr_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN OK', 72)
                                ocr_ok_val= bool(self.tag_manager.get_value(ocr_ok_addr))
                                ocr_not_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN OK', 76)
                                ocr_not_ok_val= bool(self.tag_manager.get_value(ocr_not_ok_addr))
                                   
                                if ocr_not_ok_val  :
                                      self.modbus_io.write_output(ocr_not_ok_addr, False)
                                      self.tag_manager.set_value(ocr_not_ok_addr, False)
                                if not ocr_ok_val:
                                       self.modbus_io.write_output(ocr_ok_addr, True)
                                       self.tag_manager.set_value(ocr_ok_addr, True)
                             except Exception:
                                 self.emit_step_status("camera_data_compare", False, "Ocr not ok failed") 

                            # bin selection ---------------
                       
                             try:
                                self._handle_trim_line_bin_move()
                             except Exception:
                                pass
                             if self.vin_memory:
                               self._pending_store_result = "OK"
                                      
                             self.emit_step_status("mark_cross_command", True, "Cross Command Not Required")
                             self._current_step = 24
                             self.currentStepChanged.emit(self._current_step)
                            

        if self._current_step == 23:
            if hasattr(self, 'marking_timer_for_cross') and self.marking_timer_for_cross.isActive():
                           self.emit_step_status("laser_mark_trigger", False, "Waiting for cross marking completion from step 23...")
                           self._current_step = 23 
                           return  # Stay in step 22 until marking timer completes
            
            self.marking_poll_count_for_cross = 0
            self.max_marking_polls_for_cross = 10  # 10 seconds (500ms x 20)
            # self._marking_done_callback_for_cross = self._after_marking_done_for_cross
            self.marking_timer_for_cross = QTimer(self)
            self.marking_timer_for_cross.timeout.connect(self._poll_marking_done_for_cross)
            self.marking_timer_for_cross.start(500)  # Poll every 500ms for 10 seconds total
            self.append_status_log("Cross marking started - waiting up to 10 seconds for completion detection")
            # self._show_laser_popup("Cross Marking Started", "Cross marking operation initiated - waiting for completion", "info")
            return      

        if self._current_step == 24:  
            if getattr(self, 'camera_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                # self.emit_step_status("camera_prog2", True, "Bypass active 2, Camera prog. change skipped")      
                if self.vin_memory:
                     self._pending_store_result = "OK"                
            fume_ext_addr = self.tag_manager.get_address_by_description('FUME EXTRACTOR START', 84)
            fume_ext_addr_val= bool(self.tag_manager.get_value(fume_ext_addr))
            if fume_ext_addr_val:
                  
                    self.modbus_io.write_output(fume_ext_addr, False)
                    self.tag_manager.set_value(fume_ext_addr, False)
                    self.emit_step_status("fume_suction_off", True, "fume suction off")
            self._servo_moving = False
            self._servo_read_pos = False
            self._current_step = 25
            return

        if self._current_step == 25:
                
                if not self._servo_moving :
                    self._activate_servo()
                    try:
                         servo_fwd_addr = self.tag_manager.get_address_by_description('SERVO FWD', 67)
                         servo_fwd_val= bool(self.tag_manager.get_value(servo_fwd_addr))
                         servo_rev_addr = self.tag_manager.get_address_by_description('SERVO REV', 68)
                         servo_rev_val= bool(self.tag_manager.get_value(servo_rev_addr))
                            
                         if servo_rev_val  :
                               self.modbus_io.write_output(servo_rev_addr, False)
                               self.tag_manager.set_value(servo_rev_addr, False)
                         if not servo_fwd_val:
                                self.modbus_io.write_output(servo_fwd_addr, True)
                                self.tag_manager.set_value(servo_fwd_addr, True)
                    except Exception:
                        # self.emit_step_status("servo_fwd", False, "servo fwd failed") 
                        pass
                   
                if not self._servo_read_pos :
                       self._ReadPos_servo()
                       self._current_step = 25
                       self.currentStepChanged.emit(self._current_step)
                       return     
                else:
                    # New: cycle repetition gating (only when a cycle is active)
                    if getattr(self, '_cycle_active', False) and not getattr(self, '_cycle_ready_for_26_30', False):
                        # Advance to next VIN repetition if any remains
                        if self._current_cycle_index < len(self._cycle_queue) - 1:
                            # Commit any deferred OK/NG for the VIN that just completed BEFORE advancing
                            if hasattr(self, '_commit_pending_store_if_any'):
                                self._commit_pending_store_if_any()
                            # Advance to next VIN in cycle
                            self._current_cycle_index += 1
                            # Reset step and servo read flags for next repetition
                            if self._servo_read_pos :
                                 self.servo_control.home() 
                            self._servo_moving = False
                            self._servo_read_pos = False
                            # Load next VIN into memory
                            self._set_current_vin_from_cycle()
                            self._current_step = 1
                            self.currentStepChanged.emit(self._current_step)
                            return
                        else:
                            # All repetitions completed; commit the last VIN and allow steps 26–30 once
                            if hasattr(self, '_commit_pending_store_if_any'):
                                self._commit_pending_store_if_any()
                            self._cycle_ready_for_26_30 = True
                    self._current_step = 26 
                    self.currentStepChanged.emit(self._current_step)  
                    return

        if self._current_step == 26:                           
            # bin_addr = self.tag_manager.get_address_by_description('BIN1 SELECT', 103)
            # bin_addr_val= bool(self.tag_manager.get_value(bin_addr))
            # if not bin_addr_val:
                
            #         self.modbus_io.write_output(bin_addr, True)
            #         self.tag_manager.set_value(bin_addr, True)
            #         self.emit_step_status("bin_select", True, "Bin1 selected")
                    self._current_step = 27
                    self.currentStepChanged.emit(self._current_step)
                    return
            # else:
            #     self._current_step = 27
            #     self.currentStepChanged.emit(self._current_step)
            #     return

        if self._current_step == 27:                           
            cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
            cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
            cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
            cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
            print(f"Fwd{cutting_addr_fwd_val},rev{cutting_addr_fwd_val}")

            if  cutting_addr_fwd_val == False:
                    print(f"Fwwwwd{cutting_addr_fwd_val},reeeev{cutting_addr_fwd_val}")
                    self.modbus_io.write_output(cutting_addr_fwd, True)
                    self.tag_manager.set_value(cutting_addr_fwd, True)
                    self.modbus_io.write_output(cutting_addr_rev, False)
                    self.tag_manager.set_value(cutting_addr_rev, False)
                    print(f"Fwwwwd{cutting_addr_fwd_val},reeeev{cutting_addr_fwd_val}")
                    self.emit_step_status("cutting", True, "Cutting done")
                    self._current_step = 28
                    return
            else :
                self._current_step = 27 
                self.currentStepChanged.emit(self._current_step) 
                return 

        if self._current_step == 28:                           
            cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
            cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
            cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
            cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
            cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
            cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
            if cutting_REED_DN_val:
                    self.modbus_io.write_output(cutting_addr_fwd, False)
                    self.tag_manager.set_value(cutting_addr_fwd, False)
                    self.modbus_io.write_output(cutting_addr_rev, True)
                    self.tag_manager.set_value(cutting_addr_rev, True)
                    self.emit_step_status("cutting", True, "Cutting done")

                    self._current_step = 29
                    self.currentStepChanged.emit(self._current_step) 

                    return
                   
            else :
                self._current_step = 28 
                self.currentStepChanged.emit(self._current_step) 
                return
        if self._current_step == 29: 
            if hasattr(self, 'step29_timer') and self.step29_timer.isActive():
                #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                #    self._current_step = 23 
               return  # Stay in step 22 until marking timer completes
            self.step29_timer_count = 0
            self.max_step29_timer= 4 
            self.step29_timer.start(1000)

        if self._current_step == 30:              
             if not hasattr(self, 'RollChangeHomeDone2'):
                self.RollChangeHomeDone2 = False

             if not self.RollChangeHomeDone2:
                  self.servo_control.home() 
                  self._start_home_timer()
                  self.RollChangeHomeDone2 = True

             if hasattr(self, 'home_timer') and self.home_timer.isActive():
                        #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                        #    self._current_step = 23 
                           return  # Stay in step 22 until marking timer completes
               
             if self.servo_control.get_position() == 0.0:     
                  self.RollChangeHomeDone2 = True
 
             if not hasattr(self, 'reverse_moving'):
                self.reverse_moving = False



             if hasattr(self, 'rev_move_timer') and self.rev_move_timer.isActive():
                        #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                        #    self._current_step = 23 
                           return  # Stay in step 22 until marking timer completes
             if not self.reverse_moving:
                 try:
                     # Check servo state before moving
                     if not self.servo_control.is_servo_on:
                         self.emit_step_status("servo_move", False, "Servo is not ON")
                         return
             
                     state = self.servo_control.get_state()
                     if state not in [1, 0]:  # Only allow move if in Ready (1) or Disabled (0) state
                         self.emit_step_status("servo_move", False, f"Invalid servo state: {state})")
                         return
             
                     # Attempt to move
                     self.servo_control.move_absolute(-100)
                     self.reverse_moving = True
                    #  self.on_step_reset_clicked()
                     self.vin_input.clear()
                     self._cycle_active = False
                     self._maybe_start_cycle()
                     try:
                         servo_fwd_addr = self.tag_manager.get_address_by_description('SERVO FWD', 67)
                         servo_fwd_val= bool(self.tag_manager.get_value(servo_fwd_addr))
                         servo_rev_addr = self.tag_manager.get_address_by_description('SERVO REV', 68)
                         servo_rev_val= bool(self.tag_manager.get_value(servo_rev_addr))
                            
                         if not servo_rev_val  :
                               self.modbus_io.write_output(servo_rev_addr, True)
                               self.tag_manager.set_value(servo_rev_addr, True)
                         if servo_fwd_val:
                                self.modbus_io.write_output(servo_fwd_addr, False)
                                self.tag_manager.set_value(servo_fwd_addr, False)
                     except Exception:
                        # self.emit_step_status("servo_fwd", False, "servo fwd failed") 
                        pass
                     self._start_rev_move_timer()
                    
                 except Exception as e:
                     self.emit_step_status("servo_move", False, f"Unexpected error: {str(e)}")
                     self._latch_fault(f"Unexpected error during servo move: {str(e)}")
                     return
             if self.servo_control.get_position() == -100:
                    self.servo_control.home() 

                    # for key,lbl in self.status_labels.items():
                    #     lbl.setText(f"{lbl.text().split(':')[0]}:")
                    #     lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: black;")
                        # New: clear cycle state after 26–30 completes
                    self._cycle_active = False
                    self._cycle_ready_for_26_30 = False
                    self._cycle_source = None
                    self._cycle_queue = []
                    self._current_cycle_index = 0
                    # Commit any deferred OK/NG store at cycle end
                    if hasattr(self, '_commit_pending_store_if_any'):
                        self._commit_pending_store_if_any()
                    # Marking cycle completed - start non-blocking label detection check
                    self._start_label_detection_check(self.vin_memory)
                    # self._set_current_vin_from_cycle()
                   
                    self._current_step = 1
                    self.currentStepChanged.emit(self._current_step)
                    return
             else:
                    self._current_step = 30 
                    self.currentStepChanged.emit(self._current_step)
                    return       

    
        if self._current_step == 31:
            if hasattr(self, 'step31_timer') and self.step31_timer.isActive():
                return  # Stay in step 30 until timer completes
            self.step31_timer_count = 0
            self.max_step31_timer= 4 
            self.step31_timer.start(1000)
            return 
            
    
    
    # Add these timer callback methods
    def _on_home_timer_timeout(self):
        if self.servo_control.get_position() == 0.0:
            self.home_timer.stop()
            self.RollChangeHomeDone2 = True
            self.reverse_moving = False  # Reset reverse moving flag
            # self._start_rev_move_timer() # Start move timer after home is done
        return
    

    
    def _start_home_timer(self):
        self.home_timer.start(3000)  # 2 second timeout for homing
    
    def _start_rev_move_timer(self):
        self.rev_move_timer.start(1000)  # 1 second delay
        self.rev_move_timer_count = 0
        self.max_rev_move_retries = 3
    
    def _on_rev_move_timer_timeout(self):
        if self.rev_move_timer_count >= self.max_rev_move_retries:
            self.rev_move_timer.stop()
            self._latch_fault("Servo move timeout")
            return
    
        try:
            if self.servo_control.get_position() == -100:
                self.rev_move_timer.stop()
                self.servo_control.home()
                self.RollChangeHomeDone2 = False
                # Reset states and go back to step 1
                for key, lbl in self.status_labels.items():
                    lbl.setText(f"{lbl.text().split(':')[0]}:")
                    lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: black;")
                self._current_step = 1
                self.currentStepChanged.emit(self._current_step)
                return
        except ServoError as e:
            self.rev_move_timer_count += 1
            self._latch_fault(f"Servo move retry {self.rev_move_timer_count}/{self.max_rev_move_retries}: {str(e)}")
    
    
    
    # Add this callback method
    def _on_step29_timer_timeout(self):
               
        self.step29_timer_count += 1
        # elapsed_time = self.marking_poll_count_for_ok * 0.5 
        if self.step29_timer_count  >= self.max_step29_timer:
            self.step29_timer.stop()
            self._current_step = 30
            self.currentStepChanged.emit(self._current_step)

        # if cutting_REED_DN_val:
            # self.modbus_io.write_output(cutting_addr_fwd, False)
            # self.tag_manager.set_value(cutting_addr_fwd, False)
            # self.modbus_io.write_output(cutting_addr_rev, True)
            # self.tag_manager.set_value(cutting_addr_rev, True)
            # self.emit_step_status("cutting", True, "Cutting done")
            
            # # Only proceed to step 29 after timer
            # self._current_step = 29
            # self.currentStepChanged.emit(self._current_step)
            return

    def _start_label_detection_check(self, vin):
        """Start non-blocking label detection sensor check with 10-second timeout"""
        try:
            sensor_addr = self.tag_manager.get_address_by_description('LABEL DETECTION COLLECTION TRAY SENSOR (E3FA-DP22)', 38)
            blower_addr = self.tag_manager.get_address_by_description('AIR BLOWER', 105)
            
            if sensor_addr is None or blower_addr is None:
                self.append_status_log("Label detection sensor or air blower address not found")
                return
            
            # Initialize monitoring variables
            self._label_sensor_start_time = time.time()
            self._label_sensor_addr = sensor_addr
            self._label_blower_addr = blower_addr
            self._label_monitoring_vin = vin
            self._label_sensor_timeout = 10.0
            self._label_blower_duration = 5.0
            self._label_monitoring_active = True
            
            # Create timer for sensor monitoring
            if not hasattr(self, 'label_sensor_timer'):
                self.label_sensor_timer = QTimer(self)
                self.label_sensor_timer.timeout.connect(self._check_label_sensor_timeout)
            
            # Start monitoring every 100ms
            self.label_sensor_timer.start(100)
            self.append_status_log(f"Started label detection monitoring for VIN: {vin} (timeout: 10s)")
            
        except Exception as e:
            self.append_status_log(f"Error starting label sensor monitoring: {e}")

    def _check_label_sensor_timeout(self):
        """Check label detection sensor status and handle timeout"""
        try:
            if not getattr(self, '_label_monitoring_active', False):
                return
                
            # Check sensor state
            sensor_value = bool(self.tag_manager.get_value(self._label_sensor_addr))
            
            # If sensor is True (label detected), stop monitoring
            if sensor_value:
                self._stop_label_sensor_monitoring(success=True)
                return
            
            # Check if timeout reached
            elapsed_time = time.time() - self._label_sensor_start_time
            if elapsed_time >= self._label_sensor_timeout:
                # Timeout reached - show popup and activate air blower
                self._handle_label_sensor_timeout()
                return
                
        except Exception as e:
            self.append_status_log(f"Error in label sensor timeout check: {e}")
            self._stop_label_sensor_monitoring(success=False)

    def _handle_label_sensor_timeout(self):
        """Handle label detection sensor timeout - show popup and activate air blower"""
        try:
            # Stop monitoring
            self._stop_label_sensor_monitoring(success=False)
            
            # Show popup alarm
            self._show_persistent_label_alarm(self._label_monitoring_vin)
            
            # Activate air blower
            if self.modbus_io and self._label_blower_addr:
                self.modbus_io.write_output(self._label_blower_addr, True)
                self.tag_manager.set_value(self._label_blower_addr, True)
                self.append_status_log("Air blower activated due to label detection timeout")
                
                # Start timer to turn off air blower after specified duration
                QTimer.singleShot(int(self._label_blower_duration * 1000), lambda: self._turn_off_air_blower_simple(self._label_blower_addr))
                
        except Exception as e:
            self.append_status_log(f"Error handling label sensor timeout: {e}")

    def _stop_label_sensor_monitoring(self, success=False):
        """Stop label detection sensor monitoring"""
        try:
            self._label_monitoring_active = False
            
            if hasattr(self, 'label_sensor_timer'):
                self.label_sensor_timer.stop()
            
            status = "detected" if success else "timeout"
            self.append_status_log(f"Label detection monitoring stopped - {status}")
            
        except Exception as e:
            self.append_status_log(f"Error stopping label sensor monitoring: {e}")

    def _turn_off_air_blower_simple(self, blower_addr):
        """Simple function to turn off air blower"""
        try:
            if self.modbus_io:
                self.modbus_io.write_output(blower_addr, False)
                self.tag_manager.set_value(blower_addr, False)
                self.append_status_log("Air blower turned off")
        except Exception as e:
            self.append_status_log(f"Error turning off air blower: {e}")

    def _show_persistent_label_alarm(self, vin):
        """Show persistent popup alarm for label detection timeout"""
        try:
            from PyQt5.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
            
            # Create alarm dialog
            alarm_dialog = QDialog(self)
            alarm_dialog.setWindowTitle("⚠️ LABEL DETECTION TIMEOUT")
            alarm_dialog.setModal(True)
            alarm_dialog.setFixedSize(400, 200)
            
            layout = QVBoxLayout(alarm_dialog)
            
            # Warning message
            warning_label = QLabel(f"""
            <b style="color:red;">LABEL DETECTION SENSOR TIMEOUT</b><br><br>
            Label not detected in collection tray within 10 seconds.<br>
            VIN: {vin}<br><br>
            Air blower has been activated for 5 seconds.
            """)
            warning_label.setWordWrap(True)
            layout.addWidget(warning_label)
            
            # Close button
            button_layout = QHBoxLayout()
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(alarm_dialog.accept)
            button_layout.addStretch()
            button_layout.addWidget(close_btn)
            button_layout.addStretch()
            layout.addLayout(button_layout)
            
            # Show dialog - stays until user closes it
            alarm_dialog.exec_()
            
        except Exception as e:
            self.append_status_log(f"Error showing label sensor alarm popup: {e}")
       
    
    def _get_mainwindow_with_interlocks(self):
        parent = self.parent()
        # Walk up the parent chain to find the main window with _check_interlocks
        while parent is not None:
            if hasattr(parent, '_check_interlocks'):
                return parent
            parent = parent.parent() if hasattr(parent, 'parent') else None
        return None



    def _poll_marking_done_for_cross(self):
        """Enhanced polling with 10-second timeout and immediate detection"""
        self.marking_poll_count_for_cross += 1
        elapsed_time = self.marking_poll_count_for_cross * 0.5  # 500ms intervals
        
        # Log progress every 2 seconds
        if self.marking_poll_count_for_cross % 4 == 0:  # Every 2 seconds
            self.append_status_log(f"Cross marking detection: {elapsed_time:.1f}s elapsed, waiting for completion...")
        
        marking = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING', 41))
        marking_done_tag = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 42))
        
        # ✅ IMMEDIATE DETECTION: If marking stopped and completion detected
        if not marking and marking_done_tag:
            self.marking_timer_for_cross.stop()
            self.append_status_log("Cross marking completion detected - proceeding")
            self.emit_step_status("laser_mark_trigger", True,  f"Marking done within timeout {elapsed_time:.1f}s - proceeding")
            self._current_step = 24
            return
        
        # ✅ 10-SECOND TIMEOUT: Proceed even if no detection
        if self.marking_poll_count_for_cross >= self.max_marking_polls_for_cross:
            self.marking_timer_for_cross.stop()
            self.append_status_log(f"⏰ OK marking timeout after 10s - proceeding to next step")
            self.emit_step_status("laser_mark_trigger", True,  f"Marking done after timeout {elapsed_time:.1f}s - proceeding")
            self._current_step = 24
            return   
        
  
        
    def _poll_marking_done_for_ok(self):
        """Enhanced polling with 10-second timeout and immediate detection"""
        self.marking_poll_count_for_ok += 1
        elapsed_time = self.marking_poll_count_for_ok * 0.5  # 500ms intervals
        self._poll_marking_done_callback_running = True
        # Log progress every 2 seconds
        if self.marking_poll_count_for_ok % 4 == 0:  # Every 2 seconds
            self.append_status_log(f"OK marking detection: {elapsed_time:.1f}s elapsed, waiting for completion...")
        
        # Check for marking completion detection
        marking = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING', 41))
        marking_done_tag = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 42))
        
        # ✅ IMMEDIATE DETECTION: If marking stopped and completion detected
        if not marking and marking_done_tag:
            self.marking_timer_for_ok.stop()
            self.append_status_log(f"✅ OK marking completion detected after {elapsed_time:.1f}s")
            self.emit_step_status("laser_mark_trigger", True,  f"Marking done within timeout {elapsed_time:.1f}s - proceeding")
            self._current_step = 20
            return
        
        # ✅ 10-SECOND TIMEOUT: Proceed even if no detection
        if self.marking_poll_count_for_ok >= self.max_marking_polls_for_ok:
            self.marking_timer_for_ok.stop()
            self.append_status_log(f"⏰ OK marking timeout after 10s - proceeding to next step")
            self.emit_step_status("laser_mark_trigger", True,  f"Marking done after timeout {elapsed_time:.1f}s - proceeding")
            self._current_step = 20
            return    
        

   

   
  
    def _activate_servo(self):

            # Only move servo after marking is done
            if getattr(self, 'servo_bypass_check_mode', False):
                self.emit_step_status("servo_move", True, "Servo bypass mode active, skipping servo move.")
                self.emit_step_status("cutting", True, "Servo bypass mode active, skipping cutting.")
                # Do NOT return here; let the function continue
            else:
                
                # ✅ COMPREHENSIVE SERVO SAFETY CHECKS BEFORE MOVEMENT
                # servo_ready = self._check_servo_ready_with_popups()
                servo_ready = self._check_servo_ready()
                if not servo_ready:
                    self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                    self._servo_moving = False
                    return
                
                # Get position from label configuration
                # vin = self.vin_input.text().strip()
                # wx_cmd, label_cfg, mes_row = self._build_wx_command(vin)
                wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
                pos = label_cfg.get('cut_pos_black', '0') if label_cfg else '0'
                self._show_servo_popup("Servo Movement Error", label_cfg, f"error{self.vin_memory}")
                # ✅ ENHANCED SERVO MOVEMENT WITH POSITION VERIFICATION
                try:
                    self.servo_control.move_absolute(float(pos))
                    self._servo_moving = True
                    self.emit_step_status("servo_move", True, f"Moving to position {pos} for normal mark")
                except Exception as e:
                           error_msg = f"Servo movement failed: {str(e)}"
                           self.emit_step_status("servo_move", False, error_msg)
                           self._show_servo_popup("Servo Movement Error", error_msg, "error")
                           self._servo_moving = False
                           return
                                   
                    # Start position verification and cutting sequence
                    #  self.parent._start_position_verification(pos, self._after_cutting_completed_ok)
    # def _ReadPos_servo(self):  
    #     try:              
    #         cur_pos = self.servo_control.get_position()

    #         # Use cached label configuration if available; else rebuild
    #         cfg = getattr(self, '_label_cfg_for_servo', None)
    #         if not cfg:
    #             try:
    #                 vin = self.vin_memory if (isinstance(self.vin_memory, str) and self.vin_memory.strip()) else (
    #                     self.vin_input.text().strip() if hasattr(self, 'vin_input') else ""
    #                 )
    #                 wx_cmd, cfg, mes_row = self._build_wx_command(vin)
    #                 self._vin_for_servo = vin
    #                 self._label_cfg_for_servo = cfg
    #                 self._mes_row_for_servo = mes_row
    #             except Exception:
    #                 cfg = None
    #         pos = '0'
    #         try:
    #             if isinstance(cfg, dict):
    #                 for k in ('cut_pos_black', 'cut_pos', 'cut_pos_white', 'position'):
    #                     v = cfg.get(k)
    #                     if v is not None and str(v).strip() not in ('', 'None', 'null'):
    #                         pos = str(v).strip()
    #                         break
    #         except Exception:
    #             pos = '0'
                            
    #         if cur_pos == float(pos):
    #             self.emit_step_status("position_verification", True, f"Position verified: {pos}")
    #             self._servo_read_pos = True
    #             return
    #         else:
    #              self.emit_step_status("position_verification", False, f"Position verification failed: expected {pos}, got {cur_pos}")
    #              #self._show_servo_popup("Position Verification Error", "Position verification failed", "error")
    #              self._servo_read_pos = False
    #              return
    #     except Exception as e:
    #                 error_msg = f"Servo movement failed: {str(e)}"
    #                 self.emit_step_status("servo_move", False, error_msg)
    #                 # self._show_servo_popup("Servo Movement Error", error_msg, "error")
    #                 self._servo_read_pos = False
    #                 return
                
    def _ReadPos_servo(self):  
        try:              
            cur_pos = self.servo_control.get_position()

            wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
            pos = label_cfg.get('cut_pos_black', '0') if label_cfg else '0'
                            
            if cur_pos >= float(pos):
                self.emit_step_status("position_verification", True, f"Position verified: {pos}")
                self._servo_read_pos = True
                return
            else:
                 self.emit_step_status("position_verification", False, f"Position verification failed: expected {pos}, got {cur_pos}")
                 #self._show_servo_popup("Position Verification Error", "Position verification failed", "error")
                 self._servo_read_pos = False
                 return
        except Exception as e:
                    error_msg = f"Servo movement failed: {str(e)}"
                    self.emit_step_status("servo_move", False, error_msg)
                    # self._show_servo_popup("Servo Movement Error", error_msg, "error")
                    self._servo_read_pos = False
                    return  
        

    # --- Helper methods for each step ---
    def _check_laser_ready(self):
        """Check if laser is ready for operation using RX,Ready command"""
        try:
            if not hasattr(self, 'laser_control') or not self.laser_control:
                self.append_status_log("Laser ready check failed: No laser control available")
                # self._show_laser_popup("Laser Error", "Laser ready check failed: No laser control available", "error")
                return False
            
            # Send RX,Ready command to laser controller (same as auto_mode_controller.py)
            success, ready_resp = self.laser_control._send_raw(b'RX,Ready\r')
            laser_ready = b'READY' in ready_resp.upper() if success else False
            
            if laser_ready:
                self.append_status_log(f"Laser ready check: OK - {ready_resp}")
                # self._show_laser_popup("Laser Ready", f"Laser is ready for operation: {ready_resp}", "success")
            else:
                self.append_status_log(f"Laser ready check failed: {ready_resp}")
                # self._show_laser_popup("Laser Not Ready", f"Laser ready check failed: {ready_resp}", "warning")
            
            return laser_ready
                
        except Exception as e:
            self.append_status_log(f"Error checking laser ready: {e}")
            return False

    def _check_laser_error(self):
        """Check if laser has any errors using RX,Error command"""
        try:
            if not hasattr(self, 'laser_control') or not self.laser_control:
                self.append_status_log("Laser error check failed: No laser control available")
                # self._show_laser_popup("Laser Error", "Laser error check failed: No laser control available", "error")
                return True  # Assume error if no control available
            
            # Send RX,Error command to laser controller (same as auto_mode_controller.py)
            success, error_resp = self.laser_control._send_raw(b'RX,Error\r')
            laser_error = b'ERROR' in error_resp.upper() if success else False
            
            if laser_error:
                self.append_status_log(f"Laser error detected: {error_resp}")
                # self._show_laser_popup("Laser Error Detected", f"Laser error detected: {error_resp}", "error")
            else:
                self.append_status_log(f"Laser error check: No errors - {error_resp}")
                # self._show_laser_popup("Laser Status OK", f"Laser error check passed: {error_resp}", "success")
            
            return laser_error
                
        except Exception as e:
            self.append_status_log(f"Error checking laser error: {e}")
            # self._show_laser_popup("Laser Error Check Failed", f"Error checking laser error: {e}", "error")
            return True  # Assume error if check fails

    def _check_servo_ready(self):
        """Check if servo is ready for operation - enhanced with connection and servo ON checks"""
        try:
            if hasattr(self, 'servo_control') and self.servo_control:
                # Step 1: Check if servo is connected
                if not self.servo_control.is_connected:
                    self.append_status_log("Servo not connected - attempting connection...")
                    try:
                        # Try to connect to servo
                        if self.servo_control.connect():
                            pass
                            self.append_status_log("Servo connected successfully")
                        else:
                            self.append_status_log("Failed to connect to servo")
                            return False
                        pass
                    except Exception as e:
                        self.append_status_log(f"Servo connection error: {e}")
                        return False
                
                # Step 2: Check if servo is ON
                if not self.servo_control.is_servo_on:
                    self.append_status_log("Servo not ON - attempting to turn ON...")
                    try:
                        # Try to turn servo ON
                        # if self.servo_control.servo_on(True):
                        #     self.append_status_log("Servo turned ON successfully")
                        # else:
                        #     self.append_status_log("Failed to turn servo ON")
                            return False
                    except Exception as e:
                        self.append_status_log(f"Servo ON error: {e}")
                        return False
                else:
                    pass        
                
                # Step 3: Check if servo is in ready state (state 1)
                if  self.servo_control.is_servo_on:
                    state = self.servo_control.get_state()
                    if state == 1:  # Ready state
                        return True
                    else:
                        state_name = self.servo_control.get_state_name()
                        self.append_status_log(f"Servo not ready - current state: {state_name} (code: {state})")
                        return False
            else:
                self.append_status_log("No servo control available")
                return False
        except Exception as e:
            self.append_status_log(f"Error checking servo ready: {e}")
            return False
    
    def _check_servo_ready_with_popups(self):
        """Enhanced servo ready check with popup notifications and auto-retry"""
        try:
            if not hasattr(self, 'servo_control') or not self.servo_control:
                error_msg = "No servo control available"
                self._show_servo_popup("Servo Error", error_msg, "error")
                return False
            
            # Check connection status
            if not self.servo_control.is_connected:
                error_msg = "Servo not connected - attempting to connect"
                self._show_servo_popup("Servo Connection", error_msg, "warning")
                
                try:
                    # self.servo_control.connect()
                    pass
                    # self._show_servo_popup("Servo Connected", "Servo connection established", "info")
                except Exception as e:
                    error_msg = f"Failed to connect servo: {str(e)}"
                    self._show_servo_popup("Connection Failed", error_msg, "error")
                    return False
            
            # Check servo ON status
            if not self.servo_control.is_servo_on:
                error_msg = "Servo not ON - attempting to turn ON"
                self._show_servo_popup("Servo Power", error_msg, "warning")
                
                try:
                    self.servo_control.servo_on(True)
                    self._show_servo_popup("Servo Powered", "Servo turned ON successfully", "info")
                except Exception as e:
                    error_msg = f"Failed to turn servo ON: {str(e)}"
                    self._show_servo_popup("Power Failed", error_msg, "error")
                    return False
            
            # Check servo state
            servo_state = self.servo_control.get_state()
            if servo_state != 1:
                error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
                self._show_servo_popup("Servo State", error_msg, "warning")
                
                try:
                    self.servo_control.reset()
                    QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
                    return False  # Will re-check after reset
                except Exception as e:
                    error_msg = f"Failed to reset servo: {str(e)}"
                    self._show_servo_popup("Reset Failed", error_msg, "error")
                    return False
            
            # Check for any servo errors
            try:
                if hasattr(self.servo_control, 'get_error') and self.servo_control.get_error():
                    error_msg = "Servo has active errors - attempting to clear"
                    self._show_servo_popup("Servo Error", error_msg, "warning")
                    
                    try:
                        self.servo_control.clear_error()
                        self._show_servo_popup("Error Cleared", "Servo errors cleared successfully", "info")
                    except Exception as e:
                        error_msg = f"Failed to clear servo errors: {str(e)}"
                        self._show_servo_popup("Error Clear Failed", error_msg, "error")
                        return False
            except:
                pass  # Error checking not available
            
            self._show_servo_popup("Servo Ready", "All servo checks passed - ready for operation", "info")
            return True
                
        except Exception as e:
            error_msg = f"Servo ready check error: {str(e)}"
            self._show_servo_popup("Check Error", error_msg, "error")
            return False
    
    def _check_servo_state_after_reset(self):
        """Re-check servo state after reset attempt"""
        try:
            servo_state = self.servo_control.get_state()
            if servo_state == 1:
                self._show_servo_popup("Servo Ready", "Servo reset successful - now ready", "info")
            else:
                error_msg = f"Servo reset failed - still in state {servo_state}"
                self._show_servo_popup("Reset Failed", error_msg, "error")
        except Exception as e:
            error_msg = f"Error checking servo state after reset: {str(e)}"
            self._show_servo_popup("State Check Error", error_msg, "error")

    def _build_wx_command(self, vin):
        conn_str = get_sqlserver_conn_str()
        conn = pyodbc.connect(conn_str, autocommit=True)
        c = conn.cursor()
        # Choose source table based on current cycle source (mirror of _store_vin_to_processed_table)
        source_table = 'mes_data'
        if getattr(self, '_cycle_source', None) == 'reprint':
            source_table = 'reprint'
        c.execute(f"SELECT * FROM {source_table} WHERE vin=? ORDER BY id DESC", (vin,))
        row = c.fetchone()
        if not row:
            conn.close()
            return "", None, None
        col_names = [desc[0] for desc in c.description]
        mes_row = dict(zip(col_names, row))
        model = mes_row.get('model_name', '').strip()
        region_code = mes_row.get('idtype_region', '').strip()
        try:
            with open('label_design_config.json', 'r') as f:
                label_designs = json.load(f)
        except Exception:
            label_designs = []
        label_cfg = next((d for d in label_designs if d.get('label_name','').strip().lower() == model.lower() and d.get('region_code','').strip().lower() == region_code.lower()), None)
        if not label_cfg:
            conn.close()
            return "", None, None
        placeholders = label_cfg.get('placeholders', [])
        trimmed_fields = []
        for f in placeholders:
            val = mes_row.get(f['col_name'], '')
            if isinstance(val, str):
                val = val[int(f['trim_start']):int(f['trim_end'])]
            trimmed_fields.append({'id': f.get('id', ''), 'value': val})
        job_number = str(label_cfg.get('job_number','')).zfill(4)
        job_str = f"WX,Job={job_number}"
        block_parts = []
        for pf in trimmed_fields:
            if not pf['value']:
                  pf['value'] = " "
            block_parts.append(f"BLK={pf['id']},CharacterString={pf['value']}")
        full_cmd = job_str + "," + ",".join(block_parts) + "\r"
        conn.close()
        return full_cmd, label_cfg, mes_row

    def _job_change(self, label_cfg,type=None):
        if type == "cross":
            job_number = str(label_cfg.get('cross_job_number','')).zfill(4)
        else:
            # Normal job change
             job_number = str(label_cfg.get('job_number','')).zfill(4)
        job_check_wx = f"WX,JobNo={job_number}\r"
        self.emit_step_status("job_change",True,f"{job_check_wx}")
        
        if not self.laser_control:
            return False
        # Send WX command
        success, response = self.laser_control._send_raw(job_check_wx.encode())
        wx_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
        if not success or not wx_text.strip().startswith('WX,OK'):
            self.emit_step_status("job_change",True,f"{job_check_wx},{wx_text},{success}")  
            return False
        # Send RX command
        job_check_rx = f"RX,JobNo\r"
        self.emit_step_status("job_change",True,f"{job_check_rx}") 
        success, response = self.laser_control._send_raw(job_check_rx.encode())
        rx_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
        # Parse RX response: RX,OK,job_number,...
        parts = rx_text.strip().split(',')
        #QMessageBox.information(self, "Job Change", f"Changing job to {parts}") 
        if len(parts) >= 3 and parts[0].strip().upper() == 'RX' and parts[1].strip().upper() == 'OK':
            rx_job_number = parts[2].strip()
            
            if rx_job_number == job_number:
                return True
            else:
                # Job number mismatch, repeat or handle as needed
                return False
        return False

    def _camera_program_change(self, prog_num):
        pl_cmd = f"PL,1,{prog_num}\r"
        # Send PL command
        success, pl_response = self.camera_control.send_command(pl_cmd)
        pl_response_str = pl_response.decode(errors='ignore') if isinstance(pl_response, bytes) else str(pl_response)
        # Store last sent program number and PL response for comparison
        self._last_camera_prog_num = int(prog_num)
        self._last_camera_pl_response = pl_response_str
        # Only check for OK in PL response
        # return success and "OK" or "PL"  in pl_response_str , pl_response_str
        return success,pl_response

    def _camera_compare(self, prog_num):
        pr_cmd = "PR\r"
        success, response = self.camera_control.send_command(pr_cmd)
        response_str = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
        # Check for OK and extract program number
        
        if not (success and "PR" in response_str):
            return False
        import re
        m = re.search(r'PL,1,(\d+)', response_str)
        if m:
            pr_prog_num = int(m.group(2))
            prog_num = pr_prog_num
            # Compare with last sent program number from _camera_program_change
            last_prog_num = getattr(self, '_last_camera_prog_num', None)
            if last_prog_num is not None and pr_prog_num == last_prog_num:
                return True ,prog_num
        return success
        
    def _camera_trg(self, trg_ok=True, trg_data=None):
        trg_cmd = "TRG\r"
        success, response = self.camera_control.send_command(trg_cmd)
        
        if not success:
            return False, "Camera command failed"
        
        try:
            # Clean and decode the response
            decoded = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
            # decoded = decoded.strip().replace('\x00', 'RC').replace('\r', 'CR')
            
            # Check for empty response
            if not decoded:
                return False, "Empty camera response"
            
            return success, decoded
                
        except Exception as e:
            return False, f"Camera response processing error: {str(e)}"     
    
    def _send_wx_command(self, wx_cmd):
        if not self.laser_control:
            return False
        success, _ = self.laser_control._send_raw(wx_cmd.encode())
        return success

    def _compare_wx_command_with_rx(self, wx_cmd,resp):
        m = re.match(r'WX,Job(?:No)?=(\d+)', wx_cmd, re.IGNORECASE)
        if not m:
            return False ,None
        job_number = m.group(1)
        block_ids = re.findall(r'BLK=(\d+),CharacterString=([^,\r]*)', wx_cmd)
        sent_values = [val for _, val in block_ids]
        rx_job_str = f"RX,Job={job_number}"
        rx_block_parts = [f"BLK={blk_id},CharacterString" for blk_id, _ in block_ids]
        rx_cmd = rx_job_str + "," + ",".join(rx_block_parts) + "\r"
        if not self.laser_control:
            return False,None
        success, response = self.laser_control._send_raw(rx_cmd.encode())
        rx_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
        resp = rx_text
        parts = rx_text.strip().split(',')
        if len(parts) >= 2 and parts[0].strip().upper() == 'RX' and parts[1].strip().upper() == 'OK':
            data_values = parts[2:]
            all_match = True
            for i, sent_val in enumerate(sent_values):
                rx_val = data_values[i] if i < len(data_values) else None
                if rx_val.strip() != sent_val.strip():
                    all_match = False
                    break
            return all_match ,resp
        return False ,resp

    def _compare_camera_data(self, wx_cmd, camera_data):
         """
         Compare WX CharacterString values with camera data after TRG[CR]
         
         Args:
             wx_cmd (str): WX command (e.g., "WX,JOB=1,BLK=0,CharacterString=MA,BLK=1,CharacterString=G4FL")
             camera_data (str): Camera data string (e.g., "TRG[CR]MA,G4FL")
         
         Returns:
             tuple: (success: bool, wx_values: list, camera_values: list)
         """
         import re
         
         # 1. Extract ALL CharacterString values from WX command
         wx_values = re.findall(r'CharacterString=([^,\r]*)', wx_cmd)
         
         # 2. Process camera data string
         camera_values = []
         if isinstance(camera_data, str) and "TRG[CR]" in camera_data:
             # Get everything after TRG[CR] and split by commas
             values_part = camera_data.split("TRG[CR]", 1)[1]
             camera_values = [v.strip() for v in values_part.split(",") if v.strip()]
         
         # 3. Compare values
         success = (len(wx_values) == len(camera_values) and
                    # all(wx == cam for wx, cam in zip(wx_values, camera_values)))
                    all(wx == cam or ("[NULL]" in cam) for wx, cam in zip(wx_values, camera_values)))
         
         return success, wx_values, camera_values
    def _trigger_cut(self, on_cut_complete=None, step_name=None):
        # Cutting bypass logic
        if getattr(self, 'cutting_bypass_check_mode', False):
            msg = f"Cutting bypassed (called from {step_name})" if step_name else "Cutting bypassed"
            self.emit_step_status("cutting", True, msg)
            if on_cut_complete:
                on_cut_complete()
            return True
        # Robust, input-confirmed cutting sequence
        if not hasattr(self, '_cutting_in_progress') or not self._cutting_in_progress:
            # Start cutting
            cutter_coil_addr = self.tag_manager.get_address_by_description('CUTTER DOWN SOL')
            if cutter_coil_addr is None:
                self.append_status_log("Warning: CUTTER DOWN SOL tag not found. Cutting coil not set.")
                return False
            self.tag_manager.set_value(cutter_coil_addr, True)
            self._cutting_in_progress = True
            self._cutting_timer_start = time.time()
            self.emit_step_status("cutting", False, "Cutting in progress...")
            return False  # Not done yet
        else:
            # Wait for both input tags to confirm cut
            up_addr = self.tag_manager.get_address_by_description('CUTTER CYL UP')
            dn_addr = self.tag_manager.get_address_by_description('CUTTER CYL DN')
            if up_addr is None or dn_addr is None:
                self.append_status_log("Warning: CUTTER CYL UP or CUTTER CYL DN tag not found. Cannot confirm cutting.")
                return False
            up = bool(self.tag_manager.get_value(up_addr))
            dn = bool(self.tag_manager.get_value(dn_addr))
            if up and dn:
                # Cutting done
                self.emit_step_status("cutting", True, "Cutting done")
                # Reset coil
                cutter_coil_addr = self.tag_manager.get_address_by_description('CUTTER DOWN SOL')
                if cutter_coil_addr is not None:
                    self.tag_manager.set_value(cutter_coil_addr, False)
                self._cutting_in_progress = False
                if on_cut_complete:
                    on_cut_complete()
                return True
            # Timeout after 5 seconds
            if time.time() - self._cutting_timer_start > 5:
                self.append_status_log("Warning: Cutting timeout. Resetting cutting step.")
                self._cutting_in_progress = False
                return False
            return False

    def _select_bin(self, camera_data_ok, rework_needed=False):
        """
        Select bin position based on camera data and rework requirements.
        
        Args:
            camera_data_ok (bool): True if camera data is OK, False if failed
            rework_needed (bool): True if rework is needed (new feature)
        
        Returns:
            str: Position selected ('LEFT', 'RIGHT', 'CENTER')
        """
        # Get position control addresses
        left_pos_addr = self.tag_manager.get_address_by_description('LEFT POSITION', 58)
        right_pos_addr = self.tag_manager.get_address_by_description('RIGHT POSITION', 59)
        center_pos_addr = self.tag_manager.get_address_by_description('CENTER POSITION', 60)
        
        # Get coil addresses for position control
        bin1_left_addr = self.tag_manager.get_address_by_description('BIN1 LEFT', 110)
        bin2_right_addr = self.tag_manager.get_address_by_description('BIN2 RIGHT', 111)
        
        # Get reed switch addresses
        reed_right_addr = self.tag_manager.get_address_by_description('REED RIGHT', 51)
        reed_left_addr = self.tag_manager.get_address_by_description('REED LEFT', 52)
        reed_center_addr = self.tag_manager.get_address_by_description('REED CENTER', 53)
        
        # Determine position based on camera data and rework requirement
        if rework_needed:
            # REWORK: Move to CENTER position
            selected_position = 'CENTER'
            if center_pos_addr:
                self.tag_manager.set_value(center_pos_addr, True)
                QTimer.singleShot(1000, lambda: self.tag_manager.set_value(center_pos_addr, False))
            
            # Use position control system to move to center
            if hasattr(self, '_handle_advance_pulse_trigger'):
                # Call the position control system
                self._handle_advance_pulse_trigger()
            
            self.append_status_log(f"Bin selection: REWORK - Moving to CENTER position")
            
        elif camera_data_ok:
            # OK: Move to RIGHT position (BIN2)
            selected_position = 'RIGHT'
            if right_pos_addr:
                self.tag_manager.set_value(right_pos_addr, True)
                QTimer.singleShot(1000, lambda: self.tag_manager.set_value(right_pos_addr, False))
            
            # Use position control system to move to right
            if hasattr(self, '_handle_advance_pulse_trigger'):
                # Call the position control system
                self._handle_advance_pulse_trigger()
            
            self.append_status_log(f"Bin selection: OK - Moving to RIGHT position (BIN2)")
            
        else:
            # FAILED: Move to LEFT position (BIN1)
            selected_position = 'LEFT'
            if left_pos_addr:
                self.tag_manager.set_value(left_pos_addr, True)
                QTimer.singleShot(1000, lambda: self.tag_manager.set_value(left_pos_addr, False))
            
            # Use position control system to move to left
            if hasattr(self, '_handle_advance_pulse_trigger'):
                # Call the position control system
                self._handle_advance_pulse_trigger()
            
            self.append_status_log(f"Bin selection: FAILED - Moving to LEFT position (BIN1)")
        
        return selected_position
    
    def _check_rework_needed(self, camera_data_ok, vin=None):
        """
        Check if rework is needed based on various criteria.
        
        Args:
            camera_data_ok (bool): Camera data status
            vin (str): VIN number for rework tracking
            
        Returns:
            bool: True if rework is needed, False otherwise
        """
        # Check if rework tag is active
        rework_tag_addr = self.tag_manager.get_address_by_description('REWORK NEEDED', 62)
        if rework_tag_addr and self.tag_manager.get_value(rework_tag_addr):
            return True
        
        # Check if this VIN was previously marked as failed and needs rework
        if vin and hasattr(self, '_failed_vin_list'):
            if vin in getattr(self, '_failed_vin_list', []):
                return True
        
        # Check if manual rework mode is enabled
        rework_mode_addr = self.tag_manager.get_address_by_description('REWORK MODE', 63)
        if rework_mode_addr and self.tag_manager.get_value(rework_mode_addr):
            return True
        
        # Check if camera data is OK but quality check indicates rework
        quality_check_addr = self.tag_manager.get_address_by_description('QUALITY CHECK REWORK', 64)
        if quality_check_addr and self.tag_manager.get_value(quality_check_addr):
            return True
        
        return False
    
    def _add_failed_vin_to_rework_list(self, vin):
        """Add VIN to failed list for potential rework."""
        if not hasattr(self, '_failed_vin_list'):
            self._failed_vin_list = []
        if vin and vin not in self._failed_vin_list:
            self._failed_vin_list.append(vin)
            self.append_status_log(f"VIN {vin} added to rework list")
    
    def _remove_vin_from_rework_list(self, vin):
        """Remove VIN from rework list after successful processing."""
        if hasattr(self, '_failed_vin_list') and vin in self._failed_vin_list:
            self._failed_vin_list.remove(vin)
            self.append_status_log(f"VIN {vin} removed from rework list")

    def on_compact_basis_changed(self, text):
        if "Collection Tray" in text:
            self.compact_counting_basis = "collection_tray"
        elif "Laser Marking" in text:
            self.compact_counting_basis = "laser_marking"
        elif "Laser Complete" in text:
            self.compact_counting_basis = "laser_complete"

    def on_compact_fail_method_changed(self, text):
        if "Laser Error" in text:
            self.compact_fail_detection_method = "laser_error"
        elif "Laser Warning" in text:
            self.compact_fail_detection_method = "laser_warning"
        elif "Camera Error" in text:
            self.compact_fail_detection_method = "camera_error"

    def update_compact_counts(self):
        if not self.tag_manager:
            return
        try:
            collection_tray = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('COLLECTION TRAY', 37)))
            laser_marking = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING', 41)))
            laser_complete = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 42)))
            laser_error = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER CONTROLLER ERROR', 43)))
            laser_warning = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER CONTROLLER WARNING', 44)))
            camera_error = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('CAMERA ERROR', 34)))
            fail_condition = False
            if self.compact_fail_detection_method == "laser_error" and laser_error:
                fail_condition = True
            elif self.compact_fail_detection_method == "laser_warning" and laser_warning:
                fail_condition = True
            elif self.compact_fail_detection_method == "camera_error" and camera_error:
                fail_condition = True
            count_triggered = False
            if self.compact_counting_basis == "collection_tray":
                if collection_tray and not self.compact_last_collection_tray_state:
                    count_triggered = True
                self.compact_last_collection_tray_state = collection_tray
            elif self.compact_counting_basis == "laser_marking":
                if laser_marking and not self.compact_last_laser_marking_state:
                    count_triggered = True
                self.compact_last_laser_marking_state = laser_marking
            elif self.compact_counting_basis == "laser_complete":
                if laser_complete and not self.compact_last_laser_complete_state:
                    count_triggered = True
                self.compact_last_laser_complete_state = laser_complete
            if count_triggered:
                self.compact_total_count_val += 1
                if fail_condition:
                    self.compact_fail_count_val += 1
                self.compact_total_count.setText(str(self.compact_total_count_val))
                self.compact_fail_count.setText(str(self.compact_fail_count_val))
                self.compact_success_count.setText(str(self.compact_total_count_val - self.compact_fail_count_val))
        except Exception as e:
            print(f"[ERROR] Error updating compact label counts: {e}")

    def reset_compact_counts(self):
        self.compact_total_count_val = 0
        self.compact_fail_count_val = 0
        self.compact_total_count.setText("0")
        self.compact_fail_count.setText("0")
        self.compact_success_count.setText("0")
        self.compact_last_collection_tray_state = False
        self.compact_last_laser_marking_state = False
        self.compact_last_laser_complete_state = False

    def _show_fault_reset_auth_dialog(self):
        """Show fault reset authentication dialog with fingerprint and admin login options"""
        dlg = QDialog(self)
        dlg.setWindowTitle("Fault Reset Authentication")
        dlg.setFixedSize(350, 200)
        layout = QVBoxLayout(dlg)
        
        info_label = QLabel("Authentication required for Fault Reset (Admin/Engineer only)")
        info_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(info_label)
        
        # Add fingerprint bypass checkbox
        self.fingerprint_bypass_check = QCheckBox("Bypass Fingerprint Authentication")
        self.fingerprint_bypass_check.setStyleSheet("color: #ff9800; font-weight: bold;")
        layout.addWidget(self.fingerprint_bypass_check)
        
        button_layout = QHBoxLayout()
        fingerprint_btn = QPushButton("Fingerprint Auth")
        admin_login_btn = QPushButton("Admin Login")
        cancel_btn = QPushButton("Cancel")
        
        fingerprint_btn.setStyleSheet("background: #4CAF50; color: white; font-weight: bold;")
        admin_login_btn.setStyleSheet("background: #2196F3; color: white; font-weight: bold;")
        
        button_layout.addWidget(fingerprint_btn)
        button_layout.addWidget(admin_login_btn)
        button_layout.addWidget(cancel_btn)
        layout.addLayout(button_layout)
        
        # Connect signals
        fingerprint_btn.clicked.connect(lambda: self._try_fingerprint_auth(dlg))
        admin_login_btn.clicked.connect(lambda: self._try_admin_login_auth(dlg))
        cancel_btn.clicked.connect(dlg.reject)
        
        if dlg.exec_() == QDialog.Accepted:
            # Authentication successful, proceed with fault reset (skip auth check)
            self._perform_fault_reset_actions()

    def _try_fingerprint_auth(self, dialog):
        """Try fingerprint authentication using SAVIOR DB"""
        try:
            # Get SAVIOR database settings
            savior_settings = self.db_settings.get('savior_database', {})
            savior_conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={savior_settings.get('server', 'DESKTOP-T253B5U')};DATABASE={savior_settings.get('name', 'SAVIOR')};UID={savior_settings.get('username', 'sa')};PWD={savior_settings.get('password', 'sql_123')}"
            
            with pyodbc.connect(savior_conn_str) as savior_conn:
                with savior_conn.cursor() as c:
                    # Get latest CARD_NO from TEMPDATA
                    c.execute("SELECT TOP 1 CARD_NO FROM TEMPDATA ORDER BY ID DESC")
                    row = c.fetchone()
                    
                    if not row or not row[0]:
                        QMessageBox.warning(dialog, "Authentication Failed", "No fingerprint detected.")
                        return
                    
                    card_no = str(row[0]).strip()
                    
                    # Extract paycode parts
                    if len(card_no) >= 4:
                        paycode1 = card_no[:2]
                        paycode2 = card_no[2:4]
                    else:
                        paycode1 = card_no
                        paycode2 = ""
            
            # Check against MESDB3 users table
            conn_str = get_sqlserver_conn_str()
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    c.execute("""
                        SELECT username, role FROM users 
                        WHERE (finger_id = ? OR finger_id = ?) AND role IN ('admin', 'engineer')
                    """, (paycode1, paycode2))
                    
                    user = c.fetchone()
                    
                    if user:
                        QMessageBox.information(dialog, "Authentication Success", f"Authenticated: {user[0]} ({user[1]})")
                        dialog.accept()
                    else:
                        QMessageBox.warning(dialog, "Access Denied", "Only Admin/Engineer can reset faults.")
                        
        except Exception as e:
            QMessageBox.critical(dialog, "Error", f"Authentication failed: {e}")

    def _try_admin_login_auth(self, dialog):
        """Try admin login authentication"""
        username, ok = QInputDialog.getText(dialog, 'Admin Login', 'Enter admin username:')
        if not ok or not username:
            return
            
        password, ok = QInputDialog.getText(dialog, 'Admin Login', 'Enter admin password:', QLineEdit.Password)
        if not ok or not password:
            return
        
        try:
            # Check credentials against MESDB3
            conn_str = get_sqlserver_conn_str()
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    c.execute('SELECT username, role FROM users WHERE username=? AND password=? AND role IN (?, ?)', 
                             (username, password, 'admin', 'engineer'))
                    user = c.fetchone()
                    
                    if user:
                        QMessageBox.information(dialog, "Authentication Success", f"Authenticated: {user[0]} ({user[1]})")
                        dialog.accept()
                    else:
                        QMessageBox.warning(dialog, "Access Denied", "Invalid credentials or insufficient privileges.")
                        
        except Exception as e:
            QMessageBox.critical(dialog, 'Error', f'Authentication failed: {e}')

    # --- Latch Fault Logic (NEW) ---
    def _latch_fault(self, reason):
        """Enhanced fault latch mechanism with closable notification popups"""
        self._fault_latched = True
        self._fault_latch_reason = reason
        self._fault_timestamp = time.time()
        
        # ✅ CLEAR VIN NUMBER WHEN FAULT OCCURS
        if hasattr(self, 'vin_input') and self.vin_input:
            current_vin = self.vin_input.text().strip()
            if current_vin:
                self.vin_input.clear()
                self.append_status_log(f"VIN number '{current_vin}' cleared due to fault: {reason}")
        
        # Show fault reset button and resume options
        self.fault_reset_btn.setVisible(True)
        self.resume_option_dropdown.setVisible(True)
        
        # Start blinking effect
        self.fault_blink_timer.start(500)
        
        # Log fault with timestamp
        from datetime import datetime
        timestamp = datetime.now().strftime('%H:%M:%S')
        self.append_status_log(f"FAULT LATCHED [{timestamp}]: {reason}")
        
        # Show closable notification popup
        self._show_fault_notification_popup(reason, timestamp)
        
        # Emit fault signal for external monitoring
        if hasattr(self, 'fault_latched_signal'):
            self.fault_latched_signal.emit(reason, timestamp)
    
    def _show_fault_notification_popup(self, reason, timestamp):
        """Show closable fault notification popup"""
        try:
            # Create fault notification dialog
            fault_dialog = QDialog(self)
            fault_dialog.setWindowTitle("🚨 FAULT DETECTED")
            fault_dialog.setFixedSize(400, 300)
            fault_dialog.setStyleSheet("""
                QDialog {
                    background-color: #2b2b2b;
                    border: 2px solid #ff4444;
                    border-radius: 10px;
                }
                QLabel {
                    color: #ffffff;
                    font-size: 12px;
                    font-weight: bold;
                }
                QPushButton {
                    background-color: #ff4444;
                    color: white;
                    border: none;
                    padding: 8px 16px;
                    border-radius: 5px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #ff6666;
                }
                QPushButton:pressed {
                    background-color: #cc3333;
                }
            """)
            
            # Set modal behavior
            fault_dialog.setModal(True)
            fault_dialog.setWindowFlags(
                Qt.Dialog | 
                Qt.WindowStaysOnTopHint | 
                Qt.CustomizeWindowHint | 
                Qt.WindowTitleHint
            )
            
            # Create layout
            layout = QVBoxLayout(fault_dialog)
            layout.setSpacing(15)
            layout.setContentsMargins(20, 20, 20, 20)
            
            # Fault icon and title
            title_label = QLabel("🚨 CRITICAL FAULT DETECTED")
            title_label.setStyleSheet("color: #ff4444; font-size: 16px; font-weight: bold;")
            title_label.setAlignment(Qt.AlignCenter)
            layout.addWidget(title_label)
            
            # Timestamp
            time_label = QLabel(f"Time: {timestamp}")
            time_label.setStyleSheet("color: #cccccc; font-size: 11px;")
            time_label.setAlignment(Qt.AlignCenter)
            layout.addWidget(time_label)
            
            # Fault reason
            reason_label = QLabel(f"Fault: {reason}")
            reason_label.setStyleSheet("color: #ffffff; font-size: 13px; background-color: #333333; padding: 10px; border-radius: 5px;")
            reason_label.setWordWrap(True)
            reason_label.setAlignment(Qt.AlignCenter)
            layout.addWidget(reason_label)
            
            # Instructions
            instruction_label = QLabel("⚠️ System operation has been stopped.\nPlease resolve the issue and press 'Reset Fault' to continue.")
            instruction_label.setStyleSheet("color: #ffaa00; font-size: 12px; background-color: #2a2a2a; padding: 10px; border-radius: 5px;")
            instruction_label.setWordWrap(True)
            instruction_label.setAlignment(Qt.AlignCenter)
            layout.addWidget(instruction_label)
            
            # Buttons layout
            button_layout = QHBoxLayout()
            
            # Reset Fault button
            reset_btn = QPushButton("Reset Fault")
            reset_btn.setStyleSheet("""
                QPushButton {
                    background-color: #44aa44;
                    color: white;
                    border: none;
                    padding: 10px 20px;
                    border-radius: 5px;
                    font-weight: bold;
                    font-size: 12px;
                }
                QPushButton:hover {
                    background-color: #55bb55;
                }
                QPushButton:pressed {
                    background-color: #339933;
                }
            """)
            reset_btn.clicked.connect(lambda: self._handle_fault_reset_from_popup(fault_dialog))
            button_layout.addWidget(reset_btn)
            
            # Close button
            close_btn = QPushButton("Close")
            close_btn.setStyleSheet("""
                QPushButton {
                    background-color: #666666;
                    color: white;
                    border: none;
                    padding: 10px 20px;
                    border-radius: 5px;
                    font-weight: bold;
                    font-size: 12px;
                }
                QPushButton:hover {
                    background-color: #777777;
                }
                QPushButton:pressed {
                    background-color: #555555;
                }
            """)
            close_btn.clicked.connect(fault_dialog.close)
            button_layout.addWidget(close_btn)
            
            layout.addLayout(button_layout)
            
            # Show the dialog
            fault_dialog.show()
            
            # Store reference to prevent garbage collection
            if not hasattr(self, '_fault_popups'):
                self._fault_popups = []
            self._fault_popups.append(fault_dialog)
            
            # Auto-close after 30 seconds if not manually closed
            QTimer.singleShot(30000, lambda: self._auto_close_fault_popup(fault_dialog))
            
        except Exception as e:
            self.append_status_log(f"Error showing fault popup: {str(e)}")
    
    def _handle_fault_reset_from_popup(self, popup_dialog):
        """Handle fault reset from popup dialog"""
        try:
            # Reset the fault latch
            self._reset_fault_latch()
            
            # Close the popup
            popup_dialog.close()
            
            # Remove from popup list
            if hasattr(self, '_fault_popups') and popup_dialog in self._fault_popups:
                self._fault_popups.remove(popup_dialog)
                
        except Exception as e:
            self.append_status_log(f"Error handling fault reset from popup: {str(e)}")
    
    def _auto_close_fault_popup(self, popup_dialog):
        """Auto-close fault popup after timeout"""
        try:
            if popup_dialog.isVisible():
                popup_dialog.close()
                self.append_status_log("Fault popup auto-closed after 30 seconds")
                
                # Remove from popup list
                if hasattr(self, '_fault_popups') and popup_dialog in self._fault_popups:
                    self._fault_popups.remove(popup_dialog)
                    
        except Exception as e:
            self.append_status_log(f"Error auto-closing fault popup: {str(e)}")

    def _reset_fault_latch(self):
        self._fault_latched = False
        self._fault_latch_reason = ""
        self.fault_reset_btn.setVisible(False)
        self.resume_option_dropdown.setVisible(False)
        self.append_status_log("FAULT LATCH CLEARED by operator.")
        if  self.tower_lamps.current_operation == "ERROR" :
            self.tower_lamps.current_operation = "STOP"
            
        # Resume logic based on dropdown selection
        if self.resume_option_dropdown.currentIndex() == 0:
            self.append_status_log("Resuming from where stopped (retentive mode)")
            # Do NOT reset step statuses - let the timer continue and _update_live_status will pick up from current state
            # The function will naturally continue from where it left off due to the linear step logic
        else:
            self.append_status_log("Restarting from beginning")
            # Reset all step statuses for a fresh start
            for key in self.status_labels:
                self.emit_step_status(key, False, "")
            # Clear VIN input for a new cycle
            self.vin_input.setText("")
            # Note: Do NOT reset counting variables (cutting_count, total_count, fail_count) as they are production statistics
        
        self.fault_blink_timer.stop()
        self.fault_reset_btn.setStyleSheet("background-color: orange; color: white; font-weight: bold; font-size: 14px; border-radius: 6px; padding: 6px 18px;")

    def append_status_log(self, message):
        parent = self.parent()
        if parent and hasattr(parent, 'append_status_log'):
            parent.append_status_log(message)
        else:
            print(f"[STATUS LOG] {message}")

    def _process_camera_trg_result(self, ok_trg, trg_data):
        # This is the continuation of step 16 after the delay
       
        ok_trg, trg_data = self._camera_trg(trg_ok=True, trg_data=None)
        if "1" in trg_data:
            ok_trg = True
        elif "0" in trg_data:
            ok_trg = False
        else:
            ok_trg = False
        self.emit_step_status("camera_trg", ok_trg, f"response: {trg_data}")
        if not ok_trg:
            self._current_step = 16
            self.currentStepChanged.emit(self._current_step)
            return
        self._current_step = 17
        # Optionally, immediately trigger the next state update
        self._update_live_status()

    def _step21_camera_trigger(self):
        camera_trg_ok, camera_data2 = self._camera_trg(trg_ok=True, trg_data=None)
        # QMessageBox.information(self, "Camera TRG", f"Camera TRG response: {camera_data2}")
        if "TRG" in camera_data2:
            camera_trg_ok = True
        else:
            camera_trg_ok = False
        self.emit_step_status("camera_trg", camera_trg_ok, camera_data2)
        if not camera_trg_ok:
            self._current_step = 21
            self.currentStepChanged.emit(self._current_step)
            return
        self._current_step = 22
        # Optionally, immediately trigger the next state update
        self._update_live_status()

    def on_step_reset_clicked(self):
        self._current_step = 1
        self._cycle_active = False
        self.vin_input.clear()
        self.currentStepChanged.emit(self._current_step)
        self._update_live_status()




    def on_fault_reset_clicked(self):
        """Unified handler for Fault Reset button. Performs all reset actions and handles authentication/latch logic."""
        # If authentication is required, show dialog
        if hasattr(self, 'require_fault_reset_auth') and self.require_fault_reset_auth:
            self._show_fault_reset_auth_dialog()
            return
        
        self._perform_fault_reset_actions()

    def _perform_fault_reset_actions(self):
        """Perform actual fault reset actions without authentication check"""
        # If fault is latched, handle latch logic
        if getattr(self, '_fault_latched', False):
            self._reset_fault_latch()
        else:
            # 1. Reset all latched faults (coils)
            if hasattr(self, '_handle_fault_reset_all'):
                self._handle_fault_reset_all()
            # 2. Reset laser error (set FAULT RESET coil)
            if hasattr(self, '_reset_laser_error'):
                self._reset_laser_error()
            # 3. Clear/acknowledge alarms
            if hasattr(self, '_handle_fault_reset'):
                self._handle_fault_reset()
            # 4. Reset manual marking state
            if hasattr(self, 'reset_fault'):
                self.reset_fault()

    def update_current_step_label(self, step):
        self.current_step_label.setText(f"Current Step: {step}")
        # Log step movement to SQL event_log (best-effort)
        try:
            log_event('MESMarking', 'STEP', f'Moved to step {step}')
        except Exception:
            pass

    # --- Servo Monitor Methods ---

    def _handle_trim_line_bin_move(self):
        """Drive bin coils based on MES trim_line without blocking other steps.
        - A2: move to center using one-shot actuation and wait flag + timeout.
        - A1: set BIN2 ON, BIN1 OFF.
        """
        try:
            wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
        except Exception:
            mes_row = None
        if mes_row is None:
            return
        trim_line = str(mes_row.get('trim_line', '')).strip().upper()

        # Addresses
        bin1_addr_fwd = self.tag_manager.get_address_by_description('BIN1 SELECT', 103)
        bin2_addr_rev = self.tag_manager.get_address_by_description('BIN2 SELECT', 104)

        if trim_line == 'A2':
            # Read reed FB values
            addr_rl = self.tag_manager.get_address_by_description('REED LEFT FB', 52)
            addr_rr = self.tag_manager.get_address_by_description('REED RIGHT FB', 51)
            addr_rc = self.tag_manager.get_address_by_description('REED CENTER FB', 53)
            rl = bool(self.tag_manager.get_value(addr_rl)) if addr_rl is not None else False
            rr = bool(self.tag_manager.get_value(addr_rr)) if addr_rr is not None else False
            rc = bool(self.tag_manager.get_value(addr_rc)) if addr_rc is not None else False

            # Init wait flags
            if not hasattr(self, '_center_wait_active'):
                self._center_wait_active = False
                self._center_wait_start = 0.0
            center_wait_timeout = 10.0

            # Already at/near center -> ensure coils off
            if rc or (not rl and not rr):
                try:
                    if bin1_addr_fwd is not None and bool(self.tag_manager.get_value(bin1_addr_fwd)):
                        self.modbus_io.write_output(bin1_addr_fwd, False)
                        self.tag_manager.set_value(bin1_addr_fwd, False)
                    if bin2_addr_rev is not None and bool(self.tag_manager.get_value(bin2_addr_rev)):
                        self.modbus_io.write_output(bin2_addr_rev, False)
                        self.tag_manager.set_value(bin2_addr_rev, False)
                except Exception:
                    pass
                self._center_wait_active = False
                return

            # From RIGHT -> drive BIN2
            if rr:
                bin1_fwd_val = bool(self.tag_manager.get_value(bin1_addr_fwd)) if bin1_addr_fwd is not None else False
                bin2_rev_val = bool(self.tag_manager.get_value(bin2_addr_rev)) if bin2_addr_rev is not None else False
                if not self._center_wait_active:
                    try:
                        if bin1_fwd_val and bin1_addr_fwd is not None:
                            self.modbus_io.write_output(bin1_addr_fwd, False)
                            self.tag_manager.set_value(bin1_addr_fwd, False)
                        if not bin2_rev_val and bin2_addr_rev is not None:
                            self.modbus_io.write_output(bin2_addr_rev, True)
                            self.tag_manager.set_value(bin2_addr_rev, True)
                    except Exception:
                        pass
                    self._center_wait_active = True
                    self._center_wait_start = time.time()
                    self.emit_step_status("bin_select", True, "Moving to center (from RIGHT)")
                # Wait non-blocking
                if not rc and (time.time() - self._center_wait_start > center_wait_timeout):
                    try:
                        if bin2_addr_rev is not None:
                            self.modbus_io.write_output(bin2_addr_rev, False)
                            self.tag_manager.set_value(bin2_addr_rev, False)
                    except Exception:
                        pass
                    self._center_wait_active = False
                    self._latch_fault("Center sensor timeout", "Center FB did not turn ON")
                if rc:
                    try:
                        if bin2_addr_rev is not None:
                            self.modbus_io.write_output(bin2_addr_rev, False)
                            self.tag_manager.set_value(bin2_addr_rev, False)
                    except Exception:
                        pass
                    self._center_wait_active = False
                    self.emit_step_status("bin_select", True, "Centered")
                return

            # From LEFT -> drive BIN1
            if rl:
                bin1_fwd_val = bool(self.tag_manager.get_value(bin1_addr_fwd)) if bin1_addr_fwd is not None else False
                bin2_rev_val = bool(self.tag_manager.get_value(bin2_addr_rev)) if bin2_addr_rev is not None else False
                if not self._center_wait_active:
                    try:
                        if bin2_rev_val and bin2_addr_rev is not None:
                            self.modbus_io.write_output(bin2_addr_rev, False)
                            self.tag_manager.set_value(bin2_addr_rev, False)
                        if not bin1_fwd_val and bin1_addr_fwd is not None:
                            self.modbus_io.write_output(bin1_addr_fwd, True)
                            self.tag_manager.set_value(bin1_addr_fwd, True)
                    except Exception:
                        pass
                    self._center_wait_active = True
                    self._center_wait_start = time.time()
                    self.emit_step_status("bin_select", True, "Moving to center (from LEFT)")
                # Wait non-blocking
                if not rc and (time.time() - self._center_wait_start > center_wait_timeout):
                    try:
                        if bin1_addr_fwd is not None:
                            self.modbus_io.write_output(bin1_addr_fwd, False)
                            self.tag_manager.set_value(bin1_addr_fwd, False)
                    except Exception:
                        pass
                    self._center_wait_active = False
                    self._latch_fault("Center sensor timeout", "Center FB did not turn ON")
                if rc:
                    try:
                        if bin1_addr_fwd is not None:
                            self.modbus_io.write_output(bin1_addr_fwd, False)
                            self.tag_manager.set_value(bin1_addr_fwd, False)
                    except Exception:
                        pass
                    self._center_wait_active = False
                    self.emit_step_status("bin_select", True, "Centered")
                return

        elif trim_line == 'A1':
            # BIN2 ON, BIN1 OFF
            try:
                if bin2_addr_rev is not None and not bool(self.tag_manager.get_value(bin2_addr_rev)):
                    self.modbus_io.write_output(bin2_addr_rev, True)
                    self.tag_manager.set_value(bin2_addr_rev, True)
                    self.emit_step_status("bin_select", True, "Bin2 selected")
                if bin1_addr_fwd is not None and bool(self.tag_manager.get_value(bin1_addr_fwd)):
                    self.modbus_io.write_output(bin1_addr_fwd, False)
                    self.tag_manager.set_value(bin1_addr_fwd, False)
            except Exception:
                pass
   


# Backward compatibility export for legacy imports
MESMarkingLivePanel = MesMarking

# --- Example Usage --- #
if __name__ == '__main__':
    import os
    # Local imports for standalone run to avoid NameError
    from tags import TagManager
    from plant_layout_ui_qt import PlantLayoutUIQt
    from PyQt5.QtGui import QPixmap
    # Create dummy icons folder and files if they don't exist
    if not os.path.exists('icons'):
        os.makedirs('icons')
    if not os.path.exists('icons/servo.png'):
        img = QPixmap(64, 64)
        img.fill(QColor("blue"))
        img.save('icons/servo.png')
    if not os.path.exists('icons/cutter.png'):
        img = QPixmap(64, 64)
        img.fill(QColor("red"))
        img.save('icons/cutter.png')

    app = QApplication(sys.argv)
    tm = TagManager() # Assumes tags.json exists
    main_win = PlantLayoutUIQt(tm)
    main_win.load_layout() # Load sample data
    main_win.setWindowTitle("Plant Layout (PyQt5)")
    main_win.resize(1200, 800)
    main_win.show()
    sys.exit(app.exec_())


